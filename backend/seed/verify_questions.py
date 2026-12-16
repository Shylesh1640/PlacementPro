"""Prove the original questions are unchanged.

Compares the "original" entries of questions.json (and, if it exists, the database) with the
ORIGINAL SOURCES as they were committed before the data-layer reset (git commit 3d248ed):
the two SQL seed files and the fallback list that was hard-coded in the assessment page.
Run:  python backend/seed/verify_questions.py
"""
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "3d248ed"
# Fingerprint of the originals, so the check still works in a copy without git history.
EXPECTED_SHA256 = "dd590e696da70e5f0302123bab844be60fccdf78d58d095023f1f5ea80150612"


def key(category, question, options, answer):
    return (category, question, tuple(options), answer)


def from_git(path):
    return subprocess.run(["git", "show", f"{BASE}:{path}"], cwd=ROOT, capture_output=True,
                          check=True).stdout.decode("utf-8")


def original_sources():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE question_bank(question,option_a,option_b,option_c,option_d,correct_answer,"
               "topic,difficulty,category)")
    seed = from_git("supabase/migrations/002_seed_data.sql")
    for statement in re.findall(r"insert into public\.question_bank\b.*?\);\s*(?=\n|$)", seed, re.S | re.I):
        db.execute(statement.replace("public.", ""))
    big = from_git("supabase/migrations/003_questions.sql").replace("public.", "")
    db.executescript(big.replace("ON CONFLICT DO NOTHING", ""))
    out = [key(r[6], r[0], r[1:5], r[5]) for r in db.execute(
        "SELECT question,option_a,option_b,option_c,option_d,correct_answer,category FROM question_bank")]
    page = from_git("web/src/pages/student/AssessmentTake.tsx")
    block = page[page.index("const FALLBACK_QUESTIONS"):page.index("const TOTAL_SECONDS")]
    pattern = (r"id:'(fq\d+)',\s*question:'((?:[^'\\]|\\.)*)',\s*option_a:'([^']*)',\s*option_b:'([^']*)',"
               r"\s*option_c:'([^']*)',\s*option_d:'([^']*)',\s*correct_answer:'([ABCD])'")
    for m in re.finditer(pattern, block):
        out.append(key("programming" if m[1] == "fq9" else "aptitude", m[2], m.groups()[2:6], m[7]))
    return out


def report(label, expected, actual):
    missing, extra = Counter(expected) - Counter(actual), Counter(actual) - Counter(expected)
    total = sum(missing.values()) + sum(extra.values())
    print(f"{label}: {len(actual)} original questions, {total} differences")
    for item in list(missing)[:5]:
        print("   missing:", item[1][:90])
    for item in list(extra)[:5]:
        print("   changed/extra:", item[1][:90])
    return total


def main():
    seed = json.loads((ROOT / "backend/seed/questions.json").read_text(encoding="utf-8"))
    mine = [key(q["category"], q["question"], q["options"], q["answer"]) for q in seed if q["source"] == "original"]
    ordered = [[q["category"], q["question"], q["options"], q["answer"]] for q in seed if q["source"] == "original"]
    digest = hashlib.sha256(json.dumps(ordered, ensure_ascii=False).encode()).hexdigest()
    failures = 0 if digest == EXPECTED_SHA256 else 1
    print(f"questions.json fingerprint (content and order): {'matches' if not failures else 'DOES NOT MATCH'}")
    try:
        sources = original_sources()
        failures += report("questions.json vs original sources", sources, mine)
    except (subprocess.CalledProcessError, FileNotFoundError):
        sources = mine
        print(f"(git commit {BASE} not available: relying on the fingerprint)")
    db_path = ROOT / "backend/data/placement.db"
    if db_path.exists():
        db = sqlite3.connect(db_path)
        rows = [key(r[0], r[1], r[2:6], r[6]) for r in db.execute(
            "SELECT category,question,option_a,option_b,option_c,option_d,answer FROM questions "
            "WHERE source='original'")]
        failures += report("database vs original sources", sources, rows)
    print("RESULT:", "0 differences" if not failures else "DIFFERENCES FOUND")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
