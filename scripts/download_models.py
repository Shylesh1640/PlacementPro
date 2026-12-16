"""Download the models once, verify they load, and write models/MANIFEST.md.

After this has run, nothing in the application needs the network to use a model.
"""
import hashlib
import json
import shutil
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml import readiness_model  # noqa: E402

MODELS = ROOT / "models"
PUBLIC = ROOT / "frontend" / "public" / "models"
HF = "https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/"
FILES = {
    MODELS / "all-MiniLM-L6-v2" / "model.onnx": HF + "onnx/model_quint8_avx2.onnx",
    MODELS / "all-MiniLM-L6-v2" / "tokenizer.json": HF + "tokenizer.json",
    PUBLIC / "blaze_face_short_range.tflite":
        "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/"
        "blaze_face_short_range.tflite",
    readiness_model.PUBLIC_CSV:
        "https://raw.githubusercontent.com/colema13/Placement_Data_Full_Class/"
        "c1499016e1e2089a33792d074f0d0380eded73cb/Placement_Data_Full_Class.csv",
}
CHECKSUMS = Path(__file__).with_name("model_checksums.json")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(path: Path, url: str, expected: str | None):
    if path.exists() and (expected is None or sha256(path) == expected):
        print(f"  have      {path.relative_to(ROOT)}")
        return
    print(f"  download  {path.relative_to(ROOT)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "setup-script"})
    with urllib.request.urlopen(request, timeout=300) as response, partial.open("wb") as out:
        shutil.copyfileobj(response, out)
    if expected and sha256(partial) != expected:
        partial.unlink()
        raise SystemExit(f"Checksum mismatch for {url}: not using the file.")
    partial.replace(path)


def copy_wasm():
    """MediaPipe's runtime ships in the npm package; serve it locally instead of from a CDN."""
    source = ROOT / "frontend" / "node_modules" / "@mediapipe" / "tasks-vision" / "wasm"
    if not source.exists():
        raise SystemExit("Run `npm install` in frontend/ first (MediaPipe runtime not found).")
    shutil.copytree(source, PUBLIC / "wasm", dirs_exist_ok=True)


def size(path: Path) -> str:
    n = path.stat().st_size
    return f"{n / 1e6:.1f} MB" if n > 1e6 else f"{n / 1e3:.0f} KB"


def main():
    checksums = json.loads(CHECKSUMS.read_text()) if CHECKSUMS.exists() else {}
    for path, url in FILES.items():
        key = path.relative_to(ROOT).as_posix()
        fetch(path, url, checksums.get(key))
        checksums[key] = sha256(path)
    CHECKSUMS.write_text(json.dumps(checksums, indent=2), encoding="utf-8")
    copy_wasm()

    print("Verifying ...")
    from backend.services import matching
    close = matching.similarity("python developer who builds REST APIs", "backend programmer for web services")
    far = matching.similarity("python developer who builds REST APIs", "recipe for a vegetable curry")
    assert close > far + 0.15, (close, far)
    print(f"  M3 loads: related {close:.2f} vs unrelated {far:.2f}")
    if (PUBLIC / "blaze_face_short_range.tflite").read_bytes()[4:8] != b"TFL3":
        raise SystemExit("Face detector file is not a TensorFlow Lite model.")
    print("  M2 file is a TensorFlow Lite flatbuffer (it runs in the browser)")
    if "--retrain" in sys.argv or not readiness_model.available():
        metrics = readiness_model.train()
    else:
        metrics = json.loads((readiness_model.ARTIFACTS / "metrics.json").read_text(encoding="utf-8"))
    probability, version, _ = readiness_model.predict([70, 70, 70, 70, 1])
    print(f"  M1 loads: {version}, sample probability {probability:.2f}, "
          f"held-out ROC AUC {metrics['holdout']['roc_auc']}")
    write_manifest(metrics)
    print("Models ready.")


def write_manifest(metrics):
    today = date.today().isoformat()
    urls = {p.relative_to(ROOT).as_posix(): u for p, u in FILES.items()}
    mini = MODELS / "all-MiniLM-L6-v2"
    face = PUBLIC / "blaze_face_short_range.tflite"
    ready = readiness_model.MODEL_DIR / "model.joblib"
    rows = [
        ("M1 readiness classifier (**trained locally**, not pretrained)", "models/readiness/model.joblib",
         "Trained by ml/readiness_model.py from the dataset below", "Project code", size(ready)),
        ("M1 training data: Campus Recruitment CSV (B. Roshan)",
         "models/readiness/Placement_Data_Full_Class.csv",
         urls["models/readiness/Placement_Data_Full_Class.csv"],
         "Listed CC0 on OpenML (id 43307); the GitHub mirror has no licence file",
         size(readiness_model.PUBLIC_CSV)),
        ("M2 MediaPipe BlazeFace short range (pretrained)", "frontend/public/models/blaze_face_short_range.tflite",
         urls["frontend/public/models/blaze_face_short_range.tflite"], "Apache-2.0", size(face)),
        ("M2 runtime: @mediapipe/tasks-vision WASM", "frontend/public/models/wasm/",
         "npm package @mediapipe/tasks-vision", "Apache-2.0", "from npm"),
        ("M3 all-MiniLM-L6-v2, 8-bit ONNX (pretrained)", "models/all-MiniLM-L6-v2/model.onnx",
         urls["models/all-MiniLM-L6-v2/model.onnx"], "Apache-2.0", size(mini / "model.onnx")),
        ("M3 tokenizer", "models/all-MiniLM-L6-v2/tokenizer.json",
         urls["models/all-MiniLM-L6-v2/tokenizer.json"], "Apache-2.0", size(mini / "tokenizer.json")),
    ]
    lines = ["# Model manifest", "", "Generated by `scripts/download_models.py`. "
             "M4 (grammar/readability model) is intentionally not used.", "",
             "| Name | File | Source | Licence | Size | Date |", "|---|---|---|---|---|---|"]
    lines += [f"| {n} | `{f}` | {s} | {lic} | {sz} | {today} |" for n, f, s, lic, sz in rows]
    lines += ["", f"Current M1 version: `{metrics['version']}`, held-out ROC AUC {metrics['holdout']['roc_auc']}, "
              f"accuracy {metrics['holdout']['accuracy']} (majority-class baseline "
              f"{metrics['holdout']['majority_class_baseline_accuracy']}).", ""]
    (MODELS / "MANIFEST.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
