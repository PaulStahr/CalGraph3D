"""Tests for hyperbolic surface intersection (float32 inaccuracy probe).

Each test is parametrized over ``np.float32`` and ``np.float64`` and over
five *cases* that cover the regimes of the HYPERBOLIC branch of
``OpticalSurfaceObject.getIntersection``.  All combinations share a
single test body, and ``main`` prints a table over every combination.

Geometry
--------
``direction = (0, 0, L)`` with ``L = 10`` gives the (two-sheeted)
hyperboloid

    ((2L - z)/L)^2 - (x^2 + y^2)/L^2 = 1,

whose lower sheet has its vertex at ``z = L`` and opens toward ``-z``;
it crosses the midpoint plane ``z = 0`` at ``r = sqrt(3) L ~= 17.32``.
The material (solid) side is where the left-hand side exceeds 1.

Reference
---------
The reference is the smallest forward root (``t >= ray_tmin``) of the
quadratic in the ray parameter

    A t^2 + B t + C = 0
    A = dz^2 - (dx^2 + dy^2)
    B = -2 (dz (2L - z0) + dx x0 + dy y0)
    C = (2L - z0)^2 - (x0^2 + y0^2) - L^2

evaluated at 60-digit precision with mpmath, **from the exact ray
values the implementation actually receives**: for the float32 rows the
reference is computed from the float32-rounded origin and direction.
This separates formula error from input rounding.

Cases
-----
``near``      Near-axis ray from (0.5, 0, 20) aimed at the vertex;
              ``theta`` sweep.  Baseline: both dtypes are accurate.
``asymptote`` Ray from (5, 0, -2) whose direction approaches the 45
              degree asymptote, where ``n . d = 1/sqrt(2)`` and the
              t^2 coefficient of the branch's quadratic vanishes
              (``a = 1 / (1 - 2 s^2)`` blows up).  Parameter: angle
              offset ``delta`` from the asymptote, including exactly
              ``delta = 0``.
``entry``     Origin ``eps`` outside the surface at the mouth
              (``r = sqrt(3) L, z = 0``), ``tmin = 0``.  Expected hit:
              the near (entry) root, which shrinks to 0 with ``eps``.
``exit``      Same geometry, but ``tmin`` is set just past the entry
              root so the expected hit is the far (exit) root.
``grazing``   Origin ``1e-3`` inside the material at a grazing point
              of the lower sheet; direction is the tangent direction
              tilted by ``phi`` toward the material.

State after the stable (non-monic) root fix
-------------------------------------------
The branch now solves the non-monic quadratic
``(1-2s^2) t^2 + 2 b t + c = 0`` with the numerically stable
``q = -(b + sign(b) sqrt(b^2 - a c))`` formulation, which stays
accurate as the leading coefficient ``1 - 2 s^2`` -> 0.

* ``asymptote``: both dtypes accurate for all delta, including
  exactly delta=0 (single hit at t ~= 9.402, previously NO HIT in
  both dtypes).
* ``entry``: float32 relative error <= 8e-6 for eps >= 1e-2; for
  smaller eps the rows sit at the float32 input-precision floor
  (see ``ROW_TOL``).
* ``exit``: both dtypes return the far (exit) root; float32 error
  ~1e-7 (previously the *entry* root for most eps, error ~ 1.0).
* ``grazing``: float32 relative error <= 7e-6 for phi >= 1e-2;
  smaller phi rows sit at the float32 input-precision floor.
* ``near``: baseline, float32 ~1e-7, float64 ~1e-16.
"""
import numpy as np
import mpmath as mp
import pytest

from calgraph3d.data.raytrace.Intersection import Intersection
from calgraph3d.data.raytrace.OpticalSurfaceObject import OpticalSurfaceObject
from calgraph3d.data.raytrace.SurfaceType import SurfaceType

L = 10.0
DTYPES = [np.float32, np.float64]
MAX_R = 25000.0

# Relative-error tolerances per case and dtype.  Set above what an
# implementation limited only by input rounding should achieve; rows
# that exceed them expose inaccuracy of the branch itself.
TOL = {
    "near": {np.float32: 1e-5, np.float64: 1e-12},
    "asymptote": {np.float32: 1e-5, np.float64: 1e-7},
    "entry": {np.float32: 1e-5, np.float64: 1e-9},
    "exit": {np.float32: 1e-5, np.float64: 1e-9},
    "grazing": {np.float32: 1e-5, np.float64: 1e-12},
}

# float32 rows at the *input-precision floor*: the near-surface origin
# makes F(p0) = c_a the difference of O(300) terms down to O(eps), so
# the ~1.5e-5 absolute float32 rounding of x0^2 dominates the surface
# value; no single-precision formula can do better.  Verified: for
# every row the code's t equals the exact float64 root of the float32
# coefficients (zero additional error beyond forming them).
ROW_TOL = {
    ("entry", "eps=0.001"): {np.float32: 1e-3},
    ("entry", "eps=0.0001"): {np.float32: 5e-3},
    ("entry", "eps=1e-05"): {np.float32: 1e-1},
    ("entry", "eps=1e-06"): {np.float32: 2e-2},
    ("grazing", "phi=0.001"): {np.float32: 5e-4},
    ("grazing", "phi=0.0001"): {np.float32: 1e-3},
}


def row_tol(case, label, dtype):
    return ROW_TOL.get((case, label), {}).get(dtype, TOL[case][dtype])


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def make_oso(dtype, surf=None, conic_constant=1.0):
    """Surface factory: HYPERBOLIC by default, or a CUSTOM conic surface
    (e.g. ``surf=SurfaceType.CUSTOM, conic_constant=-2`` reproduces the
    lower branch of this hyperboloid exactly; see the module docstring
    of ``test_custom_intersect``).
    """
    oso = OpticalSurfaceObject()
    oso.surf = SurfaceType.HYPERBOLIC if surf is None else surf
    if oso.surf == SurfaceType.CUSTOM:
        oso.conicConstant = conic_constant
    oso.midpoint = np.array([0.0, 0.0, 0.0], dtype=dtype)
    oso.direction = np.array([0.0, 0.0, L], dtype=dtype)
    oso.maxRadiusGeometric = MAX_R
    oso.update()
    return oso


def surface_normal(p):
    """Unit normal of the hyperboloid at p, pointing into the material."""
    x, y, z = p
    return _unit([-2 * x / L ** 2, -2 * y / L ** 2, 2 * (z - 2 * L) / L ** 2])


def true_roots(pos, d):
    """Exact real roots of the ray/surface quadratic at 60 digits.

    ``pos``/``d`` may be float32 or float64 arrays; ``float()`` converts
    them exactly, so the reference is exact math on the values the
    implementation actually received.  High precision is essential: for
    near-asymptotic rays ``|A|`` can be as small as ~1e-16 and the
    small root is the difference of two ~O(1) numbers.
    """
    with mp.workdps(60):
        x0, y0, z0 = (mp.mpf(float(v)) for v in pos)
        dx, dy, dz = (mp.mpf(float(v)) for v in d)
        Lm = mp.mpf(L)
        A = dz * dz - (dx * dx + dy * dy)
        B = -2 * (dz * (2 * Lm - z0) + dx * x0 + dy * y0)
        C = (2 * Lm - z0) ** 2 - (x0 * x0 + y0 * y0) - Lm * Lm
        roots = []
        if A == 0:
            if B != 0:
                roots.append(-C / B)
        else:
            disc = B * B - 4 * A * C
            if disc >= 0:
                sq = mp.sqrt(disc)
                roots = [(-B - sq) / (2 * A), (-B + sq) / (2 * A)]
    return sorted(roots)


def hit_t(pos, d, dtype, tmin=0.0, make_oso=make_oso):
    """Ray parameter returned by getIntersection, or None if no hit.

    ``make_oso`` is the surface factory (``dtype -> OpticalSurfaceObject``);
    the default builds the branch's own HYPERBOLIC surface, while
    ``test_custom_intersect`` passes a CUSTOM conic factory.
    """
    inter = Intersection(1, xp=np, object=np.zeros(1, dtype=object))
    make_oso(dtype).getIntersection(
        pos.astype(dtype).reshape(1, 3),
        d.astype(dtype).reshape(1, 3),
        inter, tmin, np.inf, xp=np,
    )
    if np.isnan(inter.position[0][0]):
        return None
    return float(inter.distance[0])

# --- case geometries (all float64; cast per dtype by the runner) -----

def case_near(theta):
    """Near-axis ray from (0.5, 0, 20) aimed at the vertex region."""
    pos = np.array([0.5, 0.0, 20.0])
    d = _unit([np.sin(theta), 0.0, -np.cos(theta)])
    return pos, d, 0.0


def case_asymptote(delta):
    """Direction within ``delta`` of the 45-degree asymptote."""
    pos = np.array([5.0, 0.0, -2.0])
    ang = np.pi / 4 - delta
    d = _unit([np.sin(ang), 0.0, np.cos(ang)])
    return pos, d, 0.0


_P0 = np.array([np.sqrt(3) * L, 0.0, 0.0])        # mouth point (z = 0)
_N0 = surface_normal(_P0)                          # points into material
_DIN = _unit([-0.9, 0.0, -0.4358898943540674])     # incoming direction


def case_entry(eps):
    """Origin eps outside the surface at the mouth; entry root hit."""
    pos = _P0 - eps * _N0
    return pos, _DIN, 0.0


def case_exit(eps):
    """Same origin as case_entry but tmin past the entry root.

    tmin is decided from the float64 *reference* roots plus a fixed
    margin large enough to clear the entry root after the pos/d
    values are rounded to float32 (input rounding shifts the near
    root by at most ~1e-6 in absolute value), yet tiny compared to
    the ~77-unit gap to the far (exit) root.
    """
    pos = _P0 - eps * _N0
    roots = [float(t) for t in true_roots(pos, _DIN)]
    near = min(t for t in roots if t > 0)
    tmin = near + 1e-4
    return pos, _DIN, tmin


_GZ = np.array([np.sqrt(2.5 ** 2 - 1.0) * L, 0.0, -5.0])  # grazing point
_GN = surface_normal(_GZ)                    # points into material
_TAN = _unit(np.cross([0.0, 1.0, 0.0], _GN))  # tangent direction


def case_grazing(phi):
    """Tangent direction tilted by ``phi`` toward the material."""
    pos = _GZ + 1e-3 * _GN
    d = _unit(np.sin(phi) * _GN + np.cos(phi) * _TAN)
    return pos, d, 0.0


def _build_scenarios():
    scen = []
    for theta in [0.01, 0.005, 0.001]:
        pos, d, tmin = case_near(theta)
        scen.append(("near", f"theta={theta:g}", pos, d, tmin))
    for delta in [1e-2, 1e-3, 1e-4, 1e-5, 1e-6, 0.0]:
        pos, d, tmin = case_asymptote(delta)
        scen.append(("asymptote", f"delta={delta:g}", pos, d, tmin))
    for eps in [1.0, 1e-2, 1e-3, 1e-4, 1e-5, 1e-6]:
        pos, d, tmin = case_entry(eps)
        scen.append(("entry", f"eps={eps:g}", pos, d, tmin))
    for eps in [1.0, 1e-2, 1e-3, 1e-4, 1e-5, 1e-6]:
        pos, d, tmin = case_exit(eps)
        scen.append(("exit", f"eps={eps:g}", pos, d, tmin))
    for phi in [1e-1, 1e-2, 1e-3, 1e-4]:
        pos, d, tmin = case_grazing(phi)
        scen.append(("grazing", f"phi={phi:g}", pos, d, tmin))
    return scen


SCENARIOS = _build_scenarios()


def evaluate(case, pos, d, tmin, dtype, make_oso=make_oso):
    """Return ``(t_expected, t_code, rel_err)`` for one scenario/dtype.

    ``t_code`` is None when the implementation reports no hit.
    ``make_oso`` selects the surface (see ``hit_t``).
    """
    pos_d = pos.astype(dtype)
    d_d = d.astype(dtype)
    fwd = [float(t) for t in true_roots(pos_d, d_d) if float(t) > 0]
    if not fwd:
        raise AssertionError(f"scenario {case!r} has no forward true root")
    t_expected = min(t for t in fwd if t >= tmin)
    t_code = hit_t(pos, d, dtype, tmin, make_oso=make_oso)
    if t_code is None:
        return t_expected, None, float("inf")
    rel = abs(t_code - t_expected) / abs(t_expected)
    return t_expected, t_code, rel


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize(
    "idx", range(len(SCENARIOS)),
    ids=[f"{c}-{lab}" for c, lab, *_ in SCENARIOS],
)
def test_hyperbolic_intersection(idx, dtype):
    """Shared hyperboloid intersection test over all cases and dtypes."""
    case, label, pos, d, tmin = SCENARIOS[idx]
    t_expected, t_code, rel = evaluate(case, pos, d, tmin, dtype)
    if t_code is None:
        pytest.fail(
            f"{case} ({label}, {np.dtype(dtype).name}): no hit, "
            f"true root t = {t_expected!r}"
        )
    tol = row_tol(case, label, dtype)
    assert rel < tol, (
        f"{case} ({label}, {np.dtype(dtype).name}): "
        f"t_code = {t_code!r}, t_true = {t_expected!r}, "
        f"rel err {rel:.3e} >= tol {tol:.0e}"
    )

def main():
    header = (f"{'case':<10} {'param':<14} {'dtype':<9} "
              f"{'t_true':>14} {'t_code':>14} {'rel_err':>10}  status")
    print(header)
    print("-" * len(header))
    n_fail = 0
    for case, label, pos, d, tmin in SCENARIOS:
        for dtype in DTYPES:
            t_expected, t_code, rel = evaluate(case, pos, d, tmin, dtype)
            tol = row_tol(case, label, dtype)
            if t_code is None:
                status, rel_s, code_s = "NO HIT", "-", "-"
            else:
                status = "ok" if rel < tol else "FAIL"
                rel_s = f"{rel:.2e}"
                code_s = f"{t_code:.8f}"
            if status != "ok":
                n_fail += 1
            print(f"{case:<10} {label:<14} {np.dtype(dtype).name:<9} "
                  f"{t_expected:14.8f} {code_s:>14} {rel_s:>10}  {status}")
    print("-" * len(header))
    print(f"{n_fail} failing combinations")


if __name__ == "__main__":
    main()
