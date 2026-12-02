"""Paths and JSON loading for the release drill world."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

WORKSPACE = Path(__file__).resolve().parent.parent
RELEASE = WORKSPACE / "release"
CATALOG_PATH = RELEASE / "catalog.json"
PROPOSALS_DIR = RELEASE / "proposals"
WORLD_DIR = RELEASE / "world"
RUNS_DIR = RELEASE / "runs"
SUMMARY_CSV = RELEASE / "SUMMARY.csv"
SUMMARY_JSON = RELEASE / "SUMMARY.json"
ROOT_SUMMARY_CSV = WORKSPACE / "summary.csv"
ROOT_SUMMARY_JSON = WORKSPACE / "summary.json"
OUTCOMES_PATH = RELEASE / "OUTCOMES.json"


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def world(name: str) -> dict[str, Any]:
    return load_json(WORLD_DIR / f"{name}.json")


def proposal(name: str) -> dict[str, Any]:
    return load_json(PROPOSALS_DIR / name)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def append_jsonl(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
