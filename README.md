# hyprmath

Terminal calculator tape for Hyprland desktops. Type expressions, keep a history, and copy results — Standard ability plus Scientific functions, comparable to the everyday Windows Calculator modes.

## Install

```bash
git clone --branch v0.1.0 --depth 1 https://github.com/Jmartgraphix/hyprmath.git ~/.local/share/hyprluggage/hyprmath
ln -sf ~/.local/share/hyprluggage/hyprmath/hyprmath ~/.local/bin/hyprmath
```

Requires Python 3.10+ and a terminal. Copy/paste uses `wl-copy` / `wl-paste` when available.

## Usage

```bash
hyprmath              # interactive tape (curses)
hyprmath -e '2+2'     # one-shot
```

In the TUI:

| Key / command | Action |
|---|---|
| Enter | Evaluate |
| Up / Down | Recall history |
| Esc | Clear entry, or clear all when empty |
| Ctrl+Y | Copy last answer (`wl-copy`) |
| Ctrl+V | Paste |
| F2 / F3 / F4 | Degrees / radians / gradians |
| Ctrl+S / R / P / Q / L | Memory store / recall / M+ / M− / clear |
| `ms` `mr` `m+` `m-` `mc` | Same memory ops as commands |
| `deg` `rad` `grad` | Angle mode |
| `ans` | Previous result in an expression |
| `mr` | Memory value in an expression |
| `?` / `help` | Toggle help |
| `q` | Quit (when input is empty) |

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
