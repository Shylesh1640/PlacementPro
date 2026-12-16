"""Model M1: placement readiness probability.

Locally trained scikit-learn model (see DATA_SOURCES.md). It is NOT a pretrained model.
The same module is used by setup (initial training), the admin "retrain" button and inference.
"""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "models" / "readiness"
ARTIFACTS = ROOT / "ml" / "artifacts"
PUBLIC_CSV = MODEL_DIR / "Placement_Data_Full_Class.csv"
FEATURES = ["ssc_p", "hsc_p", "degree_p", "etest_p", "workex"]
FEATURE_LABELS = {"ssc_p": "10th percentage", "hsc_p": "12th / diploma percentage",
                  "degree_p": "Degree percentage", "etest_p": "Employability (aptitude) test",
                  "workex": "Work experience / internship"}
_loaded = None  # (mtime, bundle)


def student_features(profile: dict, aptitude: float, internships: int) -> list[float]:
    """Map our records onto the public dataset's columns.
    degree_p is imputed from CGPA using the common CGPA x 9.5 conversion."""
    return [profile["tenth_pct"], profile["twelfth_pct"], min(100.0, profile["cgpa"] * 9.5),
            aptitude, 1.0 if internships else 0.0]


def read_csv(path) -> tuple[list, list]:
    X, y = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            workex = str(row["workex"]).strip().lower()
            X.append([float(row["ssc_p"]), float(row["hsc_p"]), float(row["degree_p"]),
                      float(row["etest_p"]), 1.0 if workex in ("yes", "1", "1.0", "true") else 0.0])
            y.append(1 if str(row["status"]).strip().lower() in ("placed", "1") else 0)
    return X, y


def train(extra_X=None, extra_y=None, charts=True) -> dict:
    """Stratified 5-fold selection, held-out test report, then refit on all data."""
    from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                                 recall_score, roc_auc_score, roc_curve)
    from sklearn.model_selection import StratifiedKFold, cross_validate, train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    X, y = read_csv(PUBLIC_CSV)
    public_rows = len(y)
    X, y = X + list(extra_X or []), y + list(extra_y or [])
    X, y = np.array(X, dtype=float), np.array(y)
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
    candidates = {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "random_forest": RandomForestClassifier(n_estimators=200, max_depth=5, min_samples_leaf=4,
                                                random_state=42),
        "gradient_boosting": GradientBoostingClassifier(n_estimators=80, max_depth=2, learning_rate=0.05,
                                                        random_state=42),
    }
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cv_results = {}
    for name, model in candidates.items():
        res = cross_validate(model, X_train, y_train, cv=cv, scoring=["accuracy", "roc_auc", "f1"])
        cv_results[name] = {m: round(float(res[f"test_{m}"].mean()), 4) for m in ("accuracy", "roc_auc", "f1")}
    best = max(cv_results, key=lambda n: cv_results[n]["roc_auc"])
    model = candidates[best].fit(X_train, y_train)
    proba = model.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    holdout = {
        "accuracy": round(float(accuracy_score(y_test, pred)), 4),
        "precision": round(float(precision_score(y_test, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, proba)), 4),
        "majority_class_baseline_accuracy": round(float(max(y_test.mean(), 1 - y_test.mean())), 4),
        "confusion_matrix": confusion_matrix(y_test, pred).tolist(),
        "test_rows": int(len(y_test)),
    }
    if charts:
        _charts(model, X_test, y_test, proba, cv_results, holdout, roc_curve)
    model.fit(X, y)
    version = f"{best}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-n{len(y)}"
    metrics = {"model": best, "version": version, "trained_locally": True, "features": FEATURES,
               "public_rows": public_rows, "validated_local_rows": int(len(y) - public_rows),
               "cross_validation_5fold": cv_results, "holdout": holdout,
               "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "dataset_sha256": hashlib.sha256(PUBLIC_CSV.read_bytes()).hexdigest()}
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "version": version, "means": X.mean(axis=0).tolist()},
                MODEL_DIR / "model.joblib")
    (ARTIFACTS / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def _charts(model, X_test, y_test, proba, cv_results, holdout, roc_curve):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.inspection import permutation_importance

    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    def save(name):
        plt.tight_layout()
        plt.savefig(ARTIFACTS / name, dpi=120)
        plt.close("all")

    fpr, tpr, _ = roc_curve(y_test, proba)
    plt.figure(figsize=(5, 4))
    plt.plot(fpr, tpr, color="#4F46E5", label=f"AUC = {holdout['roc_auc']:.3f}")
    plt.plot([0, 1], [0, 1], "--", color="#9CA3AF")
    plt.xlabel("False positive rate"), plt.ylabel("True positive rate")
    plt.title("ROC curve (held-out data)"), plt.legend()
    save("roc_curve.png")

    cm = np.array(holdout["confusion_matrix"])
    plt.figure(figsize=(4.5, 4))
    plt.imshow(cm, cmap="Blues")
    for i in range(2):
        for j in range(2):
            plt.text(j, i, cm[i, j], ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
    plt.xticks([0, 1], ["Not placed", "Placed"]), plt.yticks([0, 1], ["Not placed", "Placed"])
    plt.xlabel("Predicted"), plt.ylabel("Actual"), plt.title("Confusion matrix (held-out data)")
    save("confusion_matrix.png")

    plt.figure(figsize=(6, 3.5))
    names = list(cv_results)
    plt.bar(names, [cv_results[n]["roc_auc"] for n in names], color="#4F46E5")
    plt.ylim(0, 1), plt.ylabel("Mean ROC AUC"), plt.title("5-fold cross-validation")
    save("cv_comparison.png")

    imp = permutation_importance(model, X_test, y_test, scoring="roc_auc", n_repeats=20, random_state=42)
    order = np.argsort(imp.importances_mean)
    plt.figure(figsize=(6.5, 3.5))
    plt.barh([FEATURE_LABELS[FEATURES[i]] for i in order], imp.importances_mean[order], color="#16A34A")
    plt.xlabel("Drop in ROC AUC when shuffled"), plt.title("Feature importance (held-out data)")
    save("feature_importance.png")


def available() -> bool:
    return (MODEL_DIR / "model.joblib").exists()


def _bundle():
    global _loaded
    path = MODEL_DIR / "model.joblib"  # our own file, written by train() on this machine
    mtime = path.stat().st_mtime
    if _loaded is None or _loaded[0] != mtime:
        _loaded = (mtime, joblib.load(path))
    return _loaded[1]


def predict(features: list[float]) -> tuple[float | None, str | None, list]:
    """Return (probability, model_version, factors) or (None, None, []) if not trained."""
    if not available():
        return None, None, []
    bundle = _bundle()
    model, means = bundle["model"], bundle["means"]
    rows = [features] + [features[:i] + [means[i]] + features[i + 1:] for i in range(len(features))]
    proba = model.predict_proba(np.array(rows, dtype=float))[:, 1]
    factors = [{"name": FEATURE_LABELS[f], "value": round(features[i], 1),
                "impact": round(float(proba[0] - proba[i + 1]) * 100, 1)} for i, f in enumerate(FEATURES)]
    factors.sort(key=lambda f: abs(f["impact"]), reverse=True)
    return float(proba[0]), bundle["version"], factors
