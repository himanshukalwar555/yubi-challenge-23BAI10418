"""Typed exceptions. Every invalid input or numerical failure raises one of these.

The engine never signals failure with NaN/inf, a bare ``ValueError`` or ``assert``.
All classes derive from :class:`PricingError`, so a caller (e.g. the batch engine)
can isolate per-row failures with one ``except PricingError``.
"""

from __future__ import annotations


class PricingError(Exception):
    """Base class for every error raised by ``yubi_pricing``."""


class TermSheetError(PricingError):
    """Invalid term sheet or settlement input.

    ``rules`` holds machine-readable rule codes (e.g. ``"face_not_positive"``) so
    callers and tests can tell exactly which validation rule fired.
    """

    def __init__(self, message: str, rules: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.rules: tuple[str, ...] = rules


class DayCountError(PricingError):
    """A day-count fraction cannot be computed (e.g. ICMA without period context)."""


class CalendarError(PricingError):
    """Invalid calendar input or a business day cannot be found."""


class ScheduleError(PricingError):
    """A coupon schedule cannot be generated from the term sheet."""


class SolverError(PricingError):
    """Root finding failed: target outside the bracket or no convergence."""


class CurveError(PricingError):
    """Invalid curve input or query outside the curve's domain."""


class ElasticityError(PricingError):
    """Demand data cannot support an elasticity fit."""


class NoInteriorOptimum(ElasticityError):
    """Elasticity <= 1: revenue has no interior maximum, so no quote is returned."""


class InputFileError(PricingError):
    """A whole input file cannot be used (unreadable, undecodable, malformed or rejected)."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason
