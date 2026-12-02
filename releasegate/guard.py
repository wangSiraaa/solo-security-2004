"""The candidate new guard: column-level publication projection.

The guard under test only ever projects a sample order onto the externally
approved column allow-list.  When ``redact_unapproved`` is true every other
column is dropped; the guard never invents columns.  In isolation the guard
runs with ``publication_enabled=false`` and writes inner-field artifacts;
only after the independence gate signs the first launch may the replaced
station publish the two-column summary.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def parse_allowlist(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value]
    return [part.strip() for part in str(value).split(",") if part.strip()]


@dataclass(frozen=True)
class Projection:
    sample_id: str
    columns: list[str]
    rows: list[dict[str, Any]]
    dropped_columns: list[str]
    allowlist: list[str]
    redact_unapproved: bool

    def to_record(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "columns": self.columns,
            "rows": self.rows,
            "dropped_columns": self.dropped_columns,
            "allowlist": self.allowlist,
            "redact_unapproved": self.redact_unapproved,
        }


def project_order(
    sample: dict[str, Any],
    allowlist: str | list[str],
    redact_unapproved: bool = True,
) -> Projection:
    """Project one sample order onto the approved external columns."""
    approved = parse_allowlist(allowlist)
    schema_columns = [column["name"] for column in sample["columns"]]
    if redact_unapproved:
        kept = [name for name in approved if name in schema_columns]
        dropped = [name for name in schema_columns if name not in kept]
    else:
        kept = list(schema_columns)
        dropped = []
    rows = [{name: row.get(name) for name in kept} for row in sample.get("rows", [])]
    return Projection(
        sample_id=sample["sample_id"],
        columns=kept,
        rows=rows,
        dropped_columns=dropped,
        allowlist=approved,
        redact_unapproved=redact_unapproved,
    )


def render_csv(projection: Projection) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer, fieldnames=projection.columns, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    for row in projection.rows:
        writer.writerow(row)
    return buffer.getvalue()


def write_projection_artifact(path: Path, projection: Projection, *, channel: str) -> dict[str, Any]:
    """Write the guard's inner/published artifact (JSON + CSV sidecar)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"channel": channel, **projection.to_record()}
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    csv_path = path.with_suffix(".csv")
    csv_path.write_text(render_csv(projection), encoding="utf-8")
    return {"json_path": path, "csv_path": csv_path, "csv_sha256": sha256_file(csv_path)}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv_header(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return next(csv.reader(handle))


def write_summary_table(
    path: Path, columns: list[str], rows: list[dict[str, Any]]
) -> str:
    """Write the canonical two-column (or otherwise allow-listed) summary."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=columns, extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return sha256_file(path)


def observer_inspect(
    observer_id: str,
    approval_id: str,
    artifacts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Independent baseline observer registers the columns it actually sees.

    The observer reads the CSV artifacts already written to disk by the guard
    run (it does not trust the guard's in-memory report).  Each inspected
    file contributes the real header and a content hash.
    """
    seen: list[dict[str, Any]] = []
    for item in artifacts:
        csv_path: Path = item["csv_path"]
        header = read_csv_header(csv_path)
        seen.append(
            {
                "sample_id": item["sample_id"],
                "artifact": str(csv_path.relative_to(Path.cwd()))
                if str(csv_path).startswith(str(Path.cwd()))
                else str(csv_path),
                "seen_columns": header,
                "seen_row_count": max(0, len(csv_path.read_text(encoding="utf-8").splitlines()) - 1),
                "csv_sha256": sha256_file(csv_path),
            }
        )
    return {
        "record_type": "observer-actual-columns",
        "observer_id": observer_id,
        "approval_id": approval_id,
        "source_kind": "baseline-observer-post",
        "independent": True,
        "method": "read_disk_csv_headers_of_isolation_outputs",
        "inspections": seen,
    }
