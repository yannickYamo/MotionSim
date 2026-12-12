"""What a core loses for the flux it really carries: the improved generalised Steinmetz
equation (Venkatachalam, Sullivan, Abdallah and Tacca, 2002), which reads the material's
Steinmetz figures for a sine and gives the loss for any waveform by how fast the flux moves
at each instant:

    P = (1/T) ∫ k_i |dB/dt|^α (ΔB)^(β−α) dt,    k_i = k / ((2π)^(α−1) ∫₀^2π |cos θ|^α 2^(β−α) dθ)

For a sine it is Steinmetz's law itself; for a triangle of duty D it is
k_i ΔB^β f^α (D^(1−α) + (1−D)^(1−α)). The flux here is piecewise linear with one loop a
period (a ripple, a bridge's square voltage), so the integral is a sum over its pieces.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from motionsim.power.magnetics.materials import Material


@lru_cache(maxsize=64)
def k_i(k: float, alpha: float, beta: float) -> float:
    """The equation's own constant from Steinmetz's three."""
    # ∫₀^2π |cos θ|^α dθ = 2 √π Γ((α+1)/2) / Γ(α/2 + 1)
    cos_alpha = 2 * math.sqrt(math.pi) * math.gamma((alpha + 1) / 2) / math.gamma(alpha / 2 + 1)
    return k / ((2 * math.pi) ** (alpha - 1) * cos_alpha * 2 ** (beta - alpha))


def sine(material: Material, f: float, b_peak: float) -> float:
    """W/m³ for a sine of peak b_peak, T, at f, Hz: Steinmetz's law."""
    return material.k * f**material.alpha * abs(b_peak) ** material.beta


def pieces(material: Material, f: float, swing: float, shares: tuple[float, ...]) -> float:
    """W/m³ for a flux that goes up by `swing`, T peak to peak, and back down once a period, in
    straight pieces: `shares` are the parts of the period each piece takes and they alternate
    up and down, each covering the whole swing (two pieces: a triangle; a piece of nought
    slope is left out, its share simply missing from the sum)."""
    if swing <= 0 or f <= 0:
        return 0.0
    a, b = material.alpha, material.beta
    moved = sum((swing * f / s) ** a * (s / f) for s in shares if s > 0) * f
    return k_i(material.k, a, b) * swing ** (b - a) * moved


def triangle(material: Material, f: float, swing: float, duty: float = 0.5) -> float:
    """W/m³ for a triangle: up for `duty` of the period, down for the rest."""
    duty = min(max(duty, 1e-6), 1 - 1e-6)
    return pieces(material, f, swing, (duty, 1 - duty))


def wave(material: Material, f: float, flux: np.ndarray) -> float:
    """W/m³ for a flux given by its samples over one period, T, evenly spaced: the equation's
    integral as a sum over the samples, for a waveform with one loop a period."""
    swing = float(flux.max() - flux.min())
    if swing <= 0 or f <= 0:
        return 0.0
    a, b = material.alpha, material.beta
    rate = np.abs(np.diff(flux, append=flux[:1])) * len(flux) * f  # T/s between samples
    return k_i(material.k, a, b) * swing ** (b - a) * float((rate**a).mean())
