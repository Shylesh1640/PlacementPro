"""Profile Score (0-100).

    score = academics + skills + projects + internships + certifications + resume_links

Each component is a ratio in [0, 1] multiplied by its weight (admin-editable, Settings).

    academics       0.6*CGPA/10 + 0.2*10th%/100 + 0.2*12th(or diploma)%/100,
                    then minus 0.05 for every active backlog (never below 0)
    skills          min(number of skills, 8) / 8
    projects        min(number of projects, 3) / 3
    internships     min(number of internships, 2) / 2
    certifications  min(number of certifications, 3) / 3
    resume_links    0.6 resume + 0.2 GitHub + 0.2 LinkedIn

Communication self-rating and preferred roles are collected for matching and review but are
deliberately not scored: communication is measured by its own assessment.
Default weights: 35 / 20 / 15 / 15 / 10 / 5. If an admin picks weights that do not add up
to 100, the result is rescaled to a 0-100 range.
"""

LABELS = {"academics": "Academics", "skills": "Skills", "projects": "Projects",
          "internships": "Internships", "certifications": "Certifications",
          "resume_links": "Resume and links"}


def profile_score(profile: dict, onboarding: dict, weights: dict) -> dict:
    academics = (0.6 * (profile["cgpa"] or 0) / 10 + 0.2 * (profile["tenth_pct"] or 0) / 100
                 + 0.2 * (profile["twelfth_pct"] or 0) / 100 - 0.05 * profile["backlogs"])
    ratios = {
        "academics": max(0.0, min(1.0, academics)),
        "skills": min(len(onboarding.get("skills") or []), 8) / 8,
        "projects": min(len(onboarding.get("projects") or []), 3) / 3,
        "internships": min(len(onboarding.get("internships") or []), 2) / 2,
        "certifications": min(len(onboarding.get("certifications") or []), 3) / 3,
        "resume_links": (0.6 * bool(onboarding.get("resume_path"))
                         + 0.2 * bool(onboarding.get("github"))
                         + 0.2 * bool(onboarding.get("linkedin"))),
    }
    total_weight = sum(weights[k] for k in ratios) or 1
    breakdown = [{"key": k, "label": LABELS[k], "ratio": round(r, 3), "weight": weights[k],
                  "points": round(r * weights[k] * 100 / total_weight, 1),
                  "max_points": round(weights[k] * 100 / total_weight, 1)}
                 for k, r in ratios.items()]
    score = sum(r * weights[k] for k, r in ratios.items()) * 100 / total_weight
    return {"score": round(score, 1), "breakdown": breakdown}
