"""Stats tools on synthetic data with known answers (seeded)."""

import numpy as np
import pandas as pd
import pytest

from ciara.engine.stats import StatsError, ols, power_n, run

rng = np.random.default_rng(1)
NUM, CAT = "numeric", "category"


def frame(groups: dict[str, np.ndarray]) -> pd.DataFrame:
    return pd.DataFrame([(k, v) for k, vals in groups.items() for v in vals], columns=["g", "y"])


def test_two_symmetric_groups_use_welch_and_ci_covers_truth():
    df = frame({"A": rng.normal(120, 20, 200), "B": rng.normal(100, 40, 150)})
    r = run(df, "y", "g", {"y": NUM, "g": CAT})
    assert r["method"] == "welch_t" and r["groups"] == ["A", "B"]
    e = r["effect"]
    assert e["kind"] == "mean_difference" and e["ci_low"] < 20 < e["ci_high"] and r["test"]["p"] < 0.001
    assert r["interpretation"] == "association" and len(r["describe"]) == 2


def test_skewed_groups_route_to_mann_whitney_with_bootstrap_ci():
    df = frame({"Online": rng.lognormal(7, 1.2, 300), "Store": rng.lognormal(6.6, 1.2, 300)})
    r = run(df, "y", "g", {"y": NUM, "g": CAT})
    assert r["method"] == "mann_whitney" and r["rejected"][0]["method"] == "welch_t"
    assert r["effect"]["kind"] == "median_difference" and r["effect"]["ci_low"] < r["effect"]["value"] < r["effect"]["ci_high"]
    assert -1 <= r["effect"]["standardized"]["value"] <= 1


def test_many_groups_with_holm_posthoc_and_small_cell_suppression():
    df = frame({"N": rng.normal(10, 2, 80), "S": rng.normal(12, 2, 80), "E": rng.normal(10, 2, 80), "W": rng.normal(10, 2, 5)})
    r = run(df, "y", "g", {"y": NUM, "g": CAT})
    assert r["method"] == "welch_anova" and set(r["groups"]) == {"N", "S", "E"}
    assert r["warnings"][0]["code"] == "SMALL_CELL_SUPPRESSED" and r["n_dropped_missing_or_suppressed"] == 5
    assert len(r["posthoc"]) == 3 and all(p["p_adjusted"] >= p["p"] for p in r["posthoc"])
    assert 0 < r["effect"]["value"] < 1


def test_too_small_raises():
    with pytest.raises(StatsError) as e:
        run(frame({"A": rng.normal(0, 1, 5), "B": rng.normal(0, 1, 50)}), "y", "g", {"y": NUM, "g": CAT})
    assert e.value.code == "SAMPLE_TOO_SMALL"


def test_chi_square_switches_to_fisher_on_small_expected_counts():
    df = pd.DataFrame({"returned": ["yes"] * 3 + ["no"] * 37 + ["yes"] * 1 + ["no"] * 39,
                       "channel": ["Online"] * 40 + ["Store"] * 40})
    r = run(df, "returned", "channel", {"returned": CAT, "channel": CAT})
    assert r["method"] == "chi_square" and r["test"]["name"] == "Fisher exact"
    assert r["warnings"][-1]["code"] == "EXPECTED_COUNT_LOW"


def test_correlation_driven_by_outlier_is_flagged():
    x = np.r_[rng.normal(0, 1, 60), 25]
    y = np.r_[rng.normal(0, 1, 60), 25]
    r = run(pd.DataFrame({"x": x, "y": y}), "y", "x", {"x": NUM, "y": NUM})
    assert r["method"] == "correlation" and r["effect"]["value"] > 0.5
    assert any(w["code"] == "CORRELATION_FORM" for w in r["warnings"])


def test_ols_flags_collinearity_and_is_not_causal():
    a = rng.normal(0, 1, 200)
    df = pd.DataFrame({"a": a, "b": a + rng.normal(0, 0.05, 200), "y": 3 * a + rng.normal(0, 1, 200)})
    r = ols(df, "y", ["a", "b"])
    assert any(w["code"] == "COLLINEARITY" for w in r["warnings"]) and "not causal" in r["interpretation"]


def test_power():
    assert power_n(0.5)["n_per_group"] == 64


def test_skew_is_measured_within_groups():
    # two tight symmetric groups far apart: pooled values look bimodal/skewed, residuals do not
    df = frame({"A": rng.normal(1000, 5, 300), "B": rng.normal(10, 5, 30)})
    assert run(df, "y", "g", {"y": NUM, "g": CAT})["method"] == "welch_t"


def test_did_skips_unit_months_with_no_outcome():
    # W1 (OWID covid): unit-months where every value is missing sum to NULL; OLS dropped them but the cluster groups did
    # not, and the fit crashed with "weights and list don't have the same length" (HTTP 500).
    import numpy as np
    import pandas as pd

    from ciara.engine.experiments import did
    months = pd.date_range("2021-01-01", periods=8, freq="MS")
    rows = [{"unit": u, "month": m, "treated": u in ("A", "B"), "y": float(10 + i + (5 if u in ("A", "B") and i >= 4 else 0) + k)}
            for k, u in enumerate("ABCDEF") for i, m in enumerate(months)]
    panel = pd.DataFrame(rows)
    panel.loc[(panel["unit"] == "C") & (panel["month"] < months[2]), "y"] = np.nan  # no data reported yet
    res = did(panel, months[4])
    assert res["design"]["units"] == {"treated": 2, "control": 4}
    assert abs(res["estimate"] - 5) < 1e-6
