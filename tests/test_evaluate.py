#!/usr/bin/env python3
"""Quick checks for the evaluator. Run: python3 tests/test_evaluate.py"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyprmath_core.evaluate import CalcError, EvalContext, Evaluator, format_number


def expect(expr: str, value: float, ctx: EvalContext | None = None, tol: float = 1e-9) -> None:
    ctx = ctx or EvalContext()
    got = Evaluator(ctx).evaluate(expr)
    if abs(got - value) > tol:
        raise AssertionError(f"{expr!r}: expected {value}, got {got}")


def main() -> int:
    expect("2+2", 4)
    expect("2*3+4", 10)
    expect("(2+3)*4", 20)
    expect("2^10", 1024)
    expect("sqrt(9)", 3)
    expect("sqr(5)", 25)
    expect("recip(4)", 0.25)
    expect("200-10%", 180)
    expect("50+10%", 55)
    expect("50*10%", 5)
    expect("50/10%", 500)
    expect("25%", 0.25)
    expect("mod(10, 3)", 1)
    expect("fact(5)", 120)
    expect("abs(-3)", 3)
    expect("floor(3.7)", 3)
    expect("ceil(3.2)", 4)
    expect("pi", math.pi)
    expect("e", math.e)

    deg = EvalContext(angle="deg")
    expect("sin(90)", 1, deg)
    expect("cos(0)", 1, deg)
    rad = EvalContext(angle="rad")
    expect("sin(pi/2)", 1, rad)

    ctx = EvalContext(ans=7)
    expect("ans*2", 14, ctx)
    ctx.memory = 3
    expect("mr+1", 4, ctx)

    try:
        Evaluator(EvalContext()).evaluate("1/0")
        raise AssertionError("expected division by zero")
    except CalcError:
        pass

    assert format_number(4.0) == "4"
    assert format_number(3.5) == "3.5"
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
