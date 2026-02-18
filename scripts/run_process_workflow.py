#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from shared.runtime import get_llm_client, get_memory_store
from workflows.process_workflows import ProcessWorkflowRunner


def _read_input(input_file: str | None, input_text: str | None) -> str:
    if input_text:
        return input_text

    if input_file:
        with open(input_file, "r", encoding="utf-8") as f:
            return f.read()

    if not sys.stdin.isatty():
        data = sys.stdin.read()
        if data.strip():
            return data

    raise ValueError("Provide input via --input-file, --input-text, or stdin.")


async def run(args: argparse.Namespace) -> dict:
    get_llm_client.cache_clear()
    get_memory_store.cache_clear()

    llm = get_llm_client()
    if type(llm).__name__ != "ZAIClient":
        raise RuntimeError(f"Expected ZAIClient, got {type(llm).__name__}")

    runner = ProcessWorkflowRunner(llm, get_memory_store())
    payload = _read_input(args.input_file, args.input_text)

    if args.workflow == "journal":
        return await runner.run_journal_automation(payload)
    if args.workflow == "live-referee":
        return await runner.run_live_referee(payload, local_time=args.local_time)
    return await runner.run_weekly_review(payload)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run process workflows (journal/live-referee/weekly-review) on real Z.AI")
    parser.add_argument("workflow", choices=["journal", "live-referee", "weekly-review"])
    parser.add_argument("--input-file", type=str, default=None)
    parser.add_argument("--input-text", type=str, default=None)
    parser.add_argument("--local-time", type=str, default=None, help="Optional local timestamp hint (live-referee only)")
    parser.add_argument("--format", choices=["sections", "json"], default="sections")
    return parser.parse_args()


def render_sections(result: dict) -> str:
    json_section = result.get("json") or {}
    brief = str(result.get("human_brief") or "")
    return f"A) JSON:\n{json.dumps(json_section, indent=2, default=str)}\n\nB) Human Brief:\n{brief}\n"


if __name__ == "__main__":
    cli_args = parse_args()
    output = asyncio.run(run(cli_args))
    if cli_args.format == "json":
        print(json.dumps(output, indent=2, default=str))
    else:
        print(render_sections(output))
