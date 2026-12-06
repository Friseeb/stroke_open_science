"""Analysis for the registration-by-design letter (plan: preregistration.md; run after collect.py).

    python letters/registration_by_design/analysis.py --frame stroke=PATH --frame neurology=PATH \
        --frame neuroscience=PATH --frame cardiology=PATH [--out DIR]
    python letters/registration_by_design/analysis.py --validation-sheets --frame ... [--out DIR]
    python letters/registration_by_design/analysis.py --score-validation [--out DIR]

Order of the runs (plan, hand check): first --validation-sheets, which reads the frames and the collected files
and writes only the blinded rating sheets (one per rater) and their key to DIR/validation/, no result; then, when
both raters have filled their sheets, the first form (tables and the figure in DIR/results/) and --score-validation
(DIR/results/validation_results.csv). Sheets that exist are never overwritten.

The full-text outcome is a registration statement detected by the pipeline's rule (ft_reg). Whether the statement
is the article's own registration is what the hand check measures.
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
# Sensitivity analysis "trials without secondary analyses": a trial report is set aside when its title names a
# secondary analysis, or its abstract describes the article as one. "Secondary prevention" or "subgroup" alone
# do not count, and a primary report that mentions its own subgroup analyses is kept.
_SECONDARY_KIND = r"(?:secondary|post[- ]?hoc|ancillary|exploratory|sub-?group|pooled|pre-?specified)"
SECONDARY_ANALYSIS_TITLE = re.compile(
    rf"\b{_SECONDARY_KIND} (?:data )?analys[ie]s\b|\bancillary stud(?:y|ies)\b|\bsub-?stud(?:y|ies)\b", re.I)
SECONDARY_ANALYSIS_ABSTRACT = re.compile(
    # the article describes itself: "this post hoc analysis", "this is a prespecified secondary analysis";
    # only these words may stand between "this" and the kind of analysis
    r"\b(?:this|the present|the current)(?: (?:is|was|study|report|paper|article|a|an|pre-?specified|pre-?planned|planned|"
    rf"retrospective|further))* (?:{_SECONDARY_KIND} (?:analys[ie]s|sub-?stud(?:y|ies))|ancillary stud(?:y|ies)|sub-?stud(?:y|ies))\b|"
    # or names the trial the data come from: "secondary analysis of the ... trial" within one sentence
    rf"\b{_SECONDARY_KIND} analys[ie]s (?:of|from|in|within|using)(?: [^\s.;]+){{0,8}} (?:randomi[sz]ed |controlled |clinical )*trials?\b",
    re.I)
# Sensitivity analysis "trials without protocols and design papers": they nearly always state a registration.
PROTOCOL_TITLE = re.compile(r"\bprotocol\b|\bstudy design\b|\brationale\b.{0,25}\bdesign\b|\bdesign\b.{0,25}\brationale\b", re.I)
# Neuroscience was retrieved by five title terms; "neural" also brings in neural-network papers from engineering.
NEURAL_TITLE = re.compile(r"\bneural\b", re.I)
OTHER_NEUROSCIENCE_TERMS = re.compile(r"neuroscien|brain|synap|neuroimag", re.I)
# Hand check: 50 audited full texts in each cell of design x registration flag, spread over the four fields.
VALIDATION_CELLS = [("trial", True), ("trial", False), ("other", True), ("other", False)]
VALIDATION_PER_FIELD = [13, 13, 12, 12]
RATED = ["is_trial", "registration_stated", "original_human"]
YEAR_STANDARDISED = "standardised to the corpus's publication years"
# RQ5: World Bank income group of the first author's country, from the classification the benchmark stored on
# 11 October 2026 (configs/country_income_groups.csv). Low-income countries have too few articles to stand alone
# and are reported with lower-middle income; articles without a country in OpenAlex, or with a country or
# territory the table does not classify, form their own group. The classification is the one of October 2026 for
# every publication year.
INCOME_CSV = ROOT / "configs" / "country_income_groups.csv"
INCOME_GROUPS = {"high": "high income", "upper_middle": "upper-middle income",
                 "lower_middle": "lower-middle and low income", "low": "lower-middle and low income"}
INCOME_UNKNOWN = "income group not known"
# Read as written: pandas would otherwise take Namibia's country code, NA, for a missing value.
LITERAL_COLUMNS = ("first_author_country", "first_author_income_group")
INCOME_ORDER = ["high income", "upper-middle income", "lower-middle and low income", INCOME_UNKNOWN]
Z = 1.959964


def jeffreys_interval(yes: np.ndarray, n: np.ndarray, weights: np.ndarray, n_draws: int = 10000, seed: int = 2026) -> tuple[float, float, float]:
    """Estimate and expanded Jeffreys posterior-based uncertainty interval for a weighted sum of proportions
    (weights sum to 1): each proportion gets the posterior Beta(yes + 0.5, no + 0.5); the interval runs from the
    2.5th to the 97.5th percentile of the weighted draws and is expanded to include the estimate. It does not
    shrink to a single value when a proportion is 0 or 1."""
    yes, n, weights = np.asarray(yes, float), np.asarray(n, float), np.asarray(weights, float)
    estimate = float((weights * yes / n).sum())
    draws = (np.random.default_rng(seed).beta(yes + 0.5, n - yes + 0.5, size=(n_draws, len(n))) * weights).sum(axis=1)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return estimate, float(min(lo, estimate)), float(max(hi, estimate))


def is_secondary_analysis(title: pd.Series, abstract: pd.Series) -> pd.Series:
    """True where the title or the abstract says the article is a secondary analysis (see the patterns above)."""
    return (title.fillna("").str.contains(SECONDARY_ANALYSIS_TITLE)
            | abstract.fillna("").str.contains(SECONDARY_ANALYSIS_ABSTRACT))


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


def difference_of_differences(d1: float, l1: float, u1: float, d2: float, l2: float, u2: float) -> tuple[float, float, float]:
    """d1 - d2 for two estimates from separate groups of articles, each with its interval: the square-and-add
    method that ``newcombe`` applies to two Wilson intervals, applied once more to two Newcombe intervals
    (the method of variance estimates recovery, MOVER: Zou & Donner 2008)."""
    d = d1 - d2
    return d, d - math.sqrt((d1 - l1) ** 2 + (u2 - d2) ** 2), d + math.sqrt((u1 - d1) ** 2 + (d2 - l2) ** 2)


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
            "das_available", "das_pmcid", "term", "first_author_country", "first_author_income_group"]
    header = pd.read_csv(frame, nrows=0).columns
    use = [c for c in cols if c in header]
    parts = []
    for chunk in pd.read_csv(frame, usecols=use, dtype={c: str for c in use if c not in LITERAL_COLUMNS},
                             converters={c: str for c in use if c in LITERAL_COLUMNS}, chunksize=200_000):
        keep = chunk.in_article_corpus.str.lower().eq("true") & chunk.year.isin([str(y) for y in range(2015, 2026)])
        parts.append(chunk[keep])
    df = pd.concat(parts, ignore_index=True)
    df["year"] = df.year.astype(int)
    df["doi"] = df.doi_norm
    # income group from the country with this repository's table, so the classification is fixed with the code;
    # a frame that carries only the group is used as it is
    if "first_author_country" in df.columns:
        mapping = P.load_country_income_groups(INCOME_CSV)
        if not mapping:
            raise ValueError(f"Missing or unreadable income-group table: {INCOME_CSV}")
        df = P.apply_country_income_group(df, mapping)
    elif "first_author_income_group" not in df.columns:
        raise ValueError(f"{field}: the frame has neither first_author_country nor first_author_income_group; "
                         "the income-group analysis (RQ5) needs one of them")
    df["income_group"] = df.first_author_income_group.fillna("").str.strip().str.lower().map(INCOME_GROUPS).fillna(INCOME_UNKNOWN)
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
    for line in C.fulltext_path(data, field).open():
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


def income_tables(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """RQ5: for trials and for other research articles, the rate by income group of the first author's country
    (Wilson intervals), and the difference trials minus other within each income group (Newcombe), per field,
    period and measure. Articles without a country are their own group. Descriptive: no test between groups."""
    rates, diffs = [], []
    d = df[df.study_design.isin(["trial", "other"])]
    for field in [f for f in FIELDS if f in set(d.field)]:
        for income in INCOME_ORDER:
            g = d[(d.field == field) & (d.income_group == income)]
            for period, (y0, y1) in PERIODS.items():
                s = g[g.year.between(y0, y1)]
                for measure, base, hit in (("abstract", s[s.has_abstract], "abstract_reg"), ("full_text", s[s.audited], "ft_reg")):
                    counts = {}
                    for design in ("trial", "other"):
                        part = base[base.study_design == design]
                        k, n = int(part[hit].astype(bool).sum()), len(part)
                        p, lo, hi = wilson(k, n)
                        counts[design] = (k, n)
                        rates.append({"field": field, "income_group": income, "design": design, "period": period, "measure": measure,
                                      "articles": int((s.study_design == design).sum()), "n": n, "k": k, "rate": p, "lo": lo, "hi": hi})
                    diff, lo, hi = newcombe(*counts["trial"], *counts["other"])
                    diffs.append({"field": field, "income_group": income, "period": period, "measure": measure,
                                  "trial_minus_other": diff, "lo": lo, "hi": hi})
    return pd.DataFrame(rates), pd.DataFrame(diffs)


FIELD_COMPARISON_COLUMNS = ["comparison_field", "period", "measure", "design", "stroke_k", "stroke_n", "stroke_rate",
                            "field_k", "field_n", "field_rate", "stroke_minus_field", "lo", "hi",
                            "field_articles_also_in_stroke_left_out"]


def field_tables(df: pd.DataFrame) -> pd.DataFrame:
    """RQ6: stroke compared with each of the other fields. For trials and for other research articles, the rate in
    stroke minus the rate in the comparison field (Newcombe), per period and measure; and, in the rows with design
    "trial minus other", the gap between trials and other research articles in stroke minus the same gap in the
    comparison field (``difference_of_differences``; the two rate columns then hold the two gaps). An article
    that is also in the stroke corpus is left out of the comparison field, so that the two groups share no
    article; the number left out is reported. Descriptive: no test between fields."""
    rows = []
    d = df[df.study_design.isin(["trial", "other"])]
    stroke = d[d.field == "stroke"]
    if stroke.empty:
        return pd.DataFrame(columns=FIELD_COMPARISON_COLUMNS)
    in_stroke = set(df.loc[df.field == "stroke", "doi"])
    for field in [f for f in FIELDS if f != "stroke" and f in set(d.field)]:
        whole = d[d.field == field]
        shared = whole.doi.isin(in_stroke)
        for period, (y0, y1) in PERIODS.items():
            s, c = stroke[stroke.year.between(y0, y1)], whole[~shared & whole.year.between(y0, y1)]
            left_out = int((shared & whole.year.between(y0, y1)).sum())
            for measure, base, hit in (("abstract", "has_abstract", "abstract_reg"), ("full_text", "audited", "ft_reg")):
                counts = {}
                for design in ("trial", "other"):
                    a, b = s[(s.study_design == design) & s[base]], c[(c.study_design == design) & c[base]]
                    counts[design] = (int(a[hit].astype(bool).sum()), len(a), int(b[hit].astype(bool).sum()), len(b))
                    ka, na, kb, nb = counts[design]
                    diff, lo, hi = newcombe(ka, na, kb, nb)
                    rows.append([field, period, measure, design, ka, na, wilson(ka, na)[0], kb, nb, wilson(kb, nb)[0],
                                 diff, lo, hi, left_out])
                (kt, nt, ft, mt), (ko, no, fo, mo) = counts["trial"], counts["other"]
                gap_stroke, gap_field = newcombe(kt, nt, ko, no), newcombe(ft, mt, fo, mo)
                diff, lo, hi = difference_of_differences(*gap_stroke, *gap_field)
                rows.append([field, period, measure, "trial minus other", math.nan, math.nan, gap_stroke[0],
                             math.nan, math.nan, gap_field[0], diff, lo, hi, left_out])
    return pd.DataFrame(rows, columns=FIELD_COMPARISON_COLUMNS)


def weighted_rate(df: pd.DataFrame) -> pd.DataFrame:
    """Full-text rate per field x design and period, standardised to the publication years of the field's whole
    corpus: each year's audited rate is weighted by the number of articles of that design in the corpus that year,
    with or without full text (the audit drew equal numbers per year, so the crude rate over-weights small years).
    This is a standardisation, not a population estimate: it does not undo the selection of open-access articles
    with full text in Europe PMC. A year without an audited article of the design carries no weight; ``articles``
    counts the years that do, and the years left out are counted. Interval: ``jeffreys_interval`` over the years."""
    rows = []
    for (field, design), g in df.groupby(["field", "study_design"]):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            articles = s.groupby("year").size()
            audited = s[s.audited].assign(hit=lambda d: d.ft_reg.astype(bool)).groupby("year")["hit"].agg(["sum", "count"])
            years = articles.index.intersection(audited.index)
            if not len(years):
                continue
            w = (articles[years] / articles[years].sum()).to_numpy(float)
            rate, lo, hi = jeffreys_interval(audited.loc[years, "sum"].to_numpy(float), audited.loc[years, "count"].to_numpy(float), w)
            rows.append({"analysis": YEAR_STANDARDISED, "field": field, "design": design, "period": period,
                         "measure": "full_text", "articles": int(articles[years].sum()), "n": int(audited.loc[years, "count"].sum()),
                         "k": int(audited.loc[years, "sum"].sum()), "rate": rate, "lo": lo, "hi": hi,
                         "years_without_audited_articles": int(len(articles) - len(years))})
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


def registration_timing(df: pd.DataFrame, data: Path) -> pd.DataFrame:
    """RQ4: among trial reports whose first stated identifier is an NCT number, whether the registry record was
    first submitted in or before the calendar month of the study start date ("registered by the start month", the
    main definition) and, as a supplementary stricter count, before that month. Month-level timing is not strict prospective registration: a trial
    registered after enrolment began in the same month passes the first, and one registered days before enrolment
    in the same month fails the second. Counted per trial report and per unique NCT number, because several
    reports of one trial repeat the same answer."""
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
            reports = []                              # one row per trial report whose first identifier is an NCT number
            for ids in s.registry_ids.fillna(""):
                first = ids.split("|", 1)[0]
                if not re.fullmatch(r"NCT\d{8}", first):
                    continue
                rec = ct.get(first)
                if not rec or not (rec.get("http") == 200 or C.unavailable(rec)):
                    raise ValueError(f"Incomplete ClinicalTrials.gov collection for {first}; rerun collect.py before analysis")
                row = {"nct": first, "status": "included", "by": False, "before": False, "estimated": False,
                       "not_interventional": bool(rec.get("study_type")) and rec.get("study_type") != "INTERVENTIONAL"}
                submitted, start = rec.get("first_submitted"), rec.get("start")
                if rec.get("http") != 200:
                    row["status"] = "missing_registry_record"
                elif not submitted or not start:
                    row["status"] = "missing_dates"
                # RQ4 compares calendar months; year-only dates cannot determine the outcome.
                elif not all(isinstance(d, str) and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])(?:-\d{2})?", d)
                             for d in (submitted, start)):
                    row["status"] = "missing_month_precision"
                else:
                    try:
                        for value in (submitted, start):
                            dt.date.fromisoformat(value if len(value) == 10 else value + "-01")
                    except ValueError:
                        raise ValueError(f"Invalid ClinicalTrials.gov date for {first}; refresh the record before analysis")
                    row.update(by=submitted[:7] <= start[:7], before=submitted[:7] < start[:7],
                               estimated=rec.get("start_type") == "ESTIMATED")
                reports.append(row)
            reports = pd.DataFrame(reports, columns=["nct", "status", "by", "before", "estimated", "not_interventional"])
            for unit, t in (("trial reports", reports), ("unique NCT numbers", reports.drop_duplicates("nct"))):
                included = t[t.status == "included"]
                n, k_by, k_before = len(included), int(included.by.sum()), int(included.before.sum())
                p, lo, hi = wilson(k_by, n)
                p_before, lo_before, hi_before = wilson(k_before, n)
                rows.append({"field": field, "period": period, "unit": unit, "n": n,
                             "registered_by_start_month": k_by, "rate": p, "lo": lo, "hi": hi,
                             "registered_before_start_month": k_before, "rate_before": p_before,
                             "lo_before": lo_before, "hi_before": hi_before,
                             "first_identifier_nct": len(t),
                             "excluded_missing_registry_record": int((t.status == "missing_registry_record").sum()),
                             "excluded_missing_dates": int((t.status == "missing_dates").sum()),
                             "excluded_missing_month_precision": int((t.status == "missing_month_precision").sum()),
                             "included_with_estimated_start_date": int(included.estimated.sum()),
                             "included_registered_as_not_interventional": int(included.not_interventional.sum())})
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
    axes[0].set_ylabel("Registration statement detected in full text (%)", fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="center left")
    fig.tight_layout()
    for ext in ("png", "svg"):
        fig.savefig(out / f"figure_registration_by_design.{ext}", dpi=300)


def validation_sheets(df: pd.DataFrame, out: Path, seed: int = 2026) -> bool:
    """The hand check: 200 audited full texts, 50 in each cell of design (trial, other research article) x
    registration flag, 13 / 13 / 12 / 12 from stroke, neurology, neuroscience and cardiology. Each rater gets the
    same sheet without the classifier's output; the key holds the output and the sampling weights.

    An article that is an audited trial or other research article in more than one field is kept in the first
    of those fields (the order of FIELDS), with the design it has there. Every article is then on exactly one
    list, the 16 lists do not overlap, the raters read 200 different articles and population / sample is the
    exact sampling weight. Returns True when the sheets were written and False when the same sample was already
    drawn (the existing sheets, which the raters may have filled, are left as they are)."""
    def sample_stratum(population: pd.DataFrame, n: int, label: str) -> pd.DataFrame:
        """The first n articles in the stratum's seeded random order."""
        if len(population) < n:
            raise ValueError(f"Validation stratum {label} needs {n} articles but contains {len(population)}; no smaller sample was substituted")
        return population.sample(frac=1, random_state=seed).head(n).assign(
            stratum=label, population_n=len(population), sample_n=n,
            sampling_fraction=n / len(population), sampling_weight=len(population) / n)

    a = df[df.audited & df.study_design.isin(["trial", "other"])]
    a = a.assign(_field_order=a.field.map(FIELDS.index)).sort_values("_field_order", kind="stable")
    a = a.drop_duplicates("das_pmcid").drop(columns="_field_order")
    parts = []
    for design, flag in VALIDATION_CELLS:
        for field, n in zip(FIELDS, VALIDATION_PER_FIELD):
            g = a[(a.field == field) & (a.study_design == design) & (a.ft_reg.astype(bool) == flag)]
            parts.append(sample_stratum(g, n, f"{field}_{design}_registration_{int(flag)}"))
    sample = pd.concat(parts).sample(frac=1, random_state=seed).reset_index(drop=True)
    sample["id"] = [f"V{i + 1:03d}" for i in range(len(sample))]
    sheet = sample[["id", "field", "das_pmcid", "doi", "year", "title"]].assign(
        url="https://europepmc.org/article/PMC/" + sample.das_pmcid,
        is_trial="", registration_stated="", registry_id="", original_human="", notes="")
    sampling_cols = ["stratum", "population_n", "sample_n", "sampling_fraction", "sampling_weight"]
    key = sample[["id", "field", "das_pmcid", "doi", "study_design", "is_trial", "ft_reg", "registry_ids", *sampling_cols]].assign(
        pubmed_trial=sample.get("pubmed_trial"))
    key_path = out / "validation_KEY.csv"
    sheets = [out / f"validation_rater{r}.csv" for r in (1, 2)]
    if not key_path.exists() and any(path.exists() for path in sheets):
        raise ValueError(f"Rating sheets exist in {out} without {key_path.name}; put the key back before running "
                         "the analysis. Nothing was overwritten")
    if key_path.exists():
        # the raters may already have filled their sheets: never overwrite them, and never draw a second sample
        drawn = pd.read_csv(key_path, dtype=str)
        if (not {"id", "das_pmcid", "stratum"} <= set(drawn.columns) or len(drawn) != len(key)
                or (drawn[["id", "das_pmcid", "stratum"]].to_numpy() != key[["id", "das_pmcid", "stratum"]].astype(str).to_numpy()).any()):
            raise ValueError(f"{key_path} holds a different hand-check sample from the one these data give; "
                             "the sample is drawn once. Move that folder away only if a new sample is really intended")
        return False
    out.mkdir(parents=True, exist_ok=True)
    for path in sheets:
        sheet.to_csv(path, index=False)
    key.to_csv(key_path, index=False)
    return True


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


def _alnum(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(text)).upper()


def _recorded_identifiers(path: Path, ids: pd.Index) -> pd.Series:
    """What a rater typed in the identifier column (blank if nothing). The column is for the study's own
    identifier only."""
    sheet = pd.read_csv(path, dtype=str).set_index("id")
    cells = sheet["registry_id"] if "registry_id" in sheet else pd.Series("", index=sheet.index)
    return cells.fillna("").astype(str).reindex(ids).fillna("")


def _holds_identifier(cell: str) -> bool:
    """True when the cell holds an identifier and not a remark such as "none given" or "unclear"."""
    return bool(P.FULLTEXT_REGISTRY_ID_RE.search(cell) or re.search(r"\d{4,}", cell))


def _names(cell: str, identifier: str) -> bool:
    """True when what the rater typed names the identifier: one contains the other, letters and digits only
    (the rater may type several of the study's identifiers, a link, or the number without the registry's prefix)."""
    recorded, identifier = _alnum(cell), _alnum(identifier)
    return len(identifier) >= 6 and len(recorded) >= 6 and (identifier in recorded or recorded in identifier)


def kappa(a: np.ndarray, b: np.ndarray) -> float:
    """Cohen's kappa for two yes/no ratings."""
    po = float(np.mean(a == b))
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return math.nan if pe == 1 else (po - pe) / (1 - pe)


def _ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    num, den = np.asarray(num, float), np.asarray(den, float)
    return np.divide(num, den, out=np.full(np.broadcast(num, den).shape, np.nan), where=den > 0)


def validation_strata(d: pd.DataFrame) -> pd.DataFrame:
    """One row per sampling stratum: what the two rules say (the same for every article of a stratum, because the
    strata are design x registration flag), the articles sampled (n), the articles they stand for (N) and how
    many the reference answers yes to for each question."""
    rows = []
    for name, g in d.groupby("stratum", sort=True):
        if g.is_trial.nunique() > 1 or g.ft_reg.nunique() > 1 or g.sampling_weight.nunique() > 1:
            raise ValueError(f"Validation stratum {name} mixes rule outputs or sampling weights; the key was altered")
        rows.append({"stratum": name, "trial": bool(g.is_trial.iloc[0]), "flag": bool(g.ft_reg.iloc[0]), "n": len(g),
                     "N": float(g.sampling_weight.iloc[0]) * len(g), **{c: int(g[f"ref_{c}"].sum()) for c in RATED}})
    return pd.DataFrame(rows)


def validation_measures(strata: pd.DataFrame, share: dict) -> dict:
    """Every weighted validation measure from the strata. ``share[question]`` is the share of each stratum the
    reference answers yes to: one value per stratum (the estimate) or an array of draws x strata (the interval)."""
    N, trial, flag = strata.N.to_numpy(float), strata.trial.to_numpy(bool), strata.flag.to_numpy(bool)

    def accuracy(test: np.ndarray, yes_share: np.ndarray, mask: np.ndarray) -> dict:
        yes, no = N * yes_share, N * (1 - yes_share)
        tp, fn = yes[..., mask & test].sum(-1), yes[..., mask & ~test].sum(-1)
        fp, tn = no[..., mask & test].sum(-1), no[..., mask & ~test].sum(-1)
        return {"sensitivity": _ratio(tp, tp + fn), "specificity": _ratio(tn, tn + fp),
                "ppv": _ratio(tp, tp + fp), "npv": _ratio(tn, tn + fn)}

    everything = np.ones(len(strata), bool)
    out = {}
    for name, value in accuracy(trial, share["is_trial"], everything).items():
        out[("trial rule", "trials and other research articles", name)] = value
    for group, mask in (("trials and other research articles", everything), ("trials", trial), ("other research articles", ~trial)):
        for name, value in accuracy(flag, share["registration_stated"], mask).items():
            out[("registration rule", group, name)] = value
    out[("original research in humans", "other research articles", "share")] = _ratio(
        (N * share["original_human"])[..., ~trial].sum(-1), N[~trial].sum())
    # the share of articles that state their own registration, by the raters' reading, next to the rule's share
    stated = {}
    for group, mask in (("trials", trial), ("other research articles", ~trial)):
        stated[group] = _ratio((N * share["registration_stated"])[..., mask].sum(-1), N[mask].sum())
        out[("own registration stated, hand check", group, "share")] = stated[group]
    out[("own registration stated, hand check", "trials minus other research articles", "difference")] = (
        stated["trials"] - stated["other research articles"])
    return out


def score_validation(folder: Path, n_draws: int = 10000, n_boot: int = 2000, seed: int = 2026) -> pd.DataFrame:
    """Accuracy of the two rules against the raters' reference, weighted back by the sampling weights to the
    de-duplicated set of audited trials and other research articles; the share of articles that state their own
    registration by the raters' reading, next to the share the rule detects; the share of other research articles
    that are original research in humans; agreement between the raters. All of these are pooled estimates for
    that de-duplicated set (all fields and years together), not estimates for each field's corpus, where an
    article retrieved in two fields is counted in both. The reference is the raters' common answer, or, where
    they differ, the answer they settle on in validation_consensus.csv (id plus the three rated columns).

    Intervals (lo, hi): expanded Jeffreys posterior-based uncertainty intervals. In each sampling stratum the
    share of articles the reference answers yes to gets a Jeffreys posterior, Beta(yes + 0.5, no + 0.5).
    ``n_draws`` draws from the strata are combined with the population sizes into each measure; the interval runs
    from the 2.5th to the 97.5th percentile of the draws and is expanded to include the estimate, so it is neither
    an ordinary 95% confidence interval nor an unchanged equal-tailed credible interval. Unlike a bootstrap of the
    rated articles, it does not shrink to a single value when the raters find no error. Kappa describes the
    sample: percentile bootstrap within strata."""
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
    strata = validation_strata(d)
    rng = np.random.default_rng(seed)
    n = strata.n.to_numpy(float)
    point = validation_measures(strata, {c: strata[c].to_numpy(float) / n for c in RATED})
    draws = validation_measures(strata, {c: rng.beta(strata[c].to_numpy(float) + 0.5, n - strata[c].to_numpy(float) + 0.5,
                                                       size=(n_draws, len(strata))) for c in RATED})
    rows = []
    for (measure, group, statistic), value in point.items():
        value, values = float(value), draws[(measure, group, statistic)]
        lo, hi = (np.nanpercentile(values, [2.5, 97.5]) if np.isfinite(values).any() and math.isfinite(value) else (math.nan, math.nan))
        rows.append({"measure": measure, "group": group, "statistic": statistic, "estimate": value,
                     "lo": float(np.fmin(lo, value)), "hi": float(np.fmax(hi, value))})
    N, trial, flag = strata.N.to_numpy(float), strata.trial.to_numpy(bool), strata.flag.to_numpy(bool)
    for group, mask in (("trials", trial), ("other research articles", ~trial)):   # known exactly, so no interval
        rows.append({"measure": "registration statement detected by the rule", "group": group, "statistic": "share",
                     "estimate": float(_ratio(N[mask & flag].sum(), N[mask].sum())), "lo": math.nan, "hi": math.nan})
    groups = [g for _, g in d.groupby("stratum", sort=True)]
    for col in RATED:
        a1, a2 = d[f"r1_{col}"].to_numpy(bool), d[f"r2_{col}"].to_numpy(bool)
        boot = []
        for _ in range(n_boot):
            resample = pd.concat([g.iloc[rng.integers(0, len(g), len(g))] for g in groups])
            boot.append(kappa(resample[f"r1_{col}"].to_numpy(bool), resample[f"r2_{col}"].to_numpy(bool)))
        boot = np.array(boot, float)
        lo, hi = np.nanpercentile(boot, [2.5, 97.5]) if np.isfinite(boot).any() else (math.nan, math.nan)
        rows.append({"measure": "agreement between raters", "group": col, "statistic": "kappa",
                     "estimate": kappa(a1, a2), "lo": float(lo), "hi": float(hi)})
        rows.append({"measure": "agreement between raters", "group": col, "statistic": "articles the raters differed on",
                     "estimate": int(differ[col].sum()), "lo": math.nan, "hi": math.nan})
    # RQ4 times the first identifier the rule finds: how often is it one that both raters recorded?
    typed1 = _recorded_identifiers(folder / "validation_rater1.csv", key.index)
    typed2 = _recorded_identifiers(folder / "validation_rater2.csv", key.index)
    first = key.get("registry_ids", pd.Series("", index=key.index)).fillna("").astype(str).str.split("|").str[0]
    stated = (d.study_design == "trial") & d.ft_reg & d.ref_registration_stated      # flagged trials the raters confirm
    both = stated & typed1.map(_holds_identifier) & typed2.map(_holds_identifier)
    named = pd.Series([_names(a, f) and _names(b, f) for a, b, f in zip(typed1, typed2, first)], index=key.index)
    for group, value in (("flagged trials that state their own registration by the reference", stated.sum()),
                         ("of these, both raters recorded an identifier", both.sum()),
                         ("of these, the rule's first identifier is one both raters recorded", (both & named).sum())):
        rows.append({"measure": "first identifier (RQ4)", "group": group, "statistic": "n", "estimate": int(value), "lo": math.nan, "hi": math.nan})
    rows.append({"measure": "sample", "group": "articles rated", "statistic": "n", "estimate": len(d), "lo": math.nan, "hi": math.nan})
    rows.append({"measure": "sample", "group": "articles the raters differed on", "statistic": "n",
                 "estimate": int(differ.any(axis=1).sum()), "lo": math.nan, "hi": math.nan})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frame", action="append", default=[], metavar="FIELD=PATH")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "letters" / "registration_by_design")
    ap.add_argument("--validation-sheets", action="store_true",
                    help="write only the blinded rating sheets and their key to OUT/validation/ (no result); run this first")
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
    if args.validation_sheets:
        written = validation_sheets(df, args.out / "validation")
        print("wrote" if written else "left untouched (already drawn):", args.out / "validation")
        return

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
    income_rates, income_diffs = income_tables(df)
    income_rates.to_csv(res / "rates_by_income_group.csv", index=False)
    income_diffs.to_csv(res / "difference_by_income_group.csv", index=False)
    field_tables(df).to_csv(res / "difference_stroke_minus_field.csv", index=False)
    registries(df).to_csv(res / "trial_registries.csv", index=False)
    registration_timing(df, args.out).to_csv(res / "registration_timing.csv", index=False)

    sens = []
    a = df.copy()
    a.loc[(a.study_design == "trial") & ~a.get("pubmed_trial", pd.Series(False, index=a.index)).fillna(False).astype(bool), "study_design"] = "trial_text_only"
    sens += rate_rows(a, "trials PubMed-typed only")
    b = df.copy()
    trials = b[b.study_design == "trial"]
    b.loc[trials.index[is_secondary_analysis(trials.title, trials.abstract)], "study_design"] = "trial_secondary"
    sens += rate_rows(b, "trials without secondary analyses")
    c = df.copy()
    c.loc[trials.index[trials.title.fillna("").str.contains(PROTOCOL_TITLE)], "study_design"] = "trial_protocol"
    sens += rate_rows(c, "trials without protocols and design papers")
    # the stroke full texts were partly seen before registration (plan, Existing data): the comparison fields
    # without the articles that are also in the stroke corpus
    in_stroke = set(df.loc[df.field == "stroke", "doi"])
    sens += rate_rows(df[(df.field != "stroke") & ~df.doi.isin(in_stroke)], "without articles also retrieved for stroke")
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
    validation_sheets(df, args.out / "validation")      # a no-op when the sheets were drawn first, as planned
    print("wrote", res, "and", args.out / "validation")


if __name__ == "__main__":
    main()
