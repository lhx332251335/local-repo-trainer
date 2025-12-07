# Configuration Guide

The application is configured via environment variables or by directly editing `backend/config.py`.

## Core Settings

| Variable | Default | Description |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | *(Placeholder)* | **Required**. Your LLM API key (e.g., OpenAI, OpenRouter). |
| `OPENAI_BASE_URL` | `https://openrouter.ai/api/v1` | Base URL for the LLM API provider. |
| `MODEL_NAME` | `google/gemini-2.5-flash` | The specific model identifier to use for generation. |
| `TARGET_REPO_PATH` | `../halo-main` | Absolute or relative path to the local repository you want to analyze. |
| `OUTPUT_DIR` | `./data` | Directory where generated datasets and logs will be saved. |

## Analysis Settings

| Variable | Default | Description |
| :--- | :--- | :--- |
| `CHUNK_TOKEN_LIMIT` | `4096` | Maximum token count per code chunk for the analyzer. |
| `FILENAME_KEYWORDS` | *(Empty)* | Comma-separated list to filter files (e.g., `Controller,Service`). Leave empty to process all code files. |
| `IGNORE_DIRS` | `.git`, `node_modules`, etc. | Set of directory names to skip during traversal. |
| `SKIP_FILE_SUFFIXES` | `.png`, `.jar`, etc. | Set of file extensions to skip. |

## Scenario 2 (Architecture) Settings

These settings control how the "Project Skeleton" is compressed to fit into the LLM context.

| Variable | Default | Description |
| :--- | :--- | :--- |
| `MAX_PATH_DEPTH` | `12` | Maximum directory depth to traverse. |
| `MAX_PATH_ENTRIES` | `900` | Hard limit on the number of file paths in the skeleton. |
| `MAX_TREE_LINES` | `900` | Maximum lines for the tree visualization. |
| `MAX_CHILDREN_PER_NODE`| `80` | Maximum number of children shown per directory node. |
