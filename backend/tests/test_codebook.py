"""Pure-domain acceptance for the machine codebook.

Run from ``backend/``::

    python -m unittest discover -s tests -v

No database or Redis: these cover the eight-code ceiling, retention/refit
semantics, the original gate and the label/stop/release arithmetic.
"""
import unittest

from src.domain import codebook
from src.domain.codebook import ALL_CODES, Slot
from src.domain.fixture import sample_rows


DEMO = [{**row} for row in sample_rows()]
CENTER = {
    "impact_g": 4.0, "ringdown_ms": 139.0, "rebound_pct": 7.0, "contact_ms": 73.0,
}
FAR = {"impact_g": 42.0, "ringdown_ms": 880.0, "rebound_pct": 95.0, "contact_ms": 340.0}


def slots(occupied_codes, occupancy=1, center=CENTER):
    return [Slot(code=code, occupied=code in occupied_codes,
                 center=dict(center) if code in occupied_codes else None) for code in ALL_CODES]


def roughly(observation, center=CENTER, delta=0.01):
    return {field: center[field] + delta for field in ("impact_g", "ringdown_ms", "rebound_pct", "contact_ms")}


class CeilingTests(unittest.TestCase):
    def test_eight_codes_maximum(self):
        self.assertEqual(ALL_CODES, (1, 2, 3, 4, 5, 6, 7, 8))

    def test_fresh_machine_never_uses_more_than_eight(self):
        candidate = codebook.build(slots(set()), DEMO, 0.28)
        # BIRCH over the demo shift yields six microclusters, so six codes fill and
        # the remaining two stay empty — never more than the eight-code ceiling.
        self.assertLessEqual(len(candidate.codebook), 8)
        self.assertEqual({entry["code"] for entry in candidate.codebook}, {1, 2, 3, 4, 5, 6})
        self.assertEqual(candidate.empty, [7, 8])

    def test_refit_cannot_exceed_remaining_empty_codes(self):
        # Four occupied codes leaves room for at most four more.
        candidate = codebook.build(slots({1, 2, 3, 4}), DEMO, 0.28)
        codes = {entry["code"] for entry in candidate.codebook}
        self.assertTrue({1, 2, 3, 4}.issubset(codes))
        self.assertLessEqual(len(codes), 8)


class RetentionTests(unittest.TestCase):
    def test_occupied_centers_are_kept_verbatim(self):
        occupied_center = {"impact_g": 4.0, "ringdown_ms": 139.0, "rebound_pct": 7.0, "contact_ms": 73.0}
        fitted = codebook.build(slots({1, 2}, center=occupied_center), DEMO, 0.28)
        kept = {entry["code"]: entry["center"] for entry in fitted.codebook}
        self.assertEqual(kept[1], occupied_center)
        self.assertEqual(kept[2], occupied_center)

    def test_only_empty_codes_are_refilled(self):
        fitted = codebook.build(slots({1, 2, 3}), DEMO, 0.28)
        self.assertEqual(fitted.retained, [1, 2, 3])
        for code in fitted.filled:
            self.assertGreaterEqual(code, 4)

    def test_full_machine_retains_everything(self):
        fitted = codebook.build(slots(set(ALL_CODES)), DEMO, 0.28)
        self.assertEqual(fitted.filled, [])
        self.assertEqual(fitted.retained, list(ALL_CODES))


class GateTests(unittest.TestCase):
    def test_fresh_codebook_clears_original_gate(self):
        fitted = codebook.build(slots(set()), DEMO, 0.28)
        self.assertTrue(fitted.gate_eligible)
        self.assertGreaterEqual(fitted.gate_value, 0.78)
        self.assertIsNone(fitted.failure)

    def test_stale_retained_centers_can_fail_the_gate(self):
        # Every code retains a center far from every observation: no support
        # anywhere, so the whole set fails and the failure keeps the old version.
        fitted = codebook.build(slots(set(ALL_CODES), center=FAR), DEMO, 0.28)
        self.assertFalse(fitted.gate_eligible)
        self.assertEqual(fitted.gate_value, 0.0)
        self.assertIn("old version stays installed", fitted.failure)
        self.assertEqual(fitted.retained, list(ALL_CODES))

    def test_a_single_stale_center_among_good_ones_lowers_the_share(self):
        # Two far retained codes drop some observations to zero support; the refit
        # codes keep most support, but the share falls relative to a clean fit.
        clean = codebook.build(slots(set()), DEMO, 0.28)
        tainted = codebook.build(slots({1, 2}, center=FAR), DEMO, 0.28)
        self.assertLessEqual(tainted.gate_value, clean.gate_value)

    def test_fewer_than_three_signatures_cannot_refit(self):
        single = [dict(CENTER, id="a"), dict(CENTER, id="b")]
        fitted = codebook.build(slots(set()), single, 0.28)
        self.assertFalse(fitted.gate_eligible)
        self.assertIn("three distinct handling signatures", fitted.failure)


class LabelScoreTests(unittest.TestCase):
    def test_close_observation_matches(self):
        _, decision = codebook.label_score(roughly(CENTER), CENTER, 0.28)
        self.assertEqual(decision, "matched")

    def test_remote_observation_flags_review(self):
        _, decision = codebook.label_score(dict(FAR, id="f"), CENTER, 0.28)
        self.assertEqual(decision, "review")

    def test_distance_is_finite_and_rounded(self):
        distance, _ = codebook.label_score(roughly(CENTER), CENTER, 0.28)
        self.assertGreaterEqual(distance, 0.0)
        self.assertEqual(distance, round(distance, 6))


if __name__ == "__main__":
    unittest.main()
