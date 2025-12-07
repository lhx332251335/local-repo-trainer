"""
Phase 3: Clean and format Scene1/Scene2 raw data into standard SFT records.
Rules:
- Minimum thinking length: thinking_trace >= 20 words
- Scene1 requires non-empty question/answer/code_content
- Scene2 requires non-empty requirement/design_solution (or full SFT fields)
Outputs:
- data/scene1_sft.jsonl
- data/scene2_sft.jsonl
- data/combined_sft.jsonl
Logs:
- data/postprocess.log
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Union

from backend.config import OUTPUT_DIR

SCENE1_RAW = OUTPUT_DIR / "scene1_raw.jsonl"
SCENE2_RAW = OUTPUT_DIR / "scene2_raw.jsonl"
SCENE1_SFT = OUTPUT_DIR / "scene1_sft.jsonl"
SCENE2_SFT = OUTPUT_DIR / "scene2_sft.jsonl"
COMBINED_SFT = OUTPUT_DIR / "combined_sft.jsonl"
LOG_PATH = OUTPUT_DIR / "postprocess.log"


def _log(lines: Iterable[str]) -> None:
    """Append log lines with timestamps to the postprocess log."""
    ts = datetime.utcnow().isoformat() + "Z"
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        for line in lines:
            f.write(f"[{ts}] {line}\n")


def _word_count(text: str) -> int:
    """Count approximate words using simple tokenization."""
    return len(re.findall(r"\w+", text))


def _norm_text(val: Union[str, Dict, List, None]) -> str:
    """Normalize arbitrary values into a string."""
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    try:
        return json.dumps(val, ensure_ascii=False)
    except Exception:
        return str(val)


def _load_jsonl(path: Path) -> List[Dict]:
    """Load JSONL content into a list of dictionaries, logging parse failures."""
    if not path.exists():
        return []
    data = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data.append(json.loads(line))
        except Exception as e:
            _log([f"Failed to parse line in {path.name}: {e} | line: {line[:120]}"])
    return data


def process_scene1(items: List[Dict]) -> List[Dict]:
    """Convert Scene1 raw records into SFT format with filtering."""
    out = []
    dropped = 0
    for item in items:
        q = _norm_text(item.get("question", "")).strip()
        ans = _norm_text(item.get("answer", "")).strip()
        trace = _norm_text(item.get("thinking_trace", "")).strip()
        code = _norm_text(item.get("code_content", "")).strip()
        if not q or not ans or not code:
            dropped += 1
            continue
        if _word_count(trace) < 20:
            dropped += 1
            continue
        out.append(
            {
                "instruction": q,
                "input": code,
                "output": f"{trace}\n\n{ans}",
                "meta": {
                    "file_path": item.get("file_path"),
                    "class_name": item.get("class_name"),
                },
            }
        )
    if dropped:
        _log([f"dropped {dropped} Scene1 records"])
    return out


def process_scene2(items: List[Dict]) -> List[Dict]:
    """Convert Scene2 raw records (or SFT-like) into SFT format."""
    out = []
    dropped = 0
    for item in items:
        if {"instruction", "input", "output"} <= set(item.keys()):
            out.append(
                {
                    "instruction": _norm_text(item.get("instruction", "")).strip(),
                    "input": _norm_text(item.get("input", "")).strip(),
                    "output": _norm_text(item.get("output", "")).strip(),
                    "meta": item.get("meta", {}),
                }
            )
            continue

        req = _norm_text(item.get("requirement", "")).strip()
        trace = _norm_text(item.get("thinking_trace", "")).strip()
        design = _norm_text(item.get("design_solution", "")).strip()
        if not req or not design:
            dropped += 1
            continue
        if _word_count(trace) < 20:
            dropped += 1
            continue
        out.append(
            {
                "instruction": req,
                "input": trace,
                "output": design,
                "meta": {},
            }
        )
    if dropped:
        _log([f"dropped {dropped} Scene2 records"])
    return out


def save_jsonl(items: List[Dict], path: Path) -> None:
    """Persist list of dictionaries as JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for obj in items:
            f.write(json.dumps(obj, ensure_ascii=False))
            f.write("\n")


def run_postprocess() -> None:
    """Run post-processing to generate SFT outputs for Scene1 and Scene2."""
    scene1_raw = _load_jsonl(SCENE1_RAW)
    scene2_raw = _load_jsonl(SCENE2_RAW)

    scene1_sft = process_scene1(scene1_raw) if scene1_raw else []
    scene2_sft = process_scene2(scene2_raw) if scene2_raw else []

    if scene1_sft:
        save_jsonl(scene1_sft, SCENE1_SFT)
    if scene2_sft:
        save_jsonl(scene2_sft, SCENE2_SFT)

    combined = scene1_sft + scene2_sft
    if combined:
        save_jsonl(combined, COMBINED_SFT)

    _log(
        [
            f"postprocess finished scene1:{len(scene1_sft)} "
            f"scene2:{len(scene2_sft)} combined:{len(combined)}"
        ]
    )


if __name__ == "__main__":
    run_postprocess()


