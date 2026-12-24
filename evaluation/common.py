"""Paths and small helpers shared by the evaluation scripts."""
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
POOL, CORPUS, MANUAL, RESULTS = HERE / "pool.json", HERE / "results" / "corpus.json", HERE / "manual.json", HERE / "results"
MEMBERS = ("1", "2")


def read(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(part, path)


def votes_path(member):
    return HERE / f"votes-{member}.json"


def order(*parts):
    """A repeatable shuffle key that says nothing about a ranking."""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


def duties(pool):
    """150 own pairs for each member and 15 of the other's: 30 pairs get both votes."""
    result = {m: [] for m in MEMBERS}
    for number, profile in enumerate(pool["profiles"]):
        lots = profile["lots"]
        half = len(lots) // 2
        parts = {"1": lots[:half], "2": lots[half:]}
        extra = {"1": 1 + number % 2, "2": 2 - number % 2}
        for member, other in (("1", "2"), ("2", "1")):
            for lot in parts[member] + parts[other][:extra[member]]:
                result[member].append((profile["id"], lot))
    return result
