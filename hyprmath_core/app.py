"""Curses TUI for hyprmath — expression tape with history, memory, and angle mode."""

from __future__ import annotations

import curses
import subprocess
import sys
from dataclasses import dataclass, field

from .evaluate import CalcError, EvalContext, Evaluator, format_number


HELP_LINES = (
    "Enter evaluate   Up/Down recall   Esc clear entry / clear all",
    "Ctrl+Y copy result   Ctrl+V paste   F2 deg  F3 rad  F4 grad",
    "Memory: Ctrl+S store  Ctrl+R recall  Ctrl+P M+  Ctrl+Q M-  Ctrl+L clear",
    "Commands: help  clear  deg|rad|grad  ms|mr|m+|m-|mc   Quit: q or Ctrl+C",
)


@dataclass
class AppState:
    ctx: EvalContext = field(default_factory=EvalContext)
    history: list[tuple[str, str]] = field(default_factory=list)  # (expr, result_text)
    input: str = ""
    cursor: int = 0
    status: str = ""
    error: str = ""
    show_help: bool = False
    recall_index: int | None = None
    scroll: int = 0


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


def insert_text(state: AppState, text: str) -> None:
    state.input = state.input[: state.cursor] + text + state.input[state.cursor :]
    state.cursor += len(text)
    state.recall_index = None
    state.error = ""


def set_input(state: AppState, text: str) -> None:
    state.input = text
    state.cursor = len(text)
    state.error = ""


def run_expression(state: AppState) -> None:
    text = state.input.strip()
    if not text:
        return
    lower = text.lower()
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
    set_input(state, "")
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


def draw(stdscr: curses.window, state: AppState) -> None:
    stdscr.erase()
    height, width = stdscr.getmaxyx()
    if height < 6 or width < 20:
        try:
            stdscr.addstr(0, 0, "resize")
        except curses.error:
            pass
        stdscr.refresh()
        return

    title = " hyprmath "
    mem = ""
    if state.ctx.memory is not None:
        mem = f" M={format_number(state.ctx.memory)} "
    angle = f" {state.ctx.angle.upper()} "
    header = f"{title}{angle}{mem}".ljust(width)[:width]
    try:
        stdscr.attron(curses.color_pair(2) | curses.A_BOLD)
        stdscr.addstr(0, 0, header)
        stdscr.attroff(curses.color_pair(2) | curses.A_BOLD)
    except curses.error:
        pass

    footer_rows = 2
    if state.show_help:
        footer_rows = 2 + len(HELP_LINES)
    tape_top = 1
    tape_bottom = height - footer_rows - 2
    if tape_bottom <= tape_top:
        tape_bottom = tape_top + 1

    tape_height = max(1, tape_bottom - tape_top)
    lines: list[tuple[str, int]] = []
    for expr, result in state.history:
        lines.append((f"  {expr}", 3))
        lines.append((f"    = {result}", 1))
    if not lines:
        lines.append(("  type an expression and press Enter", 4))

    max_scroll = max(0, len(lines) - tape_height)
    state.scroll = max(0, min(state.scroll, max_scroll))
    # Keep newest visible by default
    if state.scroll == 0 and len(lines) > tape_height:
        view_start = len(lines) - tape_height
    else:
        view_start = max(0, len(lines) - tape_height - state.scroll)
    view = lines[view_start : view_start + tape_height]

    for offset, (text, color) in enumerate(view):
        row = tape_top + offset
        clipped = text[: width - 1]
        try:
            stdscr.attron(curses.color_pair(color))
            stdscr.addstr(row, 0, clipped.ljust(width - 1))
            stdscr.attroff(curses.color_pair(color))
        except curses.error:
            pass

    prompt_row = height - footer_rows - 1
    prompt = "> " + state.input
    prompt = prompt[: width - 1]
    try:
        stdscr.attron(curses.color_pair(5) | curses.A_BOLD)
        stdscr.addstr(prompt_row, 0, prompt.ljust(width - 1))
        stdscr.attroff(curses.color_pair(5) | curses.A_BOLD)
        cursor_x = min(width - 2, 2 + state.cursor)
        stdscr.move(prompt_row, cursor_x)
    except curses.error:
        pass

    status_row = height - footer_rows
    if state.error:
        status = state.error
        color = 1
    else:
        status = state.status or "Enter evaluate · ? help · q quit"
        color = 4
    try:
        stdscr.attron(curses.color_pair(color))
        stdscr.addstr(status_row, 0, status[: width - 1].ljust(width - 1))
        stdscr.attroff(curses.color_pair(color))
    except curses.error:
        pass

    if state.show_help:
        for index, line in enumerate(HELP_LINES):
            row = status_row + 1 + index
            if row >= height:
                break
            try:
                stdscr.attron(curses.color_pair(3))
                stdscr.addstr(row, 0, line[: width - 1].ljust(width - 1))
                stdscr.attroff(curses.color_pair(3))
            except curses.error:
                pass
    else:
        hint = "F2/F3/F4 angle · Ctrl+Y copy · Esc clear"
        try:
            stdscr.attron(curses.color_pair(4))
            stdscr.addstr(height - 1, 0, hint[: width - 1].ljust(width - 1))
            stdscr.attroff(curses.color_pair(4))
        except curses.error:
            pass

    stdscr.refresh()


def init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    # Indexed ANSI colors so kitty theme palettes apply.
    curses.init_pair(1, curses.COLOR_RED, -1)       # errors / result accent
    curses.init_pair(2, curses.COLOR_CYAN, -1)      # header
    curses.init_pair(3, curses.COLOR_YELLOW, -1)    # expressions / help
    curses.init_pair(4, curses.COLOR_WHITE, -1)     # muted / hints
    curses.init_pair(5, curses.COLOR_GREEN, -1)     # input


def handle_key(state: AppState, key: int) -> bool:
    """Return False to quit."""
    if key in (3,):  # Ctrl+C
        return False
    if key in (17,):  # Ctrl+Q used for M-; quit only on bare q when empty handled below
        pass

    if key == curses.KEY_RESIZE:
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
        state.ctx.memory = state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if key == 18:  # Ctrl+R → MR into input
        if state.ctx.memory is None:
            state.error = "memory empty"
        else:
            insert_text(state, format_number(state.ctx.memory))
            state.status = "recalled"
        return True
    if key == 16:  # Ctrl+P → M+
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory += state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if key == 17:  # Ctrl+Q → M-
        if state.ctx.memory is None:
            state.ctx.memory = 0.0
        state.ctx.memory -= state.ctx.ans
        state.status = f"M={format_number(state.ctx.memory)}"
        return True
    if key == 12:  # Ctrl+L → MC
        state.ctx.memory = None
        state.status = "memory cleared"
        return True
    if key == 25:  # Ctrl+Y copy last result / ans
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
        run_expression(state)
        return True

    if key == 27:  # Esc
        if state.input:
            set_input(state, "")
            state.status = "cleared entry"
        else:
            state.history.clear()
            state.ctx.ans = 0.0
            state.status = "cleared all"
            state.scroll = 0
        state.error = ""
        state.show_help = False
        return True

    if key == curses.KEY_BACKSPACE or key in (127, 8):
        if state.cursor > 0:
            state.input = state.input[: state.cursor - 1] + state.input[state.cursor :]
            state.cursor -= 1
            state.recall_index = None
            state.error = ""
        return True

    if key == curses.KEY_DC:
        if state.cursor < len(state.input):
            state.input = state.input[: state.cursor] + state.input[state.cursor + 1 :]
            state.recall_index = None
            state.error = ""
        return True

    if key == curses.KEY_LEFT:
        state.cursor = max(0, state.cursor - 1)
        return True
    if key == curses.KEY_RIGHT:
        state.cursor = min(len(state.input), state.cursor + 1)
        return True
    if key == curses.KEY_HOME:
        state.cursor = 0
        return True
    if key == curses.KEY_END:
        state.cursor = len(state.input)
        return True

    if key == curses.KEY_UP:
        recall(state, -1)
        return True
    if key == curses.KEY_DOWN:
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
        if ch in {"q", "Q"} and not state.input:
            return False
        if ch == "?" and not state.input:
            state.show_help = not state.show_help
            state.status = "help" if state.show_help else ""
            return True
        insert_text(state, ch)
        return True

    return True


def curses_main(stdscr: curses.window) -> None:
    curses.curs_set(1)
    stdscr.keypad(True)
    stdscr.timeout(-1)
    init_colors()
    state = AppState()
    state.status = "ready"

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
    if argv:
        print("unknown arguments; try hyprmath --help", file=sys.stderr)
        return 2

    try:
        curses.wrapper(curses_main)
    except KeyboardInterrupt:
        pass
    return 0
