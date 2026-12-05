"""Analysis for the registration-by-design letter (plan: preregistration.md; run after collect.py).

    python letters/registration_by_design/analysis.py --frame stroke=PATH --frame neurology=PATH \
        --frame neuroscience=PATH --frame cardiology=PATH [--out DIR]
    python letters/registration_by_design/analysis.py --score-validation [--out DIR]

The first form reads the 2026-10-13 run frames and the collected files in DIR and writes tables and the figure to
DIR/results/ and the blinded validation sheets (one per rater) with their key to DIR/validation/. The second form
is run when both raters have filled their sheets: it writes DIR/results/validation_results.csv.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import search_stroke_dois as P  # noqa: E402
import collect as C  # noqa: E402

FIELDS = ["stroke", "neurology", "neuroscience", "cardiology"]
COLORS = {"stroke": "#d7263d", "neurology": "#2a78d6", "neuroscience": "#1baf7a", "cardiology": "#eda100"}
PERIODS = {"2022-2025": (2022, 2025), "2015-2025": (2015, 2025)}   # 2022-2025 is the primary period
REPORTED = ["trial", "other", "systematic_review", "case_report", "animal", "correspondence", "review"]
SECONDARY_ANALYSIS = re.compile(r"secondary|post[- ]hoc|ancillary|sub-?study|subgroup|pooled|exploratory analysis", re.I)
# Neuroscience was retrieved by five title terms; "neural" also brings in neural-network papers from engineering.
NEURAL_TITLE = re.compile(r"\bneural\b", re.I)
OTHER_NEUROSCIENCE_TERMS = re.compile(r"neuroscien|brain|synap|neuroimag", re.I)
# Hand check: 50 audited full texts in each cell of design x registration flag, spread over the four fields.
VALIDATION_CELLS = [("trial", True), ("trial", False), ("other", True), ("other", False)]
VALIDATION_PER_FIELD = [13, 13, 12, 12]
RATED = ["is_trial", "registration_stated", "original_human"]
Z = 1.959964


def wilson(k: int, n: int) -> tuple[float, float, float]:
    if n == 0:
        return (math.nan, math.nan, math.nan)
    p = k / n
    centre = (p + Z * Z / (2 * n)) / (1 + Z * Z / n)
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / (1 + Z * Z / n)
    return p, max(0.0, centre - half), min(1.0, centre + half)


def newcombe(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Difference p1 - p2 with Newcombe's hybrid score interval (method 10)."""
    p1, l1, u1 = wilson(k1, n1)
    p2, l2, u2 = wilson(k2, n2)
    d = p1 - p2
    return d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)


def logit_trend(year: np.ndarray, y: np.ndarray) -> tuple[float, float, float]:
    """Odds ratio per year (logistic regression on year, centred at 2020; Newton-Raphson, Wald interval)."""
    if len(y) < 20 or y.sum() == 0 or y.sum() == len(y) or np.unique(year).size < 2:
        return (math.nan, math.nan, math.nan)
    X = np.column_stack([np.ones(len(y)), year - 2020.0])
    beta = np.zeros(2)
    for _ in range(50):
        p = np.exp(-np.logaddexp(0, -X @ beta))
        W = p * (1 - p)
        H = X.T @ (X * W[:, None])
        try:
            step = np.linalg.solve(H, X.T @ (y - p))
        except np.linalg.LinAlgError:
            return (math.nan, math.nan, math.nan)
        if not np.isfinite(step).all():
            return (math.nan, math.nan, math.nan)
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    else:
        return (math.nan, math.nan, math.nan)
    p = np.exp(-np.logaddexp(0, -X @ beta))
    H = X.T @ (X * (p * (1 - p))[:, None])
    try:
        se = math.sqrt(np.linalg.inv(H)[1, 1])
        return math.exp(beta[1]), math.exp(beta[1] - Z * se), math.exp(beta[1] + Z * se)
    except (np.linalg.LinAlgError, OverflowError, ValueError):
        return (math.nan, math.nan, math.nan)


def load_field(field: str, frame: Path, data: Path) -> pd.DataFrame:
    cols = ["doi_norm", "year", "in_article_corpus", "title", "abstract", "work_type", "registration_signal",
            "das_available", "das_pmcid", "term"]
    header = pd.read_csv(frame, nrows=0).columns
    parts = []
    for chunk in pd.read_csv(frame, usecols=[c for c in cols if c in header], dtype=str, chunksize=200_000):
        keep = chunk.in_article_corpus.str.lower().eq("true") & chunk.year.isin([str(y) for y in range(2015, 2026)])
        parts.append(chunk[keep])
    df = pd.concat(parts, ignore_index=True)
    df["year"] = df.year.astype(int)
    df["doi"] = df.doi_norm
    design_path = data / f"{field}_pubmed_design_dois.json"
    designs = P.load_pubmed_design_dois(design_path)
    required_designs = {"trial", *P.PUBMED_DESIGN_FILTERS}
    if (not isinstance(designs, dict) or not required_designs <= designs.keys()
            or any(not isinstance(designs[k], list) or any(not isinstance(d, str) for d in designs[k])
                   for k in required_designs)):
        raise ValueError(f"Missing or incomplete PubMed design cache: {design_path}; run collect.py before analysis")
    df = P.apply_study_design_flags(df, designs)
    df["has_abstract"] = df.abstract.fillna("").str.len() >= 50
    df["abstract_reg"] = df.registration_signal.fillna("").str.lower().eq("true")
    latest = {}
    for line in (data / f"{field}_fulltext_v3.jsonl").open():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue  # Interrupted append; expected PMCIDs are checked below.
        if isinstance(rec, dict) and isinstance(rec.get("pmcid"), str):
            latest[rec["pmcid"]] = rec
    originally_audited = df.das_available.fillna("").str.lower().eq("true")
    expected = set(df.loc[originally_audited, "das_pmcid"])
    incomplete = []
    for pmcid in expected:
        rec = latest.get(pmcid, {})
        flags = rec.get("flags") or {}
        valid = (rec.get("http") == 200 and not rec.get("parse_error")
                 and isinstance(flags, dict) and flags.get("flags_version") == P.DAS_FLAGS_VERSION
                 and isinstance(flags.get("mentions_trial_registration"), bool)
                 and isinstance(rec.get("registry_ids"), list)
                 and all(isinstance(i, str) for i in rec["registry_ids"]))
        if not C.unavailable(rec) and not valid:
            incomplete.append(pmcid)
    if incomplete:
        raise ValueError(f"{field}: incomplete or invalid full-text collection for {len(incomplete)} originally audited articles; rerun collect.py before analysis")
    ft = {pmcid: latest[pmcid] for pmcid in expected if latest[pmcid].get("http") == 200}
    audited = originally_audited & df.das_pmcid.isin(ft)
    df["originally_audited"] = originally_audited
    df["fulltext_unavailable"] = originally_audited & ~audited
    df["audited"] = audited
    df["ft_reg"] = df.das_pmcid.map(lambda p: bool((ft.get(p) or {}).get("flags", {}).get("mentions_trial_registration")) if p in ft else None)
    df["registry_ids"] = df.das_pmcid.map(lambda p: "|".join((ft.get(p) or {}).get("registry_ids") or []) if p in ft else "")
    df["registry_ids_order"] = df.das_pmcid.map(lambda p: (ft.get(p) or {}).get("registry_ids_order", ""))
    df["field"] = field
    return df


def rate_rows(df: pd.DataFrame, label: str) -> list[dict]:
    rows = []
    for (field, design), g in df.groupby(["field", "study_design"]):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            for measure, base, hit in (("abstract", s[s.has_abstract], "abstract_reg"), ("full_text", s[s.audited], "ft_reg")):
                k, n = int(base[hit].astype(bool).sum()), len(base)
                p, lo, hi = wilson(k, n)
                rows.append({"analysis": label, "field": field, "design": design, "period": period, "measure": measure,
                             "articles": len(s), "n": n, "k": k, "rate": p, "lo": lo, "hi": hi})
    return rows


def weighted_rate(df: pd.DataFrame) -> pd.DataFrame:
    """Full-text rate per field x design and period, with each year weighted by the design's articles that year
    (the audit drew equal numbers per year, so the unweighted rate over-weights small years). Years are strata:
    the interval is the normal approximation for a stratified proportion."""
    rows = []
    for (field, design), g in df.groupby(["field", "study_design"]):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            articles = s.groupby("year").size()
            audited = s[s.audited].assign(hit=lambda d: d.ft_reg.astype(bool)).groupby("year")["hit"].agg(["mean", "count"])
            years = articles.index.intersection(audited.index)
            if not len(years):
                continue
            w = articles[years] / articles[years].sum()
            rate = float((w * audited.loc[years, "mean"]).sum())
            se = math.sqrt(float((w ** 2 * audited.loc[years, "mean"] * (1 - audited.loc[years, "mean"]) / audited.loc[years, "count"]).sum()))
            rows.append({"analysis": "year-weighted", "field": field, "design": design, "period": period,
                         "measure": "full_text", "articles": len(s), "n": int(audited.loc[years, "count"].sum()),
                         "rate": rate, "lo": max(0.0, rate - Z * se), "hi": min(1.0, rate + Z * se)})
    return pd.DataFrame(rows)


def abstract_rate_by_audit(df: pd.DataFrame) -> pd.DataFrame:
    """Abstract-level rate for trials and other research articles with and without an audited open-access full
    text: how far the articles behind the primary outcome differ from the rest of the field."""
    rows = []
    d = df[df.has_abstract & df.study_design.isin(["trial", "other"])]
    for (field, design), g in d.groupby(["field", "study_design"]):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            for group, part in (("audited full text", s[s.audited]), ("no audited full text", s[~s.audited])):
                k, n = int(part.abstract_reg.sum()), len(part)
                p, lo, hi = wilson(k, n)
                rows.append({"field": field, "design": design, "period": period, "group": group,
                             "n": n, "k": k, "rate": p, "lo": lo, "hi": hi})
    return pd.DataFrame(rows)


def prospective(df: pd.DataFrame, data: Path) -> pd.DataFrame:
    path = data / "ctgov.jsonl"
    if not path.exists():
        raise ValueError(f"Missing ClinicalTrials.gov cache: {path}; run collect.py before analysis")
    ct = {}
    for line in path.open():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue  # Expected first identifiers are checked before computing an outcome.
        if isinstance(rec, dict) and isinstance(rec.get("nct"), str):
            ct[rec["nct"]] = rec
    rows = []
    trials = df[(df.study_design == "trial") & df.audited & df.ft_reg.astype(bool)]
    nonempty_ids = trials.registry_ids.fillna("").str.strip().ne("")
    order = trials.get("registry_ids_order", pd.Series("", index=trials.index))
    if (nonempty_ids & order.ne("article")).any():
        raise ValueError("RQ4 requires registry identifiers in article order; rerun collect.py to refresh legacy full-text caches")
    for field, g in trials.groupby("field"):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            flags = []
            first_nct = missing_record = missing_dates = missing_month = estimated = 0
            for ids in s.registry_ids.fillna(""):
                first = ids.split("|", 1)[0]
                if not re.fullmatch(r"NCT\d{8}", first):
                    continue
                first_nct += 1
                rec = ct.get(first)
                if not rec or not (rec.get("http") == 200 or C.unavailable(rec)):
                    raise ValueError(f"Incomplete ClinicalTrials.gov collection for {first}; rerun collect.py before analysis")
                if rec.get("http") != 200:
                    missing_record += 1
                    continue
                submitted, start = rec.get("first_submitted"), rec.get("start")
                if not submitted or not start:
                    missing_dates += 1
                    continue
                # RQ4 compares calendar months; year-only dates cannot determine the outcome.
                if not all(isinstance(d, str) and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])(?:-\d{2})?", d)
                           for d in (submitted, start)):
                    missing_month += 1
                    continue
                try:
                    for value in (submitted, start):
                        dt.date.fromisoformat(value if len(value) == 10 else value + "-01")
                except ValueError:
                    raise ValueError(f"Invalid ClinicalTrials.gov date for {first}; refresh the record before analysis")
                flags.append(submitted[:7] <= start[:7])
                estimated += rec.get("start_type") == "ESTIMATED"
            k, n = int(sum(flags)), len(flags)
            p, lo, hi = wilson(k, n)
            rows.append({"field": field, "period": period, "trials_with_nct": n, "prospective": k, "rate": p, "lo": lo, "hi": hi,
                         "trials_first_identifier_nct": first_nct, "excluded_missing_registry_record": missing_record,
                         "excluded_missing_dates": missing_dates, "excluded_missing_month_precision": missing_month,
                         "included_with_estimated_start_date": int(estimated)})
    return pd.DataFrame(rows)


def registries(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    t = df[(df.study_design == "trial") & df.audited & df.ft_reg.astype(bool)]
    for field, g in t.groupby("field"):
        ids = g.registry_ids.fillna("")
        row = {"field": field, "registered_trials": len(g)}
        for name, pat in (("ClinicalTrials.gov", r"NCT"), ("ChiCTR", r"CHICTR"), ("ISRCTN", r"ISRCTN"), ("ANZCTR", r"ACTRN"),
                          ("Other trial registry", r"CTRI|IRCT|UMIN|DRKS|JRCT|KCT|TCTR|PACTR|EUDRACT|NTR|NL\d|SLCTR|RBR-|-00(?:\||$)"),
                          ("PROSPERO", r"CRD42"), ("INPLASY", r"INPLASY"), ("Research Registry", r"RESEARCHREGISTRY"),
                          ("OSF", r"OSF\.IO/"), ("AsPredicted", r"ASPREDICTED\.ORG"),
                          ("Preclinical Trials", r"PCTE"), ("Animal Study Registry", r"10\.17590/ASR\.")):
            k = int(ids.str.contains(pat, regex=True).sum())
            p, lo, hi = wilson(k, len(g))
            row.update({name: p, f"{name}_n": k, f"{name}_lo": lo, f"{name}_hi": hi})
        rows.append(row)
    return pd.DataFrame(rows)


def figure(df: pd.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.2), sharey=True)
    for ax, field in zip(axes, FIELDS):
        g = df[(df.field == field) & df.audited]
        for design, color, label in (("trial", COLORS[field], "Trials"), ("other", "#85857f", "Other research articles")):
            s = g[g.study_design == design].groupby("year")["ft_reg"].agg(["sum", "count"])
            s = s[s["count"] >= 20]
            ci = np.array([wilson(int(k), int(n)) for k, n in zip(s["sum"], s["count"])])
            if len(ci):
                ax.errorbar(s.index, ci[:, 0] * 100, yerr=[(ci[:, 0] - ci[:, 1]) * 100, (ci[:, 2] - ci[:, 0]) * 100],
                            color=color, marker="o", ms=3, lw=1.5, capsize=0, label=label)
        ax.set_title(field.capitalize(), fontsize=10, loc="left")
        ax.set_ylim(0, 100)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=8)
    axes[0].set_ylabel("Registration stated in full text (%)", fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="center left")
    fig.tight_layout()
    for ext in ("png", "svg"):
        fig.savefig(out / f"figure_registration_by_design.{ext}", dpi=300)


def validation_sheets(df: pd.DataFrame, out: Path, seed: int = 2026) -> None:
    """The hand check: 200 audited full texts, 50 in each cell of design (trial, other research article) x
    registration flag, 13 / 13 / 12 / 12 from stroke, neurology, neuroscience and cardiology. Each rater gets the
    same sheet without the classifier's output; the key holds the output and the sampling weights."""
    def sample_stratum(population: pd.DataFrame, n: int, label: str, taken: set) -> pd.DataFrame:
        """The first n articles in the stratum's seeded random order. The unit is the article within a field, so
        an article listed under two fields is in both strata; ``taken`` holds the PMCIDs drawn from earlier
        strata, which are skipped so that every article is rated once."""
        order = population.sample(frac=1, random_state=seed)
        order = order[~order.das_pmcid.isin(taken) & ~order.das_pmcid.duplicated()]
        if len(order) < n:
            raise ValueError(f"Validation stratum {label} needs {n} articles but contains {len(order)}; no smaller sample was substituted")
        return order.head(n).assign(
            stratum=label, population_n=len(population), sample_n=n,
            sampling_fraction=n / len(population), sampling_weight=len(population) / n)

    a = df[df.audited & df.study_design.isin(["trial", "other"])]
    parts = []
    taken: set = set()
    for design, flag in VALIDATION_CELLS:
        for field, n in zip(FIELDS, VALIDATION_PER_FIELD):
            g = a[(a.field == field) & (a.study_design == design) & (a.ft_reg.astype(bool) == flag)]
            part = sample_stratum(g, n, f"{field}_{design}_registration_{int(flag)}", taken)
            taken.update(part.das_pmcid)
            parts.append(part)
    sample = pd.concat(parts).sample(frac=1, random_state=seed).reset_index(drop=True)
    sample["id"] = [f"V{i + 1:03d}" for i in range(len(sample))]
    sheet = sample[["id", "field", "das_pmcid", "doi", "year", "title"]].assign(
        url="https://europepmc.org/article/PMC/" + sample.das_pmcid,
        is_trial="", registration_stated="", registry_id="", original_human="", notes="")
    sampling_cols = ["stratum", "population_n", "sample_n", "sampling_fraction", "sampling_weight"]
    key = sample[["id", "field", "das_pmcid", "doi", "study_design", "is_trial", "ft_reg", "registry_ids", *sampling_cols]].assign(
        pubmed_trial=sample.get("pubmed_trial"))
    out.mkdir(parents=True, exist_ok=True)
    for r in (1, 2):
        sheet.to_csv(out / f"validation_rater{r}.csv", index=False)
    key.to_csv(out / "validation_KEY.csv", index=False)


def _answers(path: Path) -> pd.DataFrame:
    """A filled rating sheet as booleans; every answer must be yes or no."""
    sheet = pd.read_csv(path, dtype=str).set_index("id")
    words = {"yes": True, "y": True, "true": True, "1": True, "no": False, "n": False, "false": False, "0": False}
    out = pd.DataFrame(index=sheet.index)
    for col in RATED:
        out[col] = sheet[col].fillna("").str.strip().str.lower().map(words)
        if out[col].isna().any():
            raise ValueError(f"{path.name}: {col} is blank or not yes/no for {', '.join(out.index[out[col].isna()][:5])}")
        out[col] = out[col].astype(bool)
    return out


def kappa(a: np.ndarray, b: np.ndarray) -> float:
    """Cohen's kappa for two yes/no ratings."""
    po = float(np.mean(a == b))
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return math.nan if pe == 1 else (po - pe) / (1 - pe)


def _accuracy(test: np.ndarray, ref: np.ndarray, w: np.ndarray) -> dict:
    """Sensitivity, specificity and predictive values of a yes/no rule against the reference, weighted."""
    def share(num: np.ndarray, den: np.ndarray) -> float:
        return float(w[num].sum() / w[den].sum()) if w[den].sum() else math.nan
    return {"sensitivity": share(test & ref, ref), "specificity": share(~test & ~ref, ~ref),
            "ppv": share(test & ref, test), "npv": share(~test & ~ref, ~test)}


def validation_estimates(d: pd.DataFrame) -> dict:
    """Every validation estimate from one table (the sample, or a bootstrap resample of it). ``d`` holds the
    classifier's output (is_trial, ft_reg, study_design), the reference (ref_*), both raters (r1_*, r2_*) and
    the sampling weight."""
    w = d.sampling_weight.to_numpy(float)
    out = {}
    for name, value in _accuracy(d.is_trial.to_numpy(bool), d.ref_is_trial.to_numpy(bool), w).items():
        out[("trial rule", "trials and other research articles", name)] = value
    for group, mask in (("trials and other research articles", np.ones(len(d), bool)),
                        ("trials", (d.study_design == "trial").to_numpy()),
                        ("other research articles", (d.study_design == "other").to_numpy())):
        for name, value in _accuracy(d.ft_reg.to_numpy(bool)[mask], d.ref_registration_stated.to_numpy(bool)[mask], w[mask]).items():
            out[("registration rule", group, name)] = value
    other = (d.study_design == "other").to_numpy()
    out[("original research in humans", "other research articles", "share")] = (
        float((w[other] * d.ref_original_human.to_numpy(bool)[other]).sum() / w[other].sum()) if w[other].sum() else math.nan)
    for col in RATED:
        out[("agreement between raters", col, "kappa")] = kappa(d[f"r1_{col}"].to_numpy(bool), d[f"r2_{col}"].to_numpy(bool))
    return out


def score_validation(folder: Path, n_boot: int = 2000, seed: int = 2026) -> pd.DataFrame:
    """Accuracy of the two rules against the raters' reference, weighted back to the audited trials and other
    research articles by the sampling weights; the share of other research articles that are original research
    in humans; agreement between the raters. The reference is the raters' common answer, or, where they differ,
    the answer they settle on in validation_consensus.csv (id plus the three rated columns). Intervals: 2.5th and
    97.5th percentiles of a bootstrap that resamples articles within each sampling stratum."""
    key = pd.read_csv(folder / "validation_KEY.csv").set_index("id")
    r1, r2 = _answers(folder / "validation_rater1.csv"), _answers(folder / "validation_rater2.csv")
    if set(r1.index) != set(key.index) or set(r2.index) != set(key.index):
        raise ValueError("The rating sheets and the key do not hold the same articles")
    r1, r2 = r1.loc[key.index], r2.loc[key.index]
    ref = r1.copy()
    differ = (r1 != r2)
    if differ.any().any():
        consensus_path = folder / "validation_consensus.csv"
        if not consensus_path.exists():
            raise ValueError(f"The raters differ on {int(differ.any(axis=1).sum())} articles; record the agreed answers in {consensus_path.name}")
        consensus = _answers(consensus_path)
        missing = [i for i in key.index[differ.any(axis=1)] if i not in consensus.index]
        if missing:
            raise ValueError(f"validation_consensus.csv has no row for {', '.join(missing[:5])}")
        for col in RATED:
            ids = key.index[differ[col]]
            ref.loc[ids, col] = consensus.loc[ids, col]
    d = key.assign(is_trial=key.is_trial.astype(bool), ft_reg=key.ft_reg.astype(bool),
                   **{f"ref_{c}": ref[c] for c in RATED}, **{f"r1_{c}": r1[c] for c in RATED}, **{f"r2_{c}": r2[c] for c in RATED})
    point = validation_estimates(d)
    rng = np.random.default_rng(seed)
    groups = [g for _, g in d.groupby("stratum", sort=True)]
    draws = {k: [] for k in point}
    for _ in range(n_boot):
        resample = pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups])
        for k, value in validation_estimates(resample).items():
            draws[k].append(value)
    rows = []
    for (measure, group, statistic), value in point.items():
        values = np.array(draws[(measure, group, statistic)], float)
        lo, hi = (np.nanpercentile(values, [2.5, 97.5]) if np.isfinite(values).any() else (math.nan, math.nan))
        rows.append({"measure": measure, "group": group, "statistic": statistic, "estimate": value, "lo": float(lo), "hi": float(hi)})
    rows.append({"measure": "sample", "group": "articles rated", "statistic": "n", "estimate": len(d), "lo": math.nan, "hi": math.nan})
    rows.append({"measure": "sample", "group": "articles the raters differed on", "statistic": "n",
                 "estimate": int(differ.any(axis=1).sum()), "lo": math.nan, "hi": math.nan})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frame", action="append", default=[], metavar="FIELD=PATH")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "letters" / "registration_by_design")
    ap.add_argument("--score-validation", action="store_true",
                    help="score the two filled rating sheets in OUT/validation/ instead of running the analysis")
    args = ap.parse_args()
    res = args.out / "results"
    res.mkdir(parents=True, exist_ok=True)
    if args.score_validation:
        score_validation(args.out / "validation").to_csv(res / "validation_results.csv", index=False)
        print("wrote", res / "validation_results.csv")
        return
    if not args.frame:
        ap.error("--frame is required unless --score-validation is given")
    frames = dict(item.split("=", 1) for item in args.frame)
    df = pd.concat([load_field(f, Path(frames[f]), args.out) for f in FIELDS if f in frames], ignore_index=True)

    main_rates = pd.DataFrame(rate_rows(df, "main"))
    main_rates.to_csv(res / "rates_by_design.csv", index=False)
    diffs = []
    for field in FIELDS:
        for period in PERIODS:
            for measure in ("full_text", "abstract"):
                r = main_rates[(main_rates.field == field) & (main_rates.period == period) & (main_rates.measure == measure)].set_index("design")
                if {"trial", "other"} <= set(r.index):
                    d, lo, hi = newcombe(r.at["trial", "k"], r.at["trial", "n"], r.at["other", "k"], r.at["other", "n"])
                    diffs.append({"field": field, "period": period, "measure": measure, "trial_minus_other": d, "lo": lo, "hi": hi})
    pd.DataFrame(diffs).to_csv(res / "difference_trial_minus_other.csv", index=False)
    trends = []
    for (field, design), g in df[df.study_design.isin(["trial", "other"])].groupby(["field", "study_design"]):
        for measure, base, hit in (("full_text", g[g.audited], "ft_reg"), ("abstract", g[g.has_abstract], "abstract_reg")):
            orr, lo, hi = logit_trend(base.year.to_numpy(float), base[hit].astype(bool).to_numpy(float))
            trends.append({"field": field, "design": design, "measure": measure, "or_per_year": orr, "lo": lo, "hi": hi})
    pd.DataFrame(trends).to_csv(res / "trend_per_year.csv", index=False)
    registries(df).to_csv(res / "trial_registries.csv", index=False)
    prospective(df, args.out).to_csv(res / "prospective_registration.csv", index=False)

    sens = []
    a = df.copy()
    a.loc[(a.study_design == "trial") & ~a.get("pubmed_trial", pd.Series(False, index=a.index)).fillna(False).astype(bool), "study_design"] = "trial_text_only"
    sens += rate_rows(a, "trials PubMed-typed only")
    b = df.copy()
    b.loc[(b.study_design == "trial") & b.title.fillna("").str.contains(SECONDARY_ANALYSIS), "study_design"] = "trial_secondary"
    sens += rate_rows(b, "trials without secondary analyses")
    # Retrieval was by title, so the articles brought in by "neural" alone are those whose title has "neural"
    # and none of the field's other terms (the frame keeps only the first matching query, not all of them).
    titles = df.title.fillna("")
    neural_only = (df.field == "neuroscience") & titles.str.contains(NEURAL_TITLE) & ~titles.str.contains(OTHER_NEUROSCIENCE_TERMS)
    sens += [row for row in rate_rows(df[~neural_only], "neuroscience without neural-only titles") if row["field"] == "neuroscience"]
    pd.concat([pd.DataFrame(sens), weighted_rate(df)], ignore_index=True).to_csv(res / "sensitivity.csv", index=False)
    abstract_rate_by_audit(df).to_csv(res / "abstract_rate_audited_vs_not.csv", index=False)
    counts = df.groupby(["field", "study_design"]).agg(articles=("doi", "size"), with_abstract=("has_abstract", "sum"),
                                                       originally_audited=("originally_audited", "sum"), audited=("audited", "sum"),
                                                       fulltext_unavailable=("fulltext_unavailable", "sum"))
    counts.to_csv(res / "design_counts.csv")
    figure(df, res)
    validation_sheets(df, args.out / "validation")
    print("wrote", res, "and", args.out / "validation")


if __name__ == "__main__":
    main()
