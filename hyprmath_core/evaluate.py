"""Safe expression evaluator with desktop-calculator percent and scientific functions."""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass
from typing import Callable

AngleMode = str  # "deg" | "rad" | "grad"


class CalcError(ValueError):
    """User-facing evaluation error."""


BINOPS: dict[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,  # only via mod() rewrite; bare % is percent
}

UNARYOPS: dict[type, Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _factorial(n: float) -> float:
    if not float(n).is_integer() or n < 0:
        raise CalcError("factorial needs a non-negative integer")
    if n > 170:
        raise CalcError("factorial too large")
    return float(math.factorial(int(n)))


def _log_base(x: float, base: float = 10.0) -> float:
    if x <= 0 or base <= 0 or base == 1:
        raise CalcError("invalid log")
    return math.log(x, base)


def _root(x: float, n: float = 2.0) -> float:
    if n == 0:
        raise CalcError("root degree cannot be zero")
    if x < 0 and float(n).is_integer() and int(n) % 2 == 0:
        raise CalcError("even root of negative")
    return math.copysign(abs(x) ** (1.0 / n), x) if x < 0 else x ** (1.0 / n)


def _recip(x: float) -> float:
    if x == 0:
        raise CalcError("division by zero")
    return 1.0 / x


@dataclass
class EvalContext:
    ans: float = 0.0
    memory: float | None = None
    angle: AngleMode = "deg"

    def to_radians(self, x: float) -> float:
        if self.angle == "rad":
            return x
        if self.angle == "grad":
            return x * math.pi / 200.0
        return math.radians(x)

    def from_radians(self, x: float) -> float:
        if self.angle == "rad":
            return x
        if self.angle == "grad":
            return x * 200.0 / math.pi
        return math.degrees(x)


def format_number(value: float) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CalcError("not a number")
    value = float(value)
    if not math.isfinite(value):
        raise CalcError("result is not finite")
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    text = format(value, ".12g")
    if "e" in text.lower():
        return text
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


# Rewrite × ÷ − and unicode operators, then percent postfix, then caret power.
_PRE_REPLACEMENTS = (
    ("×", "*"),
    ("÷", "/"),
    ("−", "-"),
    ("√", "sqrt"),
    ("π", "pi"),
    ("^", "**"),
)


def normalize_source(text: str) -> str:
    source = text.strip()
    for old, new in _PRE_REPLACEMENTS:
        source = source.replace(old, new)
    # Allow 2pi, 3ans, )sin → implicit multiply
    source = re.sub(r"(\d)(pi|e|ans|mr)\b", r"\1*\2", source, flags=re.I)
    source = re.sub(r"(\))(\d)", r"\1*\2", source)
    source = re.sub(r"(\d|\))(\()", r"\1*\2", source)
    source = re.sub(
        r"(\d|\))(sin|cos|tan|asin|acos|atan|sinh|cosh|tanh|"
        r"asinh|acosh|atanh|ln|log|sqrt|cbrt|abs|floor|ceil|fact|factorial|mod|root)\b",
        r"\1*\2",
        source,
        flags=re.I,
    )
    return source


def _rewrite_percent(source: str) -> str:
    """Turn desktop-style percent into explicit expressions.

    a + b%  → a + (a * b / 100)
    a - b%  → a - (a * b / 100)
    a * b%  → a * (b / 100)
    a / b%  → a / (b / 100)
    n%      → (n / 100) when not part of a +/− binary pair handled above
    """

    # Binary form with + or - : left (+|-) right%
    pattern_addsub = re.compile(
        r"(?P<left>(?:\([^()]*\)|[A-Za-z_][\w]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))"
        r"\s*(?P<op>[+\-])\s*"
        r"(?P<right>(?:\([^()]*\)|[A-Za-z_][\w]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))\s*%"
    )
    # Binary form with * or / 
    pattern_muldiv = re.compile(
        r"(?P<left>(?:\([^()]*\)|[A-Za-z_][\w]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))"
        r"\s*(?P<op>[*/])\s*"
        r"(?P<right>(?:\([^()]*\)|[A-Za-z_][\w]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))\s*%"
    )

    previous = None
    while previous != source:
        previous = source
        source = pattern_addsub.sub(
            lambda m: f"({m.group('left')}{m.group('op')}({m.group('left')}*{m.group('right')}/100))",
            source,
        )
        source = pattern_muldiv.sub(
            lambda m: f"({m.group('left')}{m.group('op')}({m.group('right')}/100))",
            source,
        )

    # Remaining bare postfix percent: n% → (n/100)
    source = re.sub(
        r"(?P<n>(?:\([^()]*\)|[A-Za-z_][\w]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))\s*%",
        r"(\g<n>/100)",
        source,
    )
    return source


class Evaluator:
    def __init__(self, ctx: EvalContext):
        self.ctx = ctx
        self.functions: dict[str, Callable[..., float]] = {
            "sin": lambda x: math.sin(self.ctx.to_radians(x)),
            "cos": lambda x: math.cos(self.ctx.to_radians(x)),
            "tan": lambda x: math.tan(self.ctx.to_radians(x)),
            "asin": lambda x: self.ctx.from_radians(math.asin(x)),
            "acos": lambda x: self.ctx.from_radians(math.acos(x)),
            "atan": lambda x: self.ctx.from_radians(math.atan(x)),
            "sinh": math.sinh,
            "cosh": math.cosh,
            "tanh": math.tanh,
            "asinh": math.asinh,
            "acosh": math.acosh,
            "atanh": math.atanh,
            "ln": math.log,
            "log": _log_base,
            "sqrt": math.sqrt,
            "cbrt": lambda x: _root(x, 3),
            "root": _root,
            "abs": abs,
            "floor": math.floor,
            "ceil": math.ceil,
            "fact": _factorial,
            "factorial": _factorial,
            "mod": operator.mod,
            "sqr": lambda x: x * x,
            "sq": lambda x: x * x,
            "recip": _recip,
            "inv": _recip,
        }
        self.constants: dict[str, float] = {
            "pi": math.pi,
            "e": math.e,
            "ans": 0.0,
            "mr": 0.0,
        }

    def evaluate(self, text: str) -> float:
        source = normalize_source(text)
        if not source:
            raise CalcError("empty expression")
        source = _rewrite_percent(source)
        # Ban remainder operator; percent already rewritten
        if "%" in source:
            raise CalcError("unexpected %")
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError as exc:
            raise CalcError("can't parse expression") from exc
        self.constants["ans"] = self.ctx.ans
        self.constants["mr"] = 0.0 if self.ctx.memory is None else self.ctx.memory
        value = self._eval(tree.body)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CalcError("not a number")
        value = float(value)
        if not math.isfinite(value):
            raise CalcError("result is not finite")
        return value

    def _eval(self, node: ast.AST) -> float:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return float(node.value)
            raise CalcError("invalid constant")

        if isinstance(node, ast.Name):
            key = node.id.lower()
            if key in self.constants:
                return float(self.constants[key])
            raise CalcError(f"unknown name: {node.id}")

        if isinstance(node, ast.UnaryOp) and type(node.op) in UNARYOPS:
            return float(UNARYOPS[type(node.op)](self._eval(node.operand)))

        if isinstance(node, ast.BinOp) and type(node.op) in BINOPS:
            left = self._eval(node.left)
            right = self._eval(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise CalcError("division by zero")
            if isinstance(node.op, ast.Pow):
                if abs(right) > 10000:
                    raise CalcError("exponent too large")
                try:
                    return float(BINOPS[type(node.op)](left, right))
                except ValueError as exc:
                    raise CalcError("invalid power") from exc
            try:
                return float(BINOPS[type(node.op)](left, right))
            except ZeroDivisionError as exc:
                raise CalcError("division by zero") from exc

        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise CalcError("invalid call")
            name = node.func.id.lower()
            if name not in self.functions:
                raise CalcError(f"unknown function: {node.func.id}")
            if node.keywords:
                raise CalcError("keyword arguments not allowed")
            args = [self._eval(arg) for arg in node.args]
            try:
                result = self.functions[name](*args)
            except TypeError as exc:
                raise CalcError(f"bad arguments for {name}") from exc
            except ValueError as exc:
                raise CalcError(str(exc) or f"domain error in {name}") from exc
            except OverflowError as exc:
                raise CalcError("overflow") from exc
            return float(result)

        if isinstance(node, ast.Expression):
            return self._eval(node.body)

        raise CalcError("unsupported expression")
