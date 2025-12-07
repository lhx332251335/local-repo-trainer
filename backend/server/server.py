"""
Simple web service:
- View data: /api/data?dataset=combined_sft|scene1_sft|scene2_sft
- Trigger generation: POST /api/run {scene: "scene1"|"scene2", limit/count:int, dry_run: bool}
- Frontend page: /

Run:
  python -m backend.server.server
Dependencies:
  pip install flask
"""
from __future__ import annotations

import json
import subprocess
import os
from pathlib import Path
from typing import List

from flask import Flask, jsonify, request, send_from_directory

from backend.config import OUTPUT_DIR, TARGET_REPO_PATH, OPENAI_BASE_URL, MODEL_NAME

app = Flask(__name__)

DATASETS = {
    "combined_sft": OUTPUT_DIR / "combined_sft.jsonl",
    "scene1_sft": OUTPUT_DIR / "scene1_sft.jsonl",
    "scene2_sft": OUTPUT_DIR / "scene2_sft.jsonl",
    "scene1_raw": OUTPUT_DIR / "scene1_raw.jsonl",
    "scene2_raw": OUTPUT_DIR / "scene2_raw.jsonl",
    "scene1_error": OUTPUT_DIR / "scene1_error.log",
    "scene2_error": OUTPUT_DIR / "scene2_error.log",
}

ANALYSIS_ARTIFACTS = [
    OUTPUT_DIR / "project_skeleton.txt",
    OUTPUT_DIR / "project_skeleton.json",
    OUTPUT_DIR / "chunks.json",
]


def _read_jsonl(path: Path, limit: int | None = None) -> List[dict]:
    """Read a JSONL or log file into a list of dictionaries (with optional limit)."""
    if not path.exists():
        return []
    items = []
    is_log = path.suffix == ".log"
    
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        if is_log:
            items.append({"log": line})
        else:
            try:
                items.append(json.loads(line))
            except Exception:
                continue
        if limit and len(items) >= limit:
            break
    return items


@app.route("/api/config")
def api_config():
    """Return current backend configuration with masked API key."""
    masked_key = os.getenv("OPENAI_API_KEY", "")
    if len(masked_key) > 8:
        masked_key = masked_key[:6] + "..." + masked_key[-4:]
    
    return jsonify({
        "target_repo_path": str(TARGET_REPO_PATH),
        "output_dir": str(OUTPUT_DIR),
        "openai_base_url": OPENAI_BASE_URL,
        "model_name": MODEL_NAME,
        "openai_api_key_masked": masked_key,
    })


@app.route("/api/data")
def api_data():
    """Serve dataset samples for inspection."""
    ds = request.args.get("dataset", "combined_sft")
    limit = request.args.get("limit", type=int, default=50)
    path = DATASETS.get(ds)
    if not path:
        return jsonify({"error": "unknown dataset"}), 400
    
    data = _read_jsonl(path, limit)
    return jsonify({"dataset": ds, "count": len(data), "items": data})


def _ensure_analysis(force: bool = False) -> dict:
    """
    Ensure prerequisite analysis artifacts (skeleton + chunks) exist.
    - If missing, invoke analyzer automatically.
    - If force=True, regenerate regardless of current files.
    Returns a dict with ok, stdout, stderr, returncode, and cmd info.
    """
    need_run = force or any(not p.exists() for p in ANALYSIS_ARTIFACTS)
    if not need_run:
        return {"ok": True, "skipped": True, "stdout": "", "stderr": "", "returncode": 0}

    cmd = ["python", "-m", "backend.pipeline.analyzer"]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            env=os.environ.copy(),
            cwd=os.getcwd(),
        )
        return {
            "ok": completed.returncode == 0,
            "skipped": False,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "returncode": completed.returncode,
            "cmd": " ".join(cmd),
        }
    except Exception as e:
        return {"ok": False, "skipped": False, "error": str(e), "returncode": 1}


@app.route("/api/run", methods=["POST"])
def api_run():
    """Trigger Scene1 or Scene2 generation via subprocess and return output."""
    payload = request.get_json(force=True) or {}
    scene = payload.get("scene")
    dry_run = payload.get("dry_run", False)
    force_analysis = payload.get("force_analysis", False)
    
    preflight = _ensure_analysis(force=force_analysis)
    if not preflight.get("ok"):
        return jsonify({"ok": False, "error": "Prerequisite analysis failed", "preflight": preflight}), 500

    cmd = []
    
    if scene == "scene1":
        # Scene 1 parameters: limit (chunks), qa_count (Q&A per chunk)
        limit = payload.get("limit", 10)
        qa_count = payload.get("qa_count", 3)
        cmd = [
            "python",
            "-m",
            "backend.pipeline.pipeline_business",
            "--limit", str(limit),
            "--qa-count", str(qa_count),
        ]
        if dry_run:
            cmd.append("--dry-run")
            
    elif scene == "scene2":
        # Scene 2 parameters: count (number of design plans)
        count = payload.get("count", 3)
        cmd = [
            "python",
            "-m",
            "backend.pipeline.pipeline_design",
            "--count", str(count),
        ]
        if dry_run:
            cmd.append("--dry-run")
            
    else:
        return jsonify({"error": "scene must be scene1 or scene2"}), 400

    # Set environment variables to ensure subprocess has required context
    env = os.environ.copy()
    
    try:
        completed = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=os.getcwd())
        
        return jsonify({
            "ok": completed.returncode == 0,
            "cmd": " ".join(cmd),
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "returncode": completed.returncode,
            "preflight": preflight,
        })
    except Exception as e:
        return jsonify({
            "ok": False,
            "cmd": " ".join(cmd),
            "error": str(e)
        }), 500


@app.route("/")
def index():
    """Serve the minimal HTML UI."""
    return send_from_directory(Path(__file__).parent, "ui.html")


if __name__ == "__main__":
    # Run from project root or configure PYTHONPATH; assumes root execution.
    app.run(host="0.0.0.0", port=8000, debug=True)
