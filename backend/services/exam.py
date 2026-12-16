"""Steps 3-5: paper generation and automatic evaluation."""
import json
import random
import re
from datetime import datetime, timedelta, timezone

from ..db import execute, one, query
from ..util import loads

GRACE_SECONDS = 15
TOPICS_PER_PAPER = 7
LETTERS = ["A", "B", "C", "D"]
ANCHORED = re.compile(r"(of the above|of these|both |all of|none of)", re.I)


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def pick_questions(rows: list[dict], count: int, rng=random) -> list[dict]:
    """Random set spread over a few topics so that each topic score means something."""
    by_topic = {}
    for row in rows:
        by_topic.setdefault(row["topic"], []).append(row)
    topics = list(by_topic)
    rng.shuffle(topics)
    for group in by_topic.values():
        rng.shuffle(group)
    chosen, active = [], topics[:TOPICS_PER_PAPER]
    spare = topics[TOPICS_PER_PAPER:]
    while len(chosen) < count and active:
        for topic in list(active):
            if len(chosen) >= count:
                break
            if by_topic[topic]:
                chosen.append(by_topic[topic].pop())
            else:
                active.remove(topic)
                if spare:
                    active.append(spare.pop())
    rng.shuffle(chosen)
    return chosen


def option_order(question: dict, rng=random) -> list[str]:
    options = [question["option_a"], question["option_b"], question["option_c"], question["option_d"]]
    order = LETTERS[:]
    if any(ANCHORED.search(o) for o in options):
        return order  # "All of the above" and friends only make sense in the authored order
    rng.shuffle(order)
    return order


def start_attempt(user_id: int, assessment: dict) -> int:
    rows = query("SELECT * FROM questions WHERE category=? AND active=1", (assessment["category"],))
    chosen = pick_questions(rows, assessment["num_questions"])
    paper = [{"question_id": q["id"], "order": option_order(q)} for q in chosen]
    attempt_no = one("SELECT COALESCE(MAX(attempt_no),0)+1 AS n FROM attempts WHERE user_id=? AND assessment_id=?",
                     (user_id, assessment["id"]))["n"]
    started = now()
    attempt_id = execute(
        "INSERT INTO attempts(user_id,assessment_id,attempt_no,paper,started_at,expires_at) VALUES(?,?,?,?,?,?)",
        (user_id, assessment["id"], attempt_no, json.dumps(paper), iso(started),
         iso(started + timedelta(minutes=assessment["duration_min"]))))
    for item in paper:
        execute("INSERT INTO attempt_answers(attempt_id,question_id) VALUES(?,?)",
                (attempt_id, item["question_id"]))
    return attempt_id


def paper_for(attempt: dict) -> list[dict]:
    """The paper as the student sees it: shuffled options, no answers."""
    paper = json.loads(attempt["paper"])
    saved = {r["question_id"]: r["selected"] for r in
             query("SELECT question_id, selected FROM attempt_answers WHERE attempt_id=?", (attempt["id"],))}
    out = []
    for item in paper:
        q = one("SELECT * FROM questions WHERE id=?", (item["question_id"],))
        out.append({"id": q["id"], "question": q["question"], "topic": q["topic"],
                    "difficulty": q["difficulty"],
                    "options": [{"key": k, "text": q[f"option_{k.lower()}"]} for k in item["order"]],
                    "selected": saved.get(q["id"])})
    return out


def save_answers(attempt: dict, answers: dict):
    ids = {str(p["question_id"]) for p in json.loads(attempt["paper"])}
    for qid, selected in answers.items():
        if str(qid) in ids and selected in (*LETTERS, None):
            execute("UPDATE attempt_answers SET selected=? WHERE attempt_id=? AND question_id=?",
                    (selected, attempt["id"], int(qid)))


def grade(attempt: dict, auto: bool = False):
    execute("UPDATE attempt_answers SET is_correct = COALESCE(selected = (SELECT answer FROM questions q "
            "WHERE q.id=attempt_answers.question_id), 0) WHERE attempt_id=?", (attempt["id"],))
    topics, correct, total = {}, 0, 0
    for row in query("SELECT q.topic, a.is_correct FROM attempt_answers a JOIN questions q "
                     "ON q.id=a.question_id WHERE a.attempt_id=?", (attempt["id"],)):
        t = topics.setdefault(row["topic"], {"correct": 0, "total": 0})
        t["total"] += 1
        t["correct"] += row["is_correct"]
        total += 1
        correct += row["is_correct"]
    score = round(100 * correct / total, 1) if total else 0.0
    execute("UPDATE attempts SET status='submitted', submitted_at=?, score=?, topic_scores=?, auto_submitted=? "
            "WHERE id=?", (iso(now()), score, json.dumps(topics), int(auto), attempt["id"]))
    return loads(one("SELECT * FROM attempts WHERE id=?", (attempt["id"],)), "topic_scores")


def expired(attempt: dict) -> bool:
    return now() > parse(attempt["expires_at"]) + timedelta(seconds=GRACE_SECONDS)
