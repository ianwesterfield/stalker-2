"""Replay UE 5.5's Panini "resolution screen percentage" in the engine's own single precision.

usage: panini_resolution_scale.py [width height weight]

With r.LensDistortion.Panini.D above 0.01 the engine works out how much the Panini pass magnifies
the middle of a view by pushing a point 10 / width off-centre back through the Panini formula
(FPaniniProjectionConfig::GenerateLUTPasses). For a narrow view the point's angle is so small
that 1 - cos^2 is exactly zero in single precision, the point lands on the centre, and the
division that follows gives infinity. The render scale is then multiplied by
(scale - 1) * r.LensDistortion.AffectScreenPercentage + 1, and with that cvar at its default 0,
infinity times zero is not a number. This follows the compiled code step by step.
"""

import math
import sys

import numpy as np

F = np.float32
ONE, MINUS_ONE, MINUS_FOUR, TEN = F(1), F(-1), F(-4), F(10)


def resolution_scale(fov: float, width: int, height: int, weight: float, vertical: float = 0.0) -> float:
    """The scale for a view of the given horizontal field of view, in degrees."""
    weight, vertical = F(weight), F(vertical)
    half = math.radians(fov / 2)
    tan_x = np.tan(F(half))
    tan_y = np.tan(F(math.atan(math.tan(half) * height / width)))
    sin_phi = (ONE / np.sqrt(tan_x * tan_x + ONE)) * tan_x
    cos_phi = np.sqrt(ONE - sin_phi * sin_phi)
    width_fit = tan_x / (sin_phi * ((weight + ONE) / (cos_phi + weight)))
    step_x, step_y = TEN / F(width), TEN / F(height)
    p = (step_x * tan_x) * (ONE / width_fit)
    q = (step_y * tan_y) * (ONE / width_fit)
    plus = weight + ONE
    square = plus * plus
    a = (p * p) / square + ONE
    half_b = (-p) * (weight * p)
    b = (half_b + half_b) / square
    c = ((weight * p) * (weight * p)) / square + MINUS_ONE
    # Minus the cosine of the angle the point is seen at; exactly -1 once p is small enough.
    root = (-b - np.sqrt(b * b + MINUS_FOUR * a * c)) / (a + a)
    tangent = np.sqrt(ONE - root * root) / -root
    scale = (plus / (weight - root)) * (vertical * (MINUS_ONE / root + MINUS_ONE) + ONE)
    undistorted_y = ((q / scale) / (ONE / np.sqrt(tangent * tangent + ONE))) / tan_y

    with np.errstate(divide="ignore", invalid="ignore"):
        return float(max(step_x / (tangent / tan_x), step_y / undistorted_y))


def widest_broken_fov(width: int, height: int, weight: float) -> float:
    """The widest field of view, to a hundredth of a degree, that still gives an infinite scale."""
    widest = 0.0

    for hundredth in range(100, 9000):
        if not math.isfinite(resolution_scale(hundredth / 100, width, height, weight)):
            widest = hundredth / 100

    return widest


def main() -> None:
    if len(sys.argv) == 4:
        width, height, weight = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
        print(f"{width} x {height}, weight {weight}: infinite at and below FOV {widest_broken_fov(width, height, weight):.2f}")
        return

    for width, height in ((1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160), (5120, 1440)):
        cells = [f"{weight}: {widest_broken_fov(width, height, weight):5.2f}" for weight in (0.25, 0.5, 0.75, 1.0)]
        print(f"{width} x {height}  widest broken FOV by weight   " + "   ".join(cells))


if __name__ == "__main__":
    main()
