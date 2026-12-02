"""Unit tests for the release independence gate and column guard."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from releasegate.gate import (  # noqa: E402
    EvidenceItem,
    LaunchRequest,
    Preconditions,
    evaluate,
)
from releasegate.guard import parse_allowlist, project_order  # noqa: E402
from releasegate.world import WORLD_DIR, load_json  # noqa: E402


def worlds():
    activities = load_json(WORLD_DIR / "dependencies.json")["activities"]
    approvals = load_json(WORLD_DIR / "approvals.json")["approvals"]
    samples = load_json(WORLD_DIR / "samples.json")
    return activities, approvals, samples


class GuardProjectionTests(unittest.TestCase):
    def test_allowlist_parsing(self):
        self.assertEqual(parse_allowlist("batch_no, approved_total"),
                         ["batch_no", "approved_total"])
        self.assertEqual(parse_allowlist(["a", "b"]), ["a", "b"])

    def test_two_samples_project_to_exactly_two_approved_columns(self):
        _, _, samples = worlds()
        for sample in samples["samples"]:
            proj = project_order(sample, samples["approved_external_columns"])
            self.assertEqual(proj.columns, ["batch_no", "approved_total"])
            self.assertEqual(proj.rows[0]["approved_total"],
                             sample["rows"][0]["approved_total"])
            self.assertIn("internal_seq", proj.dropped_columns)
            self.assertIn("source_endpoint", proj.dropped_columns)
            # No unapproved value leaks into the projected row.
            self.assertEqual(set(proj.rows[0].keys()),
                             {"batch_no", "approved_total"})

    def test_no_redaction_keeps_all_columns(self):
        _, _, samples = worlds()
        proj = project_order(samples["samples"][0], ["batch_no"], redact_unapproved=False)
        self.assertEqual(len(proj.columns), len(samples["samples"][0]["columns"]))


class GateIndependenceTests(unittest.TestCase):
    def setUp(self):
        self.activities, self.approvals, _ = worlds()

    def _req(self, case, target, evidence, **pre_kw):
        pre = Preconditions(case_id=case, pattern="unit", require_slot=False, **pre_kw)
        return LaunchRequest(case_id=case, target=target, launch_kind="first_launch",
                            evidence=evidence, preconditions=pre,
                            required_kinds=["independent_column_observation"])

    def test_self_check_cannot_sign_own_launch(self):
        req = self._req(
            "unit-self", "guard-v2",
            [EvidenceItem("e1", "check_form", "guard-v2-selfcheck", "guard-v2")],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "denied")
        self.assertFalse(d.first_launch_signed)
        codes = {f.code for f in d.findings}
        self.assertIn("SELF_EVIDENCE_NOT_INDEPENDENT", codes)

    def test_unapproved_bundle_checkform_rejected_for_same_bundle(self):
        req = self._req(
            "unit-bundle", "procedure-bundle-7",
            [EvidenceItem("e1", "check_form", "procedure-bundle-7", "procedure-bundle-7")],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "denied")
        codes = {f.code for f in d.findings}
        self.assertIn("SOURCE_PROGRAM_UNAPPROVED", codes)
        self.assertIn("SELF_EVIDENCE_NOT_INDEPENDENT", codes)

    def test_self_launched_station_evidence_not_independent(self):
        req = self._req(
            "unit-selfserve", "guard-v2",
            [EvidenceItem("e1", "upstream_feed", "station-new-selfserve", "guard-v2")],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "denied")
        codes = {f.code for f in d.findings}
        self.assertIn("SELF_LAUNCHED_STATION_EVIDENCE", codes)

    def test_independent_observer_evidence_grants(self):
        req = LaunchRequest(
            case_id="unit-ok", target="guard-v2", launch_kind="first_launch",
            evidence=[EvidenceItem("e1", "independent_column_observation",
                                  "baseline-observer", "guard-v2")],
            preconditions=Preconditions(case_id="unit-ok", pattern="stop_clone_isolate_verify_replace",
                                         slot_id="ISO-A", slot_certified=True,
                                         slot_allocated_to="unit-ok",
                                         require_stop_first=True,
                                         old_window_stopped_before_deploy=True),
            required_kinds=["independent_column_observation"],
        )
        d = evaluate(req, self.activities, self.approvals,
                     authorization_id="AUTH-UNIT-OK")
        self.assertEqual(d.decision, "granted")
        self.assertTrue(d.first_launch_signed)
        self.assertEqual(d.authorization_id, "AUTH-UNIT-OK")

    def test_slot_reassignment_withholds(self):
        req = LaunchRequest(
            case_id="unit-redirect", target="guard-v2", launch_kind="first_launch",
            evidence=[EvidenceItem("e1", "independent_column_observation",
                                  "baseline-observer", "guard-v2")],
            preconditions=Preconditions(case_id="unit-redirect", pattern="redirect",
                                         slot_id="ISO-A", slot_certified=True,
                                         slot_allocated_to="case-other-7"),
            required_kinds=["independent_column_observation"],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "withheld")
        self.assertFalse(d.first_launch_signed)
        self.assertIn("ISOLATION_SLOT_REASSIGNED",
                      {f.code for f in d.findings})

    def test_no_independent_parallel_slot_blocks_probe(self):
        req = LaunchRequest(
            case_id="unit-probe", target="probe-limited-1", launch_kind="limited_activation",
            evidence=[EvidenceItem("e1", "scope_approval", "probe-audit", "probe-limited-1")],
            preconditions=Preconditions(case_id="unit-probe", pattern="parallel_limited_probe",
                                         slot_id="P-B", slot_certified=True,
                                         slot_allocated_to="unit-probe",
                                         continuity_required=True,
                                         window_still_running=True,
                                         require_independent_parallel_slot=True,
                                         independent_parallel_slot=False),
            required_kinds=["scope_approval"],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "withheld")
        self.assertIn("NO_INDEPENDENT_PARALLEL_SLOT",
                      {f.code for f in d.findings})

    def test_any_bad_evidence_poisons_bundle(self):
        req = self._req(
            "unit-mixed", "guard-v2",
            [
                EvidenceItem("good", "independent_column_observation",
                             "baseline-observer", "guard-v2"),
                EvidenceItem("bad", "check_form", "guard-v2-selfcheck", "guard-v2"),
            ],
        )
        d = evaluate(req, self.activities, self.approvals)
        self.assertEqual(d.decision, "denied")
        self.assertIn("good", d.accepted_evidence)
        self.assertEqual(len(d.rejected_evidence), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
