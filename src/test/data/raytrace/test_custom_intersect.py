"""Tests for CUSTOM (general conic) surface intersection.

The CUSTOM branch of ``OpticalSurfaceObject.getIntersection`` solves the
implicit conic

    |u|^2 + k (L - dirN . u)^2 = L^2,        u = P - midpoint

in the plane of the direction axis.  With ``midpoint = 0`` and
``direction = (0, 0, L)`` (so ``dirN = (0, 0, 1)`` and ``L = 10``) the
conic constant selects exactly the surfaces built by the dedicated
PARABOLIC / HYPERBOLIC branches:

* ``k = -1`` (parabolic conic) gives
      r^2 + z^2 - (L - z)^2 = L^2   <=>   z = L - r^2 / (2L),
  the same paraboloid as ``test_parabolic_intersect``.
* ``k = -2`` (hyperbolic conic) gives
      r^2 + z^2 - 2 (L - z)^2 = L^2   <=>   ((2L - z)/L)^2 - r^2/L^2 = 1,
  the same two-sheeted hyperboloid as ``test_hyperbolic_intersect``.

The conic quadratic ``a_a t^2 + 2 b_a t + c_a = 0`` of the CUSTOM branch
carries the leading coefficient ``a_a = 1 + k scal_a^2`` explicitly, so
its accuracy degrades exactly where the dedicated branches used to fail:

* ``k = -2``, rays approaching the 45-degree asymptote: ``a_a -> 0``
  (the old monic form divided by ``a_a`` lost the root entirely).
* ``k = -1``, near-axis rays: the near root cancels in the naive
  quadratic formula (the old form returned a root with absolute error
  ~5e-12 in float64, and the *far* root for some small angles).

This test reuses the scenario definitions, references and tolerances of
the two dedicated tests and re-runs them against CUSTOM surfaces built
with the corresponding conic constant, so the CUSTOM branch is checked
against the same ground truth and with the same tolerances as the
branches it generalises.

* ``k = -2``: every scenario of ``TH.SCENARIOS`` (near / asymptote /
  entry / exit / grazing) in both dtypes, tolerance ``TH.row_tol``
  (i.e. ``TH.TOL`` with the float32 input-precision floor ``TH.ROW_TOL``),
  plus a geometric check that the hit point satisfies the hyperboloid
  equation.
* ``k = -1``: the near/far root variants of the parabolic test for the
  same angle sweep, with the parabolic test's tolerances and its
  ``on_paraboloid`` geometric check.
"""

from __future__ import annotations

import numpy as np
import pytest

import test_hyperbolic_intersect as TH
import test_parabolic_intersect as TP

from calgraph3d.data.raytrace.SurfaceType import SurfaceType


# --- CUSTOM surface factories -------------------------------------------

def custom_hyp_oso(dtype):
    """k = -2 CUSTOM conic: exactly the hyperboloid of ``TH`` (L = 10)."""
    return TH.make_oso(dtype, surf=SurfaceType.CUSTOM, conic_constant=-2.0)


def custom_par_oso(dtype, max_radius: float = 25000.0):
    """k = -1 CUSTOM conic: exactly the paraboloid of ``TP`` (L = 10).

    ``max_radius`` is the second positional parameter because
    ``TP.intersect_near_axis`` calls the factory as ``factory(dt,
    max_radius)``.
    """
    return TP._parabolic_oso(
        dtype, max_radius, surf=SurfaceType.CUSTOM, conic_constant=-1.0)


def on_hyperboloid(pos, t, d, dtype, atol: float) -> bool:
    """Geometric check: the endpoint ``pos + t d`` lies on the
    hyperboloid ``((2L - z)/L)^2 - r^2/L^2 = 1`` (both sheets) within
    ``atol``.

    The endpoint is rebuilt in the dtype the implementation used for the
    intersection, then the (dimensionless) surface equation is evaluated
    in float64.  ``atol`` should cover the dtype's own rounding of the
    endpoint (float32: ~1e-6 in position times |grad F| ~ 1; float64:
    round-off level).
    """
    dt = np.dtype(dtype)
    p = (pos.astype(dt) + t * d.astype(dt)).astype(np.float64)
    x, y, z = float(p[0]), float(p[1]), float(p[2])
    resid = ((2.0 * TH.L - z) / TH.L) ** 2 - (x * x + y * y) / TH.L ** 2 - 1.0
    return bool(abs(resid) <= atol)


# --- k = -2: hyperbolic scenarios on the CUSTOM conic --------------------

@pytest.mark.parametrize("dtype", TH.DTYPES)
@pytest.mark.parametrize(
    "idx", range(len(TH.SCENARIOS)),
    ids=[f"{c}-{lab}" for c, lab, *_ in TH.SCENARIOS],
)
def test_custom_hyperbolic(idx, dtype):
    """All of TH's scenarios, intersected with the k = -2 CUSTOM conic.

    Tolerances are TH's (``TOL`` plus the ``ROW_TOL`` input-precision
    floor), since the CUSTOM branch is expected to be at least as
    accurate as the dedicated HYPERBOLIC branch it generalises.  The
    hit point must additionally satisfy the hyperboloid equation.
    """
    case, label, pos, d, tmin = TH.SCENARIOS[idx]
    t_expected, t_code, rel = TH.evaluate(
        case, pos, d, tmin, dtype, make_oso=custom_hyp_oso)
    if t_code is None:
        pytest.fail(
            f"{case} ({label}, {np.dtype(dtype).name}): no hit, "
            f"true root t = {t_expected!r}"
        )
    tol = TH.row_tol(case, label, dtype)
    assert rel < tol, (
        f"{case} ({label}, {np.dtype(dtype).name}): "
        f"t_code = {t_code!r}, t_true = {t_expected!r}, "
        f"rel err {rel:.3e} >= tol {tol:.0e}"
    )
    geo_atol = 1e-3 if dtype == np.float32 else 1e-9
    assert on_hyperboloid(pos, t_code, d, dtype, geo_atol), (
        f"{case} ({label}, {np.dtype(dtype).name}): hit point "
        f"(t = {t_code!r}) not on the hyperboloid"
    )


# --- k = -1: parabolic scenarios on the CUSTOM conic ---------------------

@pytest.mark.parametrize("dtype", TP.DTYPES)
@pytest.mark.parametrize("variant", ["near", "far"])
@pytest.mark.parametrize("theta", [0.01, 0.005, 0.001, np.deg2rad(10)])
def test_custom_parabolic(theta, variant, dtype):
    """The parabolic test's near/far variants on the k = -1 CUSTOM conic.

    Same references (the analytic near/far roots of the paraboloid
    quadratic) and same tolerances as ``TP.test_parabolic_axis_
    intersection``:

        float64 near  |t - t_ref| < 1e-12 (absolute)
        float64 far   rel err < 1e-9
        float32 near  rel err < 100 * eps32
        float32 far   rel err < 0.1   (input-precision floor)

    plus the geometric ``TP.on_paraboloid`` check.
    """
    t_near_ref = TP.analytical_reference(theta, dtype)
    if variant == "near":
        t, _ = TP.intersect_near_axis(theta, dtype, make_oso=custom_par_oso)
        t_ref = t_near_ref
    else:
        ray_tmin = float(t_near_ref.item()) + TP.TMIN_EPS
        t, _ = TP.intersect_near_axis(
            theta, dtype, max_radius=25000.0, ray_tmin=ray_tmin,
            make_oso=custom_par_oso)
        t_ref = TP.analytical_reference_far(theta, dtype)
    t_ref = float(np.asarray(t_ref).ravel()[0])

    geo_rtol = 0.1 if variant == "far" else 1e-2
    assert TP.on_paraboloid(t, theta, dtype, rtol=geo_rtol), (
        f"variant={variant} dtype={np.dtype(dtype).name} "
        f"theta={theta:.5f}: hit point not on the paraboloid "
        f"(t={t}, t_ref={t_ref})"
    )

    err_abs = float(np.abs(t - t_ref))
    err_rel = err_abs / float(np.abs(t_ref))

    if dtype == np.float64:
        if variant == "near":
            assert err_abs < 1e-12, (
                f"theta={theta}: float64 near abs error {err_abs:.3e} "
                f">= 1e-12"
            )
        else:
            assert err_rel < 1e-9, (
                f"theta={theta}: float64 far rel error {err_rel:.3e} "
                f">= 1e-9"
            )
    else:  # float32
        if variant == "near":
            assert err_rel < 100 * TP.F32_EPS, (
                f"theta={theta}: float32 near rel error {err_rel:.3e} "
                f">= 100*eps32"
            )
        else:
            assert err_rel < 0.1, (
                f"theta={theta}: float32 far rel error {err_rel:.3e} "
                f">= 0.1"
            )
