"""S13: traceability. Every INVARIANTS ID and every adversarial row maps to a real test.

This turns the CLAUDE.md rule "every ID in docs/INVARIANTS.md maps to a test_<ID>_*"
into an executable check, so the mapping cannot silently rot.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_SOURCE = "\n".join(p.read_text("utf-8") for p in sorted((ROOT / "tests").glob("test_*.py")))
DEFINED = set(re.findall(r"^def (test_\w+)\(", TEST_SOURCE, flags=re.MULTILINE))

# INVARIANTS.md "Adversarial / edge table" row -> the named test(s) that cover it
ADVERSARIAL = {
    "Feb-29 maturity": ["test_feb29_maturity_without_eom", "test_feb29_maturity_with_eom"],
    "maturity on 31st with EOM on/off": [
        "test_31st_maturity_eom_off_no_drift",
        "test_31st_maturity_eom_on",
    ],
    "settlement exactly on coupon date": ["test_settlement_on_coupon_date_and_day_after"],
    "settlement on the day after coupon": ["test_settlement_on_coupon_date_and_day_after"],
    "one coupon left": ["test_one_coupon_left"],
    "zero coupon (<1y and >1y)": [
        "test_zero_coupon_single_flow",
        "test_PR_6_zero_coupon_closed_form",
    ],
    "negative yield": ["test_edge_yields_round_trip", "test_edge_yields_finite"],
    "y ~ 0 (division safety)": ["test_edge_yields_round_trip", "test_edge_yields_finite"],
    "very high yield (500%)": ["test_edge_yields_round_trip", "test_edge_yields_finite"],
    "price very low/high": ["test_very_low_and_high_prices"],
    "zero or negative face (rejected)": ["test_PR_10_invalid_term_sheet_raises_typed_error"],
    "maturity <= settlement (rejected)": ["test_settlement_out_of_range_rejected"],
    "holiday/weekend on pay date (each BDC)": [
        "test_adjust_weekend_each_bdc",
        "test_adjust_holiday_on_pay_date_each_bdc",
    ],
    "long and short first/last stub": [
        "test_short_first_stub_is_irregular_others_regular",
        "test_long_first_stub_via_first_coupon_date",
        "test_short_last_stub_via_penultimate_date",
        "test_long_last_stub",
    ],
    "30/360 end-of-Feb": ["test_DC_4_thirty_360_us_vs_30e"],
    "ACT/ACT ICMA irregular period": [
        "test_DC_1_golden_values",
        "test_D002_long_first_stub_exponent",
    ],
    "amortizing with balloon": ["test_amortizing_with_balloon"],
    "duplicate dates in holiday list": [
        "test_holidays_sorted_and_deduplicated",
        "test_calendar_from_term_sheet_duplicate_holidays",
    ],
    "huge batch with one invalid bond": ["test_one_invalid_row_does_not_break_batch"],
}


def test_every_invariant_id_has_a_test() -> None:
    text = (ROOT / "docs" / "INVARIANTS.md").read_text("utf-8")
    ids = re.findall(r"\*\*([A-Z0-9]+-\d+)\*\*", text)
    assert len(ids) == 42  # exactly the IDs in docs/INVARIANTS.md (audit F-08)
    missing = [
        i for i in ids if not any(t.startswith(f"test_{i.replace('-', '_')}_") for t in DEFINED)
    ]
    assert not missing, missing


def test_every_adversarial_row_maps_to_existing_tests() -> None:
    absent = {row: [t for t in tests if t not in DEFINED] for row, tests in ADVERSARIAL.items()}
    assert not any(absent.values()), absent
    assert len(ADVERSARIAL) == 19  # rows in the INVARIANTS adversarial table
