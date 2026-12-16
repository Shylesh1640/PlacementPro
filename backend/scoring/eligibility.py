"""Step 10: readiness category plus company-specific criteria."""


def check(student: dict, readiness: dict | None, job: dict, eligible_categories: list) -> tuple[bool, list]:
    """Return (eligible, checks). `job['eligible_departments']` must already be a list."""
    checks = []

    def add(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    if readiness is None:
        add("Readiness", False, "All three assessments must be completed first")
    else:
        add("Readiness category", readiness["category"] in eligible_categories,
            f"{readiness['category']} (allowed: {', '.join(eligible_categories)})")
        add("Readiness score", readiness["final_score"] >= job["min_readiness"],
            f"{readiness['final_score']} (minimum {job['min_readiness']:g})")
    add("CGPA", student["cgpa"] >= job["min_cgpa"], f"{student['cgpa']:g} (minimum {job['min_cgpa']:g})")
    departments = job["eligible_departments"]
    add("Department", not departments or student["department"] in departments,
        f"{student['department']} (allowed: {', '.join(departments) or 'all'})")
    add("Backlogs", student["backlogs"] <= job["max_backlogs"],
        f"{student['backlogs']} (maximum {job['max_backlogs']})")
    return all(c["passed"] for c in checks), checks
