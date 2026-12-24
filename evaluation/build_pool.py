"""Collect open lots and choose 30 candidates for each supplier profile.

Reads only Goszakup and MITWORK, one page at a time with the pauses their robots.txt asks for.
Candidates are a shuffled union of BM25, similarity and random picks, so neither ranking decides alone.
"""
import argparse
import re
import sys
from common import CORPUS, MEMBERS, POOL, order, read, votes_path, write, HERE

SIZE = 30


def collect():
    from tender.autosearch import listing_url, match, parse_listing, validate
    from tender.network import Network
    network, found = Network(), read(CORPUS, {})
    words = sorted({w for p in read(HERE / "profiles.json") for w in p["search"] + p["around"]})
    for word in words:
        for source in ("public_goszakup", "public_mitwork"):
            spec = validate({"category": "custom", "query": word, "sources": [source]})
            try:
                html, final = network.get(listing_url(source, word, spec))
                rows, _ = parse_listing(html, final, source)
            except Exception as exc:
                print(f"{word}, {source}: {exc}", file=sys.stderr)
                continue
            for r in rows:
                if match(r, spec)[0] != "excluded":
                    found[r["id"]] = {k: r.get(k) for k in ("id", "title", "raw_spec", "budget", "quantity", "url", "customer", "status", "lot_number", "method", "provider")}
            print(f"{word}, {source}: {len(rows)}")
        write(CORPUS, found)
    return found


def notice(lot):
    """One announcement keeps the same number in all its lots. Repeats with the same words count as one."""
    return re.sub(r"\W+", " ", f"{lot['title']} {lot['raw_spec'] or ''}".casefold()).strip()


def choose(corpus, profiles):
    from tender.ranking import ENCODER, Vectors, lot_text, scores
    if not ENCODER.ready():
        raise SystemExit("Нет файлов модели. Сначала выполните: python prepare_match.py")
    unique = {}
    for lot in sorted(corpus.values(), key=lambda r: r["id"]):
        unique.setdefault(notice(lot), lot)
    lots, vectors, used = list(unique.values()), Vectors(), set()
    texts, result = [lot_text(r) for r in lots], []
    for profile in profiles:
        best = {0.0: {}, 1.0: {}}
        for share, table in best.items():
            for _, found in scores(profile["offers"], texts, vectors, share):
                for i, value in found.items():
                    table[i] = max(table.get(i, 0), value[0])
        ranked = [sorted(t, key=lambda i: (-t[i], lots[i]["id"])) for t in best.values()]
        chance = sorted(range(len(lots)), key=lambda i: order(profile["id"], "any", lots[i]["id"]))
        picked = []
        def take(source, count):
            for i in source:
                if count and i not in used:
                    used.add(i)
                    picked.append(i)
                    count -= 1
        take(ranked[0], 11)
        take(ranked[1], 11)
        take(chance, SIZE - len(picked))
        if len(picked) < SIZE:
            raise SystemExit("Лотов не хватает. Повторите сбор позже: python evaluation/build_pool.py")
        picked.sort(key=lambda i: order(profile["id"], lots[i]["id"]))
        result.append({**{k: profile[k] for k in ("id", "split", "lang", "name", "offers")}, "lots": [lots[i] for i in picked]})
    return {"profiles": result}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--reuse", action="store_true", help="не ходить на площадки, взять собранные ранее лоты")
    options = args.parse_args()
    if any(read(votes_path(m)) for m in MEMBERS):
        raise SystemExit("Разметка уже начата. Новый набор сделал бы готовые оценки бесполезными.")
    corpus = read(CORPUS) if options.reuse else collect()
    if not corpus:
        raise SystemExit("Нет собранных лотов")
    pool = choose(corpus, read(HERE / "profiles.json"))
    write(POOL, pool)
    print(f"Пар: {sum(len(p['lots']) for p in pool['profiles'])}, лотов собрано: {len(corpus)}")


if __name__ == "__main__":
    main()
