"""
Unified entry point for running the web server and data pipelines.
- Start web server: python run.py serve --host 0.0.0.0 --port 8000
- Generate scene1 data: python run.py scene1 --limit 4 [--dry-run]
- Generate scene2 data: python run.py scene2 --count 3 [--dry-run]
"""
from __future__ import annotations

import argparse
import subprocess
import sys


def run_cmd(cmd: list[str]) -> int:
    """Execute a subprocess command and return the exit code."""
    print(f"[RUN] {' '.join(cmd)}")
    try:
        completed = subprocess.run(cmd, check=True)
        return completed.returncode
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] returncode={e.returncode}")
        return e.returncode


def main():
    """Parse CLI arguments and dispatch to the selected task."""
    parser = argparse.ArgumentParser(description="Unified entry for repo-trainer tasks.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Start the Flask web server")
    p_serve.add_argument("--host", default="0.0.0.0")
    p_serve.add_argument("--port", default="8000")

    p_s1 = sub.add_parser("scene1", help="Generate Scene1 business Q&A data")
    p_s1.add_argument("--limit", type=int, default=4)
    p_s1.add_argument("--qa-count", type=int, default=3)
    p_s1.add_argument("--dry-run", action="store_true")

    p_s2 = sub.add_parser("scene2", help="Generate Scene2 architecture design data")
    p_s2.add_argument("--count", type=int, default=3)
    p_s2.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    if args.command == "serve":
        cmd = [
            sys.executable,
            "-m",
            "backend.server.server",
            "--host",
            args.host,
            "--port",
            args.port,
        ]
        return sys.exit(run_cmd(cmd))

    if args.command == "scene1":
        cmd = [
            sys.executable,
            "-m",
            "backend.pipeline.pipeline_business",
            "--limit",
            str(args.limit),
        ]
        if args.qa_count is not None:
            cmd += ["--qa-count", str(args.qa_count)]
        if args.dry_run:
            cmd.append("--dry-run")
        return sys.exit(run_cmd(cmd))

    if args.command == "scene2":
        cmd = [
            sys.executable,
            "-m",
            "backend.pipeline.pipeline_design",
            "--count",
            str(args.count),
        ]
        if args.dry_run:
            cmd.append("--dry-run")
        return sys.exit(run_cmd(cmd))


if __name__ == "__main__":
    main()

