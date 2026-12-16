"""The automated "AI System" lane: skill gaps -> recommendations -> readiness -> eligibility -> matching."""
import json

from ml import readiness_model

from ..db import execute, get_setting, one, query
from ..scoring import eligibility, readiness
from ..scoring.profile_score import profile_score
from ..util import loads
from . import matching
from .notify import notify, notify_admin

CATEGORIES = ("aptitude", "programming", "communication")


def student_record(user_id: int):
    """(user+profile row, onboarding dict) for a student."""
    profile = one("SELECT u.id, u.name, u.email, u.status, p.* FROM users u JOIN student_profiles p "
                  "ON p.user_id=u.id WHERE u.id=?", (user_id,))
    onboarding = one("SELECT * FROM student_onboarding WHERE user_id=?", (user_id,)) or {}
    loads(onboarding, "skills", "projects", "internships", "certifications", "preferred_roles")
    return profile, onboarding


def current_profile_score(user_id: int) -> dict:
    profile, onboarding = student_record(user_id)
    return profile_score(profile, onboarding, get_setting("profile_weights"))


def counted_attempts(user_id: int) -> dict:
    """The attempt that counts per category, following the best-or-latest setting."""
    order = "a.score DESC, a.attempt_no DESC" if get_setting("assessment")["score_policy"] == "best" \
        else "a.attempt_no DESC"
    out = {}
    for row in query("SELECT a.*, s.category FROM attempts a JOIN assessments s ON s.id=a.assessment_id "
                     f"WHERE a.user_id=? AND a.status='submitted' ORDER BY {order}", (user_id,)):
        out.setdefault(row["category"], loads(row, "topic_scores"))
    return out


def update_skill_gaps(user_id: int):
    threshold = get_setting("assessment")["gap_threshold"]
    execute("DELETE FROM skill_gaps WHERE user_id=?", (user_id,))
    insert = ("INSERT INTO skill_gaps(user_id,category,topic,score,correct,total,is_weak) "
              "VALUES(?,?,?,?,?,?,?)")
    for category, attempt in counted_attempts(user_id).items():
        topics = attempt["topic_scores"] or {}
        correct, total = sum(t["correct"] for t in topics.values()), sum(t["total"] for t in topics.values())
        execute(insert, (user_id, category, "", attempt["score"], correct, total,
                         int(attempt["score"] < threshold)))
        for topic, t in topics.items():
            pct = round(100 * t["correct"] / t["total"], 1)
            execute(insert, (user_id, category, topic, pct, t["correct"], t["total"], int(pct < threshold)))


def update_recommendations(user_id: int, force: bool = False):
    """Recommend videos for weak categories/topics, weakest first. `force` (a rejected placement
    review) recommends the weakest topics even when everything is above the threshold."""
    execute("UPDATE recommendations SET active=0 WHERE user_id=?", (user_id,))
    gaps = query("SELECT * FROM skill_gaps WHERE user_id=?", (user_id,))
    cats = {g["category"]: g for g in gaps if g["topic"] == ""}
    topics = sorted((g for g in gaps if g["topic"]), key=lambda g: (g["score"], -g["total"]))
    wanted = []
    for category, row in cats.items():
        mine = [t for t in topics if t["category"] == category]
        chosen = [t for t in mine if t["is_weak"]]
        if row["is_weak"] and not chosen:
            chosen = mine[:3]
        wanted += chosen[:4]
    if not wanted and force:
        wanted = topics[:4]
    for priority, gap in enumerate(sorted(wanted, key=lambda g: g["score"])):
        band = "beginner" if gap["score"] < 40 else "developing"
        rows = query("SELECT id FROM learning_resources WHERE category=? AND topic=? "
                     "ORDER BY (band=?) DESC, id LIMIT 2", (gap["category"], gap["topic"], band))
        for r in rows:
            execute("INSERT INTO recommendations(user_id,resource_id,priority) VALUES(?,?,?) "
                    "ON CONFLICT(user_id,resource_id) DO UPDATE SET active=1, priority=excluded.priority",
                    (user_id, r["id"], priority))


def update_readiness(user_id: int):
    """Store a new readiness score once all three assessments have been taken."""
    attempts = counted_attempts(user_id)
    if any(c not in attempts for c in CATEGORIES):
        return None
    profile, onboarding = student_record(user_id)
    settings = get_setting("readiness")
    components = {"profile": profile_score(profile, onboarding, get_setting("profile_weights"))["score"],
                  **{c: attempts[c]["score"] for c in CATEGORIES}}
    rule = readiness.rule_score(components, settings["weights"])
    features = readiness_model.student_features(profile, components["aptitude"],
                                                len(onboarding.get("internships") or []))
    probability, version, ml_factors = readiness_model.predict(features)
    final = readiness.final_score(rule, probability, settings)
    category = readiness.category_for(final, settings)
    factors = {"components": readiness.top_factors(components, settings["weights"]), "model": ml_factors}
    previous = latest_readiness(user_id)
    execute("INSERT INTO readiness_scores(user_id,profile_score,aptitude,programming,communication,rule_score,"
            "ml_probability,final_score,category,factors,model_version) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, components["profile"], components["aptitude"], components["programming"],
             components["communication"], round(rule, 1),
             None if probability is None else round(probability, 4), final, category,
             json.dumps(factors), version))
    if not previous or previous["category"] != category:
        notify(user_id, "Readiness updated", f"Your readiness score is {final} ({category}).", "/student")
    return latest_readiness(user_id)


def latest_readiness(user_id: int):
    row = one("SELECT * FROM readiness_scores WHERE user_id=? ORDER BY id DESC LIMIT 1", (user_id,))
    return loads(row, "factors")


def job_row(job_id: int):
    return loads(one("SELECT j.*, c.name AS company_name FROM job_descriptions j JOIN companies c "
                     "ON c.id=j.company_id WHERE j.id=?", (job_id,)), "required_skills", "eligible_departments")


def match_student(user_id: int, jobs=None):
    """Steps 10 and 11 for one student against active jobs."""
    profile, onboarding = student_record(user_id)
    if not profile or not onboarding.get("completed") or profile["status"] != "active":
        return
    jobs = jobs if jobs is not None else [
        job_row(r["id"]) for r in query("SELECT id FROM job_descriptions WHERE status='active'")]
    latest, settings = latest_readiness(user_id), get_setting("matching")
    for job in jobs:
        eligible, checks = eligibility.check(profile, latest, job, settings["eligible_categories"])
        old = one("SELECT * FROM job_matches WHERE user_id=? AND job_id=?", (user_id, job["id"]))
        if old and old["approval_status"] == "approved":
            continue  # an approved connection is a record; do not rewrite its evidence
        result = matching.score(onboarding, profile["department"], job, settings) if eligible else \
            {"match_score": None, "similarity": None, "skill_overlap": None,
             "matched_skills": [], "missing_skills": []}
        status = old["approval_status"] if old else "pending"
        # A rejected student returns to the review queue only after re-assessing.
        if status == "rejected" and one(
                "SELECT 1 FROM attempts WHERE user_id=? AND status='submitted' AND "
                "datetime(submitted_at) > datetime(?)", (user_id, old["reviewed_at"])):
            status = "pending"
        execute(
            "INSERT INTO job_matches(user_id,job_id,eligible,eligibility_reasons,match_score,similarity,"
            "skill_overlap,matched_skills,missing_skills,approval_status) VALUES(?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(user_id,job_id) DO UPDATE SET eligible=excluded.eligible,"
            "eligibility_reasons=excluded.eligibility_reasons, match_score=excluded.match_score,"
            "similarity=excluded.similarity, skill_overlap=excluded.skill_overlap,"
            "matched_skills=excluded.matched_skills, missing_skills=excluded.missing_skills,"
            "approval_status=excluded.approval_status, updated_at=datetime('now')",
            (user_id, job["id"], int(eligible), json.dumps(checks), result["match_score"], result["similarity"],
             result["skill_overlap"], json.dumps(result["matched_skills"]),
             json.dumps(result["missing_skills"]), status))
        if eligible and (not old or not old["eligible"]):
            notify(user_id, "New job match",
                   f"You match {job['title']} at {job['company_name']} ({result['match_score']}%).",
                   "/student/jobs")


def match_job(job_id: int):
    job = job_row(job_id)
    if not job or job["status"] != "active":
        return
    for row in query("SELECT id FROM users WHERE role='student' AND status='active'"):
        match_student(row["id"], [job])


def match_all():
    for row in query("SELECT id FROM users WHERE role='student' AND status='active'"):
        match_student(row["id"])


def after_assessment(user_id: int):
    update_skill_gaps(user_id)
    update_recommendations(user_id)
    if update_readiness(user_id):
        match_student(user_id)
        if one("SELECT 1 FROM job_matches WHERE user_id=? AND eligible=1 AND approval_status='pending'",
               (user_id,)):
            name = one("SELECT name FROM users WHERE id=?", (user_id,))["name"]
            notify_admin("Matches ready for review", f"{name} has job matches awaiting approval.",
                         "/admin/approvals")
