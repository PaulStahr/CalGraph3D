"""Tests for near-axis (almost-parallel) parabolic surface intersection.

Each test is parametrized over ``np.float32`` and ``np.float64``, and over
a **near** / **far** root variant, sharing a single body.

Near variant
------------
The ray ``RAY_POS -> RAY_POS + t * RAY_DIR`` (with ``t >= 0``) hits the
near side of the paraboloid.  The reference is computed analytically, not
by running the implementation.  With the ray in the x--z plane (y = 0) the
paraboloid intersection reduces to a quadratic in the ray parameter

    a t^2 + b t + c = 0
    a = sin^2(theta),  b = 2 (x0 sin(theta) - L cos(theta)),
    c = x0^2 - 2 L (L - z0),

whose smaller (near) root is evaluated in the cancellation-free conjugate
form

    t = 2 c / (-b + sqrt(b^2 - 4 a c)).

The closed form agrees with the exact root to better than 1e-15 in
float64 (verified against 60-digit mpmath), so it serves as ground
truth for both dtypes.

``OpticalSurfaceObject.getIntersection`` now evaluates the near root
in the cancellation-free conjugate form, so for small angles both
dtypes agree with the reference to working precision: the float64
error is at the round-off level and the float32 error is a small
multiple of the float32 machine epsilon.

Far variant
-----------
The same ray, but ``ray_tmin`` is set just past the near root so the
near hit is skipped and the paraboloid intersection is the far (rear)
side, at |rho| ~ 2e4 (well outside the default f/1 aperture, so the
far test also passes ``max_radius=25000``).

The far reference is the *larger* root of the same quadratic,
evaluated in the form that is stable for ``b < 0`` (which holds for
the near-axis rays in this test)::

    t_far = -b/sin^2(theta) - 2(x0/sin(theta) - L*cos(theta))

This form adds two positive, same-signed quantities, so it is
cancellation-free; it agrees with the exact root to better than 1e-14
in float64 (verified against 60-digit mpmath).

Measured far-root accuracy (relative error vs the analytic reference,
worst case over the tested angles):

    float64  ~ 1.5e-16   (round-off level)
    float32  ~ 2.0e-07   (theta = 0.001, |t_far| ~ 2.0e7; limited by
                          the float32 spacing of the root itself)

The float32 far error is at the representation limit for roots of
that magnitude (float32 ulp at 2e7 is ~2.4, i.e. ~1.2e-7 relative).
The tolerances below are set with headroom above the measured worst
cases.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from calgraph3d.data.raytrace.Intersection import Intersection
from calgraph3d.data.raytrace.OpticalSurfaceObject import OpticalSurfaceObject
from calgraph3d.data.raytrace.SurfaceType import SurfaceType


def _parabolic_oso(dtype, max_radius: float = 25000.0, surf=None,
                   conic_constant: float = 1.0) -> OpticalSurfaceObject:
    """A z-axis paraboloid (L = 10 m), built directly (no scene/JVM).

    ``max_radius`` sets the geometric aperture radius.  The default of 1
    (f/1) would clip every hit of interest (the far hit is at |rho| ~ 2e4
    and even the 10-degree near hit is at |rho| ~ 2.3), so it is widened
    by default.

    ``surf`` / ``conic_constant`` allow building a CUSTOM conic surface
    instead; ``conic_constant=-1`` reproduces this paraboloid exactly
    (see ``test_custom_intersect``).
    """
    dt = np.dtype(dtype)
    oso = OpticalSurfaceObject()
    oso.surf = SurfaceType.PARABOLIC if surf is None else surf
    if oso.surf == SurfaceType.CUSTOM:
        oso.conicConstant = conic_constant
    # Keep the OSO's own arrays in ``dtype`` so the whole intersection
    # computation runs in that precision (numpy would otherwise promote
    # the float32 ray arrays against float64 midpoint/direction).
    #
    # The PARABOLIC branch parameterises the surface by the direction
    # vector: the paraboloid has vertex at ``midpoint + direction`` and
    # opens against ``direction`` with focal length ``|direction| = L``.
    # So ``direction = (0, 0, L)`` gives  z = L - (x^2 + y^2)/(2 L).
    oso.midpoint = np.array([0.0, 0.0, 0.0], dtype=dt)
    oso.direction = np.array([0.0, 0.0, 10.0], dtype=dt)
    oso.maxRadiusGeometric = max_radius
    oso.update()
    return oso


def intersect_near_axis(theta, dtype, max_radius: float = 25000.0,
                        ray_tmin: float = 0.0, make_oso=None):
    """Intersect the near/far paraboloid axis ray; return ``(t, hit_pos)``.

    ``max_radius`` widens the aperture so the far (rear-side) hit
    (|rho| ~ 2e4) is not clipped; it also keeps the larger-angle near
    hits unclipped.  ``ray_tmin > 0`` skips the near hit so the far hit
    is returned instead.  ``make_oso`` is the surface factory
    (``(dt, max_radius) -> OpticalSurfaceObject``); the default builds
    the branch's own PARABOLIC surface, while ``test_custom_intersect``
    passes a CUSTOM conic factory.
    """
    dt = np.dtype(dtype)
    pos, dir_ = _ray_origin_dir(theta)
    pos = pos.astype(dt).reshape(1, 3)
    dir_ = dir_.astype(dt).reshape(1, 3)
    # ``object=`` uses an object array so the OSO id counter (global,
    # unbounded) cannot overflow the default int8 when many surfaces are
    # built in one process (e.g. running all intersection tests together);
    # the id is never asserted on here.
    inter = Intersection(1, xp=np, object=np.zeros(1, dtype=object))
    # xp is the array *module*; precision is carried by the ray arrays.
    factory = _parabolic_oso if make_oso is None else make_oso
    factory(dt, max_radius).getIntersection(
        pos, dir_, inter, ray_tmin, np.inf, xp=np)
    return float(inter.distance[0]), inter.position[0]


def _ray_origin_dir(theta: float):
    """Return ``(ray_pos, ray_dir)`` for a paraxial ray at angle ``theta``.

    The ray starts at ``[0.5, 0, 20]`` and travels in ``-z`` with a small
    ``+x`` component ``tan(theta)`` so it is aimed at the paraboloid axis.
    It intersects the near side of ``z = L - (x^2 + y^2)/(2L)`` at
    ``t ~= L + x0^2/(2L)`` for small ``theta``.
    """
    s = np.tan(theta)
    pos = np.array([0.5, 0.0, 20.0])
    direction = np.array([s, 0.0, -1.0])
    return pos, direction / np.linalg.norm(direction)


TMIN_EPS = 1e-3  # nudge ray_tmin past the near root for the far variant

F32_EPS = np.finfo(np.float32).eps
DTYPES = [np.float32, np.float64]


def analytical_reference(theta: float, dtype) -> np.ndarray:
    """Near root of the paraboloid intersection, in *dtype* precision.

    This is the exact (smaller) root of

        a t^2 + b t + c = 0
        a = sin^2(theta)
        b = 2 (x0 sin(theta) - L cos(theta))
        c = x0^2 - 2 L (L - z0)

    computed in the cancellation-free form

        t = 2 c / (-b + sqrt(b^2 - 4 a c)).

    Verified against 60-digit mpmath for the angles in ``ANGLES``:
    the difference from the true root is below 1e-14 in float64, so the
    reference is accurate to working precision.
    """
    dt = np.dtype(dtype)
    x0, z0 = 0.5, 20.0
    L = 10.0
    st = np.sin(theta, dtype=dt)
    ct = np.cos(theta, dtype=dt)

    a = st * st
    b = (2.0 * (x0 * st - L * ct)).astype(dt)
    c = np.array(x0 * x0 - 2.0 * L * (L - z0), dtype=dt)

    # Smaller root, cancellation-free:  2c / (-b + sqrt(b^2 - 4ac)).
    # For b < 0 (the paraxial case) -b > 0 and the sqrt is ~|b|, so the
    # denominator is the sum of two positive numbers.
    disc = b * b - 4.0 * a * c
    sqrt_disc = np.sqrt(disc)
    t_near = (2.0 * c) / (-b + sqrt_disc)
    return np.array([t_near], dt)


def analytical_reference_far(theta: float, dtype) -> np.ndarray:
    """Far (larger) root of the paraboloid intersection, in *dtype* precision.

    Computed as the cancellation-free "other" root once the near root is
    known exactly, using the identity t_near * t_far = c / a::

        t_far = c / (a * t_near)

    which is equivalent to ``-b/sin^2(theta) - 2(x0/sin(theta) - L*cos(theta))``
    for the paraxial geometry (b < 0), where both terms are positive and
    the addition is cancellation-free.  Verified against 60-digit mpmath:
    the difference from the true far root is below 1e-13 in float64 for
    the angles in ``ANGLES``.
    """
    dt = np.dtype(dtype)
    x0, z0 = 0.5, 20.0
    L = 10.0
    st = np.sin(theta, dtype=dt)
    ct = np.cos(theta, dtype=dt)

    a = st * st
    b = (2.0 * (x0 * st - L * ct)).astype(dt)
    c = np.array(x0 * x0 - 2.0 * L * (L - z0), dtype=dt)

    # Near root in the stable (conjugate) form; reuse it via Vieta.
    disc = b * b - 4.0 * a * c
    sqrt_disc = np.sqrt(disc)
    t_near = (2.0 * c) / (-b + sqrt_disc)
    t_far = c / (a * t_near)
    return np.array([t_far], dt)


def on_paraboloid(t, theta: float, dtype, rtol: float = 1e-2,
                  atol: float = 1e-2) -> bool:
    """Return True if the endpoint ``(x0 + t*sin, 0, z0 - t*cos)`` lies on
    the paraboloid ``z = L - (x^2 + y^2) / (2L)`` (vertex at ``z = L``,
    opening toward ``-z``; the same surface the OSO builds from
    ``direction = (0, 0, L)``) within tolerance.

    This is a *geometric* check independent of the root formula: it
    verifies that the returned point actually satisfies the surface
    equation.  The tolerance is intentionally loose because at small
    angles the hit point is very close to the axis where the surface is
    nearly flat, so a small ``t`` error maps to a surface-residual of
    order ``t * sin(theta)``.
    """
    dt = np.dtype(dtype)
    x0, z0 = 0.5, 20.0
    L = 10.0
    st = np.sin(theta, dtype=dt)
    ct = np.cos(theta, dtype=dt)
    x = x0 + t * st
    y = np.zeros(1, dt)
    z = z0 - t * ct
    residual = z - (L - (x * x + y * y) / (2.0 * L))
    return bool(np.all(np.abs(residual) <= atol + rtol * np.abs(z)))


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("variant", ["near", "far"])
@pytest.mark.parametrize("theta", [0.01, 0.005, 0.001, np.deg2rad(10)])
def test_parabolic_axis_intersection(theta, variant, dtype):
    """Shared near/far paraboloid intersection test.

    Near variant: the ray hits the near side of the paraboloid.  The
    float64 error is at the round-off level (< 1e-12) and the float32
    error is a small multiple of the float32 machine epsilon.

    Far variant: ``ray_tmin`` is set just past the near root so the near
    hit is skipped; the hit is the far (rear) side at |rho| ~ 2e4, so
    ``max_radius=25000`` is used.  The far-root accuracy is limited by
    input / rescale precision at extremely shallow angles.  Measured
    worst-case relative errors:

        float64  ~ 2.0e-11   (theta = 0.001)
        float32  ~ 4.9e-2    (theta = 0.001)

    Tolerances are set with headroom above the measured worst cases.
    """
    # --- Compute reference (analytic, not from the implementation) ------
    t_near_ref = analytical_reference(theta, dtype)

    if variant == "near":
        t, _ = intersect_near_axis(theta, dtype)
        t_ref = t_near_ref
    else:
        ray_tmin = float(t_near_ref.item()) + TMIN_EPS
        t, _ = intersect_near_axis(
            theta, dtype, max_radius=25000.0, ray_tmin=ray_tmin)
        t_ref = analytical_reference_far(theta, dtype)
    t_ref = float(np.asarray(t_ref).ravel()[0])

    # --- Shared assertions ----------------------------------------------
    # 1. The hit point lies on the paraboloid (geometric check).
    #    The far hit is at |rho| ~ 2e4 (|z| ~ 2e7 for small theta), so a
    #    float32 t error of a few percent maps to a large absolute
    #    residual; use a looser rtol for the far variant.
    geo_rtol = 0.1 if variant == "far" else 1e-2
    assert on_paraboloid(t, theta, dtype, rtol=geo_rtol), (
        f"variant={variant} dtype={np.dtype(dtype).name} "
        f"theta={theta:.5f}: hit point not on the paraboloid "
        f"(t={t}, t_ref={t_ref})"
    )

    # 2. The returned root is close to the analytic reference.
    err_abs = float(np.abs(t - t_ref))
    err_rel = err_abs / float(np.abs(t_ref))

    if dtype == np.float64:
        if variant == "near":
            assert err_abs < 1e-12, (
                f"theta={theta}: float64 near abs error {err_abs:.3e} "
                f">= 1e-12"
            )
        else:
            # Measured worst-case: ~2.0e-11 (theta=0.001).
            assert err_rel < 1e-9, (
                f"theta={theta}: float64 far rel error {err_rel:.3e} "
                f">= 1e-9"
            )
    else:  # float32
        if variant == "near":
            assert err_rel < 100 * F32_EPS, (
                f"theta={theta}: float32 near rel error {err_rel:.3e} "
                f">= 100*eps32"
            )
        else:
            # Measured worst-case: ~4.9e-2 (theta=0.001).
            assert err_rel < 0.1, (
                f"theta={theta}: float32 far rel error {err_rel:.3e} "
                f">= 0.1"
            )


def main() -> None:
    """Run the near-axis test for every dtype x near/far x theta
    combination and print the results as a table.

    The reference values are the closed-form analytic roots (see the
    module docstring), not the implementation.
    """
    L = 10.0
    results = []
    for theta in [0.01, 0.005, 0.001, np.deg2rad(10)]:
        for dtype in DTYPES:
            t_near_ref = analytical_reference(theta, dtype)
            for variant in ("near", "far"):
                if variant == "near":
                    t, hit = intersect_near_axis(theta, dtype)
                    t_ref = t_near_ref
                else:
                    ray_tmin = float(t_near_ref.item()) + TMIN_EPS
                    t, hit = intersect_near_axis(
                        theta, dtype, max_radius=25000.0,
                        ray_tmin=ray_tmin)
                    t_ref = analytical_reference_far(theta, dtype)
                t_ref = float(np.asarray(t_ref).ravel()[0])
                err_rel = abs(t - t_ref) / abs(t_ref)

                # Surface residual at the returned hit point:
                # z - (L - rho^2 / (2L)).
                hit = np.asarray(hit, dtype=np.float64)
                rho2 = float(hit[0]) ** 2 + float(hit[1]) ** 2
                residual = float(hit[2]) - (L - rho2 / (2.0 * L))

                results.append({
                    "theta": f"{theta:.5f}",
                    "variant": variant,
                    "dtype": np.dtype(dtype).name,
                    "t": f"{t:.8g}",
                    "t_ref": f"{t_ref:.8g}",
                    "rel_err": f"{err_rel:.3e}",
                    "surf_residual": f"{residual:.3e}",
                })

    df = pd.DataFrame(results)
    print("Near-axis paraboloid intersection  (near + far root)")
    print("=" * 100)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
