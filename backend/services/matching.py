"""Step 11: AI job matching.

Model M3 (sentence-transformers/all-MiniLM-L6-v2, ONNX, CPU) embeds the student's profile text and
the job description; their cosine similarity is combined with an explicit skill-overlap check:

    match = (similarity_weight * similarity% + skill_weight * overlap%) / (similarity_weight + skill_weight)

`matched_skills` / `missing_skills` are exact: a required skill is matched only if it (or a listed
alias) is one of the student's skills or appears as a whole word in their profile or resume text.
"""
import re
import threading

import numpy as np

from .. import config

MODEL_DIR = config.MODELS_DIR / "all-MiniLM-L6-v2"
_lock = threading.Lock()
_model = None
_cache: dict[str, np.ndarray] = {}

ALIASES = [
    {"javascript", "js"}, {"typescript", "ts"}, {"python", "python3"},
    {"machine learning", "ml"}, {"artificial intelligence", "ai"},
    {"data structures", "dsa", "data structures and algorithms"},
    {"react", "react.js", "reactjs"}, {"node", "node.js", "nodejs"},
    {"c++", "cpp"}, {"c#", "csharp", "c sharp"},
    {"sql", "mysql", "postgresql", "sqlite", "sql server"},
    {"object oriented programming", "oop", "oops"},
    {"html", "html5"}, {"css", "css3"},
    {"amazon web services", "aws"}, {"communication", "communication skills"},
]


def _load():
    global _model
    with _lock:
        if _model is None:
            import onnxruntime as ort
            from tokenizers import Tokenizer
            tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
            tokenizer.enable_truncation(max_length=256)
            tokenizer.no_padding()
            session = ort.InferenceSession(str(MODEL_DIR / "model.onnx"), providers=["CPUExecutionProvider"])
            _model = (tokenizer, session)
    return _model


def available() -> bool:
    return (MODEL_DIR / "model.onnx").exists() and (MODEL_DIR / "tokenizer.json").exists()


def _embed_chunk(text: str) -> np.ndarray:
    tokenizer, session = _load()
    enc = tokenizer.encode(text)
    feeds = {"input_ids": np.array([enc.ids], dtype=np.int64),
             "attention_mask": np.array([enc.attention_mask], dtype=np.int64),
             "token_type_ids": np.array([enc.type_ids], dtype=np.int64)}
    feeds = {i.name: feeds[i.name] for i in session.get_inputs()}
    hidden = session.run(None, feeds)[0][0]                       # tokens x 384
    mask = feeds["attention_mask"][0][:, None]
    vector = (hidden * mask).sum(axis=0) / max(mask.sum(), 1)     # mean pooling
    return vector / (np.linalg.norm(vector) or 1)


def embed(text: str) -> np.ndarray:
    """Embed text of any length by averaging ~180-word chunks (the model truncates at 256 tokens)."""
    if text not in _cache:
        words = text.split() or ["none"]
        chunks = [" ".join(words[i:i + 180]) for i in range(0, min(len(words), 1800), 180)]
        vector = np.mean([_embed_chunk(c) for c in chunks], axis=0)
        if len(_cache) > 500:
            _cache.clear()
        _cache[text] = vector / (np.linalg.norm(vector) or 1)
    return _cache[text]


def similarity(a: str, b: str) -> float:
    return float(max(0.0, min(1.0, np.dot(embed(a), embed(b)))))


def _variants(skill: str) -> set[str]:
    key = skill.strip().lower()
    for group in ALIASES:
        if key in group:
            return group
    return {key}


def _mentions(text: str, term: str) -> bool:
    # Single letters such as "C" or "R" are too ambiguous to find in free text.
    if len(term) < 2:
        return False
    return re.search(rf"(?<![A-Za-z0-9+#]){re.escape(term)}(?![A-Za-z0-9+#])", text, re.I) is not None


def skill_overlap(required: list[str], skills: list[str], free_text: str) -> tuple[list, list]:
    have = {v for s in skills for v in _variants(s)}
    matched, missing = [], []
    for skill in required:
        variants = _variants(skill)
        if variants & have or any(_mentions(free_text, v) for v in variants):
            matched.append(skill)
        else:
            missing.append(skill)
    return matched, missing


def profile_text(onboarding: dict, department: str) -> str:
    def lines(items):
        return ". ".join(" ".join(str(v) for v in item.values() if v) if isinstance(item, dict) else str(item)
                         for item in items or [])
    return "\n".join(filter(None, [
        f"{department} student.",
        "Skills: " + ", ".join(onboarding.get("skills") or []),
        "Preferred roles: " + ", ".join(onboarding.get("preferred_roles") or []),
        "Projects: " + lines(onboarding.get("projects")),
        "Internships: " + lines(onboarding.get("internships")),
        "Certifications: " + lines(onboarding.get("certifications")),
        onboarding.get("resume_text") or "",
    ]))


def job_text(job: dict) -> str:
    return f"{job['title']}. {job['description']} Required skills: {', '.join(job['required_skills'])}."


def score(onboarding: dict, department: str, job: dict, weights: dict) -> dict:
    text = profile_text(onboarding, department)
    matched, missing = skill_overlap(job["required_skills"], onboarding.get("skills") or [], text)
    overlap = len(matched) / len(job["required_skills"]) if job["required_skills"] else None
    sim = similarity(text, job_text(job)) if available() else None
    parts = [(v, w) for v, w in ((sim, weights["similarity_weight"]), (overlap, weights["skill_weight"]))
             if v is not None and w > 0]
    total = sum(w for _, w in parts)
    return {
        "match_score": round(100 * sum(v * w for v, w in parts) / total, 1) if total else 0.0,
        "similarity": None if sim is None else round(100 * sim, 1),
        "skill_overlap": None if overlap is None else round(100 * overlap, 1),
        "matched_skills": matched,
        "missing_skills": missing,
    }
