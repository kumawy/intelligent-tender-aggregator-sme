"""Text ranking of lots and offers: BM25, multilingual similarity and their weighted mix.

Rules decide what is excluded (matching.py, lot_rules.py). This module only orders what is left
and never confirms a characteristic. Without the model file the BM25 part keeps working.
"""
import hashlib
import json
import math
import re
import sqlite3
import sys
import threading
from collections import Counter
from contextlib import closing
from pathlib import Path
from .relevance import stem, words
from .workstore import digest

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets" / "match"
K1, B = 1.2, 0.75
KZ_LETTERS = re.compile("[әғқңөұүһі]")
# Case, plural and possessive endings, longest first. Enough to join forms of one Kazakh noun.
KZ_ENDINGS = sorted(("лардың лердің дардың дердің тардың тердің ларды лерді дарды дерді тарды терді ларға лерге дарға дерге тарға терге "
                     "лары лері дары дері тары тері лар лер дар дер тар тер ның нің дың дің тың тің ға ге қа ке ды ді ты ті ны ні "
                     "дан ден тан тен да де та те мен бен пен сы сі").split(), key=len, reverse=True)
# General goods. An offer is compared with them first: the model gives every pair a high cosine.
REFERENCE = ["Бумага офисная", "Ноутбук", "Стол письменный", "Мыло жидкое", "Цемент", "Кабель силовой", "Молоко", "Перчатки", "Аккумулятор автомобильный",
             "Насос", "Краска", "Одеяло", "Лампа светодиодная", "Принтер", "Хлеб", "Труба стальная", "Куртка рабочая", "Холодильник", "Мешки для мусора",
             "Лекарственное средство", "Уголь", "Қағаз", "Үстел", "Сабын", "Киім", "Дәрі-дәрмек", "Компьютер жабдығы", "Азық-түлік"]


def dictionary():
    """Kazakh names of common goods: the model alone does not join them with Russian lots reliably."""
    try:
        return json.loads((ROOT / "kazakh.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


KAZAKH = dictionary()
PHRASES = {k: v for k, v in KAZAKH.items() if not k.isalpha()}
ENDING = re.compile("(?:" + "|".join([*KZ_ENDINGS, "ы", "і"]) + ")$")
VOICED = {"ғ": "қ", "г": "к", "б": "п"}


def base_form(word):
    """The dictionary form of a Kazakh word: үстелдері → үстел, орындығы → орындық."""
    for _ in range(3):
        for form in (word, word[:-1] + VOICED.get(word[-1:], word[-1:])):
            if form in KAZAKH:
                return form
        shorter = ENDING.sub("", word)
        if shorter == word or len(shorter) < 2:
            break
        word = shorter
    return ""


def russian(text):
    """The same text with known Kazakh names of goods written in Russian."""
    low = str(text).casefold()
    for phrase, value in PHRASES.items():
        low = low.replace(phrase, value)
    changed = low != str(text).casefold()
    result = []
    for word in re.findall(r"\w+|\W+", low):
        # A short Kazakh word can end like a Russian one, so without Kazakh letters only the exact name or a longer form counts.
        form = base_form(word) if word.isalpha() and (KZ_LETTERS.search(word) or word in KAZAKH or len(word) > 4 and KZ_LETTERS.search(low)) else ""
        result.append(KAZAKH[form] if form else word)
        changed = changed or bool(form)
    return "".join(result) if changed else str(text)


def tokens(text):
    result = []
    for word in words(russian(text)):
        if KZ_LETTERS.search(word) and len(word) > 5:
            word = next((word[:-len(e)] for e in KZ_ENDINGS if word.endswith(e) and len(word) - len(e) >= 3), word)
        else:
            word = stem(word)
        result.append(word)
    return result


class Bm25:
    """BM25 over a fixed set of texts. Scores are divided by the best score this query could get, so they stay in 0..1."""

    def __init__(self, documents):
        self.postings, self.size = {}, len(documents)
        counted = [Counter(tokens(d)) for d in documents]
        lengths = [sum(c.values()) for c in counted]
        average = (sum(lengths) / self.size if self.size else 0) or 1
        self.norm = [K1 * (1 - B + B * n / average) for n in lengths]
        for index, counts in enumerate(counted):
            for term, count in counts.items():
                self.postings.setdefault(term, []).append((index, count))

    def weight(self, term):
        found = len(self.postings.get(term, ()))
        value = math.log(1 + (self.size - found + 0.5) / (found + 0.5))
        # A bare number or a word no text contains (a brand, as a rule) says little about the kind of goods.
        return value * (0.5 if term.isdecimal() or not found else 1)

    def search(self, query):
        terms = list(dict.fromkeys(tokens(query)))
        best = sum(self.weight(t) for t in terms) or 1
        scores, found = {}, {}
        for term in terms:
            weight = self.weight(term)
            for index, count in self.postings.get(term, ()):
                scores[index] = scores.get(index, 0) + weight * min(1, count * (K1 + 1) / (count + self.norm[index]))
                found.setdefault(index, []).append(term)
        return {i: (s / best, found[i]) for i, s in scores.items()}


class Encoder:
    """multilingual-e5-small on the CPU, loaded on first use and shared by all accounts."""

    def __init__(self, directory=ROOT / "models"):
        self.directory, self.lock = Path(directory), threading.Lock()
        self.session = self.tokenizer = self.reference = None
        self.failed = False

    def ready(self):
        if self.session:
            return True
        with self.lock:
            if self.session or self.failed:
                return bool(self.session)
            try:
                import onnxruntime
                from tokenizers import Tokenizer
                self.tokenizer = Tokenizer.from_file(str(self.directory / "tokenizer.json"))
                self.tokenizer.enable_truncation(128)
                self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = 2
                self.session = onnxruntime.InferenceSession(str(self.directory / "model_int8.onnx"), options, providers=["CPUExecutionProvider"])
            except Exception:
                self.failed = True
        return bool(self.session)

    def encode(self, texts):
        import numpy as np
        parts = []
        for start in range(0, len(texts), 32):
            batch = self.tokenizer.encode_batch(texts[start:start + 32])
            ids = np.array([e.ids for e in batch], np.int64)
            mask = np.array([e.attention_mask for e in batch], np.int64)
            hidden = self.session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
            vectors = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            parts.append(vectors / np.linalg.norm(vectors, axis=1, keepdims=True))
        return np.concatenate(parts).astype(np.float32)

    def base(self):
        if self.reference is None:
            self.reference = self.encode(["passage: " + t for t in REFERENCE])
        return self.reference


ENCODER = Encoder()


class Vectors:
    """Keeps computed vectors on disk under a hash of the text, so a restart does not count them again."""

    def __init__(self, path=None, encoder=None):
        self.path, self.encoder = path, encoder or ENCODER
        if path:
            with closing(sqlite3.connect(path, timeout=15)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS vectors(id TEXT PRIMARY KEY,data BLOB NOT NULL)")

    def get(self, texts):
        import numpy as np
        keys = [hashlib.sha256(t.encode()).hexdigest() for t in texts]
        saved = {}
        if self.path:
            with closing(sqlite3.connect(self.path, timeout=15)) as db:
                for start in range(0, len(keys), 500):
                    part = keys[start:start + 500]
                    saved.update(db.execute(f"SELECT id,data FROM vectors WHERE id IN ({','.join('?' * len(part))})", part).fetchall())
        saved = {k: np.frombuffer(v, np.float32) for k, v in saved.items()}
        new = {k: t for k, t in zip(keys, texts) if k not in saved}
        if new:
            fresh = dict(zip(new, self.encoder.encode(list(new.values()))))
            saved.update(fresh)
            if self.path:
                with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
                    db.executemany("INSERT OR REPLACE INTO vectors VALUES(?,?)", [(k, v.tobytes()) for k, v in fresh.items()])
        return np.stack([saved[k] for k in keys])


def weights():
    """The share of similarity in the mix. evaluation/evaluate.py picks it on the development profiles only."""
    try:
        return min(1.0, max(0.0, float(json.loads((ROOT / "weights.json").read_text(encoding="utf-8"))["semantic"])))
    except (OSError, ValueError, KeyError, TypeError):
        return 0.5


def scores(queries, documents, vectors=None, semantic=None):
    """Yield (query index, {document index: (score, bm25, similarity, common words)}) for every query."""
    if not queries or not documents:
        return
    vectors = vectors or Vectors()
    share = weights() if semantic is None else semantic
    index = Bm25(documents)
    near = None
    if share and vectors.encoder.ready():
        import numpy as np
        left = vectors.get(["query: " + russian(q)[:600] for q in queries])
        near = left @ vectors.get(["passage: " + d[:600] for d in documents]).T
        usual = (left @ vectors.encoder.base().T).mean(1, keepdims=True)
        near = np.clip((near - usual) / 0.07, 0, 1)
    for number, query in enumerate(queries):
        found = index.search(query)
        result = {}
        for i in range(len(documents)) if near is not None else found:
            lexical, common = found.get(i, (0.0, []))
            close = float(near[number][i]) if near is not None else None
            total = lexical if close is None else (1 - share) * lexical + share * close
            if total > 0.05:
                result[i] = (total, lexical, close, common)
        yield number, result


def surface(query, common):
    """Common words the way the offer spells them, not as stems."""
    return list(dict.fromkeys(w for w in words(query) if not w.isdecimal() and any(t in common for t in tokens(w))))[:5]


def lot_text(row):
    return " ".join(str(row.get(k) or "") for k in ("title", "raw_spec"))[:900]


def annotate(products, request, vectors=None):
    """Offers of one lot: how close each title is to what the lot asks for."""
    if not products or not request.get("query"):
        return products
    query = " ".join(filter(None, (request.get("query"), request.get("model"))))
    titles = [str(p.get("title", ""))[:400] for p in products]
    try:
        found = next(scores([query], titles, vectors))[1]
    except Exception:
        return products
    return [{**p, "match": {"score": round(found[i][0] * 100), "words": surface(query, found[i][3])} if i in found else {"score": 0, "words": []}}
            for i, p in enumerate(products)]


def similar(products, query, vectors, limit=30):
    """Catalogue goods named with other words or in the other language. Always marked as needing a check."""
    if not products or not vectors.encoder.ready():
        return []
    found = next(scores([query], [str(p.get("title", ""))[:400] for p in products], vectors))[1]
    best = sorted(((v[2], i) for i, v in found.items() if (v[2] or 0) >= 0.7), reverse=True)[:limit]
    return [{**products[i], "search_match": {"accepted": True, "matched": [], "missing": [], "expanded": [],
             "note": "Название близко по смыслу, но слова другие. Сверьте с ТЗ", "score": round(v * 100)}} for v, i in best]


class Matcher:
    """Ranks the lots of one workspace against what the company sells. Counts in the background."""

    MAX_OFFERS = 3000

    def __init__(self, work):
        self.work, self.lock, self.thread = work, threading.Lock(), None
        self.vectors = Vectors(Path(work.app.data_dir) / "match.sqlite3")
        self.key, self.result = "", {}

    def offers(self):
        lines = [x.strip() for x in re.split(r"[\n;,]", str(self.work.profile().get("offers", ""))) if x.strip()]
        titles = [str(p.get("title", "")).strip()[:300] for p in self.work.app.store.catalog()]
        return list({t.casefold(): t for t in lines + titles if t}.values())[:self.MAX_OFFERS]

    def lots(self):
        db, rows = self.work.db, {}
        for run in db.list("hunt", 30):
            rows.update({r["id"]: r for r in run.get("items", [])})
        rows.update({r["id"]: r for r in db.list("tender", 2000)})
        rows.update({r["id"]: r for r in self.work.app.store.lots()})
        return {k: t for k, r in rows.items() if (t := lot_text(r)).strip()}

    def state(self):
        offers, lots = self.offers(), self.lots()
        key = digest([offers, sorted(lots.items()), weights()])
        with self.lock:
            busy = bool(self.thread and self.thread.is_alive())
            if key != self.key and not busy:
                self.thread = threading.Thread(target=self.count, args=(key, offers, lots), daemon=True)
                self.thread.start()
                busy = True
            return {"offers": len(offers), "busy": busy, "semantic": bool(ENCODER.session), "lots": self.result if offers else {}}

    def count(self, key, offers, lots):
        best = {}
        try:
            ids = list(lots)
            for number, found in scores(offers, list(lots.values()), self.vectors):
                for i, value in found.items():
                    if i not in best or value[0] > best[i][0]:
                        best[i] = (*value, offers[number])
            result = {ids[i]: {"score": round(v[0] * 100), "offer": v[4], "words": surface(v[4], v[3]), "near": v[2] is not None and v[2] >= 0.5}
                      for i, v in best.items()}
        except Exception:
            self.work.db.event("match", "main", "Не удалось сравнить лоты с вашими товарами")
            result = {}
        with self.lock:
            self.key, self.result = key, result
