"""
Scene 2: Generate architecture design plans from the project structure
(Requirement -> Thinking -> Solution). Defaults to dry-run (DRY_RUN=1)
for quick local validation.
"""
import argparse
import json
import ast
import random
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Set

from backend.config import (
    OUTPUT_DIR,
    MAX_PATH_DEPTH,
    MAX_PATH_ENTRIES,
    MAX_TREE_LINES,
    MAX_CHILDREN_PER_NODE,
)
from backend.llm.llm_client import chat_completion
from backend.pipeline.postprocess import run_postprocess

CHUNKS_PATH = OUTPUT_DIR / "chunks.json"
SKELETON_PATH = OUTPUT_DIR / "project_skeleton.txt"
# Prefer JSON path list to reduce prompt size
SKELETON_JSON_PATH = OUTPUT_DIR / "project_skeleton.json"

design_system_prompt = """You are the Chief Software Architect of the project provided in the context. 

Your goal is to design new feature extensions that perfectly adhere to the project's existing architectural patterns (e.g., DDD, MVC, reactive programming)."""

design_user_prompt_template = """Here is the **Project Structure and Context** of the target codebase:

```text
{project_skeleton}
```

(Optional: Here are some interface definitions from the current codebase for style reference:
{few_shot_code_snippets}
)

---

**Your Task:**
1. **Propose a valid, realistic feature requirement** that is currently missing but would be valuable. (e.g., 'Third-party Login', 'Audit Log', 'Data Export').
2. **Conduct a Step-by-Step Architectural Analysis (Thinking Trace)**. Analyze the project structure provided above. Which packages/modules should be modified? What new classes are needed? Why?
3. **Provide the Final Design Solution** in JSON format.

**Output Format (Strict JSON):**
{{
  "instruction": "The clear user requirement statement (e.g., 'As an admin, I want to...')",
  "thinking_trace": "Your detailed step-by-step reasoning process...",
  "design_output": {{
       "api_changes": [...],
       "db_changes": [...],
       "new_classes": [...]
  }}
}}

Constraints: keep JSON compact; thinking_trace <= 120 words; design_output <= 200 words; total response < 400 tokens.

Respond with JSON only."""


def _tree_to_paths(tree_text: str, max_depth: int, max_entries: int) -> str:
    """
    Convert analyzer tree text into a deduplicated list of relative paths.
    Rules:
    - Use prefix indentation (3 characters per level: '│  ' or '   ') to compute depth.
    - Keep directories with a trailing '/', files without.
    - Skip nodes deeper than max_depth.
    - Return at most max_entries items.
    """
    lines = tree_text.splitlines()
    if not lines:
        return ""
    paths: List[str] = []
    stack: List[str] = []
    root = lines[0].strip().rstrip("/")
    if root:
        stack = [root]
        paths.append(root + "/")

    def line_depth(line: str) -> Tuple[int, str, bool]:
        i = 0
        depth = 0
        while line[i : i + 3] in ("│  ", "   "):
            depth += 1
            i += 3
        if line[i : i + 3] in ("├─ ", "└─ "):
            i += 3
        name = line[i:].strip()
        is_dir = name.endswith("/")
        name = name.rstrip("/")
        return depth, name, is_dir

    for raw in lines[1:]:
        if raw.startswith("===="):
            break  # Stop before the dependency section
        if not raw.strip():
            continue
        depth, name, is_dir = line_depth(raw)
        if not name:
            continue
        # Align the stack to the current depth
        stack = stack[: depth + 1]
        full_path = "/".join(stack + [name])
        if depth < max_depth:
            paths.append(full_path + ("/" if is_dir else ""))
        if is_dir:
            stack.append(name)
        if len(paths) >= max_entries:
            break

    # Deduplicate while preserving order
    dedup: List[str] = []
    seen: Set[str] = set()
    for p in paths:
        if p in seen:
            continue
        seen.add(p)
        dedup.append(p)
    return "\n".join(dedup)


def _paths_to_tree_text(
    paths: List[str],
    max_depth: int = MAX_PATH_DEPTH,
    max_lines: int = MAX_TREE_LINES,
    max_children: int = MAX_CHILDREN_PER_NODE,
) -> str:
    """
    Render a compact tree view from a list of paths while trimming noise.
    Rules:
    - Directories are detected by trailing "/".
    - If depth exceeds max_depth, emit an ellipsis placeholder.
    - Limit each level to max_children nodes and show overflow counts.
    - Cap total lines at max_lines.
    """
    class Node:
        __slots__ = ("dirs", "files")
        def __init__(self):
            self.dirs: Dict[str, "Node"] = {}
            self.files: Set[str] = set()

    root = Node()

    def add_path(p: str):
        # Normalize into relative segments
        parts = [seg for seg in p.strip("/").split("/") if seg]
        if not parts:
            return
        is_dir = p.endswith("/")
        node = root
        for i, seg in enumerate(parts):
            last = i == len(parts) - 1
            if last and not is_dir:
                node.files.add(seg)
            else:
                node = node.dirs.setdefault(seg, Node())

    for p in paths:
        add_path(p)

    lines: List[str] = []
    total = 0

    def dfs(node: Node, name: str, depth: int):
        nonlocal total
        if total >= max_lines:
            return
        indent = "  " * depth
        label = f"{indent}{name}"
        if name:
            label += "/"
            lines.append(label)
            total += 1
            if total >= max_lines:
                return
        if depth >= max_depth:
            if node.dirs or node.files:
                lines.append(f"{indent}  ...")
                total += 1
            return

        # Render child directories
        dir_items = sorted(node.dirs.items(), key=lambda kv: kv[0])[:max_children]
        for idx, (child_name, child_node) in enumerate(dir_items):
            if total >= max_lines:
                break
            dfs(child_node, child_name, depth + 1)

        if len(node.dirs) > max_children and total < max_lines:
            lines.append(f"{indent}  ... ({len(node.dirs) - max_children} more dirs)")
            total += 1
            if total >= max_lines:
                return

        # Render files
        file_items = sorted(node.files)[:max_children]
        for fname in file_items:
            if total >= max_lines:
                break
            lines.append(f"{indent}  {fname}")
            total += 1
        if len(node.files) > max_children and total < max_lines:
            lines.append(f"{indent}  ... ({len(node.files) - max_children} more files)")
            total += 1

    # Render root nodes (may contain multiple top-level directories)
    top_dirs = sorted(root.dirs.items(), key=lambda kv: kv[0])
    top_files = sorted(root.files)
    for name, child in top_dirs:
        if total >= max_lines:
            break
        dfs(child, name, 0)
    for fname in top_files:
        if total >= max_lines:
            break
        lines.append(fname)
        total += 1

    return "\n".join(lines)


def load_skeleton() -> str:
    """Load the project skeleton, preferring the JSON path list for compact context."""
    if SKELETON_JSON_PATH.exists():
        data = json.loads(SKELETON_JSON_PATH.read_text(encoding="utf-8"))
        paths = data.get("paths", [])
        paths = paths[:MAX_PATH_ENTRIES]
        return _paths_to_tree_text(paths)
    if not SKELETON_PATH.exists():
        raise FileNotFoundError(f"Skeleton file not found: {SKELETON_PATH}")
    raw = SKELETON_PATH.read_text(encoding="utf-8")
    return _tree_to_paths(raw, max_depth=MAX_PATH_DEPTH, max_entries=MAX_PATH_ENTRIES)


def load_chunks() -> List[Dict[str, str]]:
    """Load code chunks used for style references."""
    if not CHUNKS_PATH.exists():
        raise FileNotFoundError(f"Chunk file not found: {CHUNKS_PATH}")
    return json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))


def pick_style_snippets(chunks: List[Dict[str, str]], count: int = 2) -> List[Tuple[str, str]]:
    """Randomly pick chunks as style references (favoring longer snippets)."""
    candidates = [c for c in chunks if len(c.get("content_with_lines", "")) > 100]
    random.shuffle(candidates)
    picked = candidates[:count]
    return [(c["file_path"], c["content_with_lines"][:600]) for c in picked]


def build_messages(skeleton: str, style_snippets: List[Tuple[str, str]]) -> List[Dict[str, str]]:
    """Construct system/user messages for the design prompt."""
    snippets_text = "\n\n".join(
        [f"File: {path}\n```\n{content}\n```" for path, content in style_snippets]
    )
    user_prompt = design_user_prompt_template.format(
        project_skeleton=skeleton,
        few_shot_code_snippets=snippets_text or "N/A",
        max_lines="compressed",
    )
    return [
        {"role": "system", "content": design_system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def parse_json_content(text: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """Parse LLM response into a design dictionary or return an error message."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
        fence_idx = cleaned.rfind("```")
        if fence_idx != -1:
            cleaned = cleaned[:fence_idx]

    candidates = [cleaned]
    # Greedily capture the first JSON object
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        candidates.append(match.group(0))
    # Slice from the first "{" to the last "}"
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidates.append(cleaned[start : end + 1])

    for cand in candidates:
        for loader in (json.loads, ast.literal_eval):
            try:
                data = loader(cand)
                if isinstance(data, dict):
                    if {"instruction", "thinking_trace", "design_output"} <= set(data.keys()):
                        return data, None
                    else:
                        return None, "Missing required fields"
            except Exception:
                continue
    return None, f"Failed to parse JSON object: {cleaned[:400]}"


def write_error_log(errors: List[str], path: Path) -> None:
    """Append errors to a log file with timestamps."""
    if not errors:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().isoformat() + "Z"
    with path.open("a", encoding="utf-8") as f:
        for err in errors:
            f.write(f"[{ts}] {err}\n")


def format_design_data(resp: Dict[str, str], project_skeleton: str) -> Dict[str, str]:
    """Normalize design response into standard SFT schema."""
    design_output = resp.get("design_output", {})
    thinking = resp.get("thinking_trace", "")
    instruction = resp.get("instruction", "").strip()
    return {
        "instruction": instruction,
        "input": f"Project Context:\n{project_skeleton}",
        "output": (
            "### Architectural Analysis\n"
            f"{thinking}\n\n"
            "### Design Solution\n"
            f"```json\n{json.dumps(design_output, ensure_ascii=False, indent=2)}\n```"
        ),
        "meta": {},
    }


def generate_scene2(n: int, dry_run: bool) -> Tuple[List[Dict[str, str]], List[str]]:
    """Generate Scene2 design records from the project skeleton using the LLM."""
    skeleton = load_skeleton()
    chunks = load_chunks()
    style_snippets = pick_style_snippets(chunks, count=2)
    messages = build_messages(skeleton, style_snippets)

    results: List[Dict[str, str]] = []
    errors: List[str] = []
    for _ in range(n):
        content = chat_completion(messages, dry_run=dry_run, max_tokens=900, temperature=0.35)
        data, err = parse_json_content(content)
        if err or not data:
            errors.append(err or "Unknown error")
            continue
        if not data.get("instruction"):
            errors.append("Missing instruction field")
            continue
        results.append(format_design_data(data, skeleton))
    return results, errors


def save_jsonl(records: List[Dict[str, str]], path: Path) -> None:
    """Save design records to a JSONL file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False))
            f.write("\n")


def main():
    """CLI entry point for generating Scene2 design data."""
    parser = argparse.ArgumentParser(description="Generate Scene2 design data.")
    parser.add_argument("--count", type=int, default=5, help="Number of design plans to generate")
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR / "scene2_raw.jsonl")
    parser.add_argument("--dry-run", action="store_true", help="Skip external LLM calls and return mocked data")
    args = parser.parse_args()

    records, errors = generate_scene2(args.count, dry_run=args.dry_run)
    save_jsonl(records, args.output)
    write_error_log(errors, OUTPUT_DIR / "scene2_error.log")
    try:
        run_postprocess()
    except Exception as e:
        print(f"[WARN] Post-processing failed: {e}")
    print(f"[DONE] Scene2 data generated -> {args.output} (total {len(records)} records)")


if __name__ == "__main__":
    main()


