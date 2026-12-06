"""Audit F-06: the shared Hypothesis strategy must reach every compounding mode.

Property tests guard SIMPLE with ``assume``; that only means something if the strategy can
draw SIMPLE (and ANNUAL / CONTINUOUS) at all.
"""

from __future__ import annotations

import pytest
from hypothesis import find, settings

from factories import term_sheets
from yubi_pricing.schema import Compounding


@pytest.mark.parametrize("mode", list(Compounding))
def test_term_sheets_strategy_draws_every_compounding_mode(mode: Compounding) -> None:
    found = find(
        term_sheets(),
        lambda ts: ts.compounding is mode,
        settings=settings(max_examples=500, database=None, derandomize=True),
    )
    assert found.compounding is mode
