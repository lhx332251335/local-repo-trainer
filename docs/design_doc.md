# Intelligent Training Data Generation System Design Document

## 1. Overview

This document outlines the system architecture and dataset design for the "Local Repo Intelligent Training Data Generation/Processing" system. The goal is to automate the creation of high-quality training data for fine-tuning models (e.g., Qwen 2.5) to understand local codebases, business rules, and architectural patterns.

![System High-Level Architecture](assets/system_architecture.jpeg)
*Figure 1: High-Level System Architecture and Data Flow*

The system functions as a bridge between raw local source code and structured training data, employing a pipeline of static analysis, context augmentation, and LLM-based reasoning/generation.

---

## 2. Dataset Design & Generation Strategy

### Scenario 1: Business Process & Rule Q&A

**Goal**: Enable the model to answer specific questions about business logic hidden in the code, teaching it *why* the code works the way it does, not just *what* it is.

#### 2.1 Conceptual Overview
The core idea is to transform static code blocks into dynamic Q&A pairs that reveal the underlying business intent.

![Scenario 1 Concept](assets/QA.jpeg)
*Figure 2a: Conceptual View - From Code to Insight*

As illustrated in Figure 2a, a raw code chunk serves as the ground truth. The system interprets this code to extract specific business rules (e.g., "Retry limit is 3") and formulates a natural language Q&A pair. Crucially, the "Thinking Trace" connects the natural language answer back to the specific lines of code, grounding the model's reasoning.

#### 2.2 Detailed Technical Pipeline
To achieve high-quality generation, we employ a multi-step pipeline ensuring context preservation and reasoning verification.

![Scenario 1 Pipeline](assets/QA_detail.jpeg)
*Figure 2b: Technical Pipeline - Detailed Processing Flow*

**Process Phases:**

1.  **Analyzer & Chunking**:
    *   The `Analyzer` module walks the file system.
    *   It splits source code into token-limited chunks. Unlike simple splitting, it attempts to preserve class/method boundaries.
    *   **Context Augmentation**: Line numbers are injected into the code context (e.g., `10: if (retries > 3)`). This allows the LLM to cite specific lines.

2.  **Prompt Builder (Persona Injection)**:
    *   Constructs a prompt with a "Senior Software Architect" persona.
    *   Injects the code chunk.
    *   Instructs the model to ignore syntax questions and focus on *business value* (e.g., "How does the system handle payment failure?" vs "What does this variable do?").

3.  **LLM Inference (Reasoning)**:
    *   The model generates the response using a Chain-of-Thought approach.
    *   It *must* produce a `thinking_trace` first, explicitly citing line numbers that support its conclusion.

4.  **JSON Parser & Validator**:
    *   The raw text response is parsed into JSON.
    *   Validation checks: Is strict JSON? Are `question`, `thinking_trace`, and `answer` fields present?

**Final Data Structure**:
```json
{
  "instruction": "Specific question about business logic (e.g., 'How is the user email resolved for anonymous subscribers?')",
  "input": "User provided code snippet with line numbers...",
  "output": "The answer derived from the code...",
  "meta": {
    "file_path": "path/to/file.java",
    "thinking_trace": "Step-by-step analysis of the code flow..."
  }
}
```

---

### Scenario 2: Architecture Design Proposal

**Goal**: Enable the model to propose valid, context-aware design solutions that fit the existing project architecture seamlessly.

#### 2.3 Conceptual Overview
This scenario simulates the role of an architect who must design new features while strictly adhering to the project's existing patterns and conventions.

![Scenario 2 Concept](assets/design.jpeg)
*Figure 3a: Conceptual View - Context Fusion*

Figure 3a demonstrates the "Fusion" concept. The system combines the **Project Skeleton** (the macro view of the directory structure) with **Style Snippets** (micro view of coding standards) into a "Design Engine". The output is not just code, but a comprehensive design document detailing analysis, file changes, and API updates.

#### 2.4 Detailed Technical Pipeline
The generation process handles the challenge of passing a large codebase context to the LLM without exceeding token limits.

![Scenario 2 Pipeline](assets/design_detail.jpeg)
*Figure 3b: Technical Pipeline - Design Generation Workflow*

**Process Phases:**

1.  **Input Phase (Parallel Processing)**:
    *   **Path Walker**: Builds a compact "Project Skeleton" tree. It filters out noise (hidden dirs, binaries) and captures the hierarchy (e.g., `src/main/java/com/example/config`).
    *   **Dependency Extractor**: Parses `pom.xml`, `package.json`, etc., to verify available libraries.
    *   **Sampler**: Randomly selects 2-3 "Style Reference" files (e.g., an existing Controller and Service). This acts as a few-shot prompting mechanism to enforce naming conventions and coding patterns.

2.  **Context Assembler**:
    *   Merges the Skeleton, Dependencies, and Style Snippets into a single, dense prompt context.
    *   This gives the LLM a "Global View" of the project structure.

3.  **LLM Design Generation**:
    *   The system prompts the LLM to *hallucinate* a plausible new feature requirement (e.g., "Add Audit Logging").
    *   The LLM performs an "Architectural Analysis" (Thinking Trace).
    *   It produces a structured Design Definition (JSON) proposing new files and API changes.

4.  **Output Parser**:
    *   Validates the generated JSON structure to ensure it contains `analysis`, `new_files`, `api_changes`, etc.
    *   Formats the output into the training dataset schema.

**Final Data Structure**:
```json
{
  "instruction": "User requirement (e.g., 'Add a new audit log feature for sensitive operations')",
  "input": "Project Context:\n<Project Skeleton Tree>\n\nDependencies:\n<List of Dependencies>",
  "output": "### Architectural Analysis\n<Reasoning about where to add code>\n\n### Design Solution\n```json\n{ \"api_changes\": [...], \"new_classes\": [...] }\n```",
  "meta": {}
}
```

---

## 3. System Architecture Details

The system is designed as a modular pipeline (`backend/pipeline/`).

### 3.1 Analysis Phase (`analyzer.py`)
*   **Tree Builder**: Recursive directory walker with extensive filtering (ignore `.git`, `node_modules`).
*   **Dependency Parsing**: Regex-based extraction of dependencies from build files.
*   **Smart Chunking**:
    *   Detects language type by extension.
    *   Attempts to split at logical boundaries (empty lines, class definitions) rather than mid-function.

### 3.2 Validation & Storage
*   **Dry-Run Mode**: A critical testing feature. It allows the pipeline to run end-to-end using mocked data (defined in `llm_client.py`), verifying the data structure without incurring LLM API costs.
*   **Post-processing**:
    *   Ensures all records are saved in uniform `jsonl` format.
    *   Merges data from both scenarios into `combined_sft.jsonl`.

## 4. Diversity & Representativeness
*   **Random Sampling**: Code chunks and style references are sampled randomly to ensure coverage of different modules (UI, Backend, API).
*   **Temperature Control**: LLM temperature is tuned (0.3 - 0.5) to balance between creative scenario generation and strict adherence to code facts.
*   **Multi-Language Support**: The analyzer supports `.java`, `.py`, `.ts`, `.js`, `.go`, `.rs`, `.cpp`, `.cs` via regex-based boundary detection.

## 5. Web Interface

The system includes a Flask-based Web UI (`backend/server/server.py`) to facilitate easy interaction and data inspection.

### 5.1 Task Console
The **Task Console** allows users to control the generation process without using the CLI.
*   **Scene Control**: Trigger generation for Scene 1 or Scene 2 with configurable parameters (Limit, Count).
*   **Dry-Run Toggle**: Quickly verify logic with mocked data.
*   **Live Logs**: View real-time execution logs from the backend pipeline.

![Task Console](assets/dashboard.png)
*Figure 4: Task Console for managing data generation jobs*

### 5.2 Data Viewer
The **Data Viewer** provides a structured view of the generated `jsonl` datasets.
*   **Dataset Selection**: Switch between `scene1_sft`, `scene2_sft`, and `combined_sft`.
*   **Pretty Print**: Displays JSON content with syntax highlighting for readability.
*   **Pagination**: efficiently browses large datasets.

![Data Viewer](assets/data_viewer.png)
*Figure 5: Data Viewer for inspecting detailed SFT records*

## 6. Data Artifacts

The system processes raw code into several intermediate and final artifacts stored in the `data/` directory.

### 6.1 Final Datasets (`.jsonl`)
These are the primary outputs intended for model fine-tuning.

| File | Description | Schema Key Fields |
| :--- | :--- | :--- |
| **`scene1_sft.jsonl`** | Business Q&A pairs | `instruction` (Question), `input` (Code + Line #), `output` (Thinking Trace + Answer) |
| **`scene2_sft.jsonl`** | Architecture Design tasks | `instruction` (Requirement), `input` (Skeleton + Dependencies), `output` (Analysis + Design JSON) |
| **`combined_sft.jsonl`** | Merged dataset | Union of Scene 1 and Scene 2 records, ready for training. |

**Example Record (Scene 1):**
```json
{
  "instruction": "What is the primary purpose of the `LocalThumbnailList` interface?",
  "input": "20 | export interface LocalThumbnailList {\n21 | /**\n22 | * Indicates whether current page is the first page.\n...",
  "output": "The `LocalThumbnailList` interface is defined on line 20... It contains properties like `first`, `hasNext`... serving as a standardized structure for pagination.",
  "meta": { "file_path": "api-client/src/models/local-thumbnail-list.ts" }
}
```

### 6.2 Intermediate Artifacts
Generated during the analysis phase and used as inputs for the LLM pipeline.

*   **`project_skeleton.txt`**: A clean, tree-like representation of the directory structure, optimized for LLM context window (ignoring hidden files and non-code assets).
*   **`chunks.json`**: The code repository split into token-sized chunks (default 2000 tokens), preserving class boundaries where possible.
*   **`scene*_raw.jsonl`**: The raw responses from the LLM before post-processing/validation. Useful for debugging prompt effectiveness.

### 6.3 Logs
*   **`scene*_error.log`**: captures any parsing errors or malformed JSON responses from the LLM, allowing for prompt refinement.

