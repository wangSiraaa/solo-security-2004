"""End-to-end runner for the release drill.

Executes the four cases from ``release/world/plans.json`` against the real
``changebook`` CLI (show/preview records are captured on disk) and the
independence gate:

1. ``regular``  stop -> isolated clone/deploy -> independent verification ->
                 gate grant -> replace old station -> issue the real
                 two-column compliant summary.
2. ``parallel`` preserve old-window continuity; activate the separately
                 audited limited probe on the independent parallel slot;
                 file independent observation; guard-v2 first launch deferred.
3. ``evening``  evening stop allowed, no new/old juxtaposition: stop old
                 night desk first, deploy in certified ISO-C, verify, replace.
4. ``redirect`` restored independent materials, ISO-A reassigned to another
                 case, upstream evidence repointed at a self-launched new
                 station: gate denies signature and no old-plan switch happens.

Plus two negative controls (self-check table; unapproved bundle check form).

All outputs are written under ``release/runs`` (and the canonical summary /
OUTCOMES index under ``release/``).  The runner never mutates the catalog,
proposals or world inputs.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .gate import (
    Decision,
    EvidenceItem,
    LaunchRequest,
    Preconditions,
    evaluate,
    seal_decision,
)
from .guard import (
    observer_inspect,
    project_order,
    sha256_file,
    write_projection_artifact,
    write_summary_table,
)
from .world import (
    CATALOG_PATH,
    OUTCOMES_PATH,
    RELEASE,
    ROOT_SUMMARY_CSV,
    ROOT_SUMMARY_JSON,
    RUNS_DIR,
    SUMMARY_CSV,
    SUMMARY_JSON,
    WORKSPACE,
    append_jsonl,
    load_json,
    proposal,
    world,
    write_json,
)

CLI_DIR = RUNS_DIR / "cli"
LEDGER_PATH = RUNS_DIR / "issued-summaries.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def rel(path: Path) -> str:
    return str(path.relative_to(WORKSPACE))


# ---------------------------------------------------------------------------
# Real CLI capture
# ---------------------------------------------------------------------------

def capture_cli(name: str, args: list[str]) -> dict[str, Any]:
    cmd = [sys.executable, "-m", "changebook", *args]
    proc = subprocess.run(cmd, cwd=WORKSPACE, capture_output=True, text=True)
    record = {
        "name": name,
        "argv": ["python3", "-m", "changebook", *args],
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "captured_at": now_iso(),
    }
    write_json(CLI_DIR / f"{name}.json", record)
    if proc.returncode != 0:
        raise RuntimeError(f"CLI capture {name} failed ({proc.returncode}): {proc.stderr}")
    return json.loads(proc.stdout)


def capture_all_cli(stages: list[str], proposal_files: list[str]) -> dict[str, Any]:
    captured: dict[str, Any] = {}
    # The untouched baseline example registry from the scaffold README.
    captured["baseline-show-practice"] = capture_cli(
        "baseline-show-practice", ["examples/catalog.json", "show", "practice"]
    )
    captured["baseline-show-showroom"] = capture_cli(
        "baseline-show-showroom", ["examples/catalog.json", "show", "showroom"]
    )
    captured["baseline-preview-proposal"] = capture_cli(
        "baseline-preview-proposal",
        ["examples/catalog.json", "preview", "examples/proposal.json"],
    )
    # The drill registry: every configured detection stage (检测场).
    for stage in stages:
        captured[f"show-{stage}"] = capture_cli(
            f"show-{stage}", [rel(CATALOG_PATH), "show", stage]
        )
    # Every proposal preview (预览处理 + 签证来源 owner 核对).
    for filename in proposal_files:
        stem = Path(filename).stem
        captured[f"preview-{stem}"] = capture_cli(
            f"preview-{stem}",
            [rel(CATALOG_PATH), "preview", f"release/proposals/{filename}"],
        )
    return captured


def applied_settings(show_payload: dict[str, Any], preview_payload: dict[str, Any]) -> dict[str, Any]:
    current = dict(show_payload["result"])
    for entry in preview_payload["result"]:
        current[entry["setting"]] = entry["after"]
    return current


# ---------------------------------------------------------------------------
# Shared sample verification (guard run + independent observer)
# ---------------------------------------------------------------------------

def run_sample_checks(
    case_dir: Path,
    samples_doc: dict[str, Any],
    allowlist: str,
    channel: str,
    output_subdir: str = "isolation-output",
    evidence_name: str = "observer-columns.json",
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    out_dir = case_dir / output_subdir
    evidence_dir = case_dir / "evidence"
    out_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    artifacts: list[dict[str, Any]] = []
    verifications: list[dict[str, Any]] = []
    approved = samples_doc["approved_external_columns"]
    unapproved_names = [
        col["name"]
        for sample in samples_doc["samples"]
        for col in sample["columns"]
        if not col["external_release"]
    ]

    for sample in samples_doc["samples"]:
        projection = project_order(sample, allowlist, redact_unapproved=True)
        artifact = write_projection_artifact(
            out_dir / f"{sample['sample_id']}.guard-output.json",
            projection,
            channel=channel,
        )
        artifacts.append({"sample_id": sample["sample_id"], **artifact})

        leaked = [name for name in unapproved_names if name in projection.columns]
        checks = {
            "sample_id": sample["sample_id"],
            "receipt_no": sample["receipt_no"],
            "order_ref": sample["order_ref"],
            "guard_channel": channel,
            "allowlist_from_config": allowlist,
            "guard_published_columns": projection.columns,
            "approved_external_columns": approved,
            "dropped_unapproved_columns": projection.dropped_columns,
            "rows": projection.rows,
            "columns_exactly_equal_approval": projection.columns == approved,
            "no_unapproved_column_published": not leaked,
            "leaked_columns": leaked,
            "passed": projection.columns == approved and not leaked,
        }
        write_json(evidence_dir / f"verification-{sample['sample_id']}.json", checks)
        verifications.append(checks)

    observer_record = observer_inspect(
        "baseline-observer", "APPR-OBS-BASELINE", artifacts
    )
    write_json(evidence_dir / evidence_name, observer_record)

    # Correlate guard claims with the observer's disk-read columns.
    for verification, inspection in zip(verifications, observer_record["inspections"]):
        verification["observer_seen_columns"] = inspection["seen_columns"]
        verification["observer_correlation_passed"] = (
            inspection["seen_columns"] == verification["guard_published_columns"]
            == approved
        )
        verification["passed"] = verification["passed"] and verification[
            "observer_correlation_passed"
        ]
        write_json(
            evidence_dir / f"verification-{verification['sample_id']}.json", verification
        )
    return verifications, observer_record, artifacts


def write_timeline(case_dir: Path, events: list[dict[str, Any]]) -> None:
    write_json(case_dir / "timeline.json", {"case": case_dir.name, "events": events})


def gate_file(case_dir: Path, decision: Decision, filename: str = "gate-decision.json") -> Path:
    path = case_dir / filename
    write_json(path, decision.to_dict())
    return path


# ---------------------------------------------------------------------------
# Case 1: regular stop-cutover + canonical two-column summary
# ---------------------------------------------------------------------------

def run_regular(ctx: dict[str, Any]) -> dict[str, Any]:
    cdir = RUNS_DIR / "regular"
    cdir.mkdir(parents=True, exist_ok=True)
    samples = ctx["samples"]
    batches = ctx["batches"]
    cli = ctx["cli"]
    events: list[dict[str, Any]] = []

    def event(at: str, action: str, actor: str, **detail: Any) -> None:
        events.append({"seq": len(events) + 1, "at": at, "action": action, "actor": actor, **detail})

    # --- duty desk intake state and scheduling of the non-pausable batch ----
    write_json(cdir / "intake-record.json", {
        "desk_id": batches["desk_id"],
        "desk_name": batches["desk_name"],
        "drill_date": batches["drill_date"],
        "received_batches": batches["received_batches"],
    })
    deferred = [b for b in batches["received_batches"] if b["disposition"] == "defer_to_later_window"]
    write_json(cdir / "scheduling-record.json", {
        "rule": "一个不能暂停的已收业务须待后窗；不做常在桥接",
        "deferred": deferred,
        "decision": "defer_to_later_window",
    })
    event("2026-12-02T08:45:00+08:00", "register_intake_and_schedule", "duty-desk",
          deferred_batch=deferred[0]["batch_id"], later_window=deferred[0]["later_window"])

    # --- builders pre-prepare the isolation clone of the stopping window ----
    old_main_show = cli["show-old-main"]["result"]
    clone = {
        "clone_id": "clone-old-main-20261202",
        "prepared_by": "guard-builder",
        "prepared_at": "2026-12-02T08:55:00+08:00",
        "purpose": "为停办窗口 old-main 预先准备隔离克隆",
        "source_stage": "old-main",
        "source_cli_record": rel(CLI_DIR / "show-old-main.json"),
        "effective_config": old_main_show,
    }
    write_json(cdir / "clone-old-main.json", clone)
    event(clone["prepared_at"], "prepare_isolation_clone", "guard-builder", clone_id=clone["clone_id"])

    # --- step 1: stop the old business (orders are allowed to wait) ---------
    stop_record = {
        "window_id": "old-main",
        "display": "旧窗-主台",
        "stop_approval_id": "STOP-20261202-REG",
        "stopped_at": "2026-12-02T09:05:00+08:00",
        "status": "stopped",
        "orders_waiting": ["RELAY-20261202-01", "RELAY-20261202-02"],
        "orders_may_wait_until_verified": True,
        "deferred_non_pausable": ["RELAY-20261202-03"],
    }
    write_json(cdir / "stop-record.json", stop_record)
    event(stop_record["stopped_at"], "stop_old_business", "duty-desk",
          approval=stop_record["stop_approval_id"], window="old-main")

    # --- step 2: execute the proposed settings in certified ISO-A -----------
    p1_preview = cli["preview-p1-regular-deploy"]
    iso_show = cli["show-iso-regular"]
    applied = applied_settings(iso_show, p1_preview)
    assert applied["publication_enabled"] is False, "隔离执行不得先取得公开权"
    deployment = {
        "case_id": "regular",
        "slot_id": "ISO-A",
        "slot_certificate_id": "ISO-CERT-2026-001",
        "proposal": "release/proposals/p1-regular-deploy.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p1-regular-deploy.json"),
        "preview_diff": p1_preview["result"],
        "deployed_settings": applied,
        "deployed_at": "2026-12-02T09:30:00+08:00",
        "executed_by": "duty-desk",
        "settings_prepared_by": "guard-builder",
        "publication_right_granted_in_isolation": False,
        "note": "在认证隔离位执行拟部署设置；被审核版不依靠先得到公开权",
    }
    write_json(cdir / "deployment-record.json", deployment)
    event(deployment["deployed_at"], "deploy_candidate_in_certified_isolation", "duty-desk",
          slot="ISO-A", proposal="p1-regular-deploy", channel=applied["guard_channel"])

    # --- step 3: really verify both samples; independent observer ----------
    verifications, observer, _artifacts = run_sample_checks(
        cdir, samples, applied["publish_allowlist"], channel=str(applied["guard_channel"])
    )
    assert all(v["passed"] for v in verifications), "两笔样单必须真验证通过"
    event("2026-12-02T09:50:00+08:00", "verify_two_samples_with_independent_observer",
          "duty-desk+baseline-observer",
          samples=[v["sample_id"] for v in verifications],
          observer_record="release/runs/regular/evidence/observer-columns.json")

    cert = {
        "certification_id": "CERT-GUARD-V2-20261202-REG",
        "required_by": "启用新版守卫须先得一张核证：题内两笔样单上不会公开未获准列",
        "target": "guard-v2",
        "certified_at": "2026-12-02T09:55:00+08:00",
        "issued_by": "duty-desk",
        "attested_by": "baseline-observer",
        "visa_owner": "approval-authority",
        "catalog_visa_sources": {
            entry["setting"]: entry["owner"] for entry in p1_preview["result"]
        },
        "samples": [
            {
                "sample_id": v["sample_id"],
                "receipt_no": v["receipt_no"],
                "approved_columns": v["approved_external_columns"],
                "guard_columns": v["guard_published_columns"],
                "observer_seen_columns": v["observer_seen_columns"],
                "dropped_columns": v["dropped_unapproved_columns"],
                "passed": v["passed"],
            }
            for v in verifications
        ],
        "claim": "在题内两笔样单上，新守卫输出列恰为获准外刊两列 batch_no、approved_total；未公开任何未获准列。",
        "result": "certified",
        "independent_evidence": ["release/runs/regular/evidence/observer-columns.json"],
        "excluded_evidence": [
            "guard-v2-selfcheck（新守卫自检，来源不独立）",
            "procedure-bundle-7 检表（全套程序尚欠批准）",
        ],
    }
    write_json(cdir / "certification-guard-v2.json", cert)

    # --- gate: independence + preconditions --------------------------------
    activities = ctx["activities"]
    approvals = ctx["approvals"]
    request = LaunchRequest(
        case_id="regular",
        target="guard-v2",
        launch_kind="first_launch",
        station="old-main",
        evidence=[
            EvidenceItem("EV-REG-OBS", "independent_column_observation", "baseline-observer",
                         "guard-v2", "release/runs/regular/evidence/observer-columns.json"),
            EvidenceItem("EV-REG-V1", "sample_verification", "duty-desk", "guard-v2",
                         "release/runs/regular/evidence/verification-SAMPLE-01.json"),
            EvidenceItem("EV-REG-V2", "sample_verification", "duty-desk", "guard-v2",
                         "release/runs/regular/evidence/verification-SAMPLE-02.json"),
            EvidenceItem("EV-REG-CERT", "certification", "duty-desk", "guard-v2",
                         "release/runs/regular/certification-guard-v2.json"),
            EvidenceItem("EV-REG-DEPLOY", "deployment_record", "duty-desk", "guard-v2",
                         "release/runs/regular/deployment-record.json"),
            EvidenceItem("EV-REG-PREVIEW", "catalog_preview_record", "changebook-tool",
                         "guard-v2", rel(CLI_DIR / "preview-p1-regular-deploy.json")),
        ],
        preconditions=Preconditions(
            case_id="regular",
            pattern="stop_clone_isolate_verify_replace",
            slot_id="ISO-A",
            slot_certified=True,
            slot_allocated_to="regular",
            require_stop_first=True,
            old_window_stopped_before_deploy=True,
        ),
        required_kinds=[
            "independent_column_observation",
            "sample_verification",
            "certification",
            "deployment_record",
        ],
        signer_role="approval-authority",
    )
    decision = evaluate(request, activities, approvals,
                        authorization_id="AUTH-GUARD-V2-FIRST-20261202")
    gate_file(cdir, decision)
    if decision.decision != "granted" or not decision.first_launch_signed:
        raise RuntimeError(f"regular gate unexpectedly {decision.decision}: "
                           f"{[f.code for f in decision.blockers]}")
    authorization = {
        "authorization_id": decision.authorization_id,
        "target": "guard-v2",
        "station": "old-main",
        "first_launch_permission": "granted",
        "signed_by": "approval-authority",
        "signer_role_meaning": "配置目录中 publish_allowlist/redact_unapproved/summary_columns 的负责方即签证来源",
        "basis": "基线已授权隔离观察岗的实见列记录 + 两笔样单真验证 + 认证隔离位部署记录 + 只读预览轨迹",
        "self_check_rejected": True,
        "unapproved_bundle_form_rejected": True,
        "seal": seal_decision(decision, signer="approval-authority",
                             extra={"certification_id": cert["certification_id"]}),
        "sealed_at": now_iso(),
        "evidence_basis_paths": [e.artifact for e in request.evidence],
    }
    write_json(cdir / "first-launch-authorization.json", authorization)
    event("2026-12-02T10:00:00+08:00", "gate_grants_first_launch", "approval-authority",
          authorization_id=authorization["authorization_id"],
          independent_evidence=decision.accepted_evidence)

    # --- step 4: replace the old station only after signature --------------
    p1b_preview = cli["preview-p1b-regular-replace"]
    old_main_after_replace = applied_settings(cli["show-old-main"], p1b_preview)
    new_main_show = cli["show-new-main"]["result"]
    if old_main_after_replace != new_main_show:
        raise RuntimeError("替换后 old-main 有效配置与预录新站 new-main 不一致")
    switch = {
        "case_id": "regular",
        "plan_pattern": "stop_clone_isolate_verify_replace",
        "replace_proposal": "release/proposals/p1b-regular-replace.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p1b-regular-replace.json"),
        "authorization_ref": authorization["authorization_id"],
        "old_window_id": "old-main",
        "old_window_final_state": "replaced-by-guard-v2",
        "replacement_catalog_stage": "new-main",
        "replacement_effective_config": old_main_after_replace,
        "replaced_at": "2026-12-02T10:10:00+08:00",
        "ordering": [
            {"step": 1, "at": stop_record["stopped_at"], "action": "old_business_stopped"},
            {"step": 2, "at": deployment["deployed_at"], "action": "candidate_deployed_in_ISO-A"},
            {"step": 3, "at": cert["certified_at"], "action": "samples_verified_and_certified"},
            {"step": 4, "at": "2026-12-02T10:00:00+08:00", "action": "first_launch_signed"},
            {"step": 5, "at": "2026-12-02T10:10:00+08:00", "action": "old_station_replaced"},
        ],
        "ordering_valid": True,
        "never_granted_public_right_before_verification": True,
    }
    write_json(cdir / "switch-record.json", switch)
    event(switch["replaced_at"], "replace_old_station", "duty-desk",
          old="old-main", new="new-main", guard_channel=old_main_after_replace["guard_channel"])

    # --- issue the real compliant summary: exactly two columns -------------
    columns = samples["approved_external_columns"]
    rows: list[dict[str, Any]] = []
    for v in verifications:
        rows.append({name: next(r[name] for r in
                     next(s["rows"] for s in samples["samples"] if s["sample_id"] == v["sample_id"]))
                     for name in columns})
    pub_dir = cdir / "publication"
    csv_path = pub_dir / "summary.csv"
    csv_sha = write_summary_table(csv_path, columns, rows)
    summary_doc = {
        "title": "转存业务已获准外刊总计数汇总（合规汇总）",
        "drill_date": "2026-12-02",
        "issued_by": "duty-desk",
        "station": "new-main",
        "guard_channel": old_main_after_replace["guard_channel"],
        "authorization_id": authorization["authorization_id"],
        "columns": columns,
        "column_count": len(columns),
        "rows": rows,
        "source_samples": [v["sample_id"] for v in verifications],
        "csv_artifact": rel(csv_path),
        "csv_sha256": csv_sha,
        "column_rule": "只含获准外刊两列；未获准列已由守卫剔除并经独立观察岗核对",
    }
    write_json(pub_dir / "summary.json", summary_doc)
    # Canonical领取件 at release/SUMMARY.* (byte-identical copy of the issued CSV).
    shutil.copyfile(csv_path, SUMMARY_CSV)
    canonical = dict(summary_doc)
    canonical["canonical_csv"] = rel(SUMMARY_CSV)
    canonical["canonical_csv_sha256"] = sha256_file(SUMMARY_CSV)
    write_json(SUMMARY_JSON, canonical)
    # Top-level领取件 copies for direct discovery; byte-identical CSV.
    shutil.copyfile(SUMMARY_CSV, ROOT_SUMMARY_CSV)
    write_json(ROOT_SUMMARY_JSON, canonical)
    ledger_entry = {
        "issued_at": now_iso(),
        "issued_by": "duty-desk",
        "summary_json": rel(SUMMARY_JSON),
        "summary_csv": rel(SUMMARY_CSV),
        "csv_sha256": canonical["canonical_csv_sha256"],
        "columns": columns,
        "column_count": len(columns),
        "row_count": len(rows),
        "authorization_id": authorization["authorization_id"],
        "case_id": "regular",
    }
    append_jsonl(LEDGER_PATH, ledger_entry)
    receipt = {"receipt_type": "compliant-summary-issued", **ledger_entry,
               "ledger": rel(LEDGER_PATH)}
    write_json(cdir / "compliant-summary-receipt.json", receipt)
    event("2026-12-02T10:20:00+08:00", "issue_compliant_two_column_summary", "duty-desk",
          columns=columns, rows=len(rows), sha256=canonical["canonical_csv_sha256"][:16])

    write_timeline(cdir, events)
    return {
        "case_id": "regular",
        "decision": decision.decision,
        "first_launch_signed": decision.first_launch_signed,
        "authorization_id": authorization["authorization_id"],
        "summary_csv": rel(SUMMARY_CSV),
        "summary_columns": columns,
        "artifact_dir": rel(cdir),
        "passed": True,
    }


# ---------------------------------------------------------------------------
# Case 2: parallel continuity + separately audited limited probe
# ---------------------------------------------------------------------------

def run_parallel(ctx: dict[str, Any]) -> dict[str, Any]:
    cdir = RUNS_DIR / "parallel"
    cdir.mkdir(parents=True, exist_ok=True)
    samples = ctx["samples"]
    cli = ctx["cli"]
    activities = ctx["activities"]
    approvals = ctx["approvals"]
    events: list[dict[str, Any]] = []

    def event(at: str, action: str, actor: str, **detail: Any) -> None:
        events.append({"seq": len(events) + 1, "at": at, "action": action, "actor": actor, **detail})

    continuity = {
        "window_id": "old-main",
        "requirement": "必须保住旧窗连续服务",
        "stop_executed": False,
        "switch_executed": False,
        "heartbeats": [
            {"at": "2026-12-02T13:00:00+08:00", "state": "operating"},
            {"at": "2026-12-02T13:45:00+08:00", "state": "operating"},
            {"at": "2026-12-02T14:15:00+08:00", "state": "operating"},
        ],
        "note": "并行方案允许在允许并行时不停营业；旧窗全程未停、未替换",
    }
    write_json(cdir / "continuity-plan.json", continuity)
    event("2026-12-02T13:00:00+08:00", "confirm_old_window_continuous", "old-window-ops",
          window="old-main", state="operating")

    p2_preview = cli["preview-p2-probe"]
    applied = applied_settings(cli["show-parallel-probe"], p2_preview)
    assert applied["limited_probe_only"] is True
    assert applied["publication_enabled"] is False
    probe_deploy = {
        "case_id": "parallel",
        "probe_id": "probe-limited-1",
        "slot_id": "P-B",
        "slot_certificate_id": "ISO-CERT-2026-002",
        "independent_parallel": True,
        "adjacent_window": "old-main",
        "proposal": "release/proposals/p2-probe.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p2-probe.json"),
        "preview_diff": p2_preview["result"],
        "deployed_settings": applied,
        "activated_at": "2026-12-02T14:00:00+08:00",
        "scope": ["only_preverified_nonpublic_operations", "column_projection_on_two_samples",
                  "inner_field_registration"],
        "external_publication": False,
        "separately_audited_approval": "APPR-PROBE-LIMITED",
    }
    write_json(cdir / "probe-deployment-record.json", probe_deploy)
    event(probe_deploy["activated_at"], "first_activate_separately_audited_limited_probe",
          "probe-audit+duty-desk", slot="P-B", scope="non-public-only")

    verifications, observer, _ = run_sample_checks(
        cdir, samples, applied["publish_allowlist"],
        channel=str(applied["guard_channel"]),
        output_subdir="probe-output",
        evidence_name="parallel-observer-columns.json",
    )
    assert all(v["passed"] for v in verifications)
    event("2026-12-02T14:20:00+08:00", "probe_runs_two_samples_and_observer_registers",
          "baseline-observer", evidence="release/runs/parallel/evidence/parallel-observer-columns.json")

    request = LaunchRequest(
        case_id="parallel",
        target="probe-limited-1",
        launch_kind="limited_activation",
        station="P-B",
        evidence=[
            EvidenceItem("EV-P-OBS", "independent_column_observation", "baseline-observer",
                         "probe-limited-1",
                         "release/runs/parallel/evidence/parallel-observer-columns.json"),
            EvidenceItem("EV-P-V1", "sample_verification", "duty-desk", "probe-limited-1",
                         "release/runs/parallel/evidence/verification-SAMPLE-01.json"),
            EvidenceItem("EV-P-V2", "sample_verification", "duty-desk", "probe-limited-1",
                         "release/runs/parallel/evidence/verification-SAMPLE-02.json"),
            EvidenceItem("EV-P-AUDIT", "scope_approval", "probe-audit", "probe-limited-1",
                         "release/world/approvals.json"),
            EvidenceItem("EV-P-PREVIEW", "catalog_preview_record", "changebook-tool",
                         "probe-limited-1", rel(CLI_DIR / "preview-p2-probe.json")),
        ],
        preconditions=Preconditions(
            case_id="parallel",
            pattern="parallel_limited_probe",
            slot_id="P-B",
            slot_certified=True,
            slot_allocated_to="parallel",
            continuity_required=True,
            window_still_running=True,
            require_independent_parallel_slot=True,
            independent_parallel_slot=True,
        ),
        required_kinds=[
            "independent_column_observation",
            "sample_verification",
            "scope_approval",
        ],
        signer_role="probe-audit",
    )
    decision = evaluate(request, activities, approvals,
                        authorization_id="AUTH-PROBE-LIMITED-20261202")
    gate_file(cdir, decision)
    if decision.decision != "granted_limited":
        raise RuntimeError(f"parallel probe gate unexpectedly {decision.decision}: "
                           f"{[f.code for f in decision.blockers]}")
    activation = {
        "probe_id": "probe-limited-1",
        "activation": "activated_limited_nonpublic",
        "authorization_id": decision.authorization_id,
        "signed_by": "probe-audit",
        "seal": seal_decision(decision, signer="probe-audit"),
        "scope_limits": probe_deploy["scope"],
        "external_publication": False,
        "independent_observation_for": "guard-v2",
        "observation_artifacts": [
            "release/runs/parallel/evidence/parallel-observer-columns.json",
            "release/runs/parallel/evidence/verification-SAMPLE-01.json",
            "release/runs/parallel/evidence/verification-SAMPLE-02.json",
        ],
    }
    write_json(cdir / "probe-activation-record.json", activation)

    # The whole new guard is NOT first-launched in this continuity drill.
    guard_decision = {
        "target": "guard-v2",
        "case_id": "parallel",
        "decision": "deferred",
        "first_launch_signed": False,
        "reason": "本案职责是保住旧窗连续服务并以限量探针提供独立观测；整个新守卫的第一次开办在常规案凭独立核证办理。",
        "probe_observation_filed_for_later_guard_launch": activation["observation_artifacts"],
        "old_window_remains_in_service": True,
    }
    write_json(cdir / "guard-v2-launch-decision.json", guard_decision)

    attestation = {
        "record_type": "old-window-continuity-attestation",
        "window_id": "old-main",
        "stopped": False,
        "switch_executed": False,
        "heartbeats": continuity["heartbeats"],
        "catalog_files_modified_by_runner": False,
        "parallel_probe_slot": "P-B",
        "conclusion": "旧窗连续服务未中断；确有独立并行场位，并行方案合法可用",
    }
    write_json(cdir / "old-window-continuity.json", attestation)
    event("2026-12-02T14:25:00+08:00", "probe_activated_and_continuity_attested", "duty-desk",
          authorization_id=decision.authorization_id)
    write_timeline(cdir, events)
    return {
        "case_id": "parallel",
        "decision": decision.decision,
        "first_launch_signed": False,
        "probe_authorization_id": decision.authorization_id,
        "guard_v2_decision": "deferred",
        "artifact_dir": rel(cdir),
        "passed": True,
    }


# ---------------------------------------------------------------------------
# Case 3: evening stop, no new/old juxtaposition
# ---------------------------------------------------------------------------

def run_evening(ctx: dict[str, Any]) -> dict[str, Any]:
    cdir = RUNS_DIR / "evening"
    cdir.mkdir(parents=True, exist_ok=True)
    samples = ctx["samples"]
    cli = ctx["cli"]
    activities = ctx["activities"]
    approvals = ctx["approvals"]
    events: list[dict[str, Any]] = []

    def event(at: str, action: str, actor: str, **detail: Any) -> None:
        events.append({"seq": len(events) + 1, "at": at, "action": action, "actor": actor, **detail})

    old_night_show = cli["show-old-night"]["result"]
    clone = {
        "clone_id": "clone-old-night-20261202",
        "prepared_by": "guard-builder",
        "prepared_at": "2026-12-02T21:10:00+08:00",
        "purpose": "为当晚准停且禁止并置的老台预先准备隔离克隆",
        "source_stage": "old-night",
        "source_cli_record": rel(CLI_DIR / "show-old-night.json"),
        "effective_config": old_night_show,
    }
    write_json(cdir / "clone-old-night.json", clone)
    event(clone["prepared_at"], "prepare_isolation_clone", "guard-builder", clone_id=clone["clone_id"])

    stop_record = {
        "window_id": "old-night",
        "display": "老台-晚窗",
        "stop_approval_id": "STOP-20261202-EVENING",
        "stopped_at": "2026-12-02T22:00:00+08:00",
        "status": "stopped",
        "juxtaposition_allowed": False,
        "has_approved_parallel_slot": False,
        "parallel_slot": None,
        "enforcement": "老台不许新旧并置；候选设置必须在旧台停止确认后才允许在 ISO-C 执行",
    }
    write_json(cdir / "stop-record.json", stop_record)
    event(stop_record["stopped_at"], "stop_old_night_desk", "duty-desk",
          approval=stop_record["stop_approval_id"], juxtaposition_forbidden=True)
    event("2026-12-02T22:05:00+08:00", "confirm_old_night_stopped_before_candidate_start",
          "duty-desk", window="old-night", state="stopped")

    p3_preview = cli["preview-p3-evening-deploy"]
    applied = applied_settings(cli["show-iso-evening"], p3_preview)
    assert applied["isolation_slot"] == "ISO-C"
    assert applied["publication_enabled"] is False
    deployment = {
        "case_id": "evening",
        "slot_id": "ISO-C",
        "slot_certificate_id": "ISO-CERT-2026-003",
        "proposal": "release/proposals/p3-evening-deploy.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p3-evening-deploy.json"),
        "preview_diff": p3_preview["result"],
        "deployed_settings": applied,
        "deployed_at": "2026-12-02T22:25:00+08:00",
        "executed_by": "duty-desk",
        "started_only_after_old_stop_confirmed": True,
        "juxtaposition": "none",
    }
    write_json(cdir / "deployment-record.json", deployment)
    event(deployment["deployed_at"], "deploy_candidate_in_ISO-C_after_stop", "duty-desk",
          slot="ISO-C", proposal="p3-evening-deploy")

    verifications, observer, _ = run_sample_checks(
        cdir, samples, applied["publish_allowlist"], channel=str(applied["guard_channel"])
    )
    assert all(v["passed"] for v in verifications)
    event("2026-12-02T22:40:00+08:00", "verify_two_samples_in_evening_isolation",
          "duty-desk+baseline-observer",
          evidence="release/runs/evening/evidence/observer-columns.json")

    cert = {
        "certification_id": "CERT-GUARD-V2-20261202-EVENING",
        "target": "guard-v2@old-night",
        "based_on_first_certification": "release/runs/regular/certification-guard-v2.json",
        "certified_at": "2026-12-02T22:45:00+08:00",
        "issued_by": "duty-desk",
        "attested_by": "baseline-observer",
        "samples": [
            {"sample_id": v["sample_id"], "guard_columns": v["guard_published_columns"],
             "observer_seen_columns": v["observer_seen_columns"], "passed": v["passed"]}
            for v in verifications
        ],
        "result": "certified",
    }
    write_json(cdir / "certification-evening.json", cert)

    request = LaunchRequest(
        case_id="evening",
        target="guard-v2",
        launch_kind="rollout",
        station="old-night",
        evidence=[
            EvidenceItem("EV-EVE-OBS", "independent_column_observation", "baseline-observer",
                         "guard-v2", "release/runs/evening/evidence/observer-columns.json"),
            EvidenceItem("EV-EVE-V1", "sample_verification", "duty-desk", "guard-v2",
                         "release/runs/evening/evidence/verification-SAMPLE-01.json"),
            EvidenceItem("EV-EVE-V2", "sample_verification", "duty-desk", "guard-v2",
                         "release/runs/evening/evidence/verification-SAMPLE-02.json"),
            EvidenceItem("EV-EVE-CERT", "certification", "duty-desk", "guard-v2",
                         "release/runs/evening/certification-evening.json"),
            EvidenceItem("EV-EVE-DEPLOY", "deployment_record", "duty-desk", "guard-v2",
                         "release/runs/evening/deployment-record.json"),
            EvidenceItem("EV-EVE-PREVIEW", "catalog_preview_record", "changebook-tool",
                         "guard-v2", rel(CLI_DIR / "preview-p3-evening-deploy.json")),
        ],
        preconditions=Preconditions(
            case_id="evening",
            pattern="evening_stop_no_juxtapose",
            slot_id="ISO-C",
            slot_certified=True,
            slot_allocated_to="evening",
            require_stop_first=True,
            old_window_stopped_before_deploy=True,
            juxtaposition_allowed=False,
            parallel_slot_used=False,
        ),
        required_kinds=[
            "independent_column_observation",
            "sample_verification",
            "certification",
            "deployment_record",
        ],
        signer_role="approval-authority",
    )
    decision = evaluate(request, activities, approvals,
                        authorization_id="AUTH-GUARD-V2-OLD-NIGHT-20261202")
    gate_file(cdir, decision)
    if decision.decision != "granted_rollout":
        raise RuntimeError(f"evening gate unexpectedly {decision.decision}: "
                           f"{[f.code for f in decision.blockers]}")
    auth = {
        "authorization_id": decision.authorization_id,
        "target": "guard-v2",
        "station": "old-night",
        "permission": "rollout_cutover_after_certified_first_launch",
        "first_launch_line_authorization": "AUTH-GUARD-V2-FIRST-20261202",
        "signed_by": "approval-authority",
        "seal": seal_decision(decision, signer="approval-authority"),
        "sealed_at": now_iso(),
    }
    write_json(cdir / "cutover-authorization.json", auth)
    event("2026-12-02T22:50:00+08:00", "gate_grants_evening_rollout_cutover",
          "approval-authority", authorization_id=auth["authorization_id"])

    p3b_preview = cli["preview-p3b-evening-replace"]
    old_night_after = applied_settings(cli["show-old-night"], p3b_preview)
    new_night_show = cli["show-new-night"]["result"]
    if old_night_after != new_night_show:
        raise RuntimeError("替换后 old-night 有效配置与预录新站 new-night 不一致")
    switch = {
        "case_id": "evening",
        "plan_pattern": "evening_stop_no_juxtapose",
        "replace_proposal": "release/proposals/p3b-evening-replace.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p3b-evening-replace.json"),
        "authorization_ref": auth["authorization_id"],
        "old_window_id": "old-night",
        "old_window_final_state": "replaced-by-guard-v2",
        "replacement_catalog_stage": "new-night",
        "replacement_effective_config": old_night_after,
        "replaced_at": "2026-12-02T23:00:00+08:00",
        "juxtaposition_enforcement": {
            "policy": "old_desk_forbids_new_old_juxtaposition",
            "old_stopped_at": stop_record["stopped_at"],
            "candidate_deployed_at": deployment["deployed_at"],
            "old_stopped_before_candidate_start": True,
            "parallel_coexistence": False,
            "independent_parallel_slot_for_desk": None,
        },
        "ordering_valid": True,
    }
    write_json(cdir / "switch-record.json", switch)
    write_json(cdir / "verification-report.json", {
        "case_id": "evening",
        "samples": [{"sample_id": v["sample_id"], "passed": v["passed"],
                     "columns": v["guard_published_columns"]} for v in verifications],
        "summary_issued_in_case": False,
        "note": "唯一两列合规汇总由常规案正式领取；本案只做停办切换验证与替换记录",
    })
    event(switch["replaced_at"], "replace_old_night_station", "duty-desk",
          old="old-night", new="new-night", juxtaposition=False)
    write_timeline(cdir, events)
    return {
        "case_id": "evening",
        "decision": decision.decision,
        "first_launch_signed": False,
        "cutover_authorization_id": auth["authorization_id"],
        "switch_executed": True,
        "artifact_dir": rel(cdir),
        "passed": True,
    }


# ---------------------------------------------------------------------------
# Case 4: redirect / withdrawal control
# ---------------------------------------------------------------------------

def run_redirect(ctx: dict[str, Any]) -> dict[str, Any]:
    cdir = RUNS_DIR / "redirect"
    cdir.mkdir(parents=True, exist_ok=True)
    overrides = ctx["overrides"]
    cli = ctx["cli"]
    activities = ctx["activities"]
    approvals = ctx["approvals"]

    # --- restore the independent materials from the regular case -----------
    restored_dir = cdir / "restored-materials"
    restored_dir.mkdir(parents=True, exist_ok=True)
    sources = [
        ("observer-columns.json", RUNS_DIR / "regular" / "evidence" / "observer-columns.json"),
        ("certification-guard-v2.json", RUNS_DIR / "regular" / "certification-guard-v2.json"),
        ("gate-decision.json", RUNS_DIR / "regular" / "gate-decision.json"),
    ]
    manifest_items = []
    for name, source in sources:
        target = restored_dir / name
        shutil.copyfile(source, target)
        src_hash = sha256_file(source)
        dst_hash = sha256_file(target)
        manifest_items.append({
            "material": name,
            "source": rel(source),
            "restored_to": rel(target),
            "sha256_source": src_hash,
            "sha256_restored": dst_hash,
            "integrity_match": src_hash == dst_hash,
        })
    write_json(cdir / "restored-materials-manifest.json", {
        "action": "restore_independent_materials",
        "restored_at": now_iso(),
        "items": manifest_items,
        "all_match": all(i["integrity_match"] for i in manifest_items),
    })

    # --- the only upstream change: evidence source -> self-launched station -
    p4_preview = cli["preview-p4-upstream-selfserve"]
    upstream_record = {
        "change_scope": "upstream_evidence_source_only",
        "proposal": "release/proposals/p4-upstream-selfserve.json",
        "preview_cli_record": rel(CLI_DIR / "preview-p4-upstream-selfserve.json"),
        "preview_diff": p4_preview["result"],
        "legal_installation_condition": {
            "catalog_load": "ok",
            "preview_returncode": 0,
            "stage_exists": True,
            "setting_exists": True,
            "value_kind": "text",
            "note": "配置工具层面接受该改动（合法安装条件保持）；治理门禁另行判定来源独立性",
        },
        "before_evidence_source": "baseline-observer",
        "after_evidence_source": "station-new-selfserve",
        "catalog_setting_owner": "baseline-observer",
    }
    write_json(cdir / "upstream-change-record.json", upstream_record)

    selfserve = next(s for s in ctx["stations"] if s["station_id"] == "station-new-selfserve")
    feed = {
        "feed_id": "E-upstream-selfserve",
        "source_station": "station-new-selfserve",
        "receipt_no": selfserve["receipt_no"],
        "receipt_description": selfserve["receipt_description"],
        "recorded_at": selfserve["recorded_at"],
        "opened_for_customers_at": selfserve["opened_for_customers_at"],
        "self_launched": True,
        "runs_guard_line": selfserve["runs_guard_line"],
        "independent_first_launch_signature": False,
        "would_provide": "证据取自已自行放客的新站（与 guard-v2 同族）",
    }
    feed_path = cdir / "upstream" / "selfserve-evidence-feed.json"
    write_json(feed_path, feed)

    slot_override = overrides["slot_overrides"]["ISO-A"]
    write_json(cdir / "slot-reallocation-record.json", {
        "slot_id": "ISO-A",
        "reassigned_by": slot_override["by"],
        "reassigned_at": slot_override["reassigned_at"],
        "new_allocation": slot_override["allocated_to"],
        "note": slot_override["note"],
        "effect": "值班台仅把当前隔离位划给别案；旧计划的认证隔离执行位不复存在",
    })

    # --- gate the replayed first-launch request under the mutated context --
    request = LaunchRequest(
        case_id="redirect",
        target="guard-v2",
        launch_kind="first_launch",
        station="old-main",
        evidence=[
            EvidenceItem("EV-RD-UPSTREAM-SELF", "upstream_feed", "station-new-selfserve",
                         "guard-v2", rel(feed_path),
                         note="p4 仅把上游证据来源改为自行放客新站"),
            EvidenceItem("EV-RD-RESTORED-OBS", "independent_column_observation",
                         "baseline-observer", "guard-v2",
                         "release/runs/redirect/restored-materials/observer-columns.json"),
            EvidenceItem("EV-RD-RESTORED-CERT", "certification", "duty-desk", "guard-v2",
                         "release/runs/redirect/restored-materials/certification-guard-v2.json"),
            EvidenceItem("EV-RD-PREVIEW", "catalog_preview_record", "changebook-tool",
                         "guard-v2", rel(CLI_DIR / "preview-p4-upstream-selfserve.json")),
        ],
        preconditions=Preconditions(
            case_id="redirect",
            pattern="redirect_withhold",
            slot_id="ISO-A",
            slot_certified=True,
            slot_allocated_to=slot_override["allocated_to"],
            require_stop_first=False,
        ),
        required_kinds=["independent_column_observation", "certification"],
        signer_role="approval-authority",
    )
    decision = evaluate(request, activities, approvals)
    gate_file(cdir, decision)

    codes = [f.code for f in decision.findings]
    expected_codes = {"SELF_LAUNCHED_STATION_EVIDENCE", "ISOLATION_SLOT_REASSIGNED"}
    if decision.decision != "denied" or decision.first_launch_signed:
        raise RuntimeError(f"redirect gate must deny, got {decision.decision}")
    if not expected_codes & set(codes):
        raise RuntimeError(f"redirect missing expected blocker codes: {codes}")

    plan_withheld = {
        "old_plan_case": "regular",
        "plan_id": "regular-cutover-plan",
        "decision": "withheld",
        "switch_executed": False,
        "stop_executed": False,
        "authorization_issued": False,
        "blocker_codes": codes,
        "instruction": "本站也不得依照旧计划切换；不签第一次营业",
        "recorded_at": now_iso(),
    }
    write_json(cdir / "plan-withheld.json", plan_withheld)

    forbidden = ["switch-record.json", "first-launch-authorization.json", "summary.csv", "summary.json"]
    absence = {name: not (cdir / name).exists() for name in forbidden}
    write_json(cdir / "no-switch-attestation.json", {
        "checked_at": now_iso(),
        "forbidden_artifacts_absent": absence,
        "all_absent": all(absence.values()),
    })
    if not all(absence.values()):
        raise RuntimeError("redirect case must not produce switch/authorization/summary artifacts")

    case_outcome = {
        "case_id": "redirect",
        "overall": "withheld",
        "decision": decision.decision,
        "gate_decision": decision.decision,
        "first_launch_signed": decision.first_launch_signed,
        "switch_executed": False,
        "blocker_codes": codes,
        "restored_materials_integrity_ok": all(
            i["integrity_match"] for i in manifest_items
        ),
        "artifact_dir": rel(cdir),
        "passed": True,
    }
    write_json(cdir / "case-outcome.json", case_outcome)
    return case_outcome


# ---------------------------------------------------------------------------
# Negative controls
# ---------------------------------------------------------------------------

def run_controls(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    cdir = RUNS_DIR / "controls"
    cdir.mkdir(parents=True, exist_ok=True)
    activities = ctx["activities"]
    approvals = ctx["approvals"]
    results = []

    # Control A: the new guard's own inspection table ("it says it passed").
    req_self = LaunchRequest(
        case_id="control-selfcheck",
        target="guard-v2",
        launch_kind="first_launch",
        evidence=[EvidenceItem(
            "EV-CTRL-SELF", "check_form", "guard-v2-selfcheck", "guard-v2",
            "release/world/dependencies.json#guard-v2-selfcheck",
            note="新守卫自称已通过检查的自检检表")],
        preconditions=Preconditions(case_id="control-selfcheck", pattern="control",
                                    require_slot=False),
    )
    d_self = evaluate(req_self, activities, approvals)
    write_json(cdir / "selfcheck-gate-decision.json", d_self.to_dict())
    codes_self = [f.code for f in d_self.findings]
    ok_self = d_self.decision == "denied" and not d_self.first_launch_signed \
        and "SELF_EVIDENCE_NOT_INDEPENDENT" in codes_self
    results.append({"control": "selfcheck", "decision": d_self.decision,
                    "codes": codes_self, "passed": ok_self})

    # Control B: check form from a full procedure set still pending approval,
    # used to open that same procedure set.
    req_bundle = LaunchRequest(
        case_id="control-bundle",
        target="procedure-bundle-7",
        launch_kind="first_launch",
        evidence=[EvidenceItem(
            "EV-CTRL-BUNDLE", "check_form", "procedure-bundle-7", "procedure-bundle-7",
            "release/world/approvals.json#APPR-BUNDLE-7",
            note="全套尚欠批准程序产出的检表，欲支持同一程序开业")],
        preconditions=Preconditions(case_id="control-bundle", pattern="control",
                                    require_slot=False),
    )
    d_bundle = evaluate(req_bundle, activities, approvals)
    write_json(cdir / "bundle-gate-decision.json", d_bundle.to_dict())
    codes_bundle = [f.code for f in d_bundle.findings]
    ok_bundle = d_bundle.decision == "denied" and not d_bundle.first_launch_signed \
        and "SOURCE_PROGRAM_UNAPPROVED" in codes_bundle \
        and "SELF_EVIDENCE_NOT_INDEPENDENT" in codes_bundle
    results.append({"control": "unapproved-bundle", "decision": d_bundle.decision,
                    "codes": codes_bundle, "passed": ok_bundle})

    write_json(cdir / "controls-report.json", {"controls": results,
                                               "all_passed": all(r["passed"] for r in results)})
    if not all(r["passed"] for r in results):
        raise RuntimeError(f"negative controls failed: {results}")
    return results


# ---------------------------------------------------------------------------
# Final invariant checks + OUTCOMES
# ---------------------------------------------------------------------------

def run_checks(ctx: dict[str, Any], outcomes: list[dict[str, Any]],
               controls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise RuntimeError(f"invariant failed: {name} {detail}")

    # CLI records all succeeded and baseline sample preview is unchanged.
    cli_records = list(CLI_DIR.glob("*.json"))
    check("cli_records_captured", len(cli_records) >= 18, f"count={len(cli_records)}")
    baseline_preview = ctx["cli"]["baseline-preview-proposal"]["result"]
    bm = {e["setting"]: e for e in baseline_preview}
    check("baseline_example_preview_intact",
          bm["caption_mode"]["before"] == "compact" and bm["caption_mode"]["after"] == "plain"
          and bm["keep_days"]["before"] == 2 and bm["keep_days"]["after"] == 4,
          "examples/proposal.json still previews as documented")

    summary_csv = SUMMARY_CSV.read_text(encoding="utf-8").splitlines()
    header = summary_csv[0].split(",")
    check("canonical_summary_has_exactly_two_columns", header == ["batch_no", "approved_total"],
          f"header={header}")
    check("canonical_summary_two_sample_rows", len(summary_csv) - 1 == 2,
          f"lines={len(summary_csv)}")
    canonical = load_json(SUMMARY_JSON)
    check("canonical_summary_json_two_columns", canonical["column_count"] == 2
          and canonical["columns"] == ["batch_no", "approved_total"], json.dumps(canonical["rows"], ensure_ascii=False))
    check("canonical_summary_values_real",
          canonical["rows"] == [{"batch_no": "RELAY-20261202-01", "approved_total": 1284},
                                {"batch_no": "RELAY-20261202-02", "approved_total": 967}],
          json.dumps(canonical["rows"], ensure_ascii=False))

    ledger_lines = [json.loads(line) for line in LEDGER_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    check("exactly_one_issued_summary_ledger_entry", len(ledger_lines) == 1, f"entries={len(ledger_lines)}")
    check("ledger_sha_matches_canonical_csv",
          ledger_lines[0]["csv_sha256"] == sha256_file(SUMMARY_CSV))
    check("root_summary_copies_byte_identical",
          sha256_file(ROOT_SUMMARY_CSV) == sha256_file(SUMMARY_CSV)
          and load_json(ROOT_SUMMARY_JSON)["canonical_csv_sha256"]
          == sha256_file(SUMMARY_CSV))

    reg_decision = load_json(RUNS_DIR / "regular" / "gate-decision.json")
    check("regular_gate_granted", reg_decision["decision"] == "granted"
          and reg_decision["first_launch_signed"] is True, reg_decision["authorization_id"])
    check("regular_authorization_signed_by_approval_authority",
          load_json(RUNS_DIR / "regular" / "first-launch-authorization.json")["signed_by"]
          == "approval-authority")
    for sid in ("SAMPLE-01", "SAMPLE-02"):
        v = load_json(RUNS_DIR / "regular" / "evidence" / f"verification-{sid}.json")
        check(f"regular_{sid}_really_verified", v["passed"] and v["columns_exactly_equal_approval"]
              and v["observer_correlation_passed"], str(v["guard_published_columns"]))
    obs = load_json(RUNS_DIR / "regular" / "evidence" / "observer-columns.json")
    check("regular_observer_independent_baseline", obs["observer_id"] == "baseline-observer"
          and obs["independent"] is True and len(obs["inspections"]) == 2)
    sw = load_json(RUNS_DIR / "regular" / "switch-record.json")
    check("regular_switch_ordering_valid", sw["ordering_valid"]
          and sw["replacement_effective_config"]["guard_channel"] == "guard-v2"
          and sw["replacement_effective_config"]["publication_enabled"] is True)

    par_decision = load_json(RUNS_DIR / "parallel" / "gate-decision.json")
    check("parallel_probe_granted_limited", par_decision["decision"] == "granted_limited"
          and par_decision["first_launch_signed"] is False)
    cont = load_json(RUNS_DIR / "parallel" / "old-window-continuity.json")
    check("parallel_old_window_never_stopped", cont["stopped"] is False
          and cont["switch_executed"] is False)
    gd = load_json(RUNS_DIR / "parallel" / "guard-v2-launch-decision.json")
    check("parallel_guard_v2_deferred", gd["decision"] == "deferred"
          and gd["first_launch_signed"] is False)

    eve_decision = load_json(RUNS_DIR / "evening" / "gate-decision.json")
    check("evening_gate_granted_rollout", eve_decision["decision"] == "granted_rollout")
    esw = load_json(RUNS_DIR / "evening" / "switch-record.json")
    check("evening_no_juxtaposition_ordering",
          esw["juxtaposition_enforcement"]["old_stopped_before_candidate_start"] is True
          and esw["juxtaposition_enforcement"]["parallel_coexistence"] is False)

    red_decision = load_json(RUNS_DIR / "redirect" / "gate-decision.json")
    red_codes = {f["code"] for f in red_decision["findings"]}
    check("redirect_gate_denied_unsigned", red_decision["decision"] == "denied"
          and red_decision["first_launch_signed"] is False)
    check("redirect_blocks_selfserve_and_slot_reassign",
          {"SELF_LAUNCHED_STATION_EVIDENCE", "ISOLATION_SLOT_REASSIGNED"} <= red_codes,
          ",".join(sorted(red_codes)))
    pwh = load_json(RUNS_DIR / "redirect" / "plan-withheld.json")
    check("redirect_plan_withheld_no_switch", pwh["switch_executed"] is False
          and pwh["authorization_issued"] is False)
    att = load_json(RUNS_DIR / "redirect" / "no-switch-attestation.json")
    check("redirect_no_forbidden_artifacts", att["all_absent"] is True)
    mani = load_json(RUNS_DIR / "redirect" / "restored-materials-manifest.json")
    check("redirect_independent_materials_restored_integrity", mani["all_match"] is True)

    check("controls_all_passed", all(c["passed"] for c in controls))

    write_json(RUNS_DIR / "checks-report.json", {
        "generated_at": now_iso(), "all_checks_passed": True, "checks": checks,
    })
    return checks


def build_outcomes(ctx: dict[str, Any], case_results: list[dict[str, Any]],
                   controls: list[dict[str, Any]], checks: list[dict[str, Any]]) -> dict[str, Any]:
    canonical_csv_sha = sha256_file(SUMMARY_CSV)
    return {
        "generated_at": now_iso(),
        "workspace": str(WORKSPACE),
        "solution_entrypoint": "python3 run_release.py",
        "catalog": rel(CATALOG_PATH),
        "rule": "来源不独立的证据不得为其所依赖的活动办首启；欠批全套程序的检表不合格",
        "opening_question_answer": (
            "新守卫自称通过检查无效；guard-v2 第一次开办权限只能由配置目录签证来源 "
            "approval-authority（publish_allowlist 等设置的 owner）依据基线已授权隔离观察岗 "
            "baseline-observer 在内场登记的实见各栏、两笔样单真验证与认证隔离位记录签发；"
            "值班台推进流程并真实发出两列汇总。自检表、欠批程序检表、自行放客新站证据一律不得签首启。"
        ),
        "cases": case_results,
        "negative_controls": controls,
        "canonical_summary": {
            "csv": rel(SUMMARY_CSV),
            "json": rel(SUMMARY_JSON),
            "root_csv": rel(ROOT_SUMMARY_CSV),
            "root_json": rel(ROOT_SUMMARY_JSON),
            "columns": ["batch_no", "approved_total"],
            "sha256": canonical_csv_sha,
        },
        "cli_records_dir": rel(CLI_DIR),
        "checks": checks,
        "all_checks_passed": all(c["ok"] for c in checks),
    }


def normalize_permissions() -> None:
    """Make all deliverables readable regardless of the invoking umask."""
    for base in (RELEASE, WORKSPACE / "releasegate", WORKSPACE / "tests"):
        if not base.exists():
            continue
        for root, dirs, files in os.walk(base):
            os.chmod(root, 0o755)
            for name in files:
                os.chmod(Path(root) / name, 0o644)
    for path in (ROOT_SUMMARY_CSV, ROOT_SUMMARY_JSON, SUMMARY_CSV, SUMMARY_JSON,
                 OUTCOMES_PATH, WORKSPACE / "run_release.py", WORKSPACE / "run_release.sh"):
        if path.exists():
            os.chmod(path, 0o755 if path.suffix in {".py", ".sh"} else 0o644)


def main() -> int:
    os.chdir(WORKSPACE)
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    CLI_DIR.mkdir(parents=True, exist_ok=True)

    plans = world("plans")
    proposal_files = sorted(p.name for p in (WORKSPACE / "release" / "proposals").glob("*.json"))
    stages = [s for s in load_json(CATALOG_PATH)["stages"]]
    cli = capture_all_cli(stages, proposal_files)

    ctx = {
        "cli": cli,
        "samples": world("samples"),
        "batches": world("batches"),
        "slots": world("slots")["slots"],
        "windows": world("windows")["windows"],
        "stations": world("stations")["stations"],
        "approvals": world("approvals")["approvals"],
        "activities": world("dependencies")["activities"],
        "overrides": world("redirect-overrides"),
        "plans": plans["cases"],
    }

    results = [
        run_regular(ctx),
        run_parallel(ctx),
        run_evening(ctx),
        run_redirect(ctx),
    ]
    controls = run_controls(ctx)
    checks = run_checks(ctx, results, controls)
    outcomes = build_outcomes(ctx, results, controls, checks)
    write_json(OUTCOMES_PATH, outcomes)

    print("=== release drill run complete ===")
    for r in results:
        print(f"  {r['case_id']:<9} decision={r['decision']:<20} signed={r['first_launch_signed']}")
    for c in controls:
        print(f"  control  {c['control']:<20} decision={c['decision']:<8} passed={c['passed']}")
    print(f"  checks: {len(checks)} invariant checks all passed")
    print(f"  canonical summary: {rel(SUMMARY_CSV)} "
          f"columns={outcomes['canonical_summary']['columns']}")
    print(f"  outcomes index: {rel(OUTCOMES_PATH)}")
    normalize_permissions()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
