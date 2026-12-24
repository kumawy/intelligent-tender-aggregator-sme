"""Compare BM25, the hybrid ranking and the manual search on the labelled pairs.

The weight is chosen on the development profiles only (--tune writes it) and is not changed afterwards.
A lot is relevant for Precision and Recall when its grade is 2. nDCG uses all three grades.
"""
import argparse
import math
from datetime import datetime, timezone
from common import HERE, MANUAL, MEMBERS, POOL, RESULTS, duties, read, votes_path, write

K = 10
METRICS = ("p10", "r10", "ndcg10")


def measure(ranking, grades):
    """ranking: lot ids, best first. grades: every labelled lot of the profile."""
    top = [grades.get(i, 0) for i in list(dict.fromkeys(ranking))[:K]]
    relevant = sum(g == 2 for g in grades.values())
    hits = sum(g == 2 for g in top)
    def gain(values):
        return sum((2 ** g - 1) / math.log2(n + 2) for n, g in enumerate(values))
    ideal = gain(sorted(grades.values(), reverse=True)[:K])
    return {"p10": hits / K, "r10": hits / relevant if relevant else None, "ndcg10": gain(top) / ideal if ideal else None, "relevant": relevant}


def rank(profile, share, vectors):
    from tender.ranking import lot_text, scores
    best = {}
    for _, found in scores(profile["offers"], [lot_text(r) for r in profile["lots"]], vectors, share):
        for i, value in found.items():
            best[i] = max(best.get(i, 0), value[0])
    ids = [r["id"] for r in profile["lots"]]
    return [ids[i] for i in sorted(range(len(ids)), key=lambda i: (-best.get(i, 0), ids[i]))]


def mean(rows):
    """Profiles without a single relevant lot are listed separately and do not enter the averages."""
    rows = [r for r in rows if r["relevant"]]
    return {**{m: sum(r[m] for r in rows) / len(rows) for m in METRICS}, "profiles": len(rows)} if rows else None


def labels(pool):
    """Final grades, agreement on the shared pairs and what is still missing. Original votes stay in their files."""
    votes = {m: read(votes_path(m), {}) for m in MEMBERS}
    resolved = read(HERE / "resolved.json", {})
    need = {m: {f"{p}/{lot['id']}" for p, lot in rows} for m, rows in duties(pool).items()}
    left = {m: len(need[m] - votes[m].keys()) for m in MEMBERS}
    grades, conflicts = {}, []
    for key in need["1"] | need["2"]:
        given = [votes[m][key]["grade"] for m in MEMBERS if key in need[m] and key in votes[m]]
        if len(set(given)) > 1 and key not in resolved:
            conflicts.append(key)
        elif given:
            grades[key] = resolved[key] if len(set(given)) > 1 else given[0]
    both = [(votes["1"][k]["grade"], votes["2"][k]["grade"]) for k in sorted(need["1"] & need["2"]) if k in votes["1"] and k in votes["2"]]
    return grades, left, sorted(conflicts), agreement(both)


def agreement(pairs):
    if not pairs:
        return None
    same = sum(a == b for a, b in pairs) / len(pairs)
    chance = sum(sum(a == g for a, _ in pairs) * sum(b == g for _, b in pairs) for g in (0, 1, 2)) / len(pairs) ** 2
    return {"pairs": len(pairs), "same": same, "kappa": (same - chance) / (1 - chance) if chance < 1 else 1.0}


def line(name, row):
    return f"{name:<28}" + "".join(f"{'нет' if row[m] is None else format(row[m], '.3f'):>10}" for m in METRICS)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--tune", action="store_true", help="подобрать вес на трёх профилях для настройки и сохранить его")
    options = args.parse_args()
    from tender.ranking import ENCODER, ROOT, Vectors, weights
    pool = read(POOL)
    if not pool:
        raise SystemExit("Нет набора пар. Сначала: python evaluation/build_pool.py")
    grades, left, conflicts, agreed = labels(pool)
    if any(left.values()):
        raise SystemExit("Разметка не закончена. Осталось: " + ", ".join(f"участник {m}: {n}" for m, n in left.items()))
    if conflicts:
        raise SystemExit("Обсудите спорные пары и впишите общий ответ (0, 1 или 2) в evaluation/resolved.json:\n" + "\n".join(conflicts))
    if not ENCODER.ready():
        raise SystemExit("Нет файлов модели. Сначала: python prepare_match.py")
    vectors = Vectors()
    known = {p["id"]: {lot["id"]: grades[f"{p['id']}/{lot['id']}"] for lot in p["lots"]} for p in pool["profiles"]}
    if options.tune:
        if read(RESULTS / "final.json"):
            raise SystemExit("Итоговое сравнение уже сделано. Менять вес после него нельзя.")
        dev = [p for p in pool["profiles"] if p["split"] == "dev"]
        table = [(share / 10, mean([measure(rank(p, share / 10, vectors), known[p["id"]]) for p in dev])) for share in range(11)]
        if not table[0][1]:
            raise SystemExit("В профилях для настройки нет подходящих лотов")
        for share, row in table:
            print(line(f"вес смысла {share}", row))
        share = max(table, key=lambda x: (round(x[1]["ndcg10"], 6), round(x[1]["p10"], 6), -x[0]))[0]
        write(ROOT / "weights.json", {"semantic": share, "tuned_on": [p["id"] for p in dev]})
        print(f"Сохранён вес {share}")
        return
    manual = read(MANUAL, {})
    result = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "semantic": weights(), "agreement": agreed, "profiles": {}, "without_relevant": []}
    rows = {}
    for p in (p for p in pool["profiles"] if p["split"] == "final"):
        numbers = {str(lot[k]): lot["id"] for lot in p["lots"] for k in ("lot_number", "id") if lot.get(k)}
        found = {"BM25": rank(p, 0.0, vectors), "Гибрид": rank(p, weights(), vectors)}
        if p["id"] in manual:
            found["Вручную"] = [numbers.get(str(n), f"outside-{n}") for n in manual[p["id"]]]
        measured = {name: measure(ids, known[p["id"]]) for name, ids in found.items()}
        result["profiles"][p["id"]] = {"lang": p["lang"], **measured}
        if not measured["BM25"]["relevant"]:
            result["without_relevant"].append(p["id"])
        for name, row in measured.items():
            rows.setdefault(name, []).append((p["lang"], row))
    result["mean"] = {name: mean([r for _, r in x]) for name, x in rows.items()}
    result["by_language"] = {lang: {name: mean([r for code, r in x if code == lang]) for name, x in rows.items()} for lang in ("ru", "kk")}
    write(RESULTS / "final.json", result)
    print(f"{'':<28}{'P@10':>10}{'R@10':>10}{'nDCG@10':>10}")
    for title, part in (("Все", result["mean"]), ("Русский", result["by_language"]["ru"]), ("Казахский", result["by_language"]["kk"])):
        for name, row in part.items():
            if row:
                print(line(f"{title}, {name} ({row['profiles']})", row))
    for key, row in result["profiles"].items():
        for name in rows:
            if name in row:
                print(line(f"{key}, {name}", row[name]))
    if result["without_relevant"]:
        print("Без подходящих лотов, в среднее не вошли: " + ", ".join(result["without_relevant"]))
    if agreed:
        print(f"Согласие на {agreed['pairs']} общих парах: {agreed['same']:.0%}, каппа {agreed['kappa']:.2f}")
    if "Вручную" not in rows:
        print("Ручного поиска нет: заполните evaluation/manual.json")
    elif len(rows["Вручную"]) < len(result["profiles"]):
        print("Ручной поиск есть не для всех профилей, средние сравнивать нельзя")


if __name__ == "__main__":
    main()
