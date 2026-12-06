"""Term-sheet schema: frozen, strictly validated input models.

All pricing is driven by these models; nothing in the engine branches on ``bond_id``.

Money and rates are ``decimal.Decimal``. A Decimal is never built from a binary
float: Python floats are rejected, and JSON is parsed with ``parse_float=Decimal``
(pydantic alone would route JSON numbers through float and drop digits).

Public entry points (they convert every failure into :class:`TermSheetError`):
``parse_term_sheet``, ``load_term_sheet``, ``load_term_sheets``, ``load_portfolio_entries``,
``dump_term_sheet``,
``parse_settlement``.
"""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Annotated, Any, NoReturn

from pydantic import BaseModel, BeforeValidator, ConfigDict, ValidationError, field_validator
from pydantic import model_validator as _model_validator
from pydantic_core import PydanticCustomError

from yubi_pricing.errors import TermSheetError


class DayCount(StrEnum):
    """Day-count conventions (ISDA 2006 Section 4.16 names)."""

    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"


class Frequency(IntEnum):
    """Coupon payments per year (also the compounding frequency of the periodic yield)."""

    ANNUAL = 1
    SEMIANNUAL = 2
    QUARTERLY = 4
    MONTHLY = 12


class BusinessDayConvention(StrEnum):
    """How a payment date falling on a non-business day is moved (ISDA 2006 Section 4.12)."""

    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    UNADJUSTED = "UNADJUSTED"


class Compounding(StrEnum):
    """Yield compounding convention (see DESIGN section 3)."""

    PERIODIC = "PERIODIC"  # street convention, compounding at the coupon frequency
    ANNUAL = "ANNUAL"
    SIMPLE = "SIMPLE"
    CONTINUOUS = "CONTINUOUS"


class CouponType(StrEnum):
    FIXED = "FIXED"
    ZERO = "ZERO"


def _reject_float(value: object) -> object:
    if isinstance(value, float):
        raise PydanticCustomError(
            "float_not_allowed",
            "binary floats are not accepted for money/rates; pass a string or Decimal",
        )
    return value


ExactDecimal = Annotated[Decimal, BeforeValidator(_reject_float)]

_FROZEN = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


def _fail(code: str, message: str) -> NoReturn:
    raise PydanticCustomError(code, message)


class Amortization(BaseModel):
    """A scheduled principal repayment of ``amount`` (currency units) on ``date``."""

    model_config = _FROZEN

    date: dt.date
    amount: ExactDecimal


class TermSheet(BaseModel):
    """Contractual definition of a fixed-rate, zero-coupon or amortizing bond.

    Principal not repaid by ``amortization`` (the balloon) is repaid at maturity,
    so total principal repaid always equals ``face`` (INVARIANTS CF-1).
    Accrual dates are unadjusted; ``bdc`` + ``holidays`` adjust payment dates only.
    """

    model_config = _FROZEN

    bond_id: str
    issue_date: dt.date
    maturity_date: dt.date
    coupon_rate: ExactDecimal  # annual rate as a fraction: 0.05 = 5 %
    face: ExactDecimal = Decimal(100)
    frequency: Frequency
    day_count: DayCount
    coupon_type: CouponType = CouponType.FIXED
    compounding: Compounding = Compounding.PERIODIC
    bdc: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    eom: bool = False
    first_coupon_date: dt.date | None = None
    penultimate_coupon_date: dt.date | None = None
    holidays: tuple[dt.date, ...] = ()
    amortization: tuple[Amortization, ...] = ()

    @field_validator("bond_id")
    @classmethod
    def _bond_id(cls, v: str) -> str:
        if not v.strip():
            _fail("bond_id_blank", "bond_id must not be blank")
        return v.strip()

    @field_validator("face")
    @classmethod
    def _face(cls, v: Decimal) -> Decimal:
        if v <= 0:
            _fail("face_not_positive", "face must be > 0")
        return v

    @field_validator("coupon_rate")
    @classmethod
    def _rate(cls, v: Decimal) -> Decimal:
        if not Decimal(0) <= v <= Decimal(1):
            _fail("coupon_rate_out_of_range", "coupon_rate must be in [0, 1]")
        return v

    @field_validator("holidays")
    @classmethod
    def _holidays(cls, v: tuple[dt.date, ...]) -> tuple[dt.date, ...]:
        # sorted tuple, not a set: hash(date) depends on PYTHONHASHSEED
        return tuple(sorted(set(v)))

    @_model_validator(mode="after")
    def _cross_field(self) -> TermSheet:
        issue, mat = self.issue_date, self.maturity_date
        if mat <= issue:
            _fail("maturity_not_after_issue", "maturity_date must be after issue_date")
        if self.coupon_type is CouponType.ZERO and self.coupon_rate != 0:
            _fail("zero_coupon_rate", "a ZERO coupon bond must have coupon_rate 0")
        first, pen = self.first_coupon_date, self.penultimate_coupon_date
        if first is not None and not issue < first <= mat:
            _fail("first_coupon_out_of_range", "first_coupon_date must be in (issue, maturity]")
        if pen is not None and not (issue < pen < mat and (first is None or first <= pen)):
            _fail(
                "penultimate_out_of_range",
                "penultimate_coupon_date must be in (issue, maturity) and >= first_coupon_date",
            )
        self._check_amortization()
        return self

    def _check_amortization(self) -> None:
        if not self.amortization:
            return
        if self.coupon_type is CouponType.ZERO:
            _fail("amortization_on_zero_coupon", "a ZERO coupon bond cannot amortize")
        prev: dt.date | None = None
        for item in self.amortization:
            if item.amount <= 0:
                _fail("amortization_amount_not_positive", "amortization amounts must be > 0")
            if prev is not None and item.date <= prev:
                _fail("amortization_dates_not_increasing", "amortization dates must increase")
            if not self.issue_date < item.date < self.maturity_date:
                _fail(
                    "amortization_date_out_of_range",
                    "amortization dates must be in (issue, maturity); the balloon is at maturity",
                )
            prev = item.date
        if sum((a.amount for a in self.amortization), Decimal(0)) >= self.face:
            _fail("amortization_exceeds_face", "amortization must sum to less than face")


class Settlement(BaseModel):
    """Trade settlement context. Checks against a term sheet happen in pricing."""

    model_config = _FROZEN

    settlement_date: dt.date


def _to_error(exc: ValidationError, what: str) -> TermSheetError:
    errors = exc.errors(include_url=False)
    detail = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or what}: {e['msg']}" for e in errors)
    return TermSheetError(f"invalid {what}: {detail}", tuple(e["type"] for e in errors))


def _reject_constant(name: str) -> NoReturn:
    raise TermSheetError(f"invalid JSON constant {name!r}", ("non_finite_number",))


def _json(text: str) -> Any:
    try:
        return json.loads(text, parse_float=Decimal, parse_constant=_reject_constant)
    except json.JSONDecodeError as exc:
        raise TermSheetError(f"invalid JSON: {exc}", ("invalid_json",)) from exc


def parse_term_sheet(data: object) -> TermSheet:
    """Validate a mapping into a :class:`TermSheet`; raise :class:`TermSheetError`."""
    try:
        return TermSheet.model_validate(data)
    except ValidationError as exc:
        raise _to_error(exc, "term sheet") from exc


def load_term_sheet(text: str) -> TermSheet:
    """Parse one term sheet from JSON text, keeping every decimal digit."""
    return parse_term_sheet(_json(text))


def load_portfolio_entries(text: str) -> list[Any]:
    """Parse a portfolio JSON array WITHOUT validating its entries (for per-entry isolation)."""
    data = _json(text)
    if not isinstance(data, list):
        raise TermSheetError("portfolio JSON must be an array", ("not_a_list",))
    return data


def load_term_sheets(text: str) -> tuple[TermSheet, ...]:
    """Parse a JSON array of term sheets (a portfolio); any invalid entry raises."""
    return tuple(parse_term_sheet(item) for item in load_portfolio_entries(text))


def dump_term_sheet(ts: TermSheet) -> str:
    """Serialise to JSON deterministically (fixed field order, decimals as strings)."""
    return ts.model_dump_json()


def parse_settlement(data: object) -> Settlement:
    """Validate a mapping into a :class:`Settlement`; raise :class:`TermSheetError`."""
    try:
        return Settlement.model_validate(data)
    except ValidationError as exc:
        raise _to_error(exc, "settlement") from exc
