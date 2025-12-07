"""
Scene 1: Generate business Q&A pairs from code chunks (Question -> Trace -> Answer).
Supports dry-run (default DRY_RUN=1) for quick local validation.
"""
import argparse
import json
import ast
import re
import random
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from backend.config import OUTPUT_DIR
from backend.llm.llm_client import chat_completion
from backend.pipeline.postprocess import run_postprocess

CHUNKS_PATH = OUTPUT_DIR / "chunks.json"

SYSTEM_PROMPT = (
    "You are a Senior Software Architect and the core developer of the target system. "
    "Your task is to educate a junior developer about the business logic within the provided code."
)

USER_PROMPT_TEMPLATE = """Analyze the following code snippet from `{filepath}`:

```
{code_content}
```

Please generate {qa_count} distinct high-quality Q&A pairs based on this code. For each pair, output in JSON format as an array of objects with the following fields:
1. question: A question about the specific business rule, workflow, or exception handling in this code.
2. thinking_trace: A detailed step-by-step analysis of the code execution flow that leads to the answer. Cite line numbers or method names explicitly.
3. answer: The direct and accurate answer to the question.

Ensure the questions sound like they are from a developer reviewing the code. Respond with JSON only."""


def load_chunks(limit: Optional[int] = None) -> List[Dict[str, str]]:
    """Load code chunks from disk, optionally sampling a subset."""
    if not CHUNKS_PATH.exists():
        raise FileNotFoundError(f"Chunk file not found: {CHUNKS_PATH}")
    chunks: List[Dict[str, str]] = json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
    if limit:
        if limit >= len(chunks):
            random.shuffle(chunks)
            return chunks
        return random.sample(chunks, k=limit)
    return chunks


def build_messages(chunk: Dict[str, str], qa_count: int) -> List[Dict[str, str]]:
    """Construct system/user messages for the LLM request."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": USER_PROMPT_TEMPLATE.format(
                filepath=chunk["file_path"],
                code_content=chunk["content_with_lines"],
                qa_count=qa_count,
            ),
        },
    ]


def parse_json_content(text: str, filepath: str) -> Tuple[List[Dict[str, str]], Optional[str]]:
    """Parse LLM output into a list of Q&A dictionaries, returning an error string if parsing fails."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned
        fence_idx = cleaned.rfind("```")
        if fence_idx != -1:
            cleaned = cleaned[:fence_idx]
    def try_load(payload: str):
        return json.loads(payload)

    candidates = [cleaned]

    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidates.append(cleaned[start : end + 1])

    match = re.search(r"\[.*?\]", cleaned, re.DOTALL)
    if match:
        candidates.append(match.group(0))

    for candidate in candidates:
        for loader in (try_load, ast.literal_eval):
            try:
                data = loader(candidate)
                if isinstance(data, list):
                    return data, None
            except Exception:
                continue
    return [], f"Failed to parse JSON array from: {filepath} | Content preview: {cleaned[:400]}"


def write_error_log(errors: List[str], path: Path) -> None:
    """Append parsing errors to a log file with timestamp."""
    if not errors:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().isoformat() + "Z"
    with path.open("a", encoding="utf-8") as f:
        for err in errors:
            f.write(f"[{ts}] {err}\n")


def generate_scene1(
    chunks: Iterable[Dict[str, str]],
    dry_run: bool,
    qa_count: int,
) -> Tuple[List[Dict[str, str]], List[str]]:
    """Generate Scene1 Q&A records from code chunks using the LLM."""
    results: List[Dict[str, str]] = []
    errors: List[str] = []
    for chunk in chunks:
        messages = build_messages(chunk, qa_count=qa_count)
        content = chat_completion(messages, dry_run=dry_run, max_tokens=1200, temperature=0.3)
        pairs, error_msg = parse_json_content(content, chunk["file_path"])
        if error_msg:
            errors.append(error_msg)
            continue
        for item in pairs:
            question = item.get("question", "")
            if question.startswith("[parse_failed_placeholder]"):
                continue
            results.append(
                {
                    "file_path": chunk["file_path"],
                    "class_name": chunk["class_name"],
                    "question": question,
                    "thinking_trace": item.get("thinking_trace", ""),
                    "answer": item.get("answer", ""),
                    "code_content": chunk["content_with_lines"],
                }
            )
    return results, errors


def save_jsonl(records: List[Dict[str, str]], path: Path) -> None:
    """Save records to a JSONL file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False))
            f.write("\n")


def main():
    """CLI entry point for generating Scene1 data."""
    parser = argparse.ArgumentParser(description="Generate Scene1 Q&A data.")
    parser.add_argument("--limit", type=int, default=10, help="Number of chunks to process (random sample)")
    parser.add_argument("--qa-count", type=int, default=3, help="Number of Q&A pairs per chunk")
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR / "scene1_raw.jsonl")
    parser.add_argument("--dry-run", action="store_true", help="Skip external LLM calls and return mocked data")
    args = parser.parse_args()

    chunks = load_chunks(limit=args.limit)
    records, errors = generate_scene1(chunks, dry_run=args.dry_run, qa_count=args.qa_count)
    save_jsonl(records, args.output)
    write_error_log(errors, OUTPUT_DIR / "scene1_error.log")
    try:
        run_postprocess()
    except Exception as e:
        print(f"[WARN] Post-processing failed: {e}")
    print(f"[DONE] Scene1 data generated -> {args.output} (total {len(records)} records)")


if __name__ == "__main__":
    main()


