"""S1 tests: term-sheet schema validation (PR-10) and JSON round trip.

Every validation rule has its own test (table-driven) asserting the *rule code* on
the typed error, so a test cannot pass because some other rule fired.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any

import pytest

from yubi_pricing.errors import PricingError, TermSheetError
from yubi_pricing.schema import (
    BusinessDayConvention,
    Compounding,
    CouponType,
    DayCount,
    Frequency,
    Settlement,
    dump_term_sheet,
    load_term_sheet,
    load_term_sheets,
    parse_settlement,
    parse_term_sheet,
)


def base() -> dict[str, Any]:
    """A valid plain fixed-rate bullet bond (as JSON-like data)."""
    return {
        "bond_id": "TEST-1",
        "issue_date": "2020-01-15",
        "maturity_date": "2030-01-15",
        "coupon_rate": "0.05",
        "face": "100",
        "frequency": 2,
        "day_count": "30/360 US",
        "coupon_type": "FIXED",
    }


def with_(**changes: Any) -> dict[str, Any]:
    data = base()
    data.update(changes)
    return data


def test_valid_term_sheet_defaults() -> None:
    ts = parse_term_sheet(base())
    assert ts.coupon_rate == Decimal("0.05")
    assert ts.face == Decimal("100")
    assert ts.frequency is Frequency.SEMIANNUAL
    assert ts.day_count is DayCount.THIRTY_360_US
    assert ts.coupon_type is CouponType.FIXED
    assert ts.compounding is Compounding.PERIODIC
    assert ts.bdc is BusinessDayConvention.UNADJUSTED
    assert ts.eom is False
    assert ts.holidays == ()
    assert ts.amortization == ()


def test_term_sheet_is_frozen_and_hashable() -> None:
    ts = parse_term_sheet(base())
    with pytest.raises(Exception):  # noqa: B017 - pydantic raises ValidationError on frozen set
        ts.coupon_rate = Decimal("0.06")  # type: ignore[misc]
    assert hash(ts) == hash(parse_term_sheet(base()))


def test_errors_are_typed_hierarchy() -> None:
    assert issubclass(TermSheetError, PricingError)
    assert not issubclass(TermSheetError, ValueError)


# --- PR-10: one row per validation rule -> (data, expected rule code) -------------
INVALID: list[tuple[str, dict[str, Any], str]] = [
    ("maturity_equals_issue", with_(maturity_date="2020-01-15"), "maturity_not_after_issue"),
    ("maturity_before_issue", with_(maturity_date="2019-01-15"), "maturity_not_after_issue"),
    ("face_zero", with_(face="0"), "face_not_positive"),
    ("face_negative", with_(face="-100"), "face_not_positive"),
    ("rate_negative", with_(coupon_rate="-0.01"), "coupon_rate_out_of_range"),
    ("rate_above_one", with_(coupon_rate="1.01"), "coupon_rate_out_of_range"),
    ("zero_coupon_with_rate", with_(coupon_type="ZERO", coupon_rate="0.05"), "zero_coupon_rate"),
    ("bond_id_blank", with_(bond_id="   "), "bond_id_blank"),
    (
        "first_coupon_before_issue",
        with_(first_coupon_date="2019-12-01"),
        "first_coupon_out_of_range",
    ),
    ("first_coupon_on_issue", with_(first_coupon_date="2020-01-15"), "first_coupon_out_of_range"),
    (
        "first_coupon_after_maturity",
        with_(first_coupon_date="2030-02-01"),
        "first_coupon_out_of_range",
    ),
    (
        "penultimate_on_maturity",
        with_(penultimate_coupon_date="2030-01-15"),
        "penultimate_out_of_range",
    ),
    (
        "penultimate_before_issue",
        with_(penultimate_coupon_date="2019-01-15"),
        "penultimate_out_of_range",
    ),
    (
        "penultimate_before_first",
        with_(first_coupon_date="2021-01-15", penultimate_coupon_date="2020-07-15"),
        "penultimate_out_of_range",
    ),
    (
        "amort_on_zero_coupon",
        with_(
            coupon_type="ZERO",
            coupon_rate="0",
            amortization=[{"date": "2025-01-15", "amount": "10"}],
        ),
        "amortization_on_zero_coupon",
    ),
    (
        "amort_amount_zero",
        with_(amortization=[{"date": "2025-01-15", "amount": "0"}]),
        "amortization_amount_not_positive",
    ),
    (
        "amort_dates_not_increasing",
        with_(
            amortization=[
                {"date": "2025-01-15", "amount": "10"},
                {"date": "2025-01-15", "amount": "10"},
            ]
        ),
        "amortization_dates_not_increasing",
    ),
    (
        "amort_on_maturity",
        with_(amortization=[{"date": "2030-01-15", "amount": "10"}]),
        "amortization_date_out_of_range",
    ),
    (
        "amort_on_issue",
        with_(amortization=[{"date": "2020-01-15", "amount": "10"}]),
        "amortization_date_out_of_range",
    ),
    (
        "amort_sum_reaches_face",
        with_(
            amortization=[
                {"date": "2025-01-15", "amount": "60"},
                {"date": "2026-01-15", "amount": "40"},
            ]
        ),
        "amortization_exceeds_face",
    ),
    ("frequency_invalid", with_(frequency=3), "enum"),
    ("day_count_unknown", with_(day_count="ACT/999"), "enum"),
    ("date_impossible", with_(maturity_date="2030-02-30"), "date_from_datetime_parsing"),
    ("rate_nan", with_(coupon_rate="NaN"), "finite_number"),
    ("face_inf", with_(face="Infinity"), "finite_number"),
    ("unknown_field", with_(coupon_rte="0.05"), "extra_forbidden"),
    ("missing_field", {k: v for k, v in base().items() if k != "maturity_date"}, "missing"),
    ("float_rate_python", with_(coupon_rate=0.05), "float_not_allowed"),
    ("float_face_python", with_(face=100.0), "float_not_allowed"),
]


@pytest.mark.parametrize(
    ("data", "rule"), [(d, r) for _, d, r in INVALID], ids=[n for n, _, _ in INVALID]
)
def test_PR_10_invalid_term_sheet_raises_typed_error(data: dict[str, Any], rule: str) -> None:
    with pytest.raises(TermSheetError) as exc:
        parse_term_sheet(data)
    assert rule in exc.value.rules, exc.value.rules


def test_PR_10_error_message_names_the_field() -> None:
    with pytest.raises(TermSheetError) as exc:
        parse_term_sheet(with_(face="-1"))
    assert "face" in str(exc.value)


def test_PR_10_valid_edge_cases_accepted() -> None:
    # zero coupon with rate exactly 0, rate exactly 1, stubs, amortization with balloon,
    # Feb-29 maturity, ACT/ACT ICMA
    parse_term_sheet(with_(coupon_type="ZERO", coupon_rate="0"))
    parse_term_sheet(with_(coupon_rate="1"))
    parse_term_sheet(with_(coupon_rate="0"))
    parse_term_sheet(with_(first_coupon_date="2020-03-01", penultimate_coupon_date="2029-11-01"))
    parse_term_sheet(with_(first_coupon_date="2030-01-15"))  # single-period bond
    parse_term_sheet(
        with_(
            amortization=[
                {"date": "2025-01-15", "amount": "60"},
                {"date": "2026-01-15", "amount": "39.99"},
            ]
        )
    )
    parse_term_sheet(with_(maturity_date="2028-02-29", day_count="ACT/ACT ICMA", eom=True))


def test_holidays_sorted_and_deduplicated() -> None:
    # adversarial: duplicate dates in holiday list. Stored as a sorted tuple, not a set:
    # hash(date) depends on PYTHONHASHSEED, so set order would not be deterministic.
    ts = parse_term_sheet(with_(holidays=["2025-12-25", "2025-01-01", "2025-12-25"]))
    assert ts.holidays == (dt.date(2025, 1, 1), dt.date(2025, 12, 25))


def test_all_day_count_and_bdc_names_parse() -> None:
    for dc in DayCount:
        assert parse_term_sheet(with_(day_count=dc.value)).day_count is dc
    for bdc in BusinessDayConvention:
        assert parse_term_sheet(with_(bdc=bdc.value)).bdc is bdc
    for comp in Compounding:
        assert parse_term_sheet(with_(compounding=comp.value)).compounding is comp


# --- JSON: exact decimals, round trip, determinism ---------------------------------
def test_json_number_keeps_full_decimal_precision() -> None:
    # pydantic alone routes JSON numbers through float (0.1000000000000000055511151231257827
    # -> Decimal('0.1')); our loader must keep every digit.
    text = json.dumps(base()).replace('"0.05"', "0.0412345678901234567890123")
    ts = load_term_sheet(text)
    assert ts.coupon_rate == Decimal("0.0412345678901234567890123")


def test_json_round_trip_is_identity() -> None:
    ts = parse_term_sheet(
        with_(
            holidays=["2025-01-01"],
            amortization=[{"date": "2025-01-15", "amount": "25.5"}],
            first_coupon_date="2020-06-01",
        )
    )
    text = dump_term_sheet(ts)
    assert load_term_sheet(text) == ts
    assert dump_term_sheet(load_term_sheet(text)) == text  # byte-identical


def test_PR_9_dump_is_deterministic() -> None:
    assert dump_term_sheet(parse_term_sheet(base())) == dump_term_sheet(parse_term_sheet(base()))


def test_load_invalid_json_raises_typed_error() -> None:
    with pytest.raises(TermSheetError) as exc:
        load_term_sheet("{not json")
    assert "invalid_json" in exc.value.rules


def test_load_term_sheets_list() -> None:
    text = json.dumps([base(), with_(bond_id="TEST-2")])
    sheets = load_term_sheets(text)
    assert [s.bond_id for s in sheets] == ["TEST-1", "TEST-2"]
    with pytest.raises(TermSheetError):
        load_term_sheets(json.dumps(base()))  # not a list


# --- Settlement ------------------------------------------------------------------
def test_settlement_parse() -> None:
    s = parse_settlement({"settlement_date": "2024-02-29"})
    assert s == Settlement(settlement_date=dt.date(2024, 2, 29))


def test_PR_10_settlement_invalid() -> None:
    with pytest.raises(TermSheetError) as exc:
        parse_settlement({"settlement_date": "2024-13-01"})
    assert exc.value.rules
    with pytest.raises(TermSheetError):
        parse_settlement({"settlement_date": "2024-01-01", "extra": 1})
