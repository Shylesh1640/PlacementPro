"""PDF / CSV reports (step 16)."""
import csv
import io
from datetime import datetime
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
from matplotlib.figure import Figure
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..db import one, query
from ..util import loads
from . import pipeline

# A student counts as placed once the recruiter or the placement office has recorded "Selected".
PLACED = ("(m.interview_status='Selected' OR EXISTS(SELECT 1 FROM interviews i "
          "WHERE i.match_id=m.id AND i.status='Selected'))")
STYLES = getSampleStyleSheet()
CATEGORIES = ["Ready", "Needs Improvement", "At Risk", "Not assessed"]
PALETTE = ["#16A34A", "#F59E0B", "#EF4444", "#9CA3AF"]


def p(text, style="BodyText"):
    return Paragraph(escape(str(text)), STYLES[style])


def table(rows, widths=None):
    data = [[p(c) for c in row] for row in rows]
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D1D5DB")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF0FF")),
        ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def section(story, title, rows, empty, widths=None):
    story.append(p(title, "Heading2"))
    story.append(table(rows, widths) if len(rows) > 1 else p(empty))


def build(title, story) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, leftMargin=16 * mm, rightMargin=16 * mm)
    head = [p("Sri Balaji Polytechnic College", "Title"), p(title, "Heading1"),
            p(f"Generated {datetime.now():%d %b %Y %H:%M}"), Spacer(1, 4 * mm)]
    doc.build(head + story)
    return buffer.getvalue()


def student_header(profile):
    return table([["Name", profile["name"], "Register no", profile["register_no"]],
                  ["Department", profile["department"], "Semester", profile["semester"]],
                  ["CGPA", profile["cgpa"], "Backlogs", profile["backlogs"]],
                  ["10th %", profile["tenth_pct"], "12th / Diploma %", profile["twelfth_pct"]]],
                 [32 * mm, 56 * mm, 36 * mm, 45 * mm])


def breakdown_rows(score):
    return [["Component", "Points", "Maximum"]] + \
        [[b["label"], b["points"], b["max_points"]] for b in score["breakdown"]]


def profile_score_pdf(user_id) -> bytes:
    profile, _ = pipeline.student_record(user_id)
    score = pipeline.current_profile_score(user_id)
    return build("Profile Score Report", [
        student_header(profile), Spacer(1, 4 * mm), p(f"Profile Score: {score['score']} / 100", "Heading2"),
        table(breakdown_rows(score), [70 * mm, 30 * mm, 30 * mm])])


def student_pdf(user_id) -> bytes:
    profile, _ = pipeline.student_record(user_id)
    score = pipeline.current_profile_score(user_id)
    latest = pipeline.latest_readiness(user_id)
    story = [student_header(profile), Spacer(1, 3 * mm), p("Readiness", "Heading2")]
    if latest:
        story.append(p(f"Readiness score {latest['final_score']} / 100: {latest['category']}. "
                       f"Rule-based score {latest['rule_score']}; model probability "
                       f"{'n/a' if latest['ml_probability'] is None else round(latest['ml_probability'] * 100, 1)}"
                       f"{'' if latest['ml_probability'] is None else '%'} "
                       f"(model {latest['model_version'] or 'none'})."))
    else:
        story.append(p("Not yet available: all three assessments must be completed."))
    section(story, "Profile score", breakdown_rows(score), "")
    section(story, "Assessment performance", [["Assessment", "Attempt", "Score %", "Submitted", "Alerts"]] + [
        [r["title"], r["attempt_no"], r["score"], r["submitted_at"][:10], r["alerts"]] for r in query(
            "SELECT s.title, a.attempt_no, a.score, a.submitted_at, (SELECT COUNT(*) FROM proctor_events e "
            "WHERE e.attempt_id=a.id) AS alerts FROM attempts a JOIN assessments s ON s.id=a.assessment_id "
            "WHERE a.user_id=? AND a.status='submitted' ORDER BY a.id", (user_id,))], "No attempts yet.")
    section(story, "Skill gaps", [["Category", "Topic", "Score %"]] + [
        [r["category"], r["topic"] or "Overall", r["score"]] for r in query(
            "SELECT * FROM skill_gaps WHERE user_id=? AND is_weak=1 ORDER BY category, score", (user_id,))],
        "No gaps below the threshold.")
    section(story, "Training", [["Video", "Topic", "Status"]] + [
        [r["title"], r["topic"], r["status"]] for r in query(
            "SELECT l.title, l.topic, r.status FROM recommendations r JOIN learning_resources l "
            "ON l.id=r.resource_id WHERE r.user_id=? AND (r.active=1 OR r.status='watched')", (user_id,))],
        "No training recommended.", [100 * mm, 45 * mm, 25 * mm])
    matches = query(
        "SELECT m.*, j.title, c.name AS company_name FROM job_matches m JOIN job_descriptions j ON j.id=m.job_id "
        "JOIN companies c ON c.id=j.company_id WHERE m.user_id=?", (user_id,))
    for m in matches:
        loads(m, "eligibility_reasons", "matched_skills", "missing_skills")
    section(story, "Eligibility and job matches",
            [["Job", "Eligibility", "Match %", "Matched", "Missing", "Review"]] + [
                [f"{m['title']} ({m['company_name']})",
                 "Eligible" if m["eligible"] else "Not eligible: " + "; ".join(
                     c["name"] for c in m["eligibility_reasons"] if not c["passed"]),
                 m["match_score"] if m["match_score"] is not None else "-",
                 ", ".join(m["matched_skills"]), ", ".join(m["missing_skills"]), m["approval_status"]]
                for m in matches], "No jobs evaluated yet.",
            [38 * mm, 32 * mm, 18 * mm, 32 * mm, 30 * mm, 22 * mm])
    section(story, "Interviews and outcome", [["Company", "Role", "Round", "Date", "Mode", "Status"]] + [
        [r["company_name"], r["title"], r["round"], f"{r['date']} {r['time']}", r["mode"], r["status"]]
        for r in query(
            "SELECT i.*, j.title, c.name AS company_name FROM interviews i JOIN job_matches m ON m.id=i.match_id "
            "JOIN job_descriptions j ON j.id=m.job_id JOIN companies c ON c.id=j.company_id WHERE m.user_id=? "
            "ORDER BY i.date", (user_id,))], "No interviews yet.")
    placed = one(f"SELECT 1 FROM job_matches m WHERE m.user_id=? AND {PLACED}", (user_id,))
    story += [p("Placement outcome", "Heading2"), p("Placed (selected)" if placed else "Not yet placed")]
    return build("Student Placement Report", story)


def department_data(department=None) -> dict:
    if department == "Unassigned":
        where, args = "WHERE (p.department IS NULL OR p.department='')", ()
    else:
        where, args = ("WHERE p.department=?", (department,)) if department else ("", ())
    students = query("SELECT p.user_id, COALESCE(NULLIF(p.department,''),'Unassigned') AS department "
                     f"FROM student_profiles p {where}", args)
    departments = {}
    for s in students:
        d = departments.setdefault(s["department"], {
            "department": s["department"], "students": 0, "categories": dict.fromkeys(CATEGORIES, 0),
            "assessment": {c: [] for c in pipeline.CATEGORIES}, "gaps": {}, "training": {},
            "interviews": dict.fromkeys(["Scheduled", "Completed", "Selected", "Rejected", "Withdrawn"], 0),
            "approved": 0, "placed": 0})
        uid = s["user_id"]
        d["students"] += 1
        latest = pipeline.latest_readiness(uid)
        d["categories"][latest["category"] if latest else "Not assessed"] += 1
        for category, attempt in pipeline.counted_attempts(uid).items():
            d["assessment"][category].append(attempt["score"])
        for gap in query("SELECT category, topic FROM skill_gaps WHERE user_id=? AND is_weak=1 AND topic<>''", (uid,)):
            key = f"{gap['topic']} ({gap['category']})"
            d["gaps"][key] = d["gaps"].get(key, 0) + 1
        for rec in query("SELECT DISTINCT l.topic FROM recommendations r JOIN learning_resources l "
                         "ON l.id=r.resource_id WHERE r.user_id=? AND r.active=1 AND r.status='pending'", (uid,)):
            d["training"][rec["topic"]] = d["training"].get(rec["topic"], 0) + 1
        for row in query("SELECT i.status, COUNT(*) n FROM interviews i JOIN job_matches m ON m.id=i.match_id "
                         "WHERE m.user_id=? GROUP BY i.status", (uid,)):
            d["interviews"][row["status"]] += row["n"]
        d["approved"] += bool(one("SELECT 1 FROM job_matches WHERE user_id=? AND approval_status='approved'", (uid,)))
        d["placed"] += bool(one(f"SELECT 1 FROM job_matches m WHERE m.user_id=? AND {PLACED}", (uid,)))
    out = []
    for d in sorted(departments.values(), key=lambda x: x["department"]):
        d["assessment"] = {c: (round(sum(v) / len(v), 1) if v else None) for c, v in d["assessment"].items()}
        for key in ("gaps", "training"):
            d[key] = [{"name": n, "students": c}
                      for n, c in sorted(d[key].items(), key=lambda x: -x[1])[:5]]
        out.append(d)
    return {"departments": out,
            "all_departments": [r["department"] for r in
                                query("SELECT DISTINCT COALESCE(NULLIF(department,''),'Unassigned') AS department "
                                  "FROM student_profiles ORDER BY 1")]}


def summary_rows(data):
    header = ["Department", "Students", *CATEGORIES, "Aptitude avg", "Programming avg", "Communication avg",
              "Approved", "Scheduled", "Completed", "Selected", "Rejected", "Withdrawn", "Placed"]
    rows = [[d["department"], d["students"], *d["categories"].values(),
             *["-" if v is None else v for v in d["assessment"].values()], d["approved"],
             *d["interviews"].values(), d["placed"]] for d in data["departments"]]
    return [header] + rows


def department_csv(department=None) -> bytes:
    data = department_data(department)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "@") else v  # CSV injection
    for row in summary_rows(data):
        writer.writerow([safe(v) for v in row])
    writer.writerow([])
    writer.writerow(["Department", "Type", "Topic", "Students"])
    for d in data["departments"]:
        for kind, label in (("gaps", "Skill gap"), ("training", "Training need")):
            for item in d[kind]:
                writer.writerow([safe(d["department"]), label, safe(item["name"]), item["students"]])
    return buffer.getvalue().encode("utf-8-sig")


def chart(departments, series, title) -> Image:
    """Grouped bar chart; `series` is [(label, colour, [value per department])]."""
    figure = Figure(figsize=(7, 3.2))
    axes = figure.subplots()
    width = 0.8 / len(series)
    for i, (label, colour, values) in enumerate(series):
        axes.bar([x + i * width for x in range(len(departments))], values, width, label=label, color=colour)
    axes.set_xticks([x + 0.4 - width / 2 for x in range(len(departments))], departments)
    axes.set_title(title)
    axes.legend(fontsize=7)
    buffer = io.BytesIO()
    figure.tight_layout()
    figure.savefig(buffer, format="png", dpi=130)
    buffer.seek(0)
    return Image(buffer, width=170 * mm, height=78 * mm)


def department_pdf(department=None) -> bytes:
    data = department_data(department)
    deps = data["departments"]
    if not deps:
        return build("Department Placement Report", [p("No students yet.")])
    names = [d["department"] for d in deps]
    story = [
        chart(names, [(c, PALETTE[i], [d["categories"][c] for d in deps]) for i, c in enumerate(CATEGORIES)],
              "Readiness categories"),
        chart(names, [(c.capitalize(), colour, [d["assessment"][c] or 0 for d in deps]) for c, colour in
                      zip(pipeline.CATEGORIES, ["#4F46E5", "#16A34A", "#F59E0B"])],
              "Average assessment score")]
    for d in deps:
        story.append(p(f"{d['department']} ({d['students']} students)", "Heading2"))
        story.append(table([["Readiness", "Students"]] + [[k, v] for k, v in d["categories"].items()]))
        story.append(Spacer(1, 2 * mm))
        story.append(table([["Interview progress / outcome", "Count"]] + [[k, v] for k, v in d["interviews"].items()]
                           + [["Students approved", d["approved"]], ["Students placed", d["placed"]]]))
        section(story, "Common skill gaps", [["Topic", "Students"]] + [[g["name"], g["students"]] for g in d["gaps"]],
                "None recorded.")
        section(story, "Training needs", [["Topic", "Students"]] + [[g["name"], g["students"]] for g in d["training"]],
                "None outstanding.")
    return build("Department Placement Report", story)
