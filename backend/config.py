from pathlib import Path
import os

# Base LLM settings
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
OPENAI_API_KEY = os.getenv(
    "OPENAI_API_KEY",
    # Placeholder example; replace with your own key or use env var injection.
    "sk-or-v1-f273c1e79599b1e0314",
)
MODEL_NAME = os.getenv("MODEL_NAME", "google/gemini-2.5-flash")

# Project path and output directory
TARGET_REPO_PATH = Path(
    os.getenv("TARGET_REPO_PATH", "../halo-main")
).resolve()
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "./data")).resolve()

# Analysis configuration
IGNORE_DIRS = {
    ".git",
    ".idea",
    ".vscode",
    "node_modules",
    "target",
    "build",
    "dist",
    "out",
    "__pycache__",
    ".gradle",
    ".mvn",
    "logs",
    ".DS_Store",
}

TEXT_EXTENSIONS = {".md", ".txt", ".adoc", ".rst", ".json", ".yml", ".yaml"}
SKIP_FILE_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".class",
    ".jar",
    ".zip",
    ".tar",
    ".gz",
    ".tgz",
    ".pdf",
    ".exe",
    ".dll",
}

# Code chunking configuration
CHUNK_TOKEN_LIMIT = int(os.getenv("CHUNK_TOKEN_LIMIT", "4096"))

# Supported code extensions
SUPPORTED_EXTENSIONS = {
    ".java", ".py", ".ts", ".js", ".go", ".rs", 
    ".cpp", ".c", ".h", ".cs", ".php", ".rb", ".kt", ".swift"
}

# Only chunk files containing these keywords (if empty, chunk all supported files)
# Example: ("Controller", "Service")
FILENAME_KEYWORDS = tuple(os.getenv("FILENAME_KEYWORDS", "").split(",")) if os.getenv("FILENAME_KEYWORDS") else ()

# Scene2 skeleton compression configuration
MAX_PATH_DEPTH = int(os.getenv("MAX_PATH_DEPTH", "12"))
MAX_PATH_ENTRIES = int(os.getenv("MAX_PATH_ENTRIES", "900"))
MAX_TREE_LINES = int(os.getenv("MAX_TREE_LINES", "900"))
MAX_CHILDREN_PER_NODE = int(os.getenv("MAX_CHILDREN_PER_NODE", "80"))


