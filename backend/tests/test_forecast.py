"""A2: a model forecast is shown only when it beats same-month-last-year on a held-out year; short history is refused."""

import numpy as np
import pytest

from ciara.engine.analysis import AnalysisError
from ciara.engine.forecast import build_forecast, forecast_series, horizon_of, select


def test_select_needs_a_win_over_the_baseline():
    assert select({"ets": 5.0, "arima": 7.0}, 6.0) == "ets"
    assert select({"ets": 8.0, "arima": 6.0}, 6.0) is None  # a tie is not a win
    assert select({}, 6.0) is None


def test_seasonal_series_forecast_beats_baseline():
    t = np.arange(48)
    rng = np.random.default_rng(1)
    truth = lambda i: 1000 + 4 * i + 300 * np.sin(2 * np.pi * i / 12)  # noqa: E731
    y = truth(t) + rng.normal(0, 20, 48)
    out = forecast_series(list(y), 3)
    assert out["model"] in ("ets", "arima") and out["mae"][out["model"]] < out["mae_naive"]
    assert out["strength"] > 0.8 and len(out["seasonal"]) == 48
    for i, v in enumerate(out["forecast"]):
        assert abs(v - truth(48 + i)) < 60, (i, v, truth(48 + i))
        assert out["lo"][i] < v < out["hi"][i]


def test_no_win_shows_the_labelled_baseline(monkeypatch):
    from ciara.engine import forecast
    monkeypatch.setattr(forecast, "select", lambda mae, naive: None)
    y = list(1000 + 300 * np.sin(2 * np.pi * np.arange(40) / 12))
    out = forecast_series(y, 2)
    assert out["model"] == "seasonal_naive" and out["forecast"] == [y[-12], y[-11]] and out["lo"] == [None, None]


def test_horizon_words():
    assert horizon_of("forecast net sales for the next 6 months") == 6
    assert horizon_of("forecast net sales next quarter") == 3
    assert horizon_of("what will net sales be next month") == 1
    assert horizon_of("forecast net sales") == 3


def card(months: int) -> dict:
    return {"columns": [{"name": "invoice_date", "role": "timestamp", "physical_type": "DATE", "semantic_type": "date",
                         "min": "2020-01-01", "max": f"{2020 + (months - 1) // 12}-{(months - 1) % 12 + 1:02d}-28"},
                        {"name": "net", "role": "measure", "physical_type": "DOUBLE", "semantic_type": "money"}],
            "candidate_metrics": [{"id": "net_sales", "name": "Net sales", "say": ["net sales"], "kind": "sum", "unit": "INR",
                                   "format": "inr", "columns": ["net"], "formula": "sum(net)"}]}


def test_short_history_refused_with_its_length():
    with pytest.raises(AnalysisError) as e:
        build_forecast("forecast net sales for the next 3 months", card(30), None)
    assert e.value.code == "FORECAST_NOT_SUPPORTED" and "30 months" in e.value.message


def test_forecast_by_group_refused():
    with pytest.raises(AnalysisError) as e:
        build_forecast("forecast net sales by region next month", card(40), None)
    assert e.value.code == "FORECAST_NOT_SUPPORTED"


def test_figures_use_sierra_tokens_not_plotly_or_gold():
    from ciara.engine.report import SIERRA, forecast_figure
    rows = [{"month": f"2025-{m:02d}", "kind": "actual", "net": 100.0 + m, "lo": None, "hi": None} for m in range(1, 4)]
    rows += [{"month": "2025-04", "kind": "forecast", "net": 104.0, "lo": 90.0, "hi": 118.0}]
    meta = {"metric_id": "net", "metric": "Net sales", "unit": "INR", "format": "inr", "model": "ets"}
    _, fig = forecast_figure({"rows": rows, "metadata": meta})
    actual, forecast, band = fig["data"]
    assert (actual["line"]["color"], forecast["line"]["color"], band["fillcolor"]) == (SIERRA["muted"], SIERRA["data"], SIERRA["data"] + "33")
    assert fig["layout"]["font"]["color"] == SIERRA["ink"] and fig["layout"]["yaxis"]["gridcolor"] == SIERRA["grid"]
    assert fig["layout"]["yaxis"]["title"]["text"] == "Net sales (₹)"
