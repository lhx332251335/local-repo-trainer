import json
import os
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from backend.config import (
    CHUNK_TOKEN_LIMIT,
    IGNORE_DIRS,
    FILENAME_KEYWORDS,
    OUTPUT_DIR,
    SKIP_FILE_SUFFIXES,
    TARGET_REPO_PATH,
    SUPPORTED_EXTENSIONS,
)


def is_hidden(path: Path) -> bool:
    """Return True if the path is hidden (name starts with a dot)."""
    return path.name.startswith(".")


def should_skip_dir(dirname: str) -> bool:
    """Return True if directory name should be skipped during traversal."""
    return dirname in IGNORE_DIRS or dirname.startswith(".")


def should_skip_file(path: Path) -> bool:
    """Return True if file should be skipped based on suffix or hidden markers."""
    return (
        is_hidden(path)
        or path.suffix.lower() in SKIP_FILE_SUFFIXES
        or path.name.endswith("~")
    )


def _walk_entries(root: Path) -> Iterable[Path]:
    """Yield child entries with deterministic ordering."""
    entries = []
    for entry in root.iterdir():
        if entry.is_dir() and should_skip_dir(entry.name):
            continue
        if entry.is_file() and should_skip_file(entry):
            continue
        entries.append(entry)
    # directories first, then files; both alphabetically
    entries.sort(key=lambda p: (p.is_file(), p.name.lower()))
    for entry in entries:
        yield entry


def build_project_tree(root: Path) -> str:
    """Produce a tree-like text representation, skipping noisy entries."""
    if not root.exists():
        raise FileNotFoundError(f"Target repository does not exist: {root}")

    lines: List[str] = [f"{root.name}/"]

    def walk(node: Path, prefix: str = "") -> None:
        children = list(_walk_entries(node))
        last_index = len(children) - 1
        for idx, child in enumerate(children):
            connector = "└─ " if idx == last_index else "├─ "
            line = f"{prefix}{connector}{child.name}"
            if child.is_dir():
                lines.append(f"{line}/")
                walk(child, prefix + ("   " if idx == last_index else "│  "))
            else:
                lines.append(line)

    walk(root)
    return "\n".join(lines)


def build_project_paths(
    root: Path,
    max_depth: int = 8,
    max_entries: int = 4000,
    include_files: bool = True,
) -> List[str]:
    """
    Build a bounded list of relative paths while preserving hierarchy.

    - Depth starts at 0 for the root; nodes deeper than `max_depth` are skipped.
    - When include_files is False, only directories are kept.
    - At most `max_entries` items are returned.
    """
    if not root.exists():
        raise FileNotFoundError(f"Target repository does not exist: {root}")

    paths: List[str] = []

    def walk(node: Path, depth: int, rel: Path) -> None:
        if depth > max_depth:
            return
        entries = list(_walk_entries(node))
        entries.sort(key=lambda p: (p.is_file(), p.name.lower()))
        for entry in entries:
            rel_path = rel / entry.name
            if entry.is_dir():
                paths.append(str(rel_path).replace("\\", "/") + "/")
                if len(paths) >= max_entries:
                    return
                walk(entry, depth + 1, rel_path)
            elif include_files:
                paths.append(str(rel_path).replace("\\", "/"))
                if len(paths) >= max_entries:
                    return

    paths.append(root.name + "/")
    walk(root, 0, Path(root.name))
    return paths


def _parse_pom_dependencies(pom_path: Path) -> List[str]:
    """Parse Maven pom.xml and return dependency coordinates."""
    text = pom_path.read_text(encoding="utf-8", errors="ignore")
    deps = []
    pattern = re.compile(
        r"<dependency>\s*<groupId>(?P<group>[^<]+)</groupId>\s*"
        r"<artifactId>(?P<artifact>[^<]+)</artifactId>.*?</dependency>",
        re.DOTALL,
    )
    for match in pattern.finditer(text):
        group = match.group("group").strip()
        artifact = match.group("artifact").strip()
        deps.append(f"{group}:{artifact}")
    return deps


def _parse_gradle_dependencies(gradle_path: Path) -> List[str]:
    """Parse Gradle build.gradle dependencies."""
    text = gradle_path.read_text(encoding="utf-8", errors="ignore")
    deps = []
    pattern = re.compile(
        r'(implementation|api|compileOnly|runtimeOnly)\s+["\']([^"\']+)["\']'
    )
    for match in pattern.finditer(text):
        deps.append(match.group(2).strip())
    return deps


def _parse_package_json_dependencies(package_json_path: Path) -> List[str]:
    """Parse npm dependencies from package.json."""
    try:
        data = json.loads(package_json_path.read_text(encoding="utf-8"))
        deps = []
        if "dependencies" in data:
            deps.extend([f"{k}@{v}" for k, v in data["dependencies"].items()])
        if "devDependencies" in data:
            deps.extend([f"{k}@{v}" for k, v in data["devDependencies"].items()])
        return deps
    except Exception:
        return []


def _parse_requirements_txt(req_path: Path) -> List[str]:
    """Parse pip requirements from requirements.txt."""
    deps = []
    for line in req_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            deps.append(line)
    return deps


def extract_dependencies(root: Path) -> Dict[str, List[str]]:
    """Collect dependency lists from common manifest files if present."""
    pom_path = root / "pom.xml"
    gradle_path = root / "build.gradle"
    package_json = root / "package.json"
    requirements = root / "requirements.txt"
    
    return {
        "pom_dependencies": _parse_pom_dependencies(pom_path) if pom_path.exists() else [],
        "gradle_dependencies": _parse_gradle_dependencies(gradle_path) if gradle_path.exists() else [],
        "npm_dependencies": _parse_package_json_dependencies(package_json) if package_json.exists() else [],
        "pip_dependencies": _parse_requirements_txt(requirements) if requirements.exists() else [],
    }


def generate_project_skeleton(root: Path) -> str:
    """Combine a compact tree view with dependency lists for the project."""
    deps = extract_dependencies(root)
    tree_text = build_project_tree(root)
    deps_lines = []
    
    if deps["pom_dependencies"]:
        deps_lines.append("Maven Dependencies:")
        deps_lines.extend(f"- {d}" for d in deps["pom_dependencies"])
    if deps["gradle_dependencies"]:
        deps_lines.append("Gradle Dependencies:")
        deps_lines.extend(f"- {d}" for d in deps["gradle_dependencies"])
    if deps["npm_dependencies"]:
        deps_lines.append("NPM Dependencies:")
        deps_lines.extend(f"- {d}" for d in deps["npm_dependencies"][:50]) # limit output
    if deps["pip_dependencies"]:
        deps_lines.append("Pip Dependencies:")
        deps_lines.extend(f"- {d}" for d in deps["pip_dependencies"][:50])

    deps_block = "\n".join(deps_lines) if deps_lines else "No dependencies detected."
    return f"{tree_text}\n\n==== Dependencies ====\n{deps_block}"


def add_line_numbers(lines: List[str], start: int = 1) -> str:
    """Prefix each line with a 1-based line number for readability."""
    numbered = []
    for idx, line in enumerate(lines, start=start):
        numbered.append(f"{idx} | {line.rstrip()}")
    return "\n".join(numbered)


def estimate_tokens(text: str) -> int:
    """Roughly estimate token count using whitespace splitting."""
    return len(text.split())


# Simple heuristics for common languages
CODE_PATTERNS = {
    ".java": [r"\b(class|interface|enum)\s+(\w+)"],
    ".kt": [r"\b(class|interface|object|fun)\s+(\w+)"],
    ".py": [r"^\s*class\s+(\w+)", r"^\s*def\s+(\w+)"],
    ".ts": [r"\b(class|interface|enum|function|type)\s+(\w+)"],
    ".js": [r"\b(class|function)\s+(\w+)"],
    ".go": [r"^func\s+(\w+)", r"^type\s+(\w+)\s+struct"],
    ".rs": [r"\b(struct|enum|trait|fn)\s+(\w+)"],
    ".cpp": [r"\b(class|struct)\s+(\w+)"],
    ".cs": [r"\b(class|interface|enum|struct)\s+(\w+)"],
}

def _find_code_indices(lines: List[str], suffix: str) -> List[int]:
    """Find start lines of classes/functions based on file extension."""
    patterns = CODE_PATTERNS.get(suffix.lower())
    if not patterns:
        return []
    
    indices = []
    regexes = [re.compile(p) for p in patterns]
    
    for idx, line in enumerate(lines):
        for rx in regexes:
            if rx.search(line):
                indices.append(idx)
                break
    return indices


def _extract_symbol_name(lines: List[str], suffix: str) -> Optional[str]:
    """Extract the first detected symbol name from the given lines."""
    patterns = CODE_PATTERNS.get(suffix.lower())
    if not patterns:
        return None
    
    regexes = [re.compile(p) for p in patterns]
    for line in lines:
        for rx in regexes:
            match = rx.search(line)
            if match:
                # usually group 1 is keyword, group 2 is name, but pattern dependent
                # My patterns above all have the name in the last group
                return match.group(match.lastindex)
    return None


def split_code_file(path: Path, token_limit: int) -> List[Dict[str, str]]:
    """Split a code file into chunks respecting the token limit."""
    raw_lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    full_numbered = add_line_numbers(raw_lines)
    
    # If small enough, return whole file
    if estimate_tokens(full_numbered) <= token_limit:
        return [
            {
                "file_path": str(path),
                "class_name": _extract_symbol_name(raw_lines, path.suffix) or path.stem,
                "content_with_lines": full_numbered,
            }
        ]

    # Try to split by code symbols (classes/functions)
    indices = _find_code_indices(raw_lines, path.suffix)
    if not indices:
        # fallback: split by fixed line count
        step = 400
        chunks = []
        for start in range(0, len(raw_lines), step):
            chunk_lines = raw_lines[start : start + step]
            chunks.append(
                {
                    "file_path": str(path),
                    "class_name": f"{path.stem}_part_{start // step + 1}",
                    "content_with_lines": add_line_numbers(chunk_lines, start=start + 1),
                }
            )
        return chunks

    slices = indices + [len(raw_lines)]
    results = []
    
    # Check if we need to merge small chunks or just take them as is
    # For simplicity, we just take the chunks defined by indices
    # But often the first chunk is imports/package info.
    
    # Special handling: if first index > 0, the part before it is "preamble"
    if indices[0] > 0:
        preamble = raw_lines[0 : indices[0]]
        if "".join(preamble).strip():
             results.append({
                "file_path": str(path),
                "class_name": f"{path.stem}_preamble",
                "content_with_lines": add_line_numbers(preamble, start=1)
             })

    for i in range(len(indices)):
        start = indices[i]
        end = slices[i + 1]
        chunk_lines = raw_lines[start:end]
        numbered = add_line_numbers(chunk_lines, start=start + 1)
        name = _extract_symbol_name([chunk_lines[0]], path.suffix) or f"{path.stem}_part_{i+1}"
        
        if estimate_tokens(numbered) > token_limit:
            # still too big, fallback to smaller slices
            step = 300
            for inner_start in range(0, len(chunk_lines), step):
                inner_lines = chunk_lines[inner_start : inner_start + step]
                results.append(
                    {
                        "file_path": str(path),
                        "class_name": f"{name}_sub_{inner_start // step + 1}",
                        "content_with_lines": add_line_numbers(
                            inner_lines, start=start + inner_start + 1
                        ),
                    }
                )
        else:
            results.append(
                {
                    "file_path": str(path),
                    "class_name": name,
                    "content_with_lines": numbered,
                }
            )
    return results


def _collect_code_files(root: Path) -> List[Path]:
    """Collect all eligible code files under the root path."""
    code_files: List[Path] = []
    
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        
        # Check exclusion
        if any(part in IGNORE_DIRS or part.startswith(".") for part in path.parts):
            continue
        if should_skip_file(path):
            continue
            
        # Check extension
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
            
        code_files.append(path)
        
    return sorted(code_files)


def chunk_code_files(root: Path, token_limit: int = CHUNK_TOKEN_LIMIT) -> List[Dict[str, str]]:
    """Chunk all supported code files under root within the token limit."""
    files = _collect_code_files(root)
    if not files:
        print(f"[Warn] No supported code files found ({SUPPORTED_EXTENSIONS}) in: {root}")
        return []

    chunks: List[Dict[str, str]] = []
    for path in files:
        # Keywords filter (if defined)
        if FILENAME_KEYWORDS:
            if not any(k in path.name for k in FILENAME_KEYWORDS):
                continue
                
        chunks.extend(split_code_file(path, token_limit))
    return chunks


def save_json(data, path: Path) -> None:
    """Persist JSON content to disk with UTF-8 encoding."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _paths_to_tree_text(paths: List[str], max_depth: int, max_tree_lines: int, max_children_per_node: int) -> str:
    """Placeholder for compact tree rendering; currently unused in analyzer."""
    raise NotImplementedError("Tree rendering is handled in pipeline_design.")

def run_full_analysis() -> None:
    """Generate project tree, paths list, and code chunks for the target repo."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    skeleton_text = generate_project_skeleton(TARGET_REPO_PATH)
    skeleton_path = OUTPUT_DIR / "project_skeleton.txt"
    skeleton_path.write_text(skeleton_text, encoding="utf-8")

    skeleton_paths = build_project_paths(TARGET_REPO_PATH)
    skeleton_json_path = OUTPUT_DIR / "project_skeleton.json"
    save_json({"paths": skeleton_paths, "generated_from": str(TARGET_REPO_PATH)}, skeleton_json_path)

    chunks = chunk_code_files(TARGET_REPO_PATH, CHUNK_TOKEN_LIMIT)
    chunks_path = OUTPUT_DIR / "chunks.json"
    save_json(chunks, chunks_path)

    print(f"[DONE] Project tree saved to: {skeleton_path}")
    print(f"[DONE] Path list saved to: {skeleton_json_path}")
    print(f"[DONE] Code chunks saved to: {chunks_path} (total {len(chunks)} items)")


if __name__ == "__main__":
    run_full_analysis()
