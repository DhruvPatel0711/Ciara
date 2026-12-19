"""Statistical tools with method gates (research 15-Phase/09, Statistical Methods Catalogue).
The router picks the method from the data; every result carries n, effect in business units, CI, diagnostics,
warnings and an 'association' interpretation level. Nothing here is causal."""

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.oneway import anova_oneway
from statsmodels.stats.outliers_influence import variance_inflation_factor
from statsmodels.stats.diagnostic import het_breuschpagan
import statsmodels.api as sm

MIN_CELL = 10  # groups smaller than this are not shown or narrated (small-cell suppression)
WARN_N = 20
MAX_GROUPS = 20
BOOT = 2000
SEED = 42


class StatsError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def route(outcome_kind: str, group_kind: str | None, n_groups: int, skew: float | None) -> tuple[str, list[dict]]:
    """Pick a method and say why the others were rejected."""
    if outcome_kind == "numeric" and group_kind == "numeric":
        return "correlation", [{"method": "ols", "why": "one predictor: correlation answers the question; regression needs more design"}]
    if outcome_kind == "category" and group_kind == "category":
        return "chi_square", []
    if outcome_kind == "numeric" and group_kind == "category":
        skewed = skew is not None and abs(skew) > 1
        if n_groups == 2:
            return ("mann_whitney", [{"method": "welch_t", "why": f"outcome is skewed (skew {skew:.1f}); means are pulled by large values"}]) if skewed \
                else ("welch_t", [{"method": "student_t", "why": "Welch does not assume equal variances"}])
        return ("kruskal_wallis", [{"method": "welch_anova", "why": f"outcome is skewed (skew {skew:.1f})"}]) if skewed \
            else ("welch_anova", [{"method": "one_way_anova", "why": "Welch does not assume equal variances"}])
    raise StatsError("NO_METHOD", "No supported method for this combination of columns.")


def suppress(df: pd.DataFrame, group: str) -> tuple[pd.DataFrame, list[dict]]:
    counts = df[group].value_counts()
    small = counts[counts < MIN_CELL]
    warnings = []
    if len(small):
        warnings.append({"code": "SMALL_CELL_SUPPRESSED", "message": f"{len(small)} group(s) with fewer than {MIN_CELL} rows are left out."})
        df = df[~df[group].isin(small.index)]
    if df[group].nunique() < 2:
        raise StatsError("SAMPLE_TOO_SMALL", f"Fewer than 2 groups have at least {MIN_CELL} rows.")
    return df, warnings


def describe(df: pd.DataFrame, outcome: str, group: str) -> list[dict]:
    g = df.groupby(group, observed=True)[outcome]
    out = g.agg(n="count", mean="mean", sd="std", median="median", q1=lambda s: s.quantile(0.25), q3=lambda s: s.quantile(0.75)).reset_index()
    return [{k: (v.item() if hasattr(v, "item") else v) for k, v in r.items()} for r in out.to_dict(orient="records")]


def fifths(df: pd.DataFrame, outcome: str, x: str) -> list[dict]:
    """The outcome within up to five equal-sized steps of x, so a link between two numbers can be drawn and read. Empty when x has too few
    different values or a step too few rows."""
    from .evidence import fmt

    df = df.dropna().astype(float)
    df = df.assign(step=pd.qcut(df[x], 5, duplicates="drop"))
    if df["step"].nunique() < 3 or df["step"].value_counts().loc[lambda n: n > 0].min() < MIN_CELL:
        return []
    ends = df.groupby("step", observed=True)[x].agg(["min", "max"])
    names = [fmt(lo, "num") if lo == hi else f"{fmt(lo, 'num')} to {fmt(hi, 'num')}" for lo, hi in ends.itertuples(index=False)]
    rows = describe(df[[outcome, "step"]], outcome, "step")
    return [{"g": n, **{k: v for k, v in r.items() if k != "step"}} for r, n in zip(rows, names)] if len(set(names)) == len(names) else []


def boot_ci(a: np.ndarray, b: np.ndarray, fn) -> tuple[float, float]:
    rng = np.random.default_rng(SEED)
    d = [fn(rng.choice(a, len(a))) - fn(rng.choice(b, len(b))) for _ in range(BOOT)]
    return float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def two_groups(df: pd.DataFrame, outcome: str, group: str, method: str) -> dict:
    (la, a), (lb, b) = sorted(((k, v[outcome].to_numpy()) for k, v in df.groupby(group, observed=True)), key=lambda kv: -np.median(kv[1]))
    warnings = [{"code": "SAMPLE_SMALL", "message": f"Fewer than {WARN_N} rows in a group; treat the result with care."}] if min(len(a), len(b)) < WARN_N else []
    if method == "welch_t":
        r = stats.ttest_ind(a, b, equal_var=False)
        ci = r.confidence_interval()
        pooled = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
        effect = {"kind": "mean_difference", "value": float(a.mean() - b.mean()), "ci_low": float(ci.low), "ci_high": float(ci.high),
                  "standardized": {"name": "cohen_d", "value": float((a.mean() - b.mean()) / pooled) if pooled else None}}
        test = {"name": "Welch t-test", "statistic": float(r.statistic), "df": float(r.df), "p": float(r.pvalue)}
    else:
        r = stats.mannwhitneyu(a, b, alternative="two-sided")
        lo, hi = boot_ci(a, b, np.median)
        effect = {"kind": "median_difference", "value": float(np.median(a) - np.median(b)), "ci_low": lo, "ci_high": hi,
                  "ci_method": f"bootstrap percentile, {BOOT} resamples, seed {SEED}",
                  "standardized": {"name": "rank_biserial", "value": float(2 * r.statistic / (len(a) * len(b)) - 1)}}
        test = {"name": "Mann–Whitney U", "statistic": float(r.statistic), "p": float(r.pvalue),
                "note": "tests whether one group tends to have larger values, not strictly a difference in medians"}
    return {"groups": [str(la), str(lb)], "effect": effect, "test": test, "warnings": warnings}


def many_groups(df: pd.DataFrame, outcome: str, group: str, method: str) -> dict:
    parts = {str(k): v[outcome].to_numpy() for k, v in df.groupby(group, observed=True)}
    vals = list(parts.values())
    allv = np.concatenate(vals)
    if method == "welch_anova":
        r = anova_oneway(vals, use_var="unequal")
        ss_between = sum(len(v) * (v.mean() - allv.mean()) ** 2 for v in vals)
        ss_total = ((allv - allv.mean()) ** 2).sum()
        test = {"name": "Welch ANOVA", "statistic": float(r.statistic), "df": [float(r.df_num), float(r.df_denom)], "p": float(r.pvalue)}
        effect = {"kind": "eta_squared", "value": float(ss_between / ss_total) if ss_total else None}
        pair = lambda x, y: stats.ttest_ind(x, y, equal_var=False).pvalue  # noqa: E731
    else:
        r = stats.kruskal(*vals)
        test = {"name": "Kruskal–Wallis", "statistic": float(r.statistic), "p": float(r.pvalue)}
        effect = {"kind": "epsilon_squared", "value": float(r.statistic / (len(allv) - 1))}
        pair = lambda x, y: stats.mannwhitneyu(x, y, alternative="two-sided").pvalue  # noqa: E731
    names = list(parts)
    pairs = [(names[i], names[j]) for i in range(len(names)) for j in range(i + 1, len(names))]
    raw = [float(pair(parts[x], parts[y])) for x, y in pairs]
    adj = multipletests(raw, method="holm")[1] if raw else []
    posthoc = [{"a": x, "b": y, "p": p, "p_adjusted": float(q), "correction": "holm"} for (x, y), p, q in zip(pairs, raw, adj)]
    return {"groups": names, "effect": effect, "test": test, "posthoc": posthoc, "warnings": []}


def chi_square(df: pd.DataFrame, a: str, b: str) -> dict:
    table = pd.crosstab(df[a], df[b])
    chi2, p, dof, expected = stats.chi2_contingency(table)
    n = table.to_numpy().sum()
    v = float(np.sqrt(chi2 / (n * (min(table.shape) - 1)))) if min(table.shape) > 1 else None
    out = {"groups": [str(x) for x in table.index], "test": {"name": "Chi-square", "statistic": float(chi2), "df": int(dof), "p": float(p)},
           "effect": {"kind": "cramers_v", "value": v}, "warnings": [],
           "table": {"rows": [str(x) for x in table.index], "columns": [str(x) for x in table.columns], "counts": table.to_numpy().tolist()}}
    if (expected < 5).any():
        if table.shape == (2, 2):
            odds, fp = stats.fisher_exact(table.to_numpy())
            out["test"] = {"name": "Fisher exact", "p": float(fp), "odds_ratio": float(odds)}
        out["warnings"].append({"code": "EXPECTED_COUNT_LOW", "message": "Some expected counts are below 5" + ("; used Fisher's exact test." if table.shape == (2, 2) else "; the chi-square p-value is unreliable.")})
    return out


def correlation(df: pd.DataFrame, x: str, y: str) -> dict:
    p = stats.pearsonr(df[x], df[y])
    s = stats.spearmanr(df[x], df[y])
    n = len(df)
    z, se = np.arctanh(s.statistic), 1 / np.sqrt(n - 3) if n > 3 else np.nan
    warnings = []
    if abs(p.statistic - s.statistic) > 0.2:
        warnings.append({"code": "CORRELATION_FORM", "message": "Pearson and Spearman disagree: the link is not a straight line or is driven by a few extreme values."})
    ci = p.confidence_interval()
    return {"test": {"name": "Pearson and Spearman correlation", "p": float(p.pvalue)},
            "effect": {"kind": "pearson_r", "value": float(p.statistic), "ci_low": float(ci.low), "ci_high": float(ci.high),
                       "spearman": {"value": float(s.statistic), "ci_low": float(np.tanh(z - 1.96 * se)), "ci_high": float(np.tanh(z + 1.96 * se)), "p": float(s.pvalue)}},
            "warnings": warnings}


def ols(df: pd.DataFrame, outcome: str, predictors: list[str]) -> dict:
    x = sm.add_constant(df[predictors].astype(float))
    m = sm.OLS(df[outcome].astype(float), x).fit()
    infl = m.get_influence()
    vif = {p: float(variance_inflation_factor(x.to_numpy(), i + 1)) for i, p in enumerate(predictors)} if len(predictors) > 1 else {}
    bp = het_breuschpagan(m.resid, x)
    warnings = [{"code": "COLLINEARITY", "message": f"{k} overlaps strongly with other predictors (VIF {v:.1f})."} for k, v in vif.items() if v > 5]
    if bp[1] < 0.05:
        warnings.append({"code": "HETEROSCEDASTICITY", "message": "Spread of errors changes with the prediction; coefficient p-values may be optimistic."})
    ci = m.conf_int()
    return {"test": {"name": "OLS regression", "r_squared": float(m.rsquared), "n": int(m.nobs), "p": float(m.f_pvalue)},
            "coefficients": [{"term": t, "estimate": float(m.params[t]), "ci_low": float(ci.loc[t, 0]), "ci_high": float(ci.loc[t, 1]), "p": float(m.pvalues[t])} for t in m.params.index],
            "diagnostics": {"vif": vif, "breusch_pagan_p": float(bp[1]), "max_cooks_distance": float(infl.cooks_distance[0].max())},
            "warnings": warnings, "interpretation": "conditional association; coefficients are not causal effects"}


def power_n(effect_size: float, alpha: float = 0.05, power: float = 0.8) -> dict:
    from statsmodels.stats.power import TTestIndPower
    n = TTestIndPower().solve_power(effect_size=effect_size, alpha=alpha, power=power)
    return {"n_per_group": int(np.ceil(n)), "assumptions": {"effect_size_d": effect_size, "alpha": alpha, "power": power, "test": "two-sided Welch-type t"}}


def run(df: pd.DataFrame, outcome: str, group: str, kinds: dict[str, str]) -> dict:
    """df has the outcome and group columns only. kinds: column -> 'numeric' | 'category'."""
    df = df.dropna()
    n0 = len(df)
    warnings = []
    if kinds[group] == "category":
        if df[group].nunique() > MAX_GROUPS:
            raise StatsError("TOO_MANY_GROUPS", f"'{group}' has more than {MAX_GROUPS} groups; pick a coarser column.")
        df, warnings = suppress(df, group)
    skew = None
    if kinds[outcome] == "numeric" and len(df) > 2:
        resid = df[outcome] - df.groupby(group)[outcome].transform("mean") if kinds[group] == "category" else df[outcome]
        skew = float(stats.skew(resid))  # within-group shape; group differences must not count as skew
    method, rejected = route(kinds[outcome], kinds[group], df[group].nunique() if kinds[group] == "category" else 0, skew)
    if method == "correlation":
        res = correlation(df, group, outcome)
    elif method == "chi_square":
        res = chi_square(df, group, outcome)
    elif method in ("welch_t", "mann_whitney"):
        res = two_groups(df, outcome, group, method)
    else:
        res = many_groups(df, outcome, group, method)
    res["method"] = method
    res["rejected"] = rejected
    res["n"] = len(df)
    res["n_dropped_missing_or_suppressed"] = n0 - len(df)
    res["skew"] = skew
    res["warnings"] = warnings + res["warnings"]
    res["interpretation"] = "association"
    if kinds[group] == "category" and kinds[outcome] == "numeric":
        res["describe"] = describe(df, outcome, group)
    return res


SRM_P = 0.001  # the usual sample-ratio-mismatch alarm level
SRM_NAME = r"\b(variant|arm|bucket|experiment|treatment|ab|a b|test group)\b"


def srm_check(counts: dict[str, int], expected: dict[str, float] | None) -> dict:
    """Gold 4: an experiment whose groups are not split as designed is broken; no effect is reported (chi-square goodness of fit)."""
    names = sorted(counts)
    shares = expected or {n: 1 / len(names) for n in names}
    if set(shares) != set(names):
        raise StatsError("SRM_SPLIT_INVALID", f"Expected split names {sorted(shares)} do not match the groups {names}.")
    total, w = sum(counts.values()), sum(shares.values())
    obs = [counts[n] for n in names]
    exp = [total * shares[n] / w for n in names]
    p = float(stats.chisquare(obs, exp).pvalue)
    if p < SRM_P:
        detail = ", ".join(f"{n}: {counts[n]:,} (expected {e:,.0f})" for n, e in zip(names, exp))
        raise StatsError("SAMPLE_RATIO_MISMATCH", f"The groups are not split as designed ({detail}; chi-square p = {p:.2g}). "
                         "Fix the assignment or logging before reading any effect.")
    return {"p": p, "observed": dict(zip(names, obs)), "expected": dict(zip(names, exp))}


def segment_reversal(df: pd.DataFrame, outcome: str, group: str, segment: str) -> tuple[list[dict], dict | None]:
    """Gold 26 (Simpson): the overall difference between 2 groups points one way and every segment's points the other."""
    levels = sorted(df[group].unique())
    if len(levels) != 2:
        return [], None
    a, b = levels
    overall = df.loc[df[group] == a, outcome].mean() - df.loc[df[group] == b, outcome].mean()
    rows = []
    for s, part in df.groupby(segment, observed=True):
        ga, gb = part.loc[part[group] == a, outcome], part.loc[part[group] == b, outcome]
        if len(ga) >= MIN_CELL and len(gb) >= MIN_CELL:
            rows.append({"segment": str(s), "a": a, "b": b, "mean_a": float(ga.mean()), "mean_b": float(gb.mean()),
                         "difference": float(ga.mean() - gb.mean()), "n": int(len(ga) + len(gb))})
    reversed_ = bool(rows) and overall != 0 and all(r["difference"] * overall < 0 for r in rows)
    warning = {"code": "SIMPSON_REVERSAL", "message": f"Overall, {a} minus {b} is {overall:+.3g}, but inside every {segment} the "
               f"difference has the opposite sign. The groups are mixed differently across {segment}; compare within {segment}, "
               "and read neither as a cause."} if reversed_ else None
    return rows, warning
