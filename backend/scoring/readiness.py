"""Placement readiness.

    rule_score  = weighted mean of the profile score and the three assessment scores
                  (default weights: profile 25, aptitude 25, programming 30, communication 20)
    final_score = (1 - ml_blend) * rule_score + ml_blend * (100 * ml_probability)
                  (default ml_blend = 0.30; if no model is available final_score = rule_score)

    category    >= 80 Ready, >= 60 Needs Improvement, otherwise At Risk  (project report)
"""


def category_for(score: float, settings: dict) -> str:
    if score >= settings["ready_min"]:
        return "Ready"
    if score >= settings["needs_improvement_min"]:
        return "Needs Improvement"
    return "At Risk"


def rule_score(components: dict, weights: dict) -> float:
    total = sum(weights[k] for k in components) or 1
    return sum(components[k] * weights[k] for k in components) / total


def final_score(rule: float, ml_probability, settings: dict) -> float:
    if ml_probability is None:
        return round(rule, 1)
    blend = settings["ml_blend"]
    return round((1 - blend) * rule + blend * 100 * ml_probability, 1)


def top_factors(components: dict, weights: dict) -> list[dict]:
    """How far each component pushes the rule score above or below the 'Ready' line (80)."""
    total = sum(weights[k] for k in components) or 1
    factors = [{"name": k.capitalize(), "value": round(v, 1),
                "impact": round((v - 80) * weights[k] / total, 1)} for k, v in components.items()]
    return sorted(factors, key=lambda f: abs(f["impact"]), reverse=True)
