"""The complex steps the exported blocks take, one rounding at a time."""

import math

from hypothesis import given
from hypothesis import strategies as st

from motionsim.control import cx

part = st.floats(min_value=-1e6, max_value=1e6, allow_nan=False).filter(lambda x: x == 0.0 or abs(x) > 1e-6)
number = st.builds(complex, part, part)


def close(a: complex, b: complex, scale: float) -> bool:
    return math.isclose(a.real, b.real, rel_tol=1e-12, abs_tol=1e-12 * scale) and math.isclose(
        a.imag, b.imag, rel_tol=1e-12, abs_tol=1e-12 * scale
    )


@given(number, number)
def test_the_product_is_the_complex_product(a: complex, b: complex) -> None:
    assert close(cx.mul(a, b), a * b, abs(a) * abs(b))
    # Each part a sum of the same two rounded terms, in either order.
    assert cx.mul(a, b) == cx.mul(b, a)


@given(number, number.filter(lambda z: z != 0))
def test_the_quotient_is_the_complex_quotient(a: complex, b: complex) -> None:
    assert close(cx.div(a, b), a / b, abs(a) / abs(b))


def test_a_quotient_by_nought_is_nought_as_in_the_exported_c() -> None:
    assert cx.div(complex(3.0, -4.0), 0j) == 0j


@given(part, part)
def test_a_length_is_the_system_s_hypot_and_the_true_length(x: float, y: float) -> None:
    assert cx.size(x, y) == abs(complex(x, y))
    assert math.isclose(cx.size(x, y), math.hypot(x, y), rel_tol=1e-15, abs_tol=1e-300)
