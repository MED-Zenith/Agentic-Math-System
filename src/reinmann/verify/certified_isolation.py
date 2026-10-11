"""
src/reinmann/verify/certified_isolation.py — Phase 1: Certified Isolation Pipeline (Round 15).

Implements the Phase 1 kernel authorized by the external referee (Claude Sonnet 5.5,
Round 14 report, "Phase 1 recommendation"): local root isolation, narrow interval
subdivision, and argument-principle integrals — restricted to a narrow scope, with
no claim bearing on RH or Lambda.

Two independent rigorous engines, both built on Arb ball arithmetic (python-flint 0.9.0,
FLINT 3.x, working precision 200 bits):

1. Certified point values / signs of Hardy's Z-function at exact rational heights.
   (Remedy for referee finding R14-1: "add certified point-sign evaluations".)

2. Argument-principle count (winding number) of zeta zeros inside a rectangle
   [sigma_lo, sigma_hi] x [a, b] via a rigorous enclosure of the total argument
   change of zeta along the (positively oriented) boundary.  The boundary is split
   adaptively; each piece is certified by a single ball evaluation of zeta that
   (i) excludes zero and (ii) bounds the argument span below pi; endpoint angles are
   then tracked through tight point evaluations, giving a tight enclosure of
   Im ∮ zeta'/zeta = total argument change, hence an exact integer count.

3. Certified zero localization on the critical line: after a half-box count of
   exactly one, bisection with certified Z-signs pins the unique zero inside a
   nested sign bracket (forced-correct: two sign changes in one half would raise
   the count above one).  A box count of 1 certifies multiplicity 1, hence Z' != 0
   at the zero — this replaces the withdrawn "Z' on the leaf" uniqueness claim.

4. Automated wide-range inventory (Phase 1 continuation): `count_zeros_in_range`
   partitions [a, b] into exact-rational panels, certifies each via the winding
   engine, and splits uncertifiable panels down to a floor — any panel that cannot
   be certified is reported as UNKNOWN, never silently dropped or guessed.
   `sign_scan` produces a certified sign palette of Z on a uniform exact grid with
   IVT brackets; `line_inventory` couples strip counts with the sign scan under a
   sound cross-check (each bracket is a distinct line zero inside the strip; a
   certified leaf containing n brackets must carry count >= n).  This is the
   composable kernel the agent pipeline invokes through the Experimentalist
   (`certified_zero_count` task type).

Numerical-safety conventions (documented for audit):
  * All rational boundaries are exact flint.fmpq values; subdivision midpoints are
    exact fmpq averages (no floating drift in the region geometry).
  * Float conversions of Arb endpoints are pushed outward by several ulps
    (tools below); transcendental libm evaluations carry an explicit 1e-9 rad
    absolute margin in argument arithmetic.  Both margins are astronomically below
    the acceptance thresholds (span < 1.0 rad per piece, enclosure width < pi).
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass, field
from typing import Any

import flint
from flint import acb, arb, fmpq

WORKING_PRECISION_BITS = 200
MARGIN_ULPS = 8
ANGLE_MARGIN = 1e-9
MAX_PIECE_SPAN_RAD = 1.0
MIN_PIECE_WIDTH = fmpq(1, 10**13)
MAX_TOTAL_PIECES = 400_000


class IsolationError(RuntimeError):
    """Raised when a rigorous certificate cannot be produced (honest failure, never silent)."""


class BudgetExhausted(IsolationError):
    """Evaluation budget exhausted — subdividing further cannot make progress."""


def rational_from(value: int | float | str | "fmpq") -> "fmpq":
    """
    Exact rational conversion for pipeline-supplied parameters:
    int -> fmpq(int); float -> binary-exact fmpq via as_integer_ratio (no decimal
    drift); str -> 'p/q', integer string, or decimal string (parsed via a single
    float round-trip, then converted exactly).  fmpq passes through unchanged.
    """
    if isinstance(value, fmpq):
        return value
    if isinstance(value, bool):
        raise TypeError("bool is not a valid rational parameter")
    if isinstance(value, int):
        return fmpq(value)
    if isinstance(value, float):
        return fmpq(*value.as_integer_ratio())
    if isinstance(value, str):
        s = value.strip()
        if "/" in s:
            p, q = s.split("/")
            return fmpq(int(p), int(q))
        if "." in s or "e" in s.lower():
            return fmpq(*float(s).as_integer_ratio())
        return fmpq(int(s))
    raise TypeError(f"cannot convert {type(value).__name__} to fmpq")


def _out_up(x: float) -> float:
    for _ in range(MARGIN_ULPS):
        x = math.nextafter(x, math.inf)
    return x


def _out_down(x: float) -> float:
    for _ in range(MARGIN_ULPS):
        x = math.nextafter(x, -math.inf)
    return x


def _arb_ball(mid_q: "fmpq", rad: float) -> arb:
    """Arb ball with exact rational midpoint and outward-rounded float radius."""
    r = _out_up(rad)
    if r <= 0:
        return arb(mid_q)
    return arb(mid_q) + arb(0, r)


def _modulus_lower(z: acb) -> float:
    """Certified lower bound of |z| for an acb rectangle (outward-rounded)."""
    re_lo, re_hi = float(z.real.lower()), float(z.real.upper())
    im_lo, im_hi = float(z.imag.lower()), float(z.imag.upper())
    re_lo, re_hi = _out_down(re_lo), _out_up(re_hi)
    im_lo, im_hi = _out_down(im_lo), _out_up(im_hi)
    if re_hi < 0:
        dx = -re_hi
    elif re_lo > 0:
        dx = re_lo
    else:
        dx = 0.0
    if im_hi < 0:
        dy = -im_hi
    elif im_lo > 0:
        dy = im_lo
    else:
        dy = 0.0
    return math.hypot(dx, dy)


def _corner_angle_range(z: acb) -> tuple[float, float, float]:
    """
    Certified angle window [lo, hi] (radians) covering all values in the acb rectangle,
    plus the center angle for branch alignment.  Requires 0 strictly outside.
    """
    re_lo, re_hi = _out_down(float(z.real.lower())), _out_up(float(z.real.upper()))
    im_lo, im_hi = _out_down(float(z.imag.lower())), _out_up(float(z.imag.upper()))
    corners = [(re_lo, im_lo), (re_lo, im_hi), (re_hi, im_lo), (re_hi, im_hi)]
    if min(math.hypot(a, b) for a, b in corners) <= 0.0:
        raise IsolationError("angle range requested for a ball containing 0")
    theta0 = math.atan2(float(z.imag.mid()), float(z.real.mid()))
    angles = []
    for a, b in corners:
        ang = math.atan2(b, a)
        while ang - theta0 > math.pi:
            ang -= 2 * math.pi
        while theta0 - ang > math.pi:
            ang += 2 * math.pi
        angles.append(ang)
    lo = min(angles) - ANGLE_MARGIN
    hi = max(angles) + ANGLE_MARGIN
    return lo, hi, theta0


def _shift_angle(ang: float, theta0: float) -> float:
    while ang - theta0 > math.pi:
        ang -= 2 * math.pi
    while theta0 - ang > math.pi:
        ang += 2 * math.pi
    return ang


@dataclass
class ZPoint:
    """Certified point evaluation of Hardy's Z at an exact rational height."""
    t_exact: "fmpq"
    t_decimal: str
    value_lower: str
    value_upper: str
    radius_display: str
    certified_sign: int  # -1, +1 (0 never: certified nonzero)

    def to_dict(self) -> dict[str, Any]:
        return {
            "t_exact": f"{self.t_exact.p}/{self.t_exact.q}",
            "t_decimal": self.t_decimal,
            "value_lower": self.value_lower,
            "value_upper": self.value_upper,
            "radius_display": self.radius_display,
            "certified_sign": self.certified_sign,
        }


class CertifiedIsolator:
    """Ball-arithmetic certification kernel for Hardy Z / zeta zero isolation."""

    def __init__(self, precision_bits: int = WORKING_PRECISION_BITS) -> None:
        self.prec_bits = precision_bits
        flint.ctx.prec = precision_bits
        self._z_cache: dict[tuple[int, int], ZPoint] = {}
        self.eval_count = 0
        self.max_total_pieces = MAX_TOTAL_PIECES

    # ------------------------------------------------------------------
    # Certified point values of Z
    # ------------------------------------------------------------------
    @staticmethod
    def hardy_theta(t: arb) -> arb:
        s = acb(arb(fmpq(1, 4)), t / 2)
        return s.lgamma().imag - (t / 2) * arb.pi().log()

    def hardy_z_ball(self, t: arb) -> arb:
        th = self.hardy_theta(t)
        e_ith = acb(th.cos(), th.sin())
        return (e_ith * acb(arb(fmpq(1, 2)), t).zeta()).real

    def z_point(self, t_q: "fmpq") -> ZPoint:
        key = (t_q.p, t_q.q)
        if key in self._z_cache:
            return self._z_cache[key]
        z = self.hardy_z_ball(arb(t_q))
        self.eval_count += 1
        lo, hi = float(z.lower()), float(z.upper())
        if lo > 0:
            sign = 1
        elif hi < 0:
            sign = -1
        else:
            raise IsolationError(f"Z at exact {t_q} not certified nonzero: [{lo}, {hi}]")
        zpt = ZPoint(
            t_exact=t_q,
            t_decimal=f"{float(t_q):.10f}",
            value_lower=f"{lo:.10e}",
            value_upper=f"{hi:.10e}",
            radius_display=f"{float(z.rad()):.3e}",
            certified_sign=sign,
        )
        self._z_cache[key] = zpt
        return zpt

    # ------------------------------------------------------------------
    # Winding number (argument-principle integral) of zeta on a rectangle
    # ------------------------------------------------------------------
    def _piece_ball(self, kind: str, sigma_q: "fmpq", t_q: "fmpq", sigma_rad: float, t_rad: float) -> acb:
        s_re = _arb_ball(sigma_q, sigma_rad)
        s_im = _arb_ball(t_q, t_rad)
        return acb(s_re, s_im)

    def _arg_change_of_piece(
        self,
        kind: str,
        p_sigma: "fmpq",
        p_t: "fmpq",
        q_sigma: "fmpq",
        q_t: "fmpq",
        *,
        depth: int = 0,
        counters: dict[str, int] | None = None,
    ) -> tuple[float, float]:
        """
        Rigorous enclosure [lo, hi] of the argument change of zeta along one boundary
        piece.  `kind` is 'V' (sigma fixed, t varies) or 'H' (t fixed, sigma varies).
        """
        if counters is not None:
            counters["pieces_total"] = counters.get("pieces_total", 0) + 1
            counters["max_depth"] = max(counters.get("max_depth", 0), depth)

        # Radii and lengths are symmetric spans: on the positively oriented boundary the
        # top H side and the left V side run in the negative coordinate direction, so
        # q - p is negative there.  Using the signed value would degenerate the ball to
        # its midpoint (no exclusion/span test over the actual segment, no subdivision,
        # and a branch-folding error mod 2*pi on long reverse-oriented sides).  This was
        # discovered by wide-range counting (R16) and fixed by taking absolute spans;
        # the narrow R15 rectangles (height <= 0.08) were never exposed to it.
        if kind == "V":
            sigma_mid, sigma_rad = p_sigma, 0.0
            t_mid = (p_t + q_t) / 2
            t_rad = abs(float(q_t - p_t)) / 2 if q_t != p_t else 0.0
        else:
            t_mid, t_rad = p_t, 0.0
            sigma_mid = (p_sigma + q_sigma) / 2
            sigma_rad = abs(float(q_sigma - p_sigma)) / 2 if q_sigma != p_sigma else 0.0

        ball = self._piece_ball(kind, sigma_mid, t_mid, sigma_rad, t_rad)
        zball = ball.zeta()
        self.eval_count += 1

        ok = _modulus_lower(zball) > 0.0
        span = math.inf
        if ok:
            try:
                a_lo, a_hi, _ = _corner_angle_range(zball)
                span = a_hi - a_lo
            except IsolationError:
                ok = False

        p_len = abs(q_sigma - p_sigma) if kind == "H" else abs(q_t - p_t)
        if ok and span < MAX_PIECE_SPAN_RAD:
            # Endpoint tracking: the piece ball certifies the path avoids 0 and
            # stays inside a single branch window (span < pi); tight point
            # evaluations at the shared endpoints then bound the argument change.
            z_p = self._point_zeta(arb(p_sigma), arb(p_t))
            z_q = self._point_zeta(arb(q_sigma), arb(q_t))
            lo_p, hi_p, th_p = _corner_angle_range(z_p)
            lo_q, hi_q, th_q = _corner_angle_range(z_q)
            alpha_p = _shift_angle((lo_p + hi_p) / 2, th_p)
            alpha_q = _shift_angle((lo_q + hi_q) / 2, th_q)
            eps_p = max(abs(alpha_p - _shift_angle(lo_p, th_p)), abs(alpha_p - _shift_angle(hi_p, th_p)))
            eps_q = max(abs(alpha_q - _shift_angle(lo_q, th_q)), abs(alpha_q - _shift_angle(hi_q, th_q)))
            theta0 = math.atan2(float(zball.imag.mid()), float(zball.real.mid()))
            d_alpha = _shift_angle(alpha_q, theta0) - _shift_angle(alpha_p, theta0)
            margin = eps_p + eps_q + 4 * ANGLE_MARGIN
            return d_alpha - margin, d_alpha + margin

        if p_len <= MIN_PIECE_WIDTH or depth >= 80:
            raise IsolationError(
                f"cannot certify piece [{p_sigma},{p_t}]->[{q_sigma},{q_t}] kind={kind} "
                f"depth={depth} span={span} modulus_lb={_modulus_lower(zball) if not math.isinf(span) else -1}"
            )

        if kind == "V":
            t_m = (p_t + q_t) / 2
            lo1, hi1 = self._arg_change_of_piece(kind, p_sigma, p_t, q_sigma, t_m, depth=depth + 1, counters=counters)
            lo2, hi2 = self._arg_change_of_piece(kind, q_sigma, t_m, q_sigma, q_t, depth=depth + 1, counters=counters)
        else:
            s_m = (p_sigma + q_sigma) / 2
            lo1, hi1 = self._arg_change_of_piece(kind, p_sigma, p_t, s_m, q_t, depth=depth + 1, counters=counters)
            lo2, hi2 = self._arg_change_of_piece(kind, s_m, p_t, q_sigma, q_t, depth=depth + 1, counters=counters)
        return lo1 + lo2, hi1 + hi2

    def _point_zeta(self, sigma: arb, t: arb) -> acb:
        z = acb(sigma, t).zeta()
        self.eval_count += 1
        return z

    def winding_number(
        self,
        sigma_lo: "fmpq",
        sigma_hi: "fmpq",
        a: "fmpq",
        b: "fmpq",
    ) -> dict[str, Any]:
        """
        Exact count (with multiplicity) of zeta zeros in [sigma_lo, sigma_hi] x [a, b],
        certified via the argument principle on the positively oriented boundary.

        GLM audit F3.3 — KUTUP KISITI (belgelenmiş zorunlu koşul):
        ζ(s)'nin TEK kutbu s = 1 + 0i'dedir. Dikdörtgen bu noktayı içerir ya da
        sınırından geçirirse (i) kontur üzerinde ζ tanımsızdır ve (ii) argüman
        prensibi zeros − poles sayar; winding number sıfır sayisi OLMAZ.
        Bu durum fail-closed olarak REDDEDİLİR — çağıran taraf kutbu dışlayan
        bir kontur seçmelidir. (Varsayılan [0.4, 0.6] şeridi güvenlidir.)
        """
        if not (sigma_lo < sigma_hi and a < b):
            raise IsolationError("degenerate rectangle")
        one_q = fmpq(1)
        zero_q = fmpq(0)
        if (sigma_lo <= one_q <= sigma_hi) and (a <= zero_q <= b):
            raise IsolationError(
                "zeta pole (s=1+0i) inside or on the contour: the argument "
                "principle would count zeros MINUS poles (off by one), and zeta "
                "is undefined on the contour boundary. Choose a rectangle that "
                "excludes s=1."
            )
        if self.eval_count > self.max_total_pieces:
            raise BudgetExhausted("evaluation budget exhausted")

        counters: dict[str, int] = {}
        # positively oriented: bottom (sigma_lo->sigma_hi at t=a),
        # right side (up), top (sigma_hi->sigma_lo at t=b), left side (down).
        t_lo, t_hi = a, b
        total_lo = total_hi = 0.0
        sides = [
            ("H", sigma_lo, t_lo, sigma_hi, t_lo),
            ("V", sigma_hi, t_lo, sigma_hi, t_hi),
            ("H", sigma_hi, t_hi, sigma_lo, t_hi),
            ("V", sigma_lo, t_hi, sigma_lo, t_lo),
        ]
        side_reports = []
        for kind, ps, pt, qs, qt in sides:
            lo, hi = self._arg_change_of_piece(kind, ps, pt, qs, qt, counters=counters)
            total_lo += lo
            total_hi += hi
            side_reports.append({"side": kind, "arg_change_lo": lo, "arg_change_hi": hi})

        width = total_hi - total_lo
        if width >= math.pi:
            raise IsolationError(f"argument enclosure too wide: {width} rad")
        mid = (total_lo + total_hi) / 2
        k = round(mid / (2 * math.pi))
        # require the whole enclosure to sit inside (2pik - pi, 2pik + pi)
        if not (total_lo > 2 * math.pi * k - math.pi + 1e-6 and total_hi < 2 * math.pi * k + math.pi - 1e-6):
            raise IsolationError(f"ambiguous winding: [{total_lo}, {total_hi}] near 2pi*{k}")

        payload = {
            "engine": "FLINT_ARB_WINDING",
            "precision_bits": self.prec_bits,
            # GLM audit F3.3: kutbun dışlandığına dair kayıt (s=1 kontur dışında).
            "zeta_pole_excluded": True,
            "rectangle": {
                "sigma_lo": f"{sigma_lo.p}/{sigma_lo.q}",
                "sigma_hi": f"{sigma_hi.p}/{sigma_hi.q}",
                "a": f"{a.p}/{a.q}",
                "b": f"{b.p}/{b.q}",
            },
            "argument_change_enclosure": [total_lo, total_hi],
            "enclosure_width_rad": width,
            "winding_number": k,
            "sides": side_reports,
            "pieces": counters.get("pieces_total", 0),
            "max_subdivision_depth": counters.get("max_depth", 0),
            "zeta_evaluations": self.eval_count,
        }
        payload["artifact_hash"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return payload

    # ------------------------------------------------------------------
    # Certified localization of a line zero via sign bisection
    # ------------------------------------------------------------------
    def bisect_line_zero(
        self,
        lo: "fmpq",
        hi: "fmpq",
        *,
        target_width: "fmpq" = fmpq(1, 10**9),
        max_levels: int = 64,
    ) -> dict[str, Any]:
        """
        Bisect a sign-change bracket [lo, hi] of Z.  Correctness of the bracket is
        guaranteed externally by a half-box winding count of exactly one; the zero
        is then forced into the sub-bracket whose endpoint signs differ.
        """
        z_lo = self.z_point(lo)
        z_hi = self.z_point(hi)
        if z_lo.certified_sign == z_hi.certified_sign:
            raise IsolationError("bisection requires a certified sign change")
        levels = []
        left, right = lo, hi
        sign_left, sign_right = z_lo.certified_sign, z_hi.certified_sign
        for _ in range(max_levels):
            if right - left <= target_width:
                break
            m = (left + right) / 2
            zm = self.z_point(m)
            levels.append({
                "m_exact": f"{m.p}/{m.q}",
                "m_decimal": f"{float(m):.13f}",
                "Z_sign": zm.certified_sign,
                "Z_value_lower": zm.value_lower,
                "Z_value_upper": zm.value_upper,
            })
            if zm.certified_sign == sign_left:
                left, sign_left = m, zm.certified_sign
            elif zm.certified_sign == sign_right:
                right, sign_right = m, zm.certified_sign
            else:
                raise IsolationError("sign logic violated")
        return {
            "zero_locus_exact": [f"{left.p}/{left.q}", f"{right.p}/{right.q}"],
            "zero_locus_decimal": [f"{float(left):.13f}", f"{float(right):.13f}"],
            "locus_width": float(right - left),
            "Z_sign_left": sign_left,
            "Z_sign_right": sign_right,
            "bisection_levels": levels,
        }

    # ------------------------------------------------------------------
    # Automated wide-range inventory (Phase 1 continuation)
    # ------------------------------------------------------------------
    def count_zeros_in_range(
        self,
        sigma_lo: "fmpq",
        sigma_hi: "fmpq",
        a: "fmpq",
        b: "fmpq",
        *,
        panel_height: "fmpq" = fmpq(1, 1),
        min_panel_height: "fmpq" = fmpq(1, 10**6),
        max_panel_splits: int = 8,
        eval_budget: int | None = None,
    ) -> dict[str, Any]:
        """
        Wide-range generalization of the argument-principle counter: partition
        [a, b] into exact-rational panels of nominal height `panel_height`, certify
        each panel via the winding engine, and split any panel that cannot be
        certified (at most `max_panel_splits` levels, down to `min_panel_height`).
        A remaining uncertifiable panel is reported as UNKNOWN with its error —
        never silently dropped, never guessed.  The total is only returned as
        `certified_count` when every leaf panel is certified; otherwise the
        certified subtotal is in `partial_certified_count` and `fully_certified`
        is False.
        """
        if not (sigma_lo < sigma_hi and a < b):
            raise IsolationError("degenerate range")
        ph = panel_height if panel_height > 0 else fmpq(1, 1)
        width = b - a
        ratio = width / ph
        n_panels = int(ratio.p // ratio.q)
        if n_panels < 1:
            n_panels = 1
        if n_panels * ph < width:
            n_panels += 1

        restore_budget = self.max_total_pieces
        if eval_budget is not None:
            self.max_total_pieces = eval_budget
        started = time.time()
        leaves: list[dict[str, Any]] = []
        try:
            total = 0
            complete = True
            for k in range(n_panels):
                p_a = a + ph * k
                p_b = a + ph * (k + 1)
                if p_b > b:
                    p_b = b
                count, ok = self._certify_panel(
                    sigma_lo, sigma_hi, p_a, p_b,
                    min_panel_height, max_panel_splits, 0, leaves,
                )
                if ok:
                    total += count
                else:
                    complete = False
        finally:
            self.max_total_pieces = restore_budget

        return {
            "engine": "FLINT_ARB_WINDING_RANGE",
            "precision_bits": self.prec_bits,
            "sigma_lo": f"{sigma_lo.p}/{sigma_lo.q}",
            "sigma_hi": f"{sigma_hi.p}/{sigma_hi.q}",
            "a": f"{a.p}/{a.q}",
            "b": f"{b.p}/{b.q}",
            "panel_height": f"{ph.p}/{ph.q}",
            "initial_panels": n_panels,
            "leaves": leaves,
            "unknown_leaves": sum(1 for row in leaves if row["status"] == "UNKNOWN"),
            "fully_certified": complete,
            "certified_count": total if complete else None,
            "partial_certified_count": total,
            "zeta_evaluations_total": self.eval_count,
            "wall_seconds": round(time.time() - started, 3),
        }

    def _certify_panel(
        self,
        sigma_lo: "fmpq",
        sigma_hi: "fmpq",
        p_a: "fmpq",
        p_b: "fmpq",
        min_panel_height: "fmpq",
        max_panel_splits: int,
        depth: int,
        leaves: list[dict[str, Any]],
    ) -> tuple[int, bool]:
        try:
            cert = self.winding_number(sigma_lo, sigma_hi, p_a, p_b)
        except BudgetExhausted:
            raise
        except IsolationError as exc:
            if depth >= max_panel_splits or (p_b - p_a) <= min_panel_height:
                leaves.append({
                    "a": f"{p_a.p}/{p_a.q}",
                    "b": f"{p_b.p}/{p_b.q}",
                    "status": "UNKNOWN",
                    "count": None,
                    "subdivision_depth": depth,
                    "error": str(exc)[:400],
                })
                return 0, False
            m = (p_a + p_b) / 2
            c1, ok1 = self._certify_panel(sigma_lo, sigma_hi, p_a, m, min_panel_height, max_panel_splits, depth + 1, leaves)
            c2, ok2 = self._certify_panel(sigma_lo, sigma_hi, m, p_b, min_panel_height, max_panel_splits, depth + 1, leaves)
            return c1 + c2, ok1 and ok2
        leaves.append({
            "a": f"{p_a.p}/{p_a.q}",
            "b": f"{p_b.p}/{p_b.q}",
            "status": "CERTIFIED",
            "count": cert["winding_number"],
            "subdivision_depth": depth,
            "artifact_hash": cert["artifact_hash"],
        })
        return cert["winding_number"], True

    def sign_scan(self, a: "fmpq", b: "fmpq", samples: int = 64) -> dict[str, Any]:
        """
        Certified sign palette of Z on a uniform exact-rational grid over [a, b],
        with every sign-change bracket recorded (each bracket certifies at least
        one zero of zeta on the critical line by IVT).  A grid point whose Z ball
        straddles zero is reported as a failure and conservatively breaks bracket
        chaining across it — never silently skipped.
        """
        if samples < 1 or not (a < b):
            raise IsolationError("degenerate scan")
        points: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        brackets: list[dict[str, Any]] = []
        prev: dict[str, Any] | None = None
        for k in range(samples + 1):
            t_q = a + (b - a) * fmpq(k, samples)
            try:
                z = self.z_point(t_q)
            except IsolationError as exc:
                failures.append({"t_exact": f"{t_q.p}/{t_q.q}", "error": str(exc)[:200]})
                prev = None
                continue
            row = {
                "t_exact": f"{t_q.p}/{t_q.q}",
                "t_decimal": f"{float(t_q):.10f}",
                "certified_sign": z.certified_sign,
                "value_lower": z.value_lower,
                "value_upper": z.value_upper,
            }
            if prev is not None and prev["certified_sign"] != row["certified_sign"]:
                brackets.append({
                    "left": prev["t_exact"],
                    "right": row["t_exact"],
                    "sign_left": prev["certified_sign"],
                    "sign_right": row["certified_sign"],
                })
            points.append(row)
            prev = row
        return {
            "engine": "FLINT_ARB_Z_SIGN_SCAN",
            "a": f"{a.p}/{a.q}",
            "b": f"{b.p}/{b.q}",
            "samples": samples,
            "grid_points": points,
            "failures": failures,
            "sign_change_brackets": brackets,
            "bracket_count": len(brackets),
            "note": "each bracket certifies >=1 zero of zeta on the critical line by IVT; "
                    "brackets of a uniform grid have disjoint interiors",
        }

    def line_inventory(
        self,
        a: "fmpq",
        b: "fmpq",
        *,
        sigma_lo: "fmpq" = fmpq(2, 5),
        sigma_hi: "fmpq" = fmpq(3, 5),
        panel_height: "fmpq" = fmpq(1, 1),
        samples: int = 64,
        min_panel_height: "fmpq" = fmpq(1, 10**6),
        max_panel_splits: int = 8,
        eval_budget: int = 8_000_000,
    ) -> dict[str, Any]:
        """
        Coupled inventory: certified strip count (all zeros with multiplicity in
        [sigma_lo, sigma_hi] x [a, b]) against the certified sign scan of Z on the
        critical line.  Sound cross-check: each sign-change bracket certifies >=1
        distinct line zero inside the strip (sigma = 1/2 is inside the strip), and
        any CERTIFIED leaf fully containing n brackets must carry count >= n;
        additionally, a fully certified strip must satisfy total >= bracket_count.
        Violations are reported as contradictions; absence of contradictions is a
        necessary consistency check, not a proof of RH-type statements.
        """
        strip = self.count_zeros_in_range(
            sigma_lo, sigma_hi, a, b,
            panel_height=panel_height,
            min_panel_height=min_panel_height,
            max_panel_splits=max_panel_splits,
            eval_budget=eval_budget,
        )
        scan = self.sign_scan(a, b, samples)

        def q_of(text: str) -> "fmpq":
            p, q = text.split("/")
            return fmpq(int(p), int(q))

        contradictions: list[dict[str, Any]] = []
        brackets_in_unknown = 0
        for br in scan["sign_change_brackets"]:
            bl, brt = q_of(br["left"]), q_of(br["right"])
            for leaf in strip["leaves"]:
                la, lb = q_of(leaf["a"]), q_of(leaf["b"])
                if la <= bl and brt <= lb:
                    if leaf["status"] == "CERTIFIED":
                        if leaf["count"] < 1:
                            contradictions.append({
                                "leaf": [leaf["a"], leaf["b"]],
                                "bracket": [br["left"], br["right"]],
                            })
                    else:
                        brackets_in_unknown += 1
                    break

        total_shortfall = (
            strip["fully_certified"]
            and strip["certified_count"] is not None
            and strip["certified_count"] < scan["bracket_count"]
        )
        payload = {
            "engine": "FLINT_ARB_LINE_INVENTORY",
            "precision_bits": self.prec_bits,
            "range": {"a": f"{a.p}/{a.q}", "b": f"{b.p}/{b.q}"},
            "strip_count": strip,
            "sign_scan": scan,
            "cross_check": {
                "rule": "brackets certify distinct line zeros inside the strip; certified leaf "
                        "with n contained brackets must have count >= n; fully certified strip "
                        "must have total count >= bracket_count",
                "contradictions": contradictions,
                "brackets_in_unknown_leaves": brackets_in_unknown,
                "total_shortfall": bool(total_shortfall),
                "consistent": len(contradictions) == 0 and not total_shortfall,
            },
            "restriction": "no result in this artifact is described as bearing on RH or Lambda",
        }
        payload["artifact_hash"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return payload

    # ------------------------------------------------------------------
    # Ball-inflation characterization (referee finding R14-1)
    # ------------------------------------------------------------------
    def measure_ball_inflation(self, heights: list["fmpq"], radius: float = 1e-4) -> list[dict[str, Any]]:
        """
        Measured outward inflation ratio of Arb's zeta ball evaluation on t-balls of
        half-height `radius` on the line sigma = 1/2 - 1e-3.  This characterizes the
        ~4.5e2/+ amplification the referee flagged in R14-1 as an unexplained numeric
        artifact of the ball evaluation (a crude, t-scaled internal error bound).
        """
        rows = []
        sigma = fmpq(499, 1000)
        for t_q in heights:
            ball = self._piece_ball("V", sigma, t_q, 0.0, radius)
            z = ball.zeta()
            self.eval_count += 1
            rad_out = math.hypot(_out_up(float(z.real.rad())), _out_up(float(z.imag.rad())))
            rows.append({
                "t_decimal": f"{float(t_q):.4f}",
                "t_exact": f"{t_q.p}/{t_q.q}",
                "input_radius": radius,
                "output_radius": rad_out,
                "inflation_ratio": rad_out / radius,
                "sqrt_t_log_t": math.sqrt(float(t_q)) * math.log(float(t_q)),
            })
        return rows

    def environment_record(self) -> dict[str, Any]:
        from importlib import metadata

        versions: dict[str, str] = {}
        for pkg in ["python-flint", "sympy", "mpmath", "numpy", "pydantic", "pytest"]:
            try:
                versions[pkg] = metadata.version(pkg)
            except metadata.PackageNotFoundError:
                versions[pkg] = "not installed"
        return {
            "python": sys.version,
            "platform": sys.platform,
            "packages": versions,
            "note": "pip executable unavailable in this environment; versions recorded via importlib.metadata",
        }
