"""A3: Bayesian A/B on request (gold 56) and difference-in-differences, the first causal design (gold 57, 58).
Every number comes from the engine. A causal word is allowed only after the DiD design check passes."""

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import integrate, stats

from .analysis import AnalysisError

PRIORS = {"uniform": (1.0, 1.0), "jeffreys": (0.5, 0.5)}  # Beta(1,1) is the default; Jeffreys is the sensitivity check


def p_b_beats_a(a: stats.rv_continuous, b: stats.rv_continuous) -> float:
    """P(pB > pA) = ∫ f_B(x) F_A(x) dx, integrated where either posterior has mass (a narrow peak hides from plain quad)."""
    lo, hi = min(a.ppf(1e-12), b.ppf(1e-12)), max(a.isf(1e-12), b.isf(1e-12))
    val, _ = integrate.quad(lambda x: b.pdf(x) * a.cdf(x), lo, hi, points=[a.mean(), b.mean()], limit=400, epsabs=1e-12)
    return float(val)


def bayes_ab(counts: dict[str, tuple[int, int]]) -> dict:
    """counts: group -> (rows, conversions), exactly 2 groups; B is the second name in sort order. Beta-Binomial posterior
    is exact (conjugate), so there is no sampler, seed, R-hat or ESS to report."""
    if len(counts) != 2:
        raise AnalysisError("AB_NEEDS_TWO_GROUPS", f"A/B needs exactly 2 groups; found {len(counts)}: {sorted(counts)[:6]}.")
    a, b = sorted(counts)
    arms, priors = [], {}
    for name, (alpha0, beta0) in PRIORS.items():
        post = {g: stats.beta(alpha0 + k, beta0 + n - k) for g, (n, k) in counts.items()}
        priors[name] = {"alpha": alpha0, "beta": beta0, "p_b_beats_a": p_b_beats_a(post[a], post[b])}
        if name == "uniform":
            arms = [{"group": g, "rows": counts[g][0], "conversions": counts[g][1], "rate": counts[g][1] / counts[g][0],
                     "posterior_mean": float(post[g].mean()), "lo": float(post[g].ppf(0.025)), "hi": float(post[g].ppf(0.975))} for g in (a, b)]
    return {"a": a, "b": b, "arms": arms, "priors": priors,
            "method": "Beta-Binomial: prior Beta(1, 1), likelihood binomial, posterior Beta(1 + conversions, 1 + non-conversions) per arm. "
                      "P(B beats A) is the exact integral of the two posteriors (no sampling, so no seed or convergence diagnostics). "
                      "Prior sensitivity: the same with Jeffreys Beta(½, ½)."}


PRETREND_P = 0.05
FEW_CLUSTERS = 30


def did(panel: pd.DataFrame, start: pd.Timestamp) -> dict:
    """panel: unit, month (Timestamp), treated (bool), y (sum per unit-month). Two-way fixed effects
    y ~ unit + month + treated×post with errors clustered by unit; with one start date this is the classic DiD.
    Design check before any causal word: >= 3 pre months, both groups seen before and after, and a pre-period
    treated×time slope that does not reject at 5%."""
    panel = panel.dropna(subset=["y"]).assign(post=lambda p: p["month"] >= start)  # a unit-month with no outcome is not a zero
    pre_months = sorted(panel.loc[~panel["post"], "month"].unique())
    post_months = sorted(panel.loc[panel["post"], "month"].unique())
    units = panel.groupby("treated")["unit"].nunique().to_dict()
    n_t, n_c = int(units.get(True, 0)), int(units.get(False, 0))
    if n_t < 2 or n_c < 2:
        raise AnalysisError("DID_TOO_FEW_UNITS", f"Difference-in-differences needs at least 2 treated and 2 comparison units; found {n_t} treated and {n_c} comparison.")
    if not post_months:
        raise AnalysisError("DID_NO_POST_PERIOD", f"No data from {start.date()} on, so there is no after period.")
    reasons = []
    if len(pre_months) < 3:
        reasons.append(f"only {len(pre_months)} months before the change (3 needed to check the trends)")
    seen = panel.groupby(["treated", "post"]).size()
    if any((t, p) not in seen.index for t in (True, False) for p in (True, False)):
        reasons.append("a group has no rows before or after the change")
    pretrend_p = None
    pre = panel.loc[~panel["post"]].assign(t=lambda d: d["month"].rank(method="dense"), tr=lambda d: d["treated"].astype(float))
    if len(pre_months) >= 3:
        fit = smf.ols("y ~ C(unit) + C(month) + tr:t", pre).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(pre["unit"])[0]}, use_t=True)
        pretrend_p = float(fit.pvalues["tr:t"])
        if pretrend_p < PRETREND_P:
            reasons.append(f"the treated units' trend before the change differs from the comparison units' (pre-trend test p = {pretrend_p:.2g})")
    d = panel.assign(tp=(panel["treated"] & panel["post"]).astype(float))
    fit = smf.ols("y ~ C(unit) + C(month) + tp", d).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d["unit"])[0]}, use_t=True)
    lo, hi = (float(x) for x in fit.conf_int().loc["tp"])
    means = (panel.groupby(["month", "treated"])["y"].mean().unstack().rename(columns={True: "treated", False: "comparison"})
             .reset_index().assign(month=lambda m: m["month"].dt.strftime("%Y-%m"), period=lambda m: np.where(m["month"] >= start.strftime("%Y-%m"), "after", "before")))
    warnings = []
    if n_t + n_c < FEW_CLUSTERS:
        warnings.append({"code": "FEW_CLUSTERS", "message": f"Only {n_t + n_c} units: clustered standard errors are rough with under {FEW_CLUSTERS}; read the interval loosely."})
    if reasons:
        warnings.insert(0, {"code": "CAUSAL_CLAIM_BLOCKED", "message": "Design check failed: " + "; ".join(reasons) + ". The difference is reported as an association only."})
    return {"estimate": float(fit.params["tp"]), "se": float(fit.bse["tp"]), "lo": lo, "hi": hi, "p": float(fit.pvalues["tp"]),
            "design": {"passed": not reasons, "reasons": reasons, "pre_periods": len(pre_months), "post_periods": len(post_months),
                       "units": {"treated": n_t, "control": n_c}, "pretrend_p": pretrend_p},
            "means": means[["month", "period", "treated", "comparison"]].to_dict("records"), "warnings": warnings,
            "method": "Two-way fixed effects: outcome per unit-month ~ unit + month + (treated × after), standard errors clustered by unit "
                      f"(t with units − 1 degrees of freedom). Pre-trend test: treated × month slope before the change, alarm at p < {PRETREND_P}."}
