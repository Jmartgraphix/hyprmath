#!/usr/bin/env python3
"""Entry-line behavior: a result stays so more math can continue until clear."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyprmath_core.app import (  # noqa: E402
    AppState,
    apply_button,
    handle_key,
    insert_text,
    run_expression,
    set_input,
    toggle_negate,
)


def _eval(state: AppState, expr: str) -> None:
    set_input(state, expr)
    run_expression(state)


def main() -> int:
    state = AppState()
    _eval(state, "34+34")
    assert state.ctx.ans == 68
    assert state.input == "68"
    assert state.held_result

    # Second Enter must not copy the result onto the tape again.
    before = len(state.history)
    run_expression(state)
    assert len(state.history) == before
    assert state.input == "68"

    for ch in "-3":
        insert_text(state, ch)
    assert state.input == "68-3"
    run_expression(state)
    assert state.ctx.ans == 65

    # Minus still subtracts when the entry was cleared without C/CE.
    state.input = ""
    state.cursor = 0
    state.held_result = False
    assert state.chain_ans
    for ch in "-5":
        insert_text(state, ch)
    assert state.input == "65-5"
    run_expression(state)
    assert state.ctx.ans == 60

    apply_button(state, "ce")
    for ch in "-3":
        insert_text(state, ch)
    assert state.input == "-3"

    _eval(state, "58+5")
    for ch in "-3":
        insert_text(state, ch)
    assert state.input == "63-3"
    run_expression(state)
    assert state.ctx.ans == 60
    assert state.history[-1] == ("63-3", "60")

    _eval(state, "34+34")
    for ch in "+20":
        insert_text(state, ch)
    assert state.input == "68+20"
    assert not state.held_result
    run_expression(state)
    assert state.ctx.ans == 88
    assert state.history[-1] == ("68+20", "88")

    # A bare number keeps going: juxtaposition multiplies until C/CE.
    insert_text(state, "5")
    assert state.input == "88*5"
    run_expression(state)
    assert state.ctx.ans == 440

    # Functions, typed or tapped, apply to the running result.
    for ch in "sin(":
        insert_text(state, ch)
    assert state.input == "sin(440)"
    run_expression(state)
    _eval(state, "90")
    apply_button(state, "insert:sin(")
    assert state.input == "sin(90)"
    run_expression(state)
    assert abs(state.ctx.ans - 1) < 1e-9

    apply_button(state, "insert:pi")
    assert state.input == "1*pi"
    apply_button(state, "ce")
    insert_text(state, "4")
    assert state.input == "4"

    # Mixed operations keep chaining until clear.
    _eval(state, "34+34")
    insert_text(state, "+20")
    run_expression(state)
    apply_button(state, "wrap:sqr")
    assert state.ctx.ans == 7744
    apply_button(state, "insert:/")
    insert_text(state, "2")
    run_expression(state)
    assert state.ctx.ans == 3872
    for ch in "clear":
        insert_text(state, ch)
    assert state.input == "3872*clear"
    run_expression(state)
    assert state.input == ""
    assert state.history == []
    insert_text(state, "9")
    assert state.input == "9"

    # A hand-typed product is not the clear command.
    fresh = AppState()
    set_input(fresh, "2*c")
    run_expression(fresh)
    assert fresh.error
    assert fresh.status != "cleared"

    # Negative results stay parenthesized so power applies to the value.
    _eval(state, "10-30")
    assert state.input == "-20"
    insert_text(state, "^2")
    assert state.input == "(-20)^2"
    run_expression(state)
    assert state.ctx.ans == 400

    # +/- flips the held result and the next operator still continues from it.
    _eval(state, "15")
    toggle_negate(state)
    assert state.input == "-15" and state.held_result
    apply_button(state, "insert:+")
    apply_button(state, "insert:5")
    assert state.input == "(-15)+5"
    run_expression(state)
    assert state.ctx.ans == -10

    # q still quits while a result is sitting in the entry.
    assert handle_key(state, ord("q")) is False

    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
