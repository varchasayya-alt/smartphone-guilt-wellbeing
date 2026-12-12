"""Exploratory DISCONNECT P5 reruns. Run python p5_exploratory.py beside analyze.py.

Only the full linked Parquet is read. Outputs are aggregate estimates and checks.
The sibling analyze.py supplies the original P5 row construction and an independent
within-person cross-product implementation. No prediction scoring is performed.
"""
from pathlib import Path
import hashlib
import io
import json
import platform
import warnings

import duckdb
import numpy as np
import pandas as pd
import scipy
import statsmodels.api as sm
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits

import analyze


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "DISCONNECT_linked_42781_beeps.parquet"
KEY = ["pid", "d"]
DRAWS, SEED = 10000, 20261212
JOINT = ("R", "Lag", "Weekend", "Beeps", "Minutes")


def build_days():
    # Compare the rebuilt daily data against the exact original Model A pipeline.
    ref = analyze.prepare(DATA, False)[-1].rename(columns={"weekend": "Weekend"})
    raw = DATA.read_bytes()
    with duckdb.connect(config={"threads": 1}) as db:
        rel = db.read_parquet(io.BytesIO(raw))
        fields = rel.columns
        df = rel.project("""
          guilt_release__ppcode as pid, cast(guilt_release__day as integer) as d,
          cast(guilt_release__beep as integer) as b,
          pressure_release__timeStampStart_offset as stamp,
          pressure_release__timeStampStop_offset as stopped,
          pressure_release__questionListName as form,
          try_cast(guilt_release__wellbeing_daily as double) as Y,
          try_cast(guilt_release__guilt as double) as G,
          try_cast(pressure_release__rushed_recoded as double) as R,
          nullif(trim(pressure_release__activity_1_imageChoice_index),'') as act,
          pressure_release__activity_11 as L,
          cast(pressure_release__total_duration as double) as minutes
        """).df().sort_values(KEY + ["b"]).reset_index(drop=True)
    assert (len(df), df.pid.nunique(), len(fields)) == (42781, 774, 107)
    assert not df.duplicated(KEY + ["b"]).any()
    assert df[["stamp", "stopped"]].notna().all().all()
    assert np.isfinite(df.minutes).all() and df.minutes.ge(0).all()
    for v in ["G", "R", "Y"]:
        df.loc[~df[v].isin(range(1, 8)), v] = np.nan
    evening = df.form.eq("ON/OFF AVOND")
    eve = df.loc[evening & df.Y.notna(), KEY + ["stamp", "Y", "minutes"]].copy()
    eve = eve.rename(columns={"stamp": "end", "minutes": "evening_minutes"})
    assert not eve.duplicated(KEY).any()
    eve["Weekend"] = eve.end.dt.day_of_week.ge(5).astype(int)
    # Include all valid prior evenings, even if that day had no earlier leisure.
    # A previous observed row separated by a gap cannot supply the lag.
    lag = eve[KEY + ["end", "Y"]].rename(columns={"end": "previous", "Y": "Lag"})
    lag["d"] += 1
    eve = eve.merge(lag, how="left", on=KEY, validate="1:1")
    gap = eve.end.dt.normalize() - eve.previous.dt.normalize()
    assert gap[eve.Lag.notna()].eq(pd.Timedelta(days=1)).all()
    before = df.loc[~evening].merge(eve[KEY + ["end"]], on=KEY, validate="m:1")
    assert (before.stamp < before.end).all() and (before.stopped < before.end).all()
    before["spans_dates"] = before.stamp.dt.normalize().ne(before.end.dt.normalize())
    leisure = before.loc[before.L.eq(1) & before[["act", "G", "R"]].notna().all(axis=1)]
    exposure = leisure.groupby(KEY, as_index=False).agg(
        G=("G", "mean"), R=("R", "mean"), n=("b", "size"), LeisureMinutes=("minutes", "mean"))
    early = before.groupby(KEY, as_index=False).agg(
        Earlier=("b", "size"), DayR=("R", "mean"), Minutes=("minutes", "sum"),
        spans_dates=("spans_dates", "max"))
    counts = df.groupby(KEY, as_index=False).size().rename(columns={"size": "Beeps"})
    days = exposure.merge(eve, on=KEY, validate="1:1").merge(
        early, on=KEY, validate="1:1").merge(counts, on=KEY, validate="1:1")
    assert days.Beeps.eq(days.Earlier + 1).all()
    days["ThroughEvening"] = days.Minutes + days.evening_minutes
    pd.testing.assert_frame_equal(
        days[ref.columns].sort_values(KEY).reset_index(drop=True),
        ref.sort_values(KEY).reset_index(drop=True), check_exact=True)
    assert days[["G", "Y", "DayR", "LeisureMinutes", *JOINT]].drop(
        columns="Lag").notna().all().all()
    previous_p5 = days[KEY].copy()
    previous_p5["d"] += 1
    other_lags = days.loc[days.Lag.notna(), KEY].merge(
        previous_p5, how="left", on=KEY, indicator=True)._merge.eq("left_only").sum()
    checks = {
        "analysis": "Exploratory full-file P5", "file": DATA.name,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "analyze_py_sha256": hashlib.sha256(Path(analyze.__file__).read_bytes()).hexdigest(),
        "versions": dict(python=platform.python_version(), duckdb=duckdb.__version__,
                         pandas=pd.__version__, numpy=np.__version__, scipy=scipy.__version__,
                         statsmodels=sm.__version__),
        "rows": len(df), "fields": len(fields), "participants": df.pid.nunique(),
        "observed_evenings": len(eve), "eligible_days": len(days),
        "eligible_people": days.pid.nunique(), "prior_leisure_beeps": len(leisure),
        "days_with_lag": int(days.Lag.count()), "lag_from_non_P5_days": int(other_lags),
        "days_missing_lag": int(days.Lag.isna().sum()),
        "days_with_beeps_on_multiple_local_dates": int(days.spans_dates.sum()),
        "days_zero_earlier_minutes": int(days.Minutes.eq(0).sum()),
        "days_zero_minutes_through_evening": int(days.ThroughEvening.eq(0).sum()),
        "min_beeps": int(days.Beeps.min()), "max_beeps": int(days.Beeps.max()),
        "bootstrap_draws": DRAWS, "seed": SEED, "original_P5_days_matched_exactly": True,
    }
    return days, checks


def specifications():
    # One control at a time from guilt alone, and each addition to original P5.
    models = {"Guilt only": (), "P5": ("R",)}
    for name in ("Lag", "Weekend", "Beeps", "Minutes", "DayR"):
        models["Guilt + " + name] = (name,)
        models["P5 + " + name] = ("R", name)
    models["Joint except lag"] = ("R", "Weekend", "Beeps", "Minutes")
    models["Joint"] = JOINT
    models["Joint + DayR"] = JOINT + ("DayR",)
    models["Joint replacing R with DayR"] = ("DayR", *JOINT[1:])
    return models


def fit(z, controls, weights, people):
    # Every daily predictor enters as its participant mean and its deviation.
    # Recompute both after any row restriction. Guilt is the first within term.
    cols = ["G", *controls]
    means = z.groupby("pid")[cols].transform("mean")
    dev = z[cols] - means
    X = sm.add_constant(pd.concat([means.add_prefix("mean_"), dev], axis=1).astype(float),
                        has_constant="add")
    assert np.linalg.matrix_rank(X.to_numpy()) == X.shape[1]
    with warnings.catch_warnings(record=True) as notes:
        warnings.simplefilter("always", ConvergenceWarning)
        result = sm.MixedLM(z.Y, X, groups=z.pid).fit(
            reml=True, method="powell", maxiter=2000, disp=False)
    messages = " | ".join(dict.fromkeys(str(n.message) for n in notes))
    assert result.converged and np.isfinite(result.fe_params).all()
    # As in analyze.py, the random intercept is orthogonal to person-centered
    # terms. Resampling entire people preserves their exact centered slopes.
    stats = analyze.group_stats(pd.concat([z[["pid", "Y"]], dev], axis=1), cols, people)
    draws = analyze.solve(stats, weights)
    error = float(np.max(np.abs(draws[0] - result.fe_params[cols].to_numpy())))
    assert error < 1e-7
    return (draws[:, 0], float(result.bse_fe["G"]), error,
            float(result.cov_re.iloc[0, 0]), messages)


def summary(x):
    low, high = np.quantile(x[1:], [0.025, 0.975])
    return float(x[0]), float(x[1:].std(ddof=1)), float(low), float(high)


def run_set(label, frame, models, rng):
    z = frame.reset_index(drop=True)
    people = pd.Index(sorted(z.pid.unique()))
    m = len(people)
    w = np.vstack([np.ones(m), rng.multinomial(m, np.full(m, 1 / m), size=DRAWS)])
    print(label, len(z), "days,", m, "people", flush=True)
    fits, rows = {}, []
    for name, controls in models.items():
        assert z[["G", "Y", *controls]].notna().all().all()
        g, se, err, variance, messages = fit(z, controls, w, people)
        fits[name] = g
        b, bse, lo, hi = summary(g)
        row = dict(analysis="Exploratory", sample=label, model=name,
                   controls=" + ".join(controls) or "None", days=len(z), people=m,
                   people_varying_guilt=int((z.groupby("pid").G.nunique() > 1).sum()),
                   guilt_b=b, bootstrap_se=bse, ci_low=lo, ci_high=hi,
                   model_se=se, converged=True, random_intercept_variance=variance,
                   warnings=messages, max_abs_slope_check_error=err)
        rows.append(row)
        print(f"{name:32s} {b: .7f} [{lo: .6f}, {hi: .6f}] {messages}", flush=True)
    for row in rows:
        g = fits[row["model"]]
        for base, code in (("Guilt only", "guilt_only"), ("P5", "p5")):
            if base not in fits:
                continue
            delta, _, dl, dh = summary(g - fits[base])
            row.update({f"delta_vs_{code}": delta, f"delta_vs_{code}_lo": dl,
                        f"delta_vs_{code}_hi": dh})
    return rows


def main():
    days, audit = build_days()
    print(json.dumps(audit, indent=2), flush=True)
    rng = np.random.default_rng(SEED)
    full = {k: v for k, v in specifications().items() if "Lag" not in v}
    common = specifications()
    # Also provide cumulative steps and alternate windows for the logged exposure.
    common["P5 + Lag + Weekend"] = JOINT[:3]
    common["Joint except minutes"] = JOINT[:4]
    for var in ("LeisureMinutes", "ThroughEvening"):
        full["P5 + " + var] = ("R", var)
        common["Joint using " + var] = (*JOINT[:-1], var)
    lagged = days.loc[days.Lag.notna()]
    rows = run_set("All P5 days", days, full, rng)
    rows += run_set("Prior evening available", lagged, common, rng)
    rows += run_set("Prior evening and positive earlier minutes", lagged.loc[lagged.Minutes.gt(0)],
                    {"P5": ("R",), "Joint except minutes": JOINT[:-1], "Joint": JOINT}, rng)
    out = pd.DataFrame(rows)
    audit["converged_models"] = int(out.converged.sum())
    audit["models_with_warnings"] = int(out.warnings.ne("").sum())
    audit["max_abs_slope_check_error"] = float(out.max_abs_slope_check_error.max())
    out.to_csv(ROOT / "p5_exploratory_estimates.csv", index=False, float_format="%.12g")
    (ROOT / "p5_exploratory_checks.json").write_text(json.dumps(audit, indent=2) + "\n",
                                                     encoding="utf-8")


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
