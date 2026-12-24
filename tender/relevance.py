"""Candidate discovery only. Word forms and related terms never certify a tender spec."""
import re
from functools import lru_cache
from snowballstemmer.russian_stemmer import RussianStemmer
from .matching import exact_model, norm

STOP = set("и или для из с со в во на по к под от до за без при купить цена товар товары".split())
ADJECTIVE = re.compile(r"(?:ый|ий|ой|ая|яя|ое|ее|ые|ие|ого|его|ому|ему|ую|юю|ым|им|ых|их|ыми|ими)$")
ACCESSORIES = {"ножк", "чехол", "креплен", "кронштейн", "картридж", "кабел", "зарядк", "подставк", "столешниц"}
# Directional discovery expansions: steel is metal, but metal is not necessarily steel.
RELATED = {
    "металлическ": {"металл", "стальн", "стал", "железн", "желез", "нержавейк", "нержавеющ"},
    "металл": {"металлическ", "стальн", "стал", "железн", "желез", "нержавейк", "нержавеющ"},
    "нержавеющ": {"нержавейк"}, "нержавейк": {"нержавеющ"},
    "кухон": {"кухн"}, "кухн": {"кухон"},
    "бумажн": {"бумаг"}, "бумаг": {"бумажн"},
}


def words(text):
    return [t for t in re.findall(r"[\w]+", re.sub(r"\bа-?([0-6])\b",r"a\1",norm(text))) if len(t) >= 2 and t not in STOP]


@lru_cache(maxsize=12000)
def stem(word):
    # A fresh instance avoids sharing mutable Snowball state between source threads.
    return RussianStemmer().stemWord(word) if re.fullmatch(r"[а-я]+", word) else word


def subject(tokens):
    return next((t for t in tokens if not ADJECTIVE.search(t) and not t.isdecimal()), tokens[0])


def query_variants(query, model=""):
    original = (query + " " + model).strip()
    tokens = words(query)
    variants = [original]
    if model:
        variants.append(model)
    elif tokens:
        stems = {stem(t) for t in tokens}
        if 'стол' in stems and any(k.startswith('монтаж') for k in stems):
            variants.extend(['стол монтажный','стол для сборочных работ'])
        if "стол" in stems and stems & {"кухон", "кухн", "разделочн", "нержавеющ", "нержавейк"}:
            variants.append("стол производственный")
        if len(tokens) > 2:
            head = subject(tokens)
            other = next((t for t in tokens if t != head), "")
            variants.append(head + " " + other)
    return list(dict.fromkeys(variants))[:3]


def assess(product, query, model=""):
    tokens = list(dict.fromkeys(words(query)))
    title = product.get("title", "")
    model_text = title + " " + product.get("model", "")
    if not tokens or (model and not exact_model(model, model_text)):
        return {"accepted": False}
    head = stem(subject(tokens))
    # An accessory naming its target after 'для' is not the target product itself.
    leading = re.split(r"\b(?:для|к|под)\b", norm(title), maxsplit=1)[0]
    title_words = words(leading)
    title_stems = {stem(t) for t in title_words}
    if head not in title_stems:
        return {"accepted": False}
    if title_words and stem(title_words[0]) in ACCESSORIES and head != stem(title_words[0]):
        return {"accepted": False}
    evidence = model_text + " " + " ".join(f"{k} {v}" for k, v in product.get("specs", {}).items())
    available = {stem(t) for t in words(evidence)}
    matched, missing, expanded = [], [], []
    for token in tokens:
        key = stem(token)
        alternatives = set(RELATED.get(key, ()))
        if head == "стол" and key in ("кухон", "кухн"):
            alternatives.update(("разделочн", "производствен"))
        if key in available:
            matched.append(token)
        elif alternatives & available:
            matched.append(token)
            expanded.append(token)
        else:
            missing.append(token)
    # Keep promising candidates with one absent descriptive word, but preserve codes/numbers.
    accepted = not missing or (len(tokens) >= 3 and len(missing) == 1 and len(matched) >= 2
                               and not any(re.search(r"\d", t) for t in missing))
    note = []
    if expanded:
        note.append("Близкие термины в поиске: " + ", ".join(expanded) + ". Проверьте по ТЗ")
    if missing:
        note.append("В названии и характеристиках не найдено: " + ", ".join(missing))
    return {"accepted": accepted, "matched": matched, "missing": missing, "expanded": expanded,
            "note": ". ".join(note), "score": round(len(matched) / len(tokens) * 100)}


def relevant(product, query, model=""):
    return assess(product, query, model)["accepted"]


def select_candidates(products, query, model=""):
    selected = []
    for product in products:
        match = assess(product, query, model)
        if match["accepted"]:
            selected.append({**product, "search_match": match})
    return selected
