"""Complex products and quotients worked out one rounding at a time.

The blocks a C export replays work in complex numbers. Python's own complex product and
quotient are C code inside the interpreter, and a compiler may fuse their multiply-adds into
one rounding (Apple's does, on its own chips); the exported C is built with that fusing off.
The two then part in the last bits, and a regulator that closes a loop inside the controller
grows that apart over a run. Worked out here in Python floats, each step is rounded on its own
on every machine, as the exported C rounds it: the same arithmetic as `ms_cx_mul` and
`ms_cx_div` in `codegen/c/runtime.c`, in the same order.

A product by a real number needs nothing of this: its other half is an exact nought, so a fused
and an unfused multiply-add round it the same.

The length of a vector is the same kind of thing: `math.hypot` is CPython's own algorithm, the C
calls the system's `hypot`, and the two can part in the last bit (Apple's does); `size` calls the
system's, as the C does.
"""

from __future__ import annotations


def mul(a: complex, b: complex) -> complex:
    """a·b, as `ms_cx_mul`."""
    return complex(a.real * b.real - a.imag * b.imag, a.real * b.imag + a.imag * b.real)


def size(x: float, y: float) -> float:
    """The length of (x, y) by the system's `hypot`, as `MS_HYPOT` and `ms_cx_abs` take it."""
    return abs(complex(x, y))


def div(a: complex, b: complex) -> complex:
    """a/b, as `ms_cx_div` (and Python's own quotient): scaled by the larger part of b. A
    quotient by nought is nought here, as in the C; the callers never divide by one."""
    if abs(b.real) >= abs(b.imag):
        if b.real == 0.0:
            return 0j
        ratio = b.imag / b.real
        denom = b.real + b.imag * ratio
        return complex((a.real + a.imag * ratio) / denom, (a.imag - a.real * ratio) / denom)
    ratio = b.real / b.imag
    denom = b.real * ratio + b.imag
    return complex((a.real * ratio + a.imag) / denom, (a.imag * ratio - a.real) / denom)
