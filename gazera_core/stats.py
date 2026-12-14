"""Statistics for condition / group comparisons.

Design choices, all reported alongside the numbers so a reader can check them:

* normality is tested per group (Shapiro-Wilk, n >= 3); small groups are
  treated as non-normal because the test has almost no power below n = 8;
* the parametric test is used only when every group looks normal, otherwise the
  rank-based alternative (Mann-Whitney U / Wilcoxon signed-rank);
* effect sizes are reported for both families (Cohen's d / rank-biserial r);
* p-values can be Holm-corrected across dependent variables, which is what most
  multi-metric eye-tracking comparisons need;
* every difference carries a 95% confidence interval, analytic where a
  large-sample formula exists (Welch–Satterthwaite for the mean difference,
  Hedges & Olkin for Cohen's d) and percentile-bootstrap where it does not
  (rank-based tests, paired dz), with the method and seed printed next to it.

The interval is the point of v0.4: a p-value on six recordings can look
significant by chance, and the interval is what shows a reader how wide the
uncertainty around that difference really is.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd
from scipy import stats as sps

__all__ = [
    "DEFAULT_BOOTSTRAP_REPS",
    "DEFAULT_BOOTSTRAP_SEED",
    "analyze_comparisons",
    "bootstrap_ci",
    "cohens_d_confidence_interval",
    "compare_many_groups",
    "compare_paired",
    "compare_two_groups",
    "describe_groups",
    "holm_correction",
    "normality_table",
]

_MIN_NORMAL_N = 8

#: Bootstrap replicates and seed used for interval estimates.  The seed is fixed
#: so the same file yields the same interval twice, and is reported with it.
DEFAULT_BOOTSTRAP_REPS = 2000
DEFAULT_BOOTSTRAP_SEED = 5020


def _clean(values: Iterable[Any]) -> np.ndarray:
    arr = pd.to_numeric(pd.Series(list(values)), errors="coerce").to_numpy(dtype=float)
    return arr[np.isfinite(arr)]


def describe_groups(df: pd.DataFrame, dv: str, group: str = "condition") -> pd.DataFrame:
    """n, mean, sd, se, median, IQR and 95% CI per group."""
    rows = []
    if df is None or df.empty or dv not in df:
        return pd.DataFrame()
    grouped = df.groupby(group, dropna=False, sort=True) if group in df else [("all", df)]
    for name, sub in grouped:
        values = _clean(sub[dv])
        n = len(values)
        sd = float(values.std(ddof=1)) if n > 1 else 0.0
        se = sd / math.sqrt(n) if n > 0 else math.nan
        ci = (math.nan, math.nan)
        if n > 1:
            half = float(sps.t.ppf(0.975, n - 1)) * se
            ci = (float(values.mean() - half), float(values.mean() + half))
        rows.append(
            {
                "group": str(name),
                "n": n,
                "mean": float(values.mean()) if n else math.nan,
                "sd": sd,
                "se": se,
                "median": float(np.median(values)) if n else math.nan,
                "iqr": float(np.percentile(values, 75) - np.percentile(values, 25)) if n else math.nan,
                "min": float(values.min()) if n else math.nan,
                "max": float(values.max()) if n else math.nan,
                "ci95_low": ci[0],
                "ci95_high": ci[1],
            }
        )
    return pd.DataFrame(rows)


def normality_table(df: pd.DataFrame, dv: str, group: str = "condition") -> pd.DataFrame:
    """Shapiro-Wilk per group plus the decision used by the pipeline."""
    rows = []
    grouped = df.groupby(group, dropna=False, sort=True) if group in df else [("all", df)]
    for name, sub in grouped:
        values = _clean(sub[dv])
        n = len(values)
        w = p = math.nan
        normal = False
        if n >= 3:
            try:
                w, p = sps.shapiro(values)
                normal = bool(p >= 0.05) and n >= _MIN_NORMAL_N
            except Exception:  # pragma: no cover - constant input
                w = p = math.nan
                normal = False
        rows.append({"group": str(name), "n": n, "W": float(w), "p": float(p), "normal": normal})
    return pd.DataFrame(rows)


def _cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return math.nan
    s1, s2 = a.std(ddof=1), b.std(ddof=1)
    pooled = math.sqrt(((n1 - 1) * s1**2 + (n2 - 1) * s2**2) / (n1 + n2 - 2))
    if pooled == 0:
        return 0.0
    return float((a.mean() - b.mean()) / pooled)


def _rank_biserial(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) == 0 or len(b) == 0:
        return math.nan
    u = sps.mannwhitneyu(a, b, alternative="two-sided").statistic
    return float(2 * u / (len(a) * len(b)) - 1)


def _z_for(level: float) -> float:
    """Two-sided normal quantile for a confidence level (0.95 → 1.9599…)."""
    return float(sps.norm.ppf(0.5 + float(level) / 2.0))


def cohens_d_confidence_interval(
    d: float,
    n_a: int,
    n_b: int,
    *,
    level: float = 0.95,
) -> dict[str, Any]:
    """Large-sample confidence interval for Cohen's d (Hedges & Olkin, 1985).

    ``SE(d) ≈ √((n_a + n_b)/(n_a·n_b) + d²/(2(n_a + n_b)))``.  The formula assumes
    two independent normal samples; with fewer than ~10 per group it is a rough
    guide, which is why the bootstrap interval is reported beside it.
    """
    out: dict[str, Any] = {
        "estimate": math.nan if d != d else float(d),
        "se": math.nan,
        "low": math.nan,
        "high": math.nan,
        "level": float(level),
        "method": "analytic (Hedges & Olkin, 1985)",
    }
    if d != d or n_a < 2 or n_b < 2:
        return out
    se = math.sqrt((n_a + n_b) / (n_a * n_b) + (d * d) / (2.0 * (n_a + n_b)))
    half = _z_for(level) * se
    out.update({"se": float(se), "low": float(d - half), "high": float(d + half)})
    return out

def bootstrap_ci(
    a: Sequence[float],
    b: Sequence[float] | None = None,
    *,
    statistic: str = "cohens_d",
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    level: float = 0.95,
) -> dict[str, Any]:
    """Percentile bootstrap interval for a difference statistic.

    ``statistic`` is one of ``cohens_d`` / ``mean_diff`` (two independent
    samples, pass ``a`` and ``b``) or ``dz`` / ``mean_diff_paired`` (paired
    differences in ``a`` only).  Resampling is seeded, so the interval is
    reproducible and the seed travels with the result.  A percentile interval
    is *not* bias-corrected: with five or six recordings it understates the tail
    in the same way the sample does, so it is reported as exploratory.
    """
    arr_a = _clean(a)
    arr_b = _clean(b) if b is not None else None
    paired = statistic in {"dz", "mean_diff_paired", "matched_r"}
    out: dict[str, Any] = {
        "estimate": math.nan,
        "low": math.nan,
        "high": math.nan,
        "level": float(level),
        "n_boot": int(n_boot),
        "seed": int(seed),
        "statistic": statistic,
        "method": f"percentile bootstrap (B={int(n_boot)}, seed={int(seed)})",
    }

    def _stat(sample_a: np.ndarray, sample_b: np.ndarray | None) -> float:
        if statistic == "mean_diff":
            if sample_b is None or len(sample_a) < 1 or len(sample_b) < 1:
                return math.nan
            return float(sample_a.mean() - sample_b.mean())
        if statistic == "mean_diff_paired":
            return float(sample_a.mean()) if len(sample_a) else math.nan
        if statistic == "dz":
            if len(sample_a) < 2:
                return math.nan
            sd = float(sample_a.std(ddof=1))
            return float(sample_a.mean() / sd) if sd > 0 else 0.0
        if statistic == "matched_r":
            nonzero = sample_a[sample_a != 0]
            if len(nonzero) == 0:
                return 0.0
            ranks = sps.rankdata(np.abs(nonzero))
            return float((ranks[nonzero > 0].sum() - ranks[nonzero < 0].sum()) / ranks.sum())
        if statistic == "rank_biserial":
            if sample_b is None or len(sample_a) == 0 or len(sample_b) == 0:
                return math.nan
            return _rank_biserial(sample_a, sample_b)
        return _cohens_d(sample_a, sample_b) if sample_b is not None else math.nan

    if paired:
        if len(arr_a) < 2:
            return out
        out["estimate"] = _stat(arr_a, None)
        if not math.isfinite(out["estimate"]):
            return out
        rng = np.random.default_rng(seed)
        n = len(arr_a)
        draws = np.empty(int(n_boot), dtype=float)
        for k in range(int(n_boot)):
            draws[k] = _stat(arr_a[rng.integers(0, n, n)], None)
    else:
        if arr_b is None or len(arr_a) < 2 or len(arr_b) < 2:
            return out
        out["estimate"] = _stat(arr_a, arr_b)
        rng = np.random.default_rng(seed)
        n_a, n_b = len(arr_a), len(arr_b)
        draws = np.empty(int(n_boot), dtype=float)
        for k in range(int(n_boot)):
            draws[k] = _stat(
                arr_a[rng.integers(0, n_a, n_a)],
                arr_b[rng.integers(0, n_b, n_b)],
            )
    finite = draws[np.isfinite(draws)]
    if len(finite) < 10:
        return out
    alpha = (1.0 - float(level)) / 2.0
    out["low"] = float(np.percentile(finite, 100 * alpha))
    out["high"] = float(np.percentile(finite, 100 * (1 - alpha)))
    out["n_effective"] = int(len(finite))
    return out


def holm_correction(pvalues: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (monotone, capped at 1)."""
    p = np.asarray([1.0 if v != v else float(v) for v in pvalues])
    m = len(p)
    if m == 0:
        return []
    order = np.argsort(p)
    adjusted = np.empty(m)
    running = 0.0
    for rank, idx in enumerate(order):
        value = min(1.0, (m - rank) * p[idx])
        running = max(running, value)
        adjusted[idx] = running
    return [float(v) for v in adjusted]


def compare_two_groups(
    df: pd.DataFrame,
    dv: str,
    group: str = "condition",
    *,
    alpha: float = 0.05,
    force: str | None = None,
    bootstrap: bool = True,
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    level: float = 0.95,
) -> dict[str, Any]:
    """Compare a dependent variable between exactly two groups.

    ``force`` may be ``"parametric"`` or ``"nonparametric"`` to override the
    automatic normality-based choice.  Every difference is returned with a
    ``level`` confidence interval: Welch–Satterthwaite for the parametric test,
    percentile bootstrap for the rank test, and both analytic and bootstrap
    intervals for Cohen's d when the parametric test is used.
    """
    groups = [g for g, sub in df.groupby(group, dropna=False, sort=True) if len(_clean(sub[dv])) >= 2]
    if len(groups) != 2:
        return {
            "metric": dv,
            "test": "not run",
            "note": f"needs exactly 2 groups with n>=2, found {len(groups)}",
            "p": math.nan,
            "effect_size": math.nan,
        }
    a = _clean(df.loc[df[group] == groups[0], dv])
    b = _clean(df.loc[df[group] == groups[1], dv])
    norm = normality_table(df[df[group].isin(groups)], dv, group)
    if force == "parametric":
        parametric = True
    elif force == "nonparametric":
        parametric = False
    else:
        parametric = bool(norm["normal"].all()) if len(norm) else False

    result: dict[str, Any] = {
        "metric": dv,
        "group_a": str(groups[0]),
        "group_b": str(groups[1]),
        "n_a": int(len(a)),
        "n_b": int(len(b)),
        "mean_a": float(a.mean()),
        "mean_b": float(b.mean()),
        "mean_diff": float(a.mean() - b.mean()),
        "ci_level": float(level),
        "mean_diff_ci95": [math.nan, math.nan],
        "mean_diff_ci_method": "not available",
        "effect_size_ci95": [math.nan, math.nan],
        "effect_size_ci_method": "not available",
        "normality": {row.group: {"W": row.W, "p": row.p, "normal": bool(row.normal)} for row in norm.itertuples()},
    }
    if parametric:
        t, p = sps.ttest_ind(a, b, equal_var=False)
        d = _cohens_d(a, b)
        se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
        dfree = (a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)) ** 2 / (
            (a.var(ddof=1) / len(a)) ** 2 / (len(a) - 1) + (b.var(ddof=1) / len(b)) ** 2 / (len(b) - 1)
        )
        half = float(sps.t.ppf(0.5 + level / 2.0, dfree)) * se
        result.update(
            {
                "test": "Welch t-test",
                "statistic": float(t),
                "df": float(dfree),
                "p": float(p),
                "effect_size": float(d),
                "effect_size_name": "Cohen's d",
                "ci95_diff": [float(a.mean() - b.mean() - half), float(a.mean() - b.mean() + half)],
                "mean_diff_ci95": [float(a.mean() - b.mean() - half), float(a.mean() - b.mean() + half)],
                "mean_diff_ci_method": "Welch–Satterthwaite t",
            }
        )
        analytic = cohens_d_confidence_interval(d, len(a), len(b), level=level)
        result["effect_size_se"] = analytic["se"]
        result["effect_size_ci95"] = [analytic["low"], analytic["high"]]
        result["effect_size_ci_method"] = analytic["method"]
        if bootstrap:
            boot = bootstrap_ci(a, b, statistic="cohens_d", n_boot=n_boot, seed=seed, level=level)
            result["effect_size_ci95_bootstrap"] = [boot["low"], boot["high"]]
            result["effect_size_ci_bootstrap_method"] = boot["method"]
    else:
        u, p = sps.mannwhitneyu(a, b, alternative="two-sided")
        r = _rank_biserial(a, b)
        result.update(
            {
                "test": "Mann-Whitney U",
                "statistic": float(u),
                "p": float(p),
                "effect_size": float(r),
                "effect_size_name": "rank-biserial r",
                "median_a": float(np.median(a)),
                "median_b": float(np.median(b)),
            }
        )
        if bootstrap:
            diff_boot = bootstrap_ci(a, b, statistic="mean_diff", n_boot=n_boot, seed=seed, level=level)
            r_boot = bootstrap_ci(a, b, statistic="rank_biserial", n_boot=n_boot, seed=seed, level=level)
            result["mean_diff_ci95"] = [diff_boot["low"], diff_boot["high"]]
            result["mean_diff_ci_method"] = diff_boot["method"]
            result["ci95_diff"] = result["mean_diff_ci95"]
            result["effect_size_ci95"] = [r_boot["low"], r_boot["high"]]
            result["effect_size_ci_method"] = r_boot["method"]
    result["alpha"] = alpha
    result["significant"] = bool(result["p"] < alpha) if result["p"] == result["p"] else False
    return result


def compare_paired(
    df: pd.DataFrame,
    dv: str,
    within: str = "condition",
    subject: str = "subject",
    *,
    force: str | None = None,
    bootstrap: bool = True,
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    level: float = 0.95,
) -> dict[str, Any]:
    """Paired comparison of two repeated conditions (same participants)."""
    if within not in df or subject not in df:
        return {"metric": dv, "test": "not run", "note": f"needs '{within}' and '{subject}' columns"}
    wide = df.pivot_table(index=subject, columns=within, values=dv, aggfunc="mean")
    if wide.shape[1] != 2:
        return {"metric": dv, "test": "not run", "note": f"needs exactly 2 levels in '{within}'"}
    wide = wide.dropna()
    if len(wide) < 3:
        return {"metric": dv, "test": "not run", "note": "needs at least 3 complete pairs"}
    a = wide.iloc[:, 0].to_numpy(float)
    b = wide.iloc[:, 1].to_numpy(float)
    diff = a - b
    try:
        w_stat, p_norm = sps.shapiro(diff)
        normal = bool(p_norm >= 0.05) and len(diff) >= _MIN_NORMAL_N
    except Exception:  # pragma: no cover
        normal = False
    parametric = (force != "nonparametric") and (normal or force == "parametric")
    if parametric:
        t, p = sps.ttest_rel(a, b)
        statistic, test = (float(t), "Paired t-test")
        d = float(diff.mean() / diff.std(ddof=1)) if diff.std(ddof=1) else 0.0
        effect, effect_name = d, "Cohen's dz"
    else:
        stat, p = sps.wilcoxon(a, b, zero_method="wilcox") if np.any(diff != 0) else (0.0, 1.0)
        statistic, test = (float(stat), "Wilcoxon signed-rank")
        nz = diff[diff != 0]
        ranks = sps.rankdata(np.abs(nz))
        effect = float((ranks[nz > 0].sum() - ranks[nz < 0].sum()) / ranks.sum()) if len(nz) else 0.0
        effect_name = "matched rank-biserial r"
    return {
        "metric": dv,
        "test": test,
        "condition_a": str(wide.columns[0]),
        "condition_b": str(wide.columns[1]),
        "n_pairs": int(len(wide)),
        "n_a": int(len(wide)),
        "n_b": int(len(wide)),
        "mean_a": float(a.mean()),
        "mean_b": float(b.mean()),
        "mean_diff": float(diff.mean()),
        "statistic": statistic,
        "p": float(p),
        "effect_size": effect,
        "effect_size_name": effect_name,
        "ci_level": float(level),
        **_paired_intervals(
            diff,
            effect,
            parametric=parametric,
            level=level,
            bootstrap=bootstrap,
            n_boot=n_boot,
            seed=seed,
        ),
        "significant": bool(p < 0.05),
    }


def _paired_intervals(
    diff: np.ndarray,
    effect: float,
    *,
    parametric: bool,
    level: float,
    bootstrap: bool,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """95% intervals for a paired mean difference and its standardised effect.

    The mean difference always gets a Student interval on the paired differences.
    The effect size gets an analytic large-sample interval only when the estimate
    is ``dz``; a rank-biserial estimate is interval-estimated by resampling the
    pairs, because the normal approximation does not apply to it.
    """
    n = int(len(diff))
    out: dict[str, Any] = {
        "mean_diff_ci95": [math.nan, math.nan],
        "mean_diff_ci_method": "not available",
        "effect_size_ci95": [math.nan, math.nan],
        "effect_size_ci_method": "not available",
    }
    sd = float(diff.std(ddof=1)) if n > 1 else math.nan
    if n > 1 and math.isfinite(sd):
        se = sd / math.sqrt(n)
        half = float(sps.t.ppf(0.5 + level / 2.0, n - 1)) * se
        out["mean_diff_ci95"] = [float(diff.mean() - half), float(diff.mean() + half)]
        out["mean_diff_ci_method"] = "paired t (Student)"
    if parametric and n > 1 and math.isfinite(sd) and sd > 0 and effect == effect:
        se_dz = math.sqrt(1.0 / n + (effect * effect) / (2.0 * n))
        half_dz = _z_for(level) * se_dz
        out["effect_size_ci95"] = [float(effect - half_dz), float(effect + half_dz)]
        out["effect_size_ci_method"] = "analytic (large-sample dz)"
        out["effect_size_se"] = float(se_dz)
    if bootstrap and n >= 3:
        boot = bootstrap_ci(diff, statistic="mean_diff_paired", n_boot=n_boot, seed=seed, level=level)
        out["mean_diff_ci95_bootstrap"] = [boot["low"], boot["high"]]
        out["mean_diff_ci_bootstrap_method"] = boot["method"]
        if parametric:
            dz_boot = bootstrap_ci(diff, statistic="dz", n_boot=n_boot, seed=seed, level=level)
            out["effect_size_ci95_bootstrap"] = [dz_boot["low"], dz_boot["high"]]
        else:
            r_boot = bootstrap_ci(diff, statistic="matched_r", n_boot=n_boot, seed=seed, level=level)
            out["effect_size_ci95"] = [r_boot["low"], r_boot["high"]]
            out["effect_size_ci_method"] = r_boot["method"]
            out["effect_size_ci95_bootstrap"] = [r_boot["low"], r_boot["high"]]
    return out


def compare_many_groups(df: pd.DataFrame, dv: str, group: str = "condition") -> dict[str, Any]:
    """One-way ANOVA with a Kruskal-Wallis fallback for k > 2 groups."""
    groups = [(name, _clean(sub[dv])) for name, sub in df.groupby(group, dropna=False, sort=True)]
    groups = [(n, v) for n, v in groups if len(v) >= 2]
    if len(groups) < 2:
        return {"metric": dv, "test": "not run", "note": "needs at least 2 groups with n>=2"}
    norm = normality_table(df, dv, group)
    parametric = bool(norm["normal"].all()) if len(norm) else False
    if parametric:
        stat, p = sps.f_oneway(*[v for _, v in groups])
        test = "One-way ANOVA"
    else:
        stat, p = sps.kruskal(*[v for _, v in groups])
        test = "Kruskal-Wallis"
    return {
        "metric": dv,
        "test": test,
        "groups": [n for n, _ in groups],
        "statistic": float(stat),
        "p": float(p),
        "significant": bool(p < 0.05),
    }


def analyze_comparisons(
    subject_df: pd.DataFrame,
    dvs: Sequence[str] | None = None,
    *,
    group: str = "condition",
    paired: str | None = None,
    subject: str = "subject",
    correction: str | None = "holm",
    alpha: float = 0.05,
    level: float = 0.95,
    bootstrap: bool = True,
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> pd.DataFrame:
    """Run the right test for every DV and return one tidy results table.

    ``paired`` names a within-subject factor (usually ``condition``); when the
    same participants appear in every level the paired test is used.

    The returned table is one *family* of tests: ``p_adj`` is the
    Holm–Bonferroni adjusted p across every row that produced a p-value, and
    ``family_size`` records how many tests that was, so a reader can see what the
    correction was actually divided over.  Intervals are flattened into
    ``mean_diff_ci_low/high`` and ``effect_size_ci_low/high`` next to the method
    that produced them.
    """
    if subject_df is None or subject_df.empty:
        return pd.DataFrame()
    dvs = list(dvs or [c for c in subject_df.columns if subject_df[c].dtype.kind in "fi" and not c.startswith("aoi_x")])
    dvs = [d for d in dvs if d in subject_df.columns and "condition" not in d]
    rows = []
    for dv in dvs:
        try:
            if group not in subject_df or subject_df[group].nunique(dropna=True) < 2:
                continue
            levels = subject_df[group].nunique(dropna=True)
            if levels == 2:
                use_paired = False
                if paired and paired in subject_df and subject in subject_df:
                    use_paired = subject_df[subject].nunique(dropna=True) >= 2
                result = (
                    compare_paired(
                        subject_df,
                        dv,
                        within=paired,
                        subject=subject,
                        bootstrap=bootstrap,
                        n_boot=n_boot,
                        seed=seed,
                        level=level,
                    )
                    if use_paired
                    else compare_two_groups(
                        subject_df,
                        dv,
                        group,
                        alpha=alpha,
                        bootstrap=bootstrap,
                        n_boot=n_boot,
                        seed=seed,
                        level=level,
                    )
                )
            else:
                result = compare_many_groups(subject_df, dv, group)
            result["metric"] = dv
            rows.append(result)
        except Exception as exc:  # pragma: no cover - defensive
            rows.append({"metric": dv, "test": "error", "note": str(exc), "p": math.nan})
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    if correction == "holm" and "p" in out:
        tested = [p for p in out["p"].tolist() if p == p]
        out["p_adjusted"] = holm_correction(out["p"].tolist())
        out["p_adj"] = out["p_adjusted"]
        out["family_size"] = len(tested)
        out["significant_adjusted"] = [
            bool(p < alpha) if p == p else False for p in out["p_adjusted"]
        ]
        out["reject_holm"] = out["significant_adjusted"]
    _flatten_intervals(out)
    return out


def _flatten_intervals(frame: pd.DataFrame) -> None:
    """Split ``[low, high]`` interval cells into plain columns (in place)."""
    for prefix, cell in (
        ("mean_diff_ci", "mean_diff_ci95"),
        ("effect_size_ci", "effect_size_ci95"),
        ("mean_diff_ci_bootstrap", "mean_diff_ci95_bootstrap"),
        ("effect_size_ci_bootstrap", "effect_size_ci95_bootstrap"),
    ):
        if cell not in frame:
            continue
        low: list[float] = []
        high: list[float] = []
        for value in frame[cell]:
            if isinstance(value, (list, tuple)) and len(value) == 2:
                low.append(value[0])
                high.append(value[1])
            else:
                low.append(math.nan)
                high.append(math.nan)
        frame[f"{prefix}_low"] = low
        frame[f"{prefix}_high"] = high
