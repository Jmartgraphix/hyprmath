"""Curses TUI for hyprmath — expression tape plus a clickable calculator pad."""

from __future__ import annotations

import curses
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Literal

from .evaluate import CalcError, EvalContext, Evaluator, format_number


PadMode = Literal["std", "sci", "hist"]

PAD_CYCLE: tuple[PadMode, ...] = ("std", "sci", "hist")
PAD_LABELS = {"std": "Standard", "sci": "Scientific", "hist": "History"}


HELP_LINES = (
    "Enter/=   more math continues until C/CE   Tab cycles views",
    "History: Up/Down select   Ctrl+Y copy selection   PgUp/PgDn scroll",
    "Esc clear entry / clear all   F2 deg  F3 rad  F4 grad",
    "Memory: pad or Ctrl+S/R/P/Q/L   Quit: [x] or q (empty)",
)


@dataclass(frozen=True)
class Btn:
    """One keypad cell. `op` is insert text, a wrap fn, or a special action."""

    label: str
    op: str
    kind: str = "digit"  # digit | op | fn | action | mem | eq | mode


@dataclass
class Hit:
    y0: int
    x0: int
    y1: int
    x1: int
    op: str


@dataclass
class AppState:
    ctx: EvalContext = field(default_factory=EvalContext)
    history: list[tuple[str, str]] = field(default_factory=list)
    input: str = ""
    cursor: int = 0
    status: str = ""
    error: str = ""
    show_help: bool = False
    recall_index: int | None = None
    scroll: int = 0
    pad_mode: PadMode = "std"
    hits: list[Hit] = field(default_factory=list)
    hist_sel: int | None = None  # selected history entry index (History tab)
    # Last result is in the entry. Further math composes with it until C/CE.
    held_result: bool = False
    # Previous answer is still the left operand, even if the entry was emptied
    # without C/CE. A leading "-" is subtraction, not a new negative number.
    chain_ans: bool = False
    # Entry was composed onto that result, so "68*clear" can still run clear.
    composed_from_result: bool = False


# Standard pad — ASCII labels only so cell width stays stable in every terminal.
STD_PAD: list[list[Btn]] = [
    [
        Btn("MC", "mc", "mem"),
        Btn("MR", "mr", "mem"),
        Btn("M+", "m+", "mem"),
        Btn("M-", "m-", "mem"),
    ],
    [
        Btn("MS", "ms", "mem"),
        Btn("CE", "ce", "action"),
        Btn("C", "c", "action"),
        Btn("Del", "del", "action"),
    ],
    [
        Btn("%", "insert:%", "fn"),
        Btn("1/x", "wrap:recip", "fn"),
        Btn("x^2", "wrap:sqr", "fn"),
        Btn("sqrt", "wrap:sqrt", "fn"),
    ],
    [
        Btn("7", "insert:7"),
        Btn("8", "insert:8"),
        Btn("9", "insert:9"),
        Btn("/", "insert:/", "op"),
    ],
    [
        Btn("4", "insert:4"),
        Btn("5", "insert:5"),
        Btn("6", "insert:6"),
        Btn("*", "insert:*", "op"),
    ],
    [
        Btn("1", "insert:1"),
        Btn("2", "insert:2"),
        Btn("3", "insert:3"),
        Btn("-", "insert:-", "op"),
    ],
    [
        Btn("+/-", "neg", "fn"),
        Btn("0", "insert:0"),
        Btn(".", "insert:."),
        Btn("+", "insert:+", "op"),
    ],
    [
        Btn("(", "insert:(", "op"),
        Btn(")", "insert:)", "op"),
        Btn("ans", "insert:ans", "fn"),
        Btn("=", "eval", "eq"),
    ],
]

SCI_PAD: list[list[Btn]] = [
    [
        Btn("DEG", "angle:deg", "mode"),
        Btn("RAD", "angle:rad", "mode"),
        Btn("GRAD", "angle:grad", "mode"),
        Btn("STD", "mode:std", "mode"),
    ],
    [
        Btn("MC", "mc", "mem"),
        Btn("MR", "mr", "mem"),
        Btn("M+", "m+", "mem"),
        Btn("M-", "m-", "mem"),
    ],
    [
        Btn("MS", "ms", "mem"),
        Btn("CE", "ce", "action"),
        Btn("C", "c", "action"),
        Btn("Del", "del", "action"),
    ],
    [
        Btn("sin", "insert:sin(", "fn"),
        Btn("cos", "insert:cos(", "fn"),
        Btn("tan", "insert:tan(", "fn"),
        Btn("pi", "insert:pi", "fn"),
    ],
    [
        Btn("asin", "insert:asin(", "fn"),
        Btn("acos", "insert:acos(", "fn"),
        Btn("atan", "insert:atan(", "fn"),
        Btn("e", "insert:e", "fn"),
    ],
    [
        Btn("ln", "insert:ln(", "fn"),
        Btn("log", "insert:log(", "fn"),
        Btn("n!", "wrap:fact", "fn"),
        Btn("^", "insert:^", "op"),
    ],
    [
        Btn("%", "insert:%", "fn"),
        Btn("1/x", "wrap:recip", "fn"),
        Btn("cbrt", "wrap:cbrt", "fn"),
        Btn("sqrt", "wrap:sqrt", "fn"),
    ],
    [
        Btn("7", "insert:7"),
        Btn("8", "insert:8"),
        Btn("9", "insert:9"),
        Btn("/", "insert:/", "op"),
    ],
    [
        Btn("4", "insert:4"),
        Btn("5", "insert:5"),
        Btn("6", "insert:6"),
        Btn("*", "insert:*", "op"),
    ],
    [
        Btn("1", "insert:1"),
        Btn("2", "insert:2"),
        Btn("3", "insert:3"),
        Btn("-", "insert:-", "op"),
    ],
    [
        Btn("+/-", "neg", "fn"),
        Btn("0", "insert:0"),
        Btn(".", "insert:."),
        Btn("+", "insert:+", "op"),
    ],
    [
        Btn("(", "insert:(", "op"),
        Btn(")", "insert:)", "op"),
        Btn("ans", "insert:ans", "fn"),
        Btn("=", "eval", "eq"),
    ],
]


def current_pad(state: AppState) -> list[list[Btn]]:
    if state.pad_mode == "sci":
        return SCI_PAD
    if state.pad_mode == "hist":
        return []
    return STD_PAD


def cycle_pad_mode(state: AppState) -> None:
    index = PAD_CYCLE.index(state.pad_mode) if state.pad_mode in PAD_CYCLE else 0
    state.pad_mode = PAD_CYCLE[(index + 1) % len(PAD_CYCLE)]
    state.status = f"{PAD_LABELS[state.pad_mode]} view"
    if state.pad_mode == "hist" and state.history:
        state.hist_sel = len(state.history) - 1
        state.scroll = 0


def selected_history_text(state: AppState) -> str | None:
    if state.hist_sel is None or not state.history:
        return None
    index = max(0, min(len(state.history) - 1, state.hist_sel))
    expr, result = state.history[index]
    return result


def ensure_hist_sel_visible(state: AppState, tape_h: int) -> None:
    """Keep the selected history entry inside the visible tape window."""
    if state.hist_sel is None or not state.history or tape_h <= 0:
        return
    # Each entry is two display lines: expr + result.
    line = state.hist_sel * 2
    total = len(state.history) * 2
    max_scroll = max(0, total - tape_h)
    # Default view shows the newest lines at scroll==0.
    newest_start = max(0, total - tape_h)
    view_start = max(0, newest_start - state.scroll)
    view_end = view_start + tape_h
    if line < view_start:
        state.scroll = max(0, newest_start - line)
    elif line + 2 > view_end:
        state.scroll = max(0, min(max_scroll, newest_start - (line + 2 - tape_h)))


def clipboard_copy(text: str) -> bool:
    try:
        result = subprocess.run(
            ["wl-copy", "--", text],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False


def clipboard_paste() -> str:
    try:
        result = subprocess.run(
            ["wl-paste", "--no-newline"],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return ""
        return result.stdout
    except FileNotFoundError:
        return ""


# Binary operators append to the held result. Anything else is composed with it.
_CONTINUE_OPS = frozenset("+-*/^%×÷−")

_FN_NAMES = frozenset({
    "sin", "cos", "tan", "asin", "acos", "atan",
    "sinh", "cosh", "tanh", "asinh", "acosh", "atanh",
    "ln", "log", "sqrt", "cbrt", "abs", "floor", "ceil",
    "fact", "factorial", "mod", "root", "sqr", "sq", "recip", "inv",
})

# Whole-line commands. Also recognized as the suffix of a composed entry
# ("68*clear") so typing one still works while a result is showing.
_LINE_COMMANDS = frozenset({
    "q", "quit", "exit",
    "help", "?",
    "clear", "c",
    "deg", "rad", "grad",
    "ms", "mr", "m+", "m-", "mc",
})


def _held_base(current: str) -> str:
    """Parenthesize negatives so the next operator applies to the value."""
    if current.startswith("-"):
        return f"({current})"
    return current


def _opening_function(text: str) -> str | None:
    """Return the function name when text is exactly 'sin(' or similar."""
    if len(text) < 2 or not text.endswith("("):
        return None
    name = text[:-1].lower()
    if name in _FN_NAMES and text[:-1].isalpha():
        return name
    return None


def _compose_held(current: str, text: str) -> str:
    """Build the next expression from a held result and the text just entered."""
    body = text.lstrip()
    base = _held_base(current)
    if not body:
        return current + text
    if body[0] in _CONTINUE_OPS:
        return base + body
    fn = _opening_function(body)
    if fn is not None:
        return f"{fn}({current})"
    if body[0] == ")":
        return base + body
    return base + "*" + body


def _wrap_typed_function(current: str) -> str | None:
    """Turn '68*sin' plus a typed '(' into 'sin(68)'."""
    star = current.rfind("*")
    if star <= 0:
        return None
    name = current[star + 1:]
    key = name.lower()
    if key not in _FN_NAMES or not name.isalpha():
        return None
    return f"{key}({current[:star]})"


def _composed_command(state: AppState, text: str) -> str | None:
    if not state.composed_from_result:
        return None
    star = text.find("*")
    if star < 0:
        return None
    cmd = text[star + 1:].lower()
    if cmd not in _LINE_COMMANDS:
        return None
    left = text[:star]
    if left.startswith("(") and left.endswith(")") and left.count("(") == 1:
        left = left[1:-1]
    try:
        float(left)
    except ValueError:
        return None
    return cmd


def insert_text(state: AppState, text: str) -> None:
    if (
        state.chain_ans
        and not state.input
        and state.cursor == 0
        and text
        and text.lstrip()
    ):
        # Entry is blank, but Clear hasn't been pressed: "-3" means ans-3.
        text = _compose_held(format_number(state.ctx.ans), text.lstrip())
        state.composed_from_result = True
    elif state.held_result and text and state.cursor == len(state.input):
        text = _compose_held(state.input, text)
        state.input = ""
        state.cursor = 0
        state.held_result = False
        state.composed_from_result = True
    elif state.held_result and text:
        state.held_result = False
    elif (
        state.composed_from_result
        and text == "("
        and state.cursor == len(state.input)
    ):
        wrapped = _wrap_typed_function(state.input)
        if wrapped is not None:
            text = wrapped
            state.input = ""
            state.cursor = 0
    state.input = state.input[: state.cursor] + text + state.input[state.cursor :]
    state.cursor += len(text)
    state.recall_index = None
    state.error = ""


def set_input(state: AppState, text: str) -> None:
    state.input = text
    state.cursor = len(text)
    state.error = ""
    state.held_result = False
    state.chain_ans = False
    state.composed_from_result = False


def run_expression(state: AppState) -> None:
    text = state.input.strip()
    if not text:
        return
    # The result is already on the tape. Enter again should not log it twice.
    if state.held_result and state.history and text == state.history[-1][1]:
        return
    lower = _composed_command(state, text) or text.lower()
    if lower in {"q", "quit", "exit"}:
        raise SystemExit(0)
    if lower in {"help", "?"}:
        state.show_help = not state.show_help
        state.status = "help" if state.show_help else ""
        return
    if lower in {"clear", "c"}:
        state.history.clear()
        state.ctx.ans = 0.0
        set_input(state, "")
        state.status = "cleared"
        state.scroll = 0
        return
    if lower in {"deg", "rad", "grad"}:
        state.ctx.angle = lower
        state.status = f"angle={lower}"
        set_input(state, "")
        return
    if lower == "ms":
        state.ctx.memory = state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        set_input(state, "")
        return
    if lower == "mr":
        if state.ctx.memory is None:
            state.error = "memory empty"
            return
        set_input(state, format_number(state.ctx.memory))
        state.status = "recalled"
        return
    if lower == "m+":
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory += state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        set_input(state, "")
        return
    if lower == "m-":
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory -= state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        set_input(state, "")
        return
    if lower == "mc":
        state.ctx.memory = None
        state.status = "memory cleared"
        set_input(state, "")
        return

    evaluator = Evaluator(state.ctx)
    try:
        value = evaluator.evaluate(text)
        rendered = format_number(value)
    except CalcError as exc:
        state.error = str(exc)
        state.status = ""
        return
    state.ctx.ans = value
    state.history.append((text, rendered))
    if len(state.history) > 500:
        state.history = state.history[-500:]
    # Leave the result in the entry so the next operator continues from it.
    set_input(state, rendered)
    state.held_result = True
    state.chain_ans = True
    state.status = f"= {rendered}"
    state.error = ""
    state.recall_index = None
    state.scroll = 0


def recall(state: AppState, delta: int) -> None:
    if not state.history:
        return
    if state.recall_index is None:
        index = len(state.history) - 1 if delta < 0 else 0
    else:
        index = state.recall_index + delta
    index = max(0, min(len(state.history) - 1, index))
    state.recall_index = index
    set_input(state, state.history[index][0])


def apply_unary_wrap(state: AppState, fn_name: str) -> None:
    inner = state.input.strip() or "ans"
    set_input(state, f"{fn_name}({inner})")
    run_expression(state)


def toggle_negate(state: AppState) -> None:
    text = state.input
    if state.held_result and text:
        set_input(state, text[1:] if text.startswith("-") else f"-{text}")
        state.held_result = True
        return
    if not text:
        insert_text(state, "-")
        return
    if text.startswith("-(") and text.endswith(")") and text.count("(") == 1:
        set_input(state, text[2:-1])
        return
    if text.startswith("-") and not text.startswith("-("):
        set_input(state, text[1:])
        return
    set_input(state, f"-({text})")


def apply_button(state: AppState, op: str) -> bool:
    """Apply a pad op. Return False to quit."""
    if op == "quit":
        return False
    if op.startswith("hist:"):
        try:
            state.hist_sel = int(op.split(":", 1)[1])
        except ValueError:
            return True
        if state.history:
            state.hist_sel = max(0, min(len(state.history) - 1, state.hist_sel))
            state.status = f"selected #{state.hist_sel + 1} — Ctrl+Y copy"
        return True
    if op == "eval":
        run_expression(state)
        return True
    if op == "ce":
        set_input(state, "")
        state.status = "cleared entry"
        return True
    if op == "c":
        state.history.clear()
        state.ctx.ans = 0.0
        set_input(state, "")
        state.status = "cleared all"
        state.scroll = 0
        state.error = ""
        return True
    if op == "del":
        state.held_result = False
        if state.cursor > 0:
            state.input = state.input[: state.cursor - 1] + state.input[state.cursor :]
            state.cursor -= 1
            state.recall_index = None
            state.error = ""
        return True
    if op == "neg":
        toggle_negate(state)
        return True
    if op == "mc":
        state.ctx.memory = None
        state.status = "memory cleared"
        return True
    if op == "mr":
        if state.ctx.memory is None:
            state.error = "memory empty"
        else:
            insert_text(state, format_number(state.ctx.memory))
            state.status = "recalled"
        return True
    if op == "ms":
        state.ctx.memory = state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if op == "m+":
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory += state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if op == "m-":
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory -= state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if op.startswith("angle:"):
        state.ctx.angle = op.split(":", 1)[1]
        state.status = f"angle={state.ctx.angle}"
        return True
    if op == "mode:std":
        state.pad_mode = "std"
        state.status = "Standard view"
        return True
    if op == "mode:sci":
        state.pad_mode = "sci"
        state.status = "Scientific view"
        return True
    if op == "mode:hist":
        state.pad_mode = "hist"
        state.status = "History view — Up/Down select, Ctrl+Y copy"
        if state.history:
            state.hist_sel = len(state.history) - 1
            state.scroll = 0
        return True
    if op.startswith("wrap:"):
        apply_unary_wrap(state, op.split(":", 1)[1])
        return True
    if op.startswith("insert:"):
        insert_text(state, op.split(":", 1)[1])
        return True
    return True


def kind_color(kind: str) -> int:
    return {
        "digit": 5,
        "op": 3,
        "fn": 2,
        "action": 1,
        "mem": 6,
        "eq": 5,
        "mode": 4,
    }.get(kind, 4)


def pad_pixel_height(rows: int) -> int:
    """Shared-border grid: top + row*(content+sep) with last sep as bottom."""
    return 1 + rows * 2


def pad_grid_width(cols: int, cell_w: int) -> int:
    """Full grid width including every vertical border: |cell|cell|...|."""
    return cols * (cell_w + 1) + 1


def fit_cell(label: str, cell_w: int) -> str:
    """Center/truncate to exactly cell_w columns (ASCII-safe labels)."""
    text = label[:cell_w]
    return text.center(cell_w)


def draw_pad(
    stdscr: curses.window,
    state: AppState,
    top: int,
    left: int,
    width: int,
    height: int,
) -> None:
    pad = current_pad(state)
    if not pad:
        return
    rows = len(pad)
    cols = max(len(r) for r in pad)
    need = pad_pixel_height(rows)
    # Leave one column free: curses often rejects writes on the final column.
    usable = max(0, width - 1)
    if height < need or usable < pad_grid_width(cols, 4):
        return

    cell_w = max(4, (usable - 1) // cols - 1)
    grid_w = pad_grid_width(cols, cell_w)
    while grid_w > usable and cell_w > 4:
        cell_w -= 1
        grid_w = pad_grid_width(cols, cell_w)
    if grid_w > usable:
        return

    # Compact single-line buttons (no vertical stretch).
    x0 = left + max(0, (usable - grid_w) // 2)
    y0 = top
    border_attr = curses.color_pair(4)

    def put(y: int, x: int, text: str, attr: int = 0) -> None:
        if y < 0 or x < 0 or not text:
            return
        max_len = usable - x
        if max_len <= 0:
            return
        text = text[:max_len]
        try:
            if attr:
                stdscr.attron(attr)
            stdscr.addstr(y, x, text)
            if attr:
                stdscr.attroff(attr)
        except curses.error:
            pass

    def hline(y: int, left_ch: str, right_ch: str, cross: str) -> None:
        parts: list[str] = [left_ch]
        for c in range(cols):
            parts.append("─" * cell_w)
            parts.append(cross if c < cols - 1 else right_ch)
        put(y, x0, "".join(parts), border_attr)

    hline(y0, "┌", "┐", "┬")
    for r, row in enumerate(pad):
        y = y0 + 1 + r * 2
        chunks: list[tuple[str, int]] = [("│", border_attr)]
        for c in range(cols):
            btn = row[c] if c < len(row) else Btn("", "", "action")
            label = fit_cell(btn.label, cell_w)
            color = kind_color(btn.kind)
            attr = curses.color_pair(color)
            if btn.kind == "eq":
                attr |= curses.A_BOLD
            chunks.append((label, attr))
            chunks.append(("│", border_attr))
            if btn.op:
                cell_x = x0 + 1 + c * (cell_w + 1)
                state.hits.append(Hit(y, cell_x, y + 1, cell_x + cell_w, btn.op))
        x = x0
        for text, attr in chunks:
            put(y, x, text, attr)
            x += len(text)
        if r < rows - 1:
            hline(y + 1, "├", "┤", "┼")
        else:
            hline(y + 1, "└", "┘", "┴")


def draw(stdscr: curses.window, state: AppState) -> None:
    stdscr.erase()
    state.hits.clear()
    height, width = stdscr.getmaxyx()
    if height < 8 or width < 24:
        try:
            stdscr.addstr(0, 0, "resize larger")
        except curses.error:
            pass
        stdscr.refresh()
        return

    hist_view = state.pad_mode == "hist"
    pad = current_pad(state)
    pad_h = 0 if hist_view else pad_pixel_height(len(pad))
    toggle_h = 1
    footer_rows = 1 + (len(HELP_LINES) if state.show_help else 0)
    tape_preview = 6

    # Pack chrome from the bottom so the pad stays bottom-aligned and compact.
    footer_top = height - footer_rows
    pad_top = footer_top - pad_h if pad_h else footer_top
    toggle_row = pad_top - toggle_h
    status_row = toggle_row - 1
    prompt_row = status_row - 1
    if prompt_row < 2:
        prompt_row = 2
        status_row = prompt_row + 1
        toggle_row = status_row + 1
        pad_top = toggle_row + 1

    if hist_view:
        tape_top = 1
        tape_h = max(2, prompt_row - tape_top)
    else:
        tape_h = min(tape_preview, max(2, prompt_row - 1))
        tape_top = max(1, prompt_row - tape_h)
    tape_bottom = tape_top + tape_h

    # Header + close button. Clear the row first so a prior "]" cannot ghost.
    title = " hyprmath "
    mode = " HIST " if hist_view else f" {PAD_LABELS.get(state.pad_mode, state.pad_mode).upper()[:4]} "
    mem = f" M={format_number(state.ctx.memory)} " if state.ctx.memory is not None else ""
    angle = f" {state.ctx.angle.upper()} "
    close_label = "[x]"
    # Keep one blank column after [x] (and avoid the often-unwritable final cell).
    close_x = max(0, width - len(close_label) - 2)
    left = f"{title}{mode}{angle}{mem}"[:close_x].ljust(close_x)
    try:
        stdscr.move(0, 0)
        stdscr.clrtoeol()
        stdscr.attron(curses.color_pair(2) | curses.A_BOLD)
        if close_x > 0:
            stdscr.addstr(0, 0, left)
        stdscr.attroff(curses.color_pair(2) | curses.A_BOLD)
        stdscr.attron(curses.color_pair(1) | curses.A_BOLD)
        stdscr.addstr(0, close_x, close_label)
        stdscr.attroff(curses.color_pair(1) | curses.A_BOLD)
        state.hits.append(Hit(0, close_x, 1, close_x + len(close_label), "quit"))
    except curses.error:
        pass

    lines: list[tuple[str, int, int | None]] = []  # text, color, hist index
    for index, (expr, result) in enumerate(state.history):
        lines.append((f"  {expr}", 3, index))
        lines.append((f"    = {result}", 1, index))
    if not lines:
        empty = (
            "  history is empty — switch to Standard/Scientific to calculate"
            if hist_view
            else "  type or tap buttons — Enter / = to evaluate"
        )
        lines.append((empty, 4, None))

    if hist_view and state.history:
        if state.hist_sel is None:
            state.hist_sel = len(state.history) - 1
        state.hist_sel = max(0, min(len(state.history) - 1, state.hist_sel))
        ensure_hist_sel_visible(state, tape_h)

    max_scroll = max(0, len(lines) - tape_h)
    state.scroll = max(0, min(state.scroll, max_scroll))
    if state.scroll == 0 and len(lines) > tape_h:
        view_start = len(lines) - tape_h
    else:
        view_start = max(0, len(lines) - tape_h - state.scroll)
    view = lines[view_start : view_start + tape_h]

    for offset, (text, color, hist_index) in enumerate(view):
        row = tape_top + offset
        if row >= tape_bottom or row >= prompt_row:
            break
        clipped = text[: width - 1]
        selected = hist_view and hist_index is not None and hist_index == state.hist_sel
        attr = curses.color_pair(color) | (curses.A_REVERSE | curses.A_BOLD if selected else 0)
        try:
            stdscr.attron(attr)
            stdscr.addstr(row, 0, clipped.ljust(width - 1))
            stdscr.attroff(attr)
        except curses.error:
            pass
        if hist_index is not None:
            state.hits.append(Hit(row, 0, row + 1, width - 1, f"hist:{hist_index}"))

    prompt = ("> " + state.input)[: width - 1]
    try:
        stdscr.attron(curses.color_pair(5) | curses.A_BOLD)
        stdscr.addstr(prompt_row, 0, prompt.ljust(width - 1))
        stdscr.attroff(curses.color_pair(5) | curses.A_BOLD)
    except curses.error:
        pass

    if state.error:
        status, color = state.error, 1
    else:
        status = state.status or "click pad · Tab mode · ? help · [x] quit"
        color = 4
    try:
        stdscr.attron(curses.color_pair(color))
        stdscr.addstr(status_row, 0, status[: width - 1].ljust(width - 1))
        stdscr.attroff(curses.color_pair(color))
    except curses.error:
        pass

    tabs = (
        ("[Standard]", "mode:std", 1),
        ("[Scientific]", "mode:sci", 14),
        ("[History]", "mode:hist", 29),
    )
    for label, op, x in tabs:
        active = (
            (op == "mode:std" and state.pad_mode == "std")
            or (op == "mode:sci" and state.pad_mode == "sci")
            or (op == "mode:hist" and state.pad_mode == "hist")
        )
        attr = curses.color_pair(2) | (curses.A_BOLD | curses.A_REVERSE if active else 0)
        try:
            stdscr.attron(attr)
            stdscr.addstr(toggle_row, x, label)
            stdscr.attroff(attr)
        except curses.error:
            pass
        state.hits.append(Hit(toggle_row, x, toggle_row + 1, x + len(label), op))

    if not hist_view and pad_h > 0 and pad_top + pad_h <= footer_top:
        draw_pad(stdscr, state, pad_top, 0, width - 1, pad_h)

    if state.show_help:
        help_top = height - len(HELP_LINES)
        for index, line in enumerate(HELP_LINES):
            row = help_top + index
            if 0 <= row < height:
                try:
                    stdscr.attron(curses.color_pair(3))
                    stdscr.addstr(row, 0, line[: width - 1].ljust(width - 1))
                    stdscr.attroff(curses.color_pair(3))
                except curses.error:
                    pass
    else:
        hint = "Tab views · History: Up/Down+Ctrl+Y copy · [x] close"
        try:
            stdscr.attron(curses.color_pair(4))
            stdscr.addstr(height - 1, 0, hint[: width - 1].ljust(width - 1))
            stdscr.attroff(curses.color_pair(4))
        except curses.error:
            pass

    try:
        stdscr.move(prompt_row, min(width - 2, 2 + state.cursor))
    except curses.error:
        pass
    stdscr.refresh()


def init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_RED, -1)       # errors / destructive
    curses.init_pair(2, curses.COLOR_CYAN, -1)      # header / fn
    curses.init_pair(3, curses.COLOR_YELLOW, -1)    # expressions / ops
    curses.init_pair(4, curses.COLOR_WHITE, -1)     # muted
    curses.init_pair(5, curses.COLOR_GREEN, -1)     # input / digits / =
    curses.init_pair(6, curses.COLOR_MAGENTA, -1)   # memory


def hit_test(state: AppState, y: int, x: int) -> str | None:
    for hit in state.hits:
        if hit.y0 <= y < hit.y1 and hit.x0 <= x < hit.x1:
            return hit.op
    return None


def handle_mouse(state: AppState) -> bool:
    try:
        _id, x, y, _z, bstate = curses.getmouse()
    except curses.error:
        return True
    if not (bstate & curses.BUTTON1_CLICKED or bstate & curses.BUTTON1_PRESSED):
        return True
    op = hit_test(state, y, x)
    if op:
        return apply_button(state, op)
    return True


def handle_key(state: AppState, key: int) -> bool:
    """Return False to quit."""
    if key in (3,):  # Ctrl+C
        return False

    if key == curses.KEY_MOUSE:
        return handle_mouse(state)

    if key == curses.KEY_RESIZE:
        return True

    if key == 9:  # Tab — cycle Standard → Scientific → History
        cycle_pad_mode(state)
        return True

    if key == curses.KEY_F2:
        state.ctx.angle = "deg"
        state.status = "angle=deg"
        return True
    if key == curses.KEY_F3:
        state.ctx.angle = "rad"
        state.status = "angle=rad"
        return True
    if key == curses.KEY_F4:
        state.ctx.angle = "grad"
        state.status = "angle=grad"
        return True

    if key == 19:  # Ctrl+S → MS
        return apply_button(state, "ms")
    if key == 18:  # Ctrl+R → MR
        return apply_button(state, "mr")
    if key == 16:  # Ctrl+P → M+
        return apply_button(state, "m+")
    if key == 17:  # Ctrl+Q → M-
        return apply_button(state, "m-")
    if key == 12:  # Ctrl+L → MC
        return apply_button(state, "mc")
    if key == 25:  # Ctrl+Y copy selection (History) or last answer
        text = None
        if state.pad_mode == "hist":
            text = selected_history_text(state)
        if not text:
            text = format_number(state.ctx.ans)
        if clipboard_copy(text):
            state.status = f"copied {text}"
        else:
            state.error = "wl-copy failed"
        return True
    if key == 22:  # Ctrl+V paste
        pasted = clipboard_paste()
        if not pasted:
            state.error = "clipboard empty"
            return True
        cleaned = "".join(ch for ch in pasted if ch.isprintable() and ch not in "\n\r\t")
        insert_text(state, cleaned)
        state.status = "pasted"
        return True

    if key in (curses.KEY_ENTER, 10, 13):
        if state.pad_mode == "hist" and state.hist_sel is not None and state.history:
            # Insert selected result into the input for reuse.
            _expr, result = state.history[state.hist_sel]
            set_input(state, result)
            state.status = "inserted selection"
            return True
        run_expression(state)
        return True

    if key == 27:  # Esc
        if state.input:
            set_input(state, "")
            state.status = "cleared entry"
        else:
            state.history.clear()
            state.ctx.ans = 0.0
            state.hist_sel = None
            state.status = "cleared all"
            state.scroll = 0
        state.error = ""
        state.show_help = False
        return True

    if key == curses.KEY_BACKSPACE or key in (127, 8):
        return apply_button(state, "del")

    if key == curses.KEY_DC:
        if state.cursor < len(state.input):
            state.held_result = False
            state.input = state.input[: state.cursor] + state.input[state.cursor + 1 :]
            state.recall_index = None
            state.error = ""
        return True

    if key == curses.KEY_LEFT:
        state.cursor = max(0, state.cursor - 1)
        if state.cursor != len(state.input):
            state.held_result = False
        return True
    if key == curses.KEY_RIGHT:
        state.cursor = min(len(state.input), state.cursor + 1)
        if state.cursor != len(state.input):
            state.held_result = False
        return True
    if key == curses.KEY_HOME:
        state.cursor = 0
        if state.input:
            state.held_result = False
        return True
    if key == curses.KEY_END:
        state.cursor = len(state.input)
        return True

    if key == curses.KEY_UP:
        if state.pad_mode == "hist" and state.history:
            if state.hist_sel is None:
                state.hist_sel = len(state.history) - 1
            else:
                state.hist_sel = max(0, state.hist_sel - 1)
            state.status = f"selected #{state.hist_sel + 1} — Ctrl+Y copy"
            return True
        recall(state, -1)
        return True
    if key == curses.KEY_DOWN:
        if state.pad_mode == "hist" and state.history:
            if state.hist_sel is None:
                state.hist_sel = 0
            else:
                state.hist_sel = min(len(state.history) - 1, state.hist_sel + 1)
            state.status = f"selected #{state.hist_sel + 1} — Ctrl+Y copy"
            return True
        recall(state, 1)
        return True

    if key == curses.KEY_PPAGE:
        state.scroll += 5
        return True
    if key == curses.KEY_NPAGE:
        state.scroll = max(0, state.scroll - 5)
        return True

    if 32 <= key <= 126:
        ch = chr(key)
        # A held result is not an in-progress expression; q and ? still work.
        idle = not state.input or state.held_result
        if ch in {"q", "Q"} and idle:
            return False
        if ch == "?" and idle:
            state.show_help = not state.show_help
            state.status = "help" if state.show_help else ""
            return True
        # Keyboard "=" matches the pad "=" button (evaluate), not a literal insert.
        if ch == "=":
            run_expression(state)
            return True
        insert_text(state, ch)
        return True

    return True


def seed_demo_state(state: AppState) -> None:
    """Populate a short tape for README / promo screenshots."""
    demos = ("200-10%", "12+8", "sqrt(144)", "5*9")
    for expr in demos:
        set_input(state, expr)
        run_expression(state)
    # Screenshot tape only — don't leave the last result sitting in the entry.
    set_input(state, "")
    state.status = "= 45"
    state.error = ""


def curses_main(stdscr: curses.window, *, demo: bool = False) -> None:
    curses.curs_set(0 if demo else 1)
    stdscr.keypad(True)
    stdscr.timeout(-1)
    # Enable mouse clicks for the pad (terminals that support it, e.g. kitty).
    curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
    curses.mouseinterval(0)
    init_colors()
    state = AppState()
    state.status = "ready"
    if demo:
        seed_demo_state(state)

    while True:
        draw(stdscr, state)
        try:
            key = stdscr.getch()
        except KeyboardInterrupt:
            break
        if key == -1:
            continue
        try:
            if not handle_key(state, key):
                break
        except SystemExit:
            break


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["-h"], ["--help"]):
        print("hyprmath — terminal calculator tape")
        print("Usage: hyprmath")
        print("       hyprmath -e '2+2'     evaluate once and print")
        print("       hyprmath --demo       seed sample tape (screenshot helper)")
        print("       hyprmath --version")
        return 0
    if argv in (["-v"], ["--version"]):
        from . import __version__

        print(__version__)
        return 0
    if len(argv) >= 2 and argv[0] in {"-e", "--eval"}:
        ctx = EvalContext()
        evaluator = Evaluator(ctx)
        try:
            value = evaluator.evaluate(argv[1])
        except CalcError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(format_number(value))
        return 0
    demo = argv == ["--demo"]
    if argv and not demo:
        print("unknown arguments; try hyprmath --help", file=sys.stderr)
        return 2

    try:
        curses.wrapper(lambda stdscr: curses_main(stdscr, demo=demo))
    except KeyboardInterrupt:
        pass
    return 0
