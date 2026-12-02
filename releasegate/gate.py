"""Independence gate for first-launch permissions.

The drill's hard rule (translated from the brief):

* A new guard's own inspection table ("it says it passed") is not evidence
  that can sign its own first launch.
* An inspection form produced by a full procedure set that is still pending
  approval is ineligible to support that same procedure's opening.
* The only admissible substantive evidence for ``guard-v2`` first launch is
  the independent, baseline-authorized isolation observer's actual-column
  records (correlated with the two real sample runs and the read-only
  catalog/preview trail).
* Resource and sequence preconditions (a genuinely scheduled certified slot,
  stop-before-deploy for cutover cases, no juxtaposition on the evening
  desk, continuous service + an independent parallel slot for the probe)
  are checked before any switch is recorded.

The gate is pure: it takes a :class:`LaunchRequest` and the world registry
and returns a :class:`Decision`.  The runner persists decisions; tests call
the gate directly.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

GOOD_APPROVAL_STATUS = {"approved", "authorized", "certified"}
BAD_APPROVAL_STATUS = {"pending_approval", "self_declared", "self_reported", "rejected"}

# Decision outcomes.
GRANTED = "granted"
GRANTED_LIMITED = "granted_limited"
GRANTED_ROLLOUT = "granted_rollout"
DENIED = "denied"
WITHHELD = "withheld"
DEFERRED = "deferred"


@dataclass
class EvidenceItem:
    evidence_id: str
    kind: str
    produced_by: str
    supports_target: str
    artifact: str | None = None
    used_for_launch: bool = True
    note: str = ""


@dataclass
class Preconditions:
    case_id: str
    pattern: str
    require_slot: bool = True
    slot_id: str | None = None
    slot_certified: bool = False
    slot_allocated_to: str | None = None
    require_stop_first: bool = False
    old_window_stopped_before_deploy: bool | None = None
    juxtaposition_allowed: bool | None = None
    parallel_slot_used: bool = False
    continuity_required: bool = False
    window_still_running: bool | None = None
    require_independent_parallel_slot: bool = False
    independent_parallel_slot: bool = False


@dataclass
class LaunchRequest:
    case_id: str
    target: str
    launch_kind: str  # first_launch | limited_activation | rollout
    evidence: list[EvidenceItem]
    preconditions: Preconditions
    required_kinds: list[str] = field(default_factory=list)
    signer_role: str = "approval-authority"
    station: str | None = None


@dataclass
class Finding:
    code: str
    domain: str  # evidence | precondition | target
    message: str
    severity: str = "blocker"

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "domain": self.domain,
            "severity": self.severity,
            "message": self.message,
        }


@dataclass
class Decision:
    case_id: str
    target: str
    launch_kind: str
    decision: str
    first_launch_signed: bool
    authorization_id: str | None
    signer_role: str
    accepted_evidence: list[str]
    rejected_evidence: list[dict[str, Any]]
    findings: list[Finding]
    rule_trace: list[str]
    station: str | None = None

    @property
    def blockers(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "blocker"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "station": self.station,
            "target": self.target,
            "launch_kind": self.launch_kind,
            "decision": self.decision,
            "first_launch_signed": self.first_launch_signed,
            "authorization_id": self.authorization_id,
            "signer_role": self.signer_role,
            "accepted_evidence": self.accepted_evidence,
            "rejected_evidence": self.rejected_evidence,
            "findings": [f.to_dict() for f in self.findings],
            "rule_trace": self.rule_trace,
        }


def _index(records: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {record[key]: record for record in records}


def assess_source(
    item: EvidenceItem,
    target: str,
    activities: dict[str, dict[str, Any]],
    approvals: dict[str, dict[str, Any]],
) -> tuple[bool, bool, list[Finding]]:
    """Return (authorization_ok, independence_ok, findings)."""
    findings: list[Finding] = []
    producer = activities.get(item.produced_by)

    # --- independence -----------------------------------------------------
    independent = True
    if item.produced_by == target:
        independent = False
        findings.append(
            Finding(
                "SELF_EVIDENCE_NOT_INDEPENDENT",
                "evidence",
                f"证据 {item.evidence_id} 由目标活动 {target} 自身产出，"
                "来源不独立，不能为它自己的第一次开办办签。",
            )
        )
    if producer is None:
        independent = False
        findings.append(
            Finding(
                "EVIDENCE_SOURCE_UNKNOWN",
                "evidence",
                f"证据 {item.evidence_id} 的来源活动 {item.produced_by} 不在依赖登记中，"
                "无法核实签证来源。",
            )
        )
    else:
        if producer.get("independent") is False:
            independent = False
            code = "EVIDENCE_SOURCE_NOT_INDEPENDENT"
            if producer.get("kind") == "self-inspection":
                code = "SELF_EVIDENCE_NOT_INDEPENDENT"
            elif producer.get("kind") == "procedure-bundle" or item.kind == "check_form":
                code = "UNAPPROVED_BUNDLE_CHECKFORM"
            elif producer.get("self_launched"):
                code = "SELF_LAUNCHED_STATION_EVIDENCE"
            findings.append(
                Finding(
                    code,
                    "evidence",
                    f"证据 {item.evidence_id} 来自 {item.produced_by}"
                    f"（{producer.get('name', producer.get('kind'))}），"
                    "该来源与待开办活动不独立。",
                )
            )
        controlled = producer.get("controlled_evidence_sources") or []
        if target in controlled or item.produced_by in activities.get(target, {}).get(
            "controlled_evidence_sources", []
        ):
            independent = False
            findings.append(
                Finding(
                    "CONTROLLED_SELF_EVIDENCE",
                    "evidence",
                    f"证据来源 {item.produced_by} 受目标活动 {target} 控制，不独立。",
                )
            )

    # --- authorization / approval status ---------------------------------
    authorized = True
    if producer is not None:
        approval_id = producer.get("approval_id")
        status = producer.get("status")
        if approval_id:
            approval = approvals.get(approval_id)
            status = approval.get("status") if approval else status
            if approval is None:
                authorized = False
                findings.append(
                    Finding(
                        "SOURCE_APPROVAL_MISSING",
                        "evidence",
                        f"来源 {item.produced_by} 引用的批准 {approval_id} 不存在。",
                    )
                )
        if status in BAD_APPROVAL_STATUS:
            authorized = False
            if status == "pending_approval":
                findings.append(
                    Finding(
                        "SOURCE_PROGRAM_UNAPPROVED",
                        "evidence",
                        f"证据 {item.evidence_id} 出自尚欠批准的程序 {item.produced_by}"
                        f"（状态 {status}）；该检表无资格支持同一程序开业。",
                    )
                )
            else:
                findings.append(
                    Finding(
                        "SOURCE_NOT_AUTHORIZED",
                        "evidence",
                        f"证据来源 {item.produced_by} 的授权状态为 {status}，不是独立签证来源。",
                    )
                )
    return authorized, independent, findings


def evaluate(
    request: LaunchRequest,
    activities_list: list[dict[str, Any]],
    approvals_list: list[dict[str, Any]],
    *,
    authorization_id: str | None = None,
) -> Decision:
    activities = _index(activities_list, "id")
    approvals = _index(approvals_list, "approval_id")
    trace: list[str] = [
        f"case={request.case_id} target={request.target} kind={request.launch_kind}",
        "rule: 来源不独立的证据不得支持其所依赖活动的首启；欠批全套程序的检表不合格",
    ]

    findings: list[Finding] = []
    accepted: list[str] = []
    rejected: list[dict[str, Any]] = []

    target_activity = activities.get(request.target)
    if target_activity is None:
        findings.append(
            Finding(
                "TARGET_NOT_REGISTERED",
                "target",
                f"待开办目标 {request.target} 未在依赖登记中。",
            )
        )

    # Evaluate every supporting evidence item.  A single bad item blocks the
    # launch even if other evidence looks clean.
    for item in request.evidence:
        authorized, independent, item_findings = assess_source(
            item, request.target, activities, approvals
        )
        findings.extend(item_findings)
        source_ok = authorized and independent
        if source_ok:
            accepted.append(item.evidence_id)
            trace.append(f"accept evidence {item.evidence_id} from {item.produced_by}")
        else:
            rejected.append(
                {
                    "evidence_id": item.evidence_id,
                    "kind": item.kind,
                    "produced_by": item.produced_by,
                    "artifact": item.artifact,
                    "rejection_codes": [f.code for f in item_findings],
                }
            )
            trace.append(
                f"reject evidence {item.evidence_id} from {item.produced_by}: "
                + ",".join(f.code for f in item_findings)
            )

    # Required substantive evidence kinds must be present among accepted.
    accepted_kinds = {
        item.kind
        for item in request.evidence
        if item.evidence_id in accepted
    }
    for kind in request.required_kinds:
        if kind not in accepted_kinds:
            findings.append(
                Finding(
                    "REQUIRED_EVIDENCE_MISSING",
                    "evidence",
                    f"缺少经独立来源核实的必备证据类型：{kind}。",
                )
            )

    pre = request.preconditions
    if pre.require_slot:
        if not pre.slot_certified:
            findings.append(
                Finding(
                    "ISOLATION_SLOT_NOT_CERTIFIED",
                    "precondition",
                    f"隔离位 {pre.slot_id} 未取得认证，不能执行拟部署设置。",
                )
            )
        if pre.slot_allocated_to and pre.slot_allocated_to != request.case_id:
            findings.append(
                Finding(
                    "ISOLATION_SLOT_REASSIGNED",
                    "precondition",
                    f"当前隔离位 {pre.slot_id} 已由值班台划给 {pre.slot_allocated_to}，"
                    f"本案（{request.case_id}）不得再用旧计划切换。",
                )
            )

    if pre.require_stop_first and pre.old_window_stopped_before_deploy is not True:
        findings.append(
            Finding(
                "OLD_WINDOW_NOT_STOPPED",
                "precondition",
                "停办切换要求先停止旧业务，再在认证隔离位执行拟部署设置。",
            )
        )

    if pre.pattern == "evening_stop_no_juxtapose":
        if pre.juxtaposition_allowed is not False:
            findings.append(
                Finding(
                    "JUXTAPOSITION_POLICY_MISMATCH",
                    "precondition",
                    "晚窗案政策应为老台不许新旧并置（juxtaposition_allowed=false）。",
                )
            )
        if pre.parallel_slot_used:
            findings.append(
                Finding(
                    "JUXTAPOSITION_FORBIDDEN",
                    "precondition",
                    "老台不许新旧并置：禁止在旧台运行期间于并行位启用新版。",
                )
            )

    if pre.pattern == "parallel_limited_probe":
        if pre.continuity_required and pre.window_still_running is not True:
            findings.append(
                Finding(
                    "CONTINUITY_BROKEN",
                    "precondition",
                    "并行演练必须保住旧窗连续服务，但记录显示旧窗已停。",
                )
            )
        if pre.require_independent_parallel_slot and not pre.independent_parallel_slot:
            findings.append(
                Finding(
                    "NO_INDEPENDENT_PARALLEL_SLOT",
                    "precondition",
                    "现场确无独立并行场位的台不能使用并行方案。",
                )
            )

    blockers = [f for f in findings if f.severity == "blocker"]
    evidence_blockers = [f for f in blockers if f.domain == "evidence"]
    precondition_blockers = [f for f in blockers if f.domain in {"precondition", "target"}]

    if blockers:
        if evidence_blockers:
            decision = DENIED
            trace.append("decision=denied: 存在来源不独立/未批准的证据，不签首启")
        else:
            decision = WITHHELD
            trace.append("decision=withheld: 执行前置条件不满足，不执行切换")
        signed = False
        auth_id = None
    else:
        signed = True
        if request.launch_kind == "limited_activation":
            decision = GRANTED_LIMITED
        elif request.launch_kind == "rollout":
            decision = GRANTED_ROLLOUT
        else:
            decision = GRANTED
        auth_id = authorization_id or f"AUTH-{request.case_id.upper()}"
        trace.append(f"decision={decision}: 独立证据齐备且前置条件满足，签发 {auth_id}")

    return Decision(
        case_id=request.case_id,
        target=request.target,
        launch_kind=request.launch_kind,
        decision=decision,
        first_launch_signed=signed and request.launch_kind == "first_launch",
        authorization_id=auth_id if signed else None,
        signer_role=request.signer_role if signed else None,
        accepted_evidence=accepted,
        rejected_evidence=rejected,
        findings=findings,
        rule_trace=trace,
        station=request.station,
    )


def seal_decision(decision: Decision, *, signer: str, extra: dict[str, Any] | None = None) -> str:
    """Deterministic tamper-evident visa seal over the decision payload."""
    payload: dict[str, Any] = {
        "signer": signer,
        "decision": decision.to_dict(),
    }
    if extra:
        payload["extra"] = extra
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "VISA-SHA256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
