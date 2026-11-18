"""Analysis for the registration-by-design letter (plan: preregistration.md; run after collect.py).

    python letters/registration_by_design/analysis.py --frame stroke=PATH --frame neurology=PATH \
        --frame neuroscience=PATH --frame cardiology=PATH [--out DIR]

Reads the 2026-10-13 run frames and the collected files in DIR, writes tables and the figure to DIR/results/ and
the blinded validation sheets (one per rater) with their keys to DIR/validation/.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import search_stroke_dois as P  # noqa: E402

FIELDS = ["stroke", "neurology", "neuroscience", "cardiology"]
COLORS = {"stroke": "#d7263d", "neurology": "#2a78d6", "neuroscience": "#1baf7a", "cardiology": "#eda100"}
PERIODS = {"2022-2025": (2022, 2025), "2015-2025": (2015, 2025)}   # 2022-2025 is the primary period
REPORTED = ["trial", "other", "systematic_review", "case_report", "animal", "correspondence", "review"]
SECONDARY_ANALYSIS = re.compile(r"secondary|post[- ]hoc|ancillary|sub-?study|subgroup|pooled|exploratory analysis", re.I)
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
    if len(y) < 20 or y.sum() == 0 or y.sum() == len(y):
        return (math.nan, math.nan, math.nan)
    X = np.column_stack([np.ones(len(y)), year - 2020.0])
    beta = np.zeros(2)
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ beta))
        W = p * (1 - p)
        H = X.T @ (X * W[:, None])
        step = np.linalg.solve(H, X.T @ (y - p))
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    se = math.sqrt(np.linalg.inv(H)[1, 1])
    return math.exp(beta[1]), math.exp(beta[1] - Z * se), math.exp(beta[1] + Z * se)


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
    designs = P.load_pubmed_design_dois(data / f"{field}_pubmed_design_dois.json")
    df = P.apply_study_design_flags(df, designs)
    df["has_abstract"] = df.abstract.fillna("").str.len() > 50
    df["abstract_reg"] = df.registration_signal.fillna("").str.lower().eq("true")
    ft = {}
    for line in (data / f"{field}_fulltext_v2.jsonl").open():
        rec = json.loads(line)
        if rec.get("http") == 200:
            ft[rec["pmcid"]] = rec
    audited = df.das_available.fillna("").str.lower().eq("true") & df.das_pmcid.isin(ft)
    df["audited"] = audited
    df["ft_reg"] = df.das_pmcid.map(lambda p: bool((ft.get(p) or {}).get("flags", {}).get("mentions_trial_registration")) if p in ft else None)
    df["registry_ids"] = df.das_pmcid.map(lambda p: "|".join((ft.get(p) or {}).get("registry_ids") or []) if p in ft else "")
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
    """Full-text rate per field x design, 2015-2025, with each year weighted by the design's articles that year
    (the audit drew equal numbers per year, so the unweighted rate over-weights small years)."""
    rows = []
    for (field, design), g in df.groupby(["field", "study_design"]):
        w = g.groupby("year").size()
        r = g[g.audited].groupby("year")["ft_reg"].mean()
        common = w.index.intersection(r.index)
        if len(common):
            rows.append({"analysis": "year-weighted", "field": field, "design": design, "period": "2015-2025",
                         "measure": "full_text", "rate": float((r[common] * w[common]).sum() / w[common].sum())})
    return pd.DataFrame(rows)


def prospective(df: pd.DataFrame, data: Path) -> pd.DataFrame:
    path = data / "ctgov.jsonl"
    if not path.exists():
        return pd.DataFrame()
    ct = {}
    for line in path.open():
        rec = json.loads(line)
        if rec.get("http") == 200 and rec.get("first_submitted") and rec.get("start"):
            ct[rec["nct"]] = rec
    rows = []
    trials = df[(df.study_design == "trial") & df.audited & df.ft_reg.astype(bool)]
    for (field), g in trials.groupby("field"):
        for period, (y0, y1) in PERIODS.items():
            s = g[g.year.between(y0, y1)]
            flags = []
            for ids in s.registry_ids:
                ncts = [i for i in ids.split("|") if i.startswith("NCT") and i in ct]
                if not ncts:
                    continue
                rec = ct[ncts[0]]  # the first NCT number the article states
                flags.append(rec["first_submitted"][:7] <= rec["start"][:7])   # registered in or before the start month
            k, n = int(sum(flags)), len(flags)
            p, lo, hi = wilson(k, n)
            rows.append({"field": field, "period": period, "trials_with_nct": n, "prospective": k, "rate": p, "lo": lo, "hi": hi})
    return pd.DataFrame(rows)


def registries(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    t = df[(df.study_design == "trial") & df.audited & df.ft_reg.astype(bool)]
    for field, g in t.groupby("field"):
        ids = g.registry_ids.fillna("")
        row = {"field": field, "registered_trials": len(g)}
        for name, pat in (("ClinicalTrials.gov", r"NCT"), ("ChiCTR", r"CHICTR"), ("ISRCTN", r"ISRCTN"), ("ANZCTR", r"ACTRN"),
                          ("Other trial registry", r"CTRI|IRCT|UMIN|DRKS|JRCT|KCT|TCTR|PACTR|EUDRACT|NTR|NL\d|SLCTR|RBR-|-00$")):
            row[name] = float(ids.str.contains(pat, regex=True).mean())
        rows.append(row)
    return pd.DataFrame(rows)


def figure(df: pd.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.2), sharey=True)
    for ax, field in zip(axes, FIELDS):
        g = df[(df.field == field) & df.audited]
        for design, color, label in (("trial", COLORS[field], "Trials"), ("other", "#85857f", "Other human research")):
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
    out.mkdir(parents=True, exist_ok=True)
    s = df[df.field == "stroke"]
    sample = pd.concat([s[s.is_trial].sample(100, random_state=seed), s[~s.is_trial].sample(100, random_state=seed)])
    sample = sample.sample(frac=1, random_state=seed).reset_index(drop=True)
    sample["id"] = [f"T{i + 1:03d}" for i in range(len(sample))]
    sheet = sample[["id", "doi", "year", "title", "abstract"]].assign(url="https://doi.org/" + sample.doi, is_trial="", notes="")
    key = sample[["id", "doi", "study_design", "is_trial"]].assign(pubmed_trial=sample.get("pubmed_trial"))
    a = df[df.audited]
    parts = []
    for flag, per_field in ((True, [13, 13, 12, 12]), (False, [13, 13, 12, 12])):
        for field, n in zip(FIELDS, per_field):
            g = a[(a.field == field) & (a.ft_reg.astype(bool) == flag)]
            parts.append(g.sample(min(n, len(g)), random_state=seed))
    ft = pd.concat(parts).sample(frac=1, random_state=seed).reset_index(drop=True)
    ft["id"] = [f"F{i + 1:03d}" for i in range(len(ft))]
    ft_sheet = ft[["id", "field", "das_pmcid", "year", "title"]].assign(
        url="https://europepmc.org/article/PMC/" + ft.das_pmcid, registration_stated="", registry_id="", notes="")
    ft_key = ft[["id", "das_pmcid", "ft_reg", "registry_ids"]]
    for r in (1, 2):
        sheet.to_csv(out / f"trial_classifier_rater{r}.csv", index=False)
        ft_sheet.to_csv(out / f"fulltext_registration_rater{r}.csv", index=False)
    key.to_csv(out / "trial_classifier_KEY.csv", index=False)
    ft_key.to_csv(out / "fulltext_registration_KEY.csv", index=False)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frame", action="append", required=True, metavar="FIELD=PATH")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "letters" / "registration_by_design")
    args = ap.parse_args()
    frames = dict(item.split("=", 1) for item in args.frame)
    df = pd.concat([load_field(f, Path(frames[f]), args.out) for f in FIELDS if f in frames], ignore_index=True)
    res = args.out / "results"
    res.mkdir(parents=True, exist_ok=True)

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
    if "term" in df:
        c = df[~((df.field == "neuroscience") & df.term.fillna("").str.strip().str.lower().eq("neural"))]
        sens += [r for r in rate_rows(c[c.field == "neuroscience"], "neuroscience without neural-only records")]
    pd.concat([pd.DataFrame(sens), weighted_rate(df)], ignore_index=True).to_csv(res / "sensitivity.csv", index=False)
    counts = df.groupby(["field", "study_design"]).agg(articles=("doi", "size"), with_abstract=("has_abstract", "sum"), audited=("audited", "sum"))
    counts.to_csv(res / "design_counts.csv")
    figure(df, res)
    validation_sheets(df, args.out / "validation")
    print("wrote", res, "and", args.out / "validation")


if __name__ == "__main__":
    main()
