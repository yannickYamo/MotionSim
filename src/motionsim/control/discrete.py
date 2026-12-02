"""A current regulator designed in discrete time, for a motor that turns through a large
angle in one sampling period.

The usual regulator is designed as if time were continuous: a PI on each axis, the coupling
between the axes fed forward from the measured currents, and the angle advanced by a period
and a half for the delay. That holds while the rotor turns a few degrees a period. At a
carrier ratio of ten the rotor turns 36° a period: the coupling fed forward is a period
late, the pole the PI was meant to cancel has moved off the real axis, and the loop that had
a phase margin of 60° at standstill oscillates.

Seen from the rotor, with the voltage held through each period in the stator's frame and
asked one period before it is applied, the winding is, as one complex equation,

    i[k+1] = p · i[k] + b · v[k−1] − (back-EMF),   p = a · e^(−jω·Ts),  a = e^(−R·Ts/L),  b = (1 − a)/R

where v is the voltage asked in the rotor's frame and turned to the stator's at the angle the
rotor will have at the END of the period it is applied through (an advance of two periods
with the delay, one without). The regulator cancels the complex pole p exactly and leaves an
integrator:

    C(z) = (K/b) · (z − p)/(z − 1)   so that   L(z) = K / (z·(z − 1))

whose closed loop, z² − z + K, does not depend on the speed at all. For a motor whose two
axes differ, p and b are 2×2 matrices on (d, q), Φ and Γ of plant.winding_period, and the
regulator is the same with Γ⁻¹ for 1/b: u[k] = u[k−1] + K·Γ⁻¹·(e[k] − Φ·e[k−1]). The error's
part the pole leaves, w[k] = e[k] − Φ·e[k−1], then runs w[k+1] − w[k] + K·w[k−1] = 0 on both
axes at once: the same closed loop, exact for either motor.
"""

from __future__ import annotations

import math

from motionsim.control import cx
from motionsim.control.blocks import Block, Param, Port, register
from motionsim.control.plant import Matrix, Period, held_voltage, winding_period


@register
class CurrentDiscrete(Block):
    kind = "current_discrete_dq"
    role = "inner_regulator"
    title = "Current regulator (discrete-time, complex vector)"
    summary = (
        "A current regulator designed at the sampling rate on the winding's exact model, delay included. It "
        "cancels the winding's pole at any speed, so the loop holds up even at low carrier ratios. It trusts "
        "L and R."
    )
    definition = (
        "A current regulator designed directly at the sampling rate on the exact model of the winding seen "
        "from the turning rotor, with the period of delay in it: it cancels the winding's complex pole "
        "a·e^(−jωTs), whatever the speed, and leaves an integrator, so the closed loop z² − z + K is the "
        "same at a carrier ratio of 6 as at standstill. A drop-in for the PI regulator; the inverse Park "
        "transform after it advances the angle by 2 periods with the delay (1 without) in place of 1.5. K "
        "= 0.25 puts both poles at z = 0.5 (no overshoot); up to 0.5 is faster with a little overshoot, and "
        "at 1 the loop is on the edge. Exact with saliency too: the pole and gain are the winding's 2×2 "
        "matrices through a held period. It trusts L and R: wrong figures bring the coupling back."
    )
    math = (
        r"i_{dq}[k+1] = a\,e^{-j\omega T_s}\,i_{dq}[k] + b\,v_{dq}[k-1] - e,\quad a = e^{-R T_s/L},\ b = \frac{1-a}{R}",
        r"C(z) = \frac{K}{b}\,\frac{z - a\,e^{-j\omega T_s}}{z - 1}",
        r"u[k] = u[k-1] + \frac{K}{b}\left(\epsilon[k] - a\,e^{-j\omega T_s}\,\epsilon[k-1]\right),\quad \epsilon = i^* - i",
        r"v_{dq} = u + j\omega\psi\,\frac{1 - a\,e^{-j\omega T_s}}{b\,(R + j\omega L)}",
        r"L(z) = \frac{K}{z\,(z-1)},\qquad z^2 - z + K = 0",
    )
    inputs = (
        Port("id_ref", "A", "d-axis current reference"),
        Port("iq_ref", "A", "q-axis current reference"),
        Port("i_d", "A", "d-axis current as measured"),
        Port("i_q", "A", "q-axis current as measured"),
        Port("omega_e", "rad/s", "electrical speed"),
        Port("v_dc", "V", "DC voltage"),
    )
    outputs = (
        Port("v_d", "V", "d-axis voltage asked for"),
        Port("v_q", "V", "q-axis voltage asked for"),
        Port("err_d", "A", "d-axis current error"),
        Port("err_q", "A", "q-axis current error"),
        Port("limited", "", "1 while the voltage limit holds"),
        Port("int_d", "V", "d axis, the regulator's own part: what its integrator holds"),
        Port("int_q", "V", "q axis, the regulator's own part"),
        Port("ff_d", "V", "d axis, the back-EMF fed forward"),
        Port("ff_q", "V", "q axis, the back-EMF fed forward"),
    )
    params = (
        Param("gain", "", 0.25, "K: the loop gain; the closed loop is z² − z + K", 0.001, 1.0),
        Param("bemf_feedforward", "", True, "feed the back-EMF forward, through the same exact model"),
        Param("voltage_share", "", 1.0, "share of the modulation's linear range the voltage is held to", 0.1, 1.5),
    )
    linear = True
    loop = "current"

    def setup(self) -> None:
        self._reach = float(self.p["voltage_share"] * self.ctx.pwm.max_modulation_index * 0.5)

    def _winding(self, inductance: float) -> tuple[float, float]:
        c = self.ctx
        if c.rs <= 0:
            return 1.0, c.ts / inductance
        keep = math.exp(-c.rs * c.ts / inductance)
        return keep, (1.0 - keep) / c.rs

    def reset(self) -> None:
        self._u = (0.0, 0.0)
        self._before = (0.0, 0.0)
        self._start: complex | None = None
        self._period: tuple[float, Period, Matrix] | None = None

    def _matrices(self, w: float) -> tuple[Period, Matrix]:
        """The winding's Φ, Γ, E at a speed, and Γ⁻¹: worked out again only when the speed moves."""
        if self._period is None or self._period[0] != w:
            c = self.ctx
            found = winding_period(c.rs, c.ld, c.lq, c.ts, w)
            g = found[1]
            det = g[0] * g[3] - g[1] * g[2]
            self._period = (w, found, (g[3] / det, -g[1] / det, -g[2] / det, g[0] / det))
        return self._period[1], self._period[2]

    def warm(self, settled: dict[str, float]) -> None:
        if "v_d" in settled and "v_q" in settled:
            self._start = complex(settled["v_d"], settled["v_q"])

    def step(self, t: float, *inputs: float) -> tuple[float, ...]:
        # Each step one rounding, in the order of the exported C (codegen/emitters.py).
        id_ref, iq_ref, i_d, i_q, w, v_dc = inputs
        c, k = self.ctx, self.p["gain"]
        (pole, gain, emf), inverse = self._matrices(w)
        error = (id_ref - i_d, iq_ref - i_q)
        # The error of the instant before, as the winding would have left it.
        b0, b1 = self._before
        gone = (pole[0] * b0 + pole[1] * b1, pole[2] * b0 + pole[3] * b1)
        # The voltage that holds the back-EMF off, through the same model: what the regulator's
        # own output would settle to with no current flowing.
        forward = (0.0, 0.0)
        if self.p["bemf_feedforward"] and w != 0.0:
            e0, e1 = emf[1] * (w * c.psi / c.lq), emf[3] * (w * c.psi / c.lq)
            forward = (inverse[0] * e0 + inverse[1] * e1, inverse[2] * e0 + inverse[3] * e1)
        held = self._u
        if self._start is not None:
            # A drive already running: the integrator holds what the settled voltage needs,
            # as a stage that holds its voltage through the period has to give it.
            start = held_voltage(c.rs, c.ld, c.lq, c.ts, w, self._start.real, self._start.imag)
            self._u, self._start = (start.real - forward[0], start.imag - forward[1]), None
            held = self._u
        else:
            x, y = error[0] - gone[0], error[1] - gone[1]
            u0, u1 = self._u
            self._u = (u0 + k * (inverse[0] * x + inverse[1] * y), u1 + k * (inverse[2] * x + inverse[3] * y))
        self._before = error
        v = (self._u[0] + forward[0], self._u[1] + forward[1])
        most, size = self._reach * v_dc, cx.size(v[0], v[1])
        limited = size > most
        if limited:
            # Held to the circle, and the regulator's memory with it: the integrator takes the
            # voltage really asked, and the error remembered is the one that would have asked
            # exactly that, so that the pole it cancels stays cancelled once the limit lets go.
            v = (v[0] * (most / size), v[1] * (most / size))
            self._u = (v[0] - forward[0], v[1] - forward[1])
            m0, m1 = self._u[0] - held[0], self._u[1] - held[1]
            self._before = ((gain[0] * m0 + gain[1] * m1) / k + gone[0], (gain[2] * m0 + gain[3] * m1) / k + gone[1])
        u = self._u
        return v[0], v[1], error[0], error[1], 1.0 if limited else 0.0, u[0], u[1], forward[0], forward[1]

    def transfer(self, axis: str = "q") -> tuple[list[float], list[float]] | None:
        """The regulator on one axis alone, as the linear analysis takes each axis (CONTROL.md)."""
        keep, gain = self._winding(self.ctx.ld if axis == "d" else self.ctx.lq)
        k = self.p["gain"]
        return [k / gain, -k * keep / gain], [1.0, -1.0]
