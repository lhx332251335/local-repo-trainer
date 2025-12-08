# Intelligent Training Data Generation System Design Document



## Table of Contents

*   [1. Overview](#1-overview)
*   [2. Shared Core Pipeline: Static Analysis](#2-shared-core-pipeline-static-analysis)
    *   [2.1 Project Skeleton & Filtering](#21-project-skeleton--filtering)
    *   [2.2 Dependency Extraction](#22-dependency-extraction)
    *   [2.3 Smart Chunking Strategy](#23-smart-chunking-strategy)
*   [3. Dataset Design & Generation Strategy](#3-dataset-design--generation-strategy)
    *   [Scenario 1: Business Process & Rule Q&A](#scenario-1-business-process--rule-qa)
        *   [3.1 Conceptual Overview](#31-conceptual-overview)
        *   [3.2 Detailed Technical Pipeline](#32-detailed-technical-pipeline)
    *   [Scenario 2: Architecture Design Proposal](#scenario-2-architecture-design-proposal)
        *   [3.3 Conceptual Overview](#33-conceptual-overview)
        *   [3.4 Detailed Technical Pipeline](#34-detailed-technical-pipeline)
*   [4. System Architecture Details](#4-system-architecture-details)
    *   [4.1 Validation & Storage](#41-validation--storage)
*   [5. Diversity & Representativeness](#5-diversity--representativeness)
*   [6. Web Interface](#6-web-interface)
    *   [6.1 Task Console](#61-task-console)
    *   [6.2 Data Viewer](#62-data-viewer)
*   [7. Data Artifacts](#7-data-artifacts)
    *   [7.1 Final Datasets (`.jsonl`)](#71-final-datasets-jsonl)
    *   [7.2 Intermediate Artifacts](#72-intermediate-artifacts)
    *   [7.3 Logs](#73-logs)

## 1. Overview

This document outlines the system architecture and dataset design for the "Local Repo Intelligent Training Data Generation/Processing" system. The goal is to automate the creation of high-quality training data for fine-tuning models (e.g., Qwen 2.5) to understand local codebases, business rules, and architectural patterns.

![System High-Level Architecture](assets/system_architecture.jpeg)
*Figure 1: High-Level System Architecture and Data Flow*

The system functions as a bridge between raw local source code and structured training data, employing a pipeline of static analysis, context augmentation, and LLM-based reasoning/generation.

---

## 2. Shared Core Pipeline: Static Analysis

Before any scenario-specific generation occurs, the system (`backend/pipeline/analyzer.py`) performs a comprehensive static analysis of the target repository. This phase transforms the raw file system into structured, LLM-ready context.

### 2.1 Project Skeleton & Filtering
The **Skeleton Builder** (`build_project_tree`) traverses the directory structure to create a clean, hierarchical view of the project.
*   **Noise Filtering**: It explicitly ignores non-code directories (e.g., `.git`, `node_modules`, `dist`, `__pycache__`) and irrelevant file types (images, binaries) using the `IGNORE_DIRS` and `SKIP_FILE_SUFFIXES` configurations.
*   **Result**: A condensed tree text (`data/project_skeleton.txt`) that fits within the LLM's context window, allowing the model to "see" the project's layout without needing to read every file.

### 2.2 Dependency Extraction
To give the LLM context about the project's capabilities, the system parses common manifest files to extract dependency lists (`extract_dependencies`):
*   **Java**: `pom.xml` (Maven), `build.gradle` (Gradle)
*   **Node.js**: `package.json` (NPM)
*   **Python**: `requirements.txt` (PIP)
This information helps in Scenario 2 (Design) by letting the model know which third-party libraries (e.g., Spring Boot, React, Pandas) are available for use in new designs.

### 2.3 Smart Chunking Strategy
The **Smart Chunker** (`chunk_code_files`) splits large code files into token-sized chunks (default: 4096 tokens) suitable for inspection, while preserving semantic coherence.
*   **Code Symbol Detection**: Instead of cutting files blindly at line 100, it uses regex patterns (`CODE_PATTERNS`) to detect class, interface, function, or struct boundaries for languages like Java, Python, TS, Go, etc.
*   **Context Augmentation**: Every line of code is prefixed with its line number (e.g., `10 | if (x > 0) {`). This is crucial for Scenario 1, enabling the LLM to cite specific lines in its reasoning trace.
*   **Preamble Handling**: Imports and package declarations are handled intelligently to ensure context isn't lost.

---

## 3. Dataset Design & Generation Strategy

### Scenario 1: Business Process & Rule Q&A

**Goal**: Enable the model to answer specific questions about business logic hidden in the code, teaching it *why* the code works the way it does, not just *what* it is.

#### 3.1 Conceptual Overview
The core idea is to transform static code blocks into dynamic Q&A pairs that reveal the underlying business intent.

![Scenario 1 Concept](assets/QA.jpeg)
*Figure 2a: Conceptual View - From Code to Insight*

As illustrated in Figure 2a, a raw code chunk serves as the ground truth. The system interprets this code to extract specific business rules (e.g., "Retry limit is 3") and formulates a natural language Q&A pair. Crucially, the "Thinking Trace" connects the natural language answer back to the specific lines of code, grounding the model's reasoning.

#### 3.2 Detailed Technical Pipeline
To achieve high-quality generation, we employ a multi-step pipeline ensuring context preservation and reasoning verification.

![Scenario 1 Pipeline](assets/QA_detail.jpeg)
*Figure 2b: Technical Pipeline - Detailed Processing Flow*

**Process Phases:**

1.  **Analyzer & Chunking**:
    *   (See Section 2.3). Raw code is split into chunks with injected line numbers.
    *   **Input Construction**: The system formats the code chunk into value-dense blocks, ensuring line numbers are visible (e.g., `10 | if (retries > 3)`).

2.  **Prompt Builder (Persona Injection)**:
    *   **Persona**: The system adopts the persona of a **"Senior Software Architect"** whose core responsibility is to "educate a junior developer".
    *   **Instruction**: It explicitly commands the model to ignore trivial syntax questions and focus on *business value*, *workflows*, and *exception handling*.

3.  **LLM Inference (Reasoning)**:
    *   The model generates a JSON array of Q&A pairs.
    *   **Chain-of-Thought**: Each pair includes a `thinking_trace`, where the model must cite specific line numbers or method names to justify its answer.

4.  **Robust JSON Parser & Validator**:
    *   **Sanitization**: The parser strips Markdown fences (```` ```json ````) and irrelevant text.
    *   **Fallback Mechanism**: It first attempts standard `json.loads`. If that fails (due to minor syntax errors like trailing commas), it falls back to `ast.literal_eval` (Python's safer eval) to recover the data.
    *   **Validation**: It discards records missing keys (`question`, `answer`, `thinking_trace`) or containing placeholder text.

5.  **Post-Processing & Logging**:
    *   **Transformation**: The raw Q&A pairs are reformatted into the SFT `instruction`/`input`/`output` schema.
    *   **Error Logging**: Malformed responses are captured in `data/scene1_error.log` for debugging prompt effectiveness.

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

#### 3.3 Conceptual Overview
This scenario simulates the role of an architect who must design new features while strictly adhering to the project's existing patterns and conventions.

![Scenario 2 Concept](assets/design.jpeg)
*Figure 3a: Conceptual View - Context Fusion*

Figure 3a demonstrates the "Fusion" concept. The system combines the **Project Skeleton** (the macro view of the directory structure) with **Style Snippets** (micro view of coding standards) into a "Design Engine". The output is not just code, but a comprehensive design document detailing analysis, file changes, and API updates.

#### 3.4 Detailed Technical Pipeline
The generation process handles the challenge of passing a large codebase context to the LLM without exceeding token limits.

![Scenario 2 Pipeline](assets/design_detail.jpeg)
*Figure 3b: Technical Pipeline - Design Generation Workflow*

**Process Phases:**

1.  **Context Assembly (The "Global View")**:
    *   **Skeleton**: The compressed project tree (from Section 2.1).
    *   **Dependencies**: The list of available libraries (from Section 2.2).
    *   **Few-Shot Style Injection**: The system randomly samples 2-3 "Gold Standard" code snippets (e.g., an existing Controller and Service) and injects them into the prompt. This forces the LLM to mimic the project's specific naming conventions and coding patterns.

2.  **Prompt Builder (Persona Injection)**:
    *   **Persona**: The system adopts the persona of a **"Chief Software Architect"**.
    *   **Goal**: Design a new feature extension that strictly adheres to the project's architectural patterns (e.g., DDD, MVC, Reactive).
    *   **Instruction**: "Propose a valid, realistic feature requirement... Conduct a Step-by-Step Architectural Analysis... Provide the Final Design Solution."

3.  **LLM Design Generation**:
    *   The model performs a creative task: it hallucinates a missing feature (e.g., "Add Audit Logging") and designs it.
    *   **Output**: A structured JSON object containing the user requirement (`instruction`), a detailed reasoning trace (`thinking_trace`), and the technical design (`design_output`).

4.  **Parsing & Formatting**:
    *   **Greedy Parsing**: The parser uses regex to greedily capture the first valid JSON object `{...}` from the response, handling potential preambles/postscripts.
    *   **Validation**: It validates that `instruction`, `thinking_trace`, and `design_output` are present.
    *   **SFT Formatting**: The raw JSON is transformed into a rich Markdown training record. The `design_output` is wrapped in a JSON code block for clear separation from the reasoning text.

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

## 4. System Architecture Details

The primary architectural components are separated into analyzing, generated, and serving.

### 4.1 Validation & Storage
*   **Dry-Run Mode**: A critical testing feature. It allows the pipeline to run end-to-end using mocked data (defined in `llm_client.py`), verifying the data structure without incurring LLM API costs.
*   **Post-processing**:
    *   Ensures all records are saved in uniform `jsonl` format.
    *   Merges data from both scenarios into `combined_sft.jsonl`.

## 5. Diversity & Representativeness
*   **Random Sampling**: Code chunks and style references are sampled randomly to ensure coverage of different modules (UI, Backend, API).
*   **Temperature Control**: LLM temperature is tuned (0.3 - 0.5) to balance between creative scenario generation and strict adherence to code facts.
*   **Multi-Language Support**: The analyzer supports `.java`, `.py`, `.ts`, `.js`, `.go`, `.rs`, `.cpp`, `.cs` via regex-based boundary detection.

## 6. Web Interface

The system includes a Flask-based Web UI (`backend/server/server.py`) to facilitate easy interaction and data inspection.

### 6.1 Task Console
The **Task Console** allows users to control the generation process without using the CLI.
*   **Scene Control**: Trigger generation for Scene 1 or Scene 2 with configurable parameters (Limit, Count).
*   **Dry-Run Toggle**: Quickly verify logic with mocked data.
*   **Live Logs**: View real-time execution logs from the backend pipeline.

![Task Console](assets/dashboard.png)
*Figure 4: Task Console for managing data generation jobs*

### 6.2 Data Viewer
The **Data Viewer** provides a structured view of the generated `jsonl` datasets.
*   **Dataset Selection**: Switch between `scene1_sft`, `scene2_sft`, and `combined_sft`.
*   **Pretty Print**: Displays JSON content with syntax highlighting for readability.
*   **Pagination**: efficiently browses large datasets.

![Data Viewer](assets/data_viewer.png)
*Figure 5: Data Viewer for inspecting detailed SFT records*

## 7. Data Artifacts

The system processes raw code into several intermediate and final artifacts stored in the `data/` directory.

### 7.1 Final Datasets (`.jsonl`)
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

### 7.2 Intermediate Artifacts
Generated during the analysis phase and used as inputs for the LLM pipeline.

*   **`project_skeleton.txt`**: A clean, tree-like representation of the directory structure, optimized for LLM context window (ignoring hidden files and non-code assets).
*   **`chunks.json`**: The code repository split into token-sized chunks (default 2000 tokens), preserving class boundaries where possible.
*   **`scene*_raw.jsonl`**: The raw responses from the LLM before post-processing/validation. Useful for debugging prompt effectiveness.

### 7.3 Logs
*   **`scene*_error.log`**: captures any parsing errors or malformed JSON responses from the LLM, allowing for prompt refinement.

