# hyprmath

Terminal calculator for Hyprland desktops — expression tape on top, clickable Standard / Scientific pad below (caltui-style buttons, with history and themed ANSI colors).

![hyprmath Standard view](docs/hyprmath-standard.png)

## Install

```bash
git clone --branch v0.2.0 --depth 1 https://github.com/Jmartgraphix/hyprmath.git ~/.local/share/hyprluggage/hyprmath
ln -sf ~/.local/share/hyprluggage/hyprmath/hyprmath ~/.local/bin/hyprmath
```

Requires Python 3.10+ and a terminal. Copy/paste uses `wl-copy` / `wl-paste` when available. Mouse clicks need a terminal that reports them (kitty does).

## Usage

```bash
hyprmath              # interactive tape + pad (curses)
hyprmath -e '2+2'     # one-shot
```

In the TUI:

| Key / command | Action |
|---|---|
| Mouse click | Press a pad button / History line / `[x]` close |
| Tab | Cycle Standard / Scientific / History |
| Enter or `=` | Evaluate (History: insert selected result) |
| Up / Down | Recall history (History tab: move selection) |
| PgUp / PgDn | Scroll the tape |
| Esc | Clear entry, or clear all when empty |
| Ctrl+Y | Copy selection (History) or last answer |
| Ctrl+V | Paste |
| F2 / F3 / F4 | Degrees / radians / gradians |
| Ctrl+S / R / P / Q / L | Memory store / recall / M+ / M− / clear |
| `ms` `mr` `m+` `m-` `mc` | Same memory ops as commands |
| `deg` `rad` `grad` | Angle mode |
| `ans` | Previous result in an expression |
| `?` / `help` | Toggle help |
| `q` | Quit (when input is empty) |

Pad buttons insert into the expression line (or run memory / clear / unary wrap). Unary keys like `x²` and `√` wrap the current entry (or `ans`) and evaluate.

## Math

**Standard**

- `+ − × ÷`, parentheses, negate
- `sqr(x)`, `sqrt(x)`, `recip(x)` / `inv(x)`
- Desktop percent: `200-10%` → `180`, `50+10%` → `55`, `50*10%` → `5`
- Memory and session history

**Scientific**

- `sin` `cos` `tan` and inverses / hyperbolics
- `ln` `log` (base 10, or `log(x, base)`)
- Powers (`^` or `**`), `cbrt`, `root(x, n)`
- `fact` / `factorial`, `abs`, `floor`, `ceil`
- Constants `pi` and `e`
- `mod(a, b)` (bare `%` is percent, not remainder)

Colors use the terminal ANSI palette, so theme switches that recolor your terminal recolor hyprmath automatically.

## License

MIT
