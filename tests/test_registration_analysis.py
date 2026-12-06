"""Synthetic regression tests for the registration plan; no study data or network calls."""
from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


TARGET = Path(__file__).resolve().parents[1] / "letters" / "registration_by_design" / "analysis.py"
SPEC = importlib.util.spec_from_file_location("registration_analysis", TARGET)
analysis = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analysis)


def write_jsonl(path, records):
    path.write_text("".join(json.dumps(rec) + "\n" for rec in records))


def trial_frame(ids):
    return pd.DataFrame({"field": "stroke", "study_design": "trial", "year": 2024,
                         "audited": True, "ft_reg": True, "registry_ids_order": "article",
                         "registry_ids": ids})


def timing(df, path, unit="trial reports", period="2022-2025"):
    out = analysis.registration_timing(df, path)
    return out[(out.unit == unit) & (out.period == period)].iloc[0]


def test_timing_uses_first_identifier_without_fallback(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [
        {"nct": "NCT00000001", "http": 200, "first_submitted": "2020-01-31", "start": "2020-01"},
        {"nct": "NCT00000002", "http": 200, "first_submitted": None, "start": "2020-01"},
        {"nct": "NCT00000003", "http": 200, "first_submitted": "2020-02-01", "start": "2020-01"},
        {"nct": "NCT00000004", "http": 200, "first_submitted": "2019-12-31", "start": "2020-01"},
        {"nct": "NCT00000005", "http": 200, "first_submitted": "2019-12-31", "start": "2020"},
        {"nct": "NCT00000006", "http": 404},
    ])
    df = trial_frame([
        "ISRCTN12345678|NCT00000001",  # A later NCT cannot create eligibility.
        "NCT00000002|NCT00000001",    # A later complete record cannot replace missing dates.
        "NCT00000003|NCT00000004",    # A later prospective trial cannot replace the first.
        "NCT00000001",               # Same calendar month: registered by the start month, not before it.
        "NCT00000005",               # Year-only precision cannot answer a month-based question.
        "NCT00000006",               # Confirmed unavailable registry record is counted separately.
    ])
    row = timing(df, tmp_path)
    assert row["n"] == 2
    assert row.registered_by_start_month == 1 and row.rate == 0.5
    assert row.registered_before_start_month == 0 and row.rate_before == 0     # the stricter bound
    assert row.first_identifier_nct == 5
    assert row.excluded_missing_dates == 1
    assert row.excluded_missing_registry_record == 1
    assert row.excluded_missing_month_precision == 1


def test_timing_counts_a_trial_with_several_reports_once_per_unique_nct(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [
        {"nct": "NCT00000001", "http": 200, "first_submitted": "2019-11-02", "start": "2020-01"},
        {"nct": "NCT00000002", "http": 200, "first_submitted": "2020-06-01", "start": "2020-01"},
        {"nct": "NCT00000003", "http": 404},
    ])
    df = trial_frame(["NCT00000001", "NCT00000001|NCT00000002", "NCT00000001", "NCT00000002", "NCT00000003", "NCT00000003"])
    reports, trials = timing(df, tmp_path), timing(df, tmp_path, unit="unique NCT numbers")
    assert (reports["n"], reports.registered_by_start_month, reports.registered_before_start_month) == (4, 3, 3)
    assert (trials["n"], trials.registered_by_start_month, trials.registered_before_start_month) == (2, 1, 1)
    assert trials.included_registered_as_not_interventional == 0
    assert (reports.first_identifier_nct, trials.first_identifier_nct) == (6, 3)
    assert (reports.excluded_missing_registry_record, trials.excluded_missing_registry_record) == (2, 1)
    assert trials.rate == 0.5 and reports.rate == 0.75


def test_timing_rejects_legacy_unordered_ids(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [])
    df = trial_frame(["NCT00000001"]).drop(columns="registry_ids_order")
    with pytest.raises(ValueError, match="article order.*collect.py"):
        analysis.registration_timing(df, tmp_path)


def test_timing_latest_failed_record_supersedes_old_success(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [
        {"nct": "NCT00000001", "http": 200, "first_submitted": "2020-01", "start": "2020-02"},
        {"nct": "NCT00000001", "http": 404},
    ])
    row = timing(trial_frame(["NCT00000001"]), tmp_path)
    assert row["n"] == 0
    assert row.excluded_missing_registry_record == 1
    assert math.isnan(row.rate)


@pytest.mark.parametrize("records", [[], [{"nct": "NCT00000001", "http": 503}]])
def test_timing_incomplete_collection_is_not_reported_as_missing_data(tmp_path, records):
    write_jsonl(tmp_path / "ctgov.jsonl", records)
    with pytest.raises(ValueError, match="Incomplete ClinicalTrials.gov collection"):
        analysis.registration_timing(trial_frame(["NCT00000001"]), tmp_path)


def test_timing_counts_repeatedly_failed_records_and_estimated_start_dates(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [
        {"nct": "NCT00000001", "http": "error", "failed_days": ["2026-12-01", "2026-12-02", "2026-12-03"]},
        {"nct": "NCT00000002", "http": 200, "first_submitted": "2020-01-10", "start": "2020-03", "start_type": "ESTIMATED"},
        {"nct": "NCT00000003", "http": 200, "first_submitted": "2020-01-10", "start": "2020-03", "start_type": "ACTUAL",
         "study_type": "OBSERVATIONAL"},
    ])
    row = timing(trial_frame(["NCT00000001", "NCT00000002", "NCT00000003"]), tmp_path)
    assert row.included_registered_as_not_interventional == 1
    assert row.excluded_missing_registry_record == 1
    assert row["n"] == 2 and row.registered_by_start_month == 2
    assert row.included_with_estimated_start_date == 1


def test_timing_two_failed_days_is_still_an_incomplete_collection(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [{"nct": "NCT00000001", "http": "error", "failed_days": ["2026-12-01", "2026-12-02"]}])
    with pytest.raises(ValueError, match="Incomplete ClinicalTrials.gov collection"):
        analysis.registration_timing(trial_frame(["NCT00000001"]), tmp_path)


def test_timing_rejects_invalid_calendar_dates(tmp_path):
    write_jsonl(tmp_path / "ctgov.jsonl", [{"nct": "NCT00000001", "http": 200,
                                           "first_submitted": "2025-01-99", "start": "2025-02-01"}])
    with pytest.raises(ValueError, match="Invalid ClinicalTrials.gov date"):
        analysis.registration_timing(trial_frame(["NCT00000001"]), tmp_path)


def write_synthetic_frame(tmp_path):
    path = tmp_path / "frame.csv"
    pd.DataFrame({
        "doi_norm": ["10.0000/a", "10.0000/b", "10.0000/c"], "year": [2024] * 3,
        "in_article_corpus": [True] * 3, "title": ["Synthetic article"] * 3,
        "abstract": ["a" * 49, "a" * 50, "a" * 51], "work_type": ["article"] * 3,
        "registration_signal": [False] * 3, "das_available": [True, True, False],
        "das_pmcid": ["PMC1", "PMC2", "PMC3"], "term": ["stroke"] * 3,
        "first_author_country": ["CA", "in", ""], "first_author_income_group": ["low", "low", "low"],   # recomputed from the country
    }).to_csv(path, index=False)
    (tmp_path / "stroke_pubmed_design_dois.json").write_text(json.dumps({
        "dois": {k: [] for k in {"trial", *analysis.P.PUBMED_DESIGN_FILTERS}}
    }))
    return path


def test_load_field_abstract_boundary_and_latest_fulltext_availability(tmp_path):
    frame = write_synthetic_frame(tmp_path)
    success = lambda pmcid: {"pmcid": pmcid, "http": 200, "registry_ids": ["NCT00000001"],
                             "registry_ids_order": "article", "flags": {"mentions_trial_registration": True,
                                                                          "flags_version": analysis.P.DAS_FLAGS_VERSION}}
    write_jsonl(tmp_path / "stroke_fulltext_v4.jsonl", [success("PMC1"), success("PMC2"),
                                                       {"pmcid": "PMC1", "http": 404}])
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.has_abstract.tolist() == [False, True, True]
    assert df.originally_audited.tolist() == [True, True, False]
    assert df.audited.tolist() == [False, True, False]
    assert df.fulltext_unavailable.tolist() == [True, False, False]
    assert df.registry_ids.tolist() == ["", "NCT00000001", ""]
    assert df.registry_ids_order.tolist() == ["", "article", ""]
    assert df.income_group.tolist() == ["high income", "lower-middle and low income", "income group not known"]


def test_load_field_needs_a_country_or_an_income_group_and_merges_low_with_lower_middle(tmp_path):
    frame = write_synthetic_frame(tmp_path)
    write_jsonl(tmp_path / "stroke_fulltext_v4.jsonl", [{"pmcid": "PMC1", "http": 404}, {"pmcid": "PMC2", "http": 404}])
    table = pd.read_csv(frame, dtype=str, keep_default_na=False)
    table.drop(columns="first_author_country").assign(first_author_income_group=["low", "Upper_Middle", ""]).to_csv(frame, index=False)
    df = analysis.load_field("stroke", frame, tmp_path)                   # only the group is in the frame: used as it is
    assert df.income_group.tolist() == ["lower-middle and low income", "upper-middle income", "income group not known"]
    table.drop(columns=["first_author_country", "first_author_income_group"]).to_csv(frame, index=False)
    with pytest.raises(ValueError, match="neither first_author_country nor first_author_income_group"):
        analysis.load_field("stroke", frame, tmp_path)


def test_load_field_reads_country_codes_as_written_so_namibia_is_not_a_missing_value(tmp_path):
    # Namibia's ISO code is NA, which pandas reads as a missing value unless the column is read as text
    frame = write_synthetic_frame(tmp_path)
    write_jsonl(tmp_path / "stroke_fulltext_v4.jsonl", [{"pmcid": "PMC1", "http": 404}, {"pmcid": "PMC2", "http": 404}])
    table = pd.read_csv(frame, dtype=str, keep_default_na=False)
    table.assign(first_author_country=["NA", " na ", "ZZ"], first_author_income_group="").to_csv(frame, index=False)
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.first_author_country.tolist() == ["NA", " na ", "ZZ"]
    assert df.income_group.tolist() == ["lower-middle and low income", "lower-middle and low income", analysis.INCOME_UNKNOWN]
    # a code the table does not classify is in the same group as a missing country, hence the group's name
    assert analysis.INCOME_UNKNOWN == "income group not known"
    # the other columns keep the usual reading: a blank or "nan" full-text id is still missing
    table.assign(first_author_country=["NA", "", "NA"], das_pmcid=["PMC1", "nan", ""],
                 das_available=[True, False, False]).to_csv(frame, index=False)
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.das_pmcid.isna().tolist() == [False, True, True]
    assert df.income_group.tolist() == ["lower-middle and low income", analysis.INCOME_UNKNOWN, "lower-middle and low income"]
    # a frame that carries only the group: read as written too
    table.drop(columns="first_author_country").assign(first_author_income_group=["high", "NA", ""]).to_csv(frame, index=False)
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.income_group.tolist() == ["high income", analysis.INCOME_UNKNOWN, analysis.INCOME_UNKNOWN]


def test_income_tables_give_rates_and_the_trial_minus_other_difference_per_income_group():
    rows = []
    for income, (trial_k, other_k) in {"high income": (8, 1), "lower-middle and low income": (4, 0), "income group not known": (1, 1)}.items():
        for design, k in (("trial", trial_k), ("other", other_k)):
            rows += [{"field": "stroke", "study_design": design, "income_group": income, "year": 2024, "has_abstract": True,
                      "abstract_reg": i < k // 2, "audited": i < 10, "ft_reg": i < k if i < 10 else None} for i in range(20)]
    rows += [{"field": "stroke", "study_design": "review", "income_group": "high income", "year": 2024, "has_abstract": True,
              "abstract_reg": True, "audited": True, "ft_reg": True} for _ in range(5)]          # other designs are not part of RQ5
    rates, diffs = analysis.income_tables(pd.DataFrame(rows))
    r = rates[(rates.period == "2022-2025") & (rates.measure == "full_text")].set_index(["income_group", "design"])
    assert (r.loc[("high income", "trial"), "k"], r.loc[("high income", "trial"), "n"], r.loc[("high income", "trial"), "articles"]) == (8, 10, 20)
    assert r.loc[("lower-middle and low income", "other"), "rate"] == 0 and r.loc[("lower-middle and low income", "other"), "hi"] > 0
    assert r.loc[("upper-middle income", "trial"), "n"] == 0 and math.isnan(r.loc[("upper-middle income", "trial"), "rate"])
    d = diffs[(diffs.period == "2022-2025") & (diffs.measure == "full_text")].set_index("income_group")
    assert d.loc["high income", "trial_minus_other"] == pytest.approx(0.7)
    assert (d.loc["high income", "lo"], d.loc["high income", "hi"]) == pytest.approx(analysis.newcombe(8, 10, 1, 10)[1:])
    assert math.isnan(d.loc["upper-middle income", "trial_minus_other"])
    assert set(rates.income_group) == set(analysis.INCOME_ORDER)
    abstract = rates[(rates.period == "2022-2025") & (rates.measure == "abstract")].set_index(["income_group", "design"])
    assert (abstract.loc[("high income", "trial"), "k"], abstract.loc[("high income", "trial"), "n"]) == (4, 20)


def test_field_tables_compare_stroke_with_each_field_without_the_articles_they_share():
    def rows(field, design, n, k, first):
        # n audited articles with an abstract, k with a registration statement in the full text, half of k in the abstract
        return [{"field": field, "study_design": design, "doi": f"10.0/{first + i}", "year": 2024, "has_abstract": True,
                 "abstract_reg": i < k // 2, "audited": True, "ft_reg": i < k} for i in range(n)]
    data = (rows("stroke", "trial", 10, 8, 0) + rows("stroke", "other", 20, 2, 100)
            + rows("neurology", "trial", 10, 5, 200) + rows("neurology", "other", 20, 1, 300)
            # the stroke trials 0-9 are also in the neurology corpus, all with a statement: left out of the comparison
            + rows("neurology", "trial", 10, 10, 0)
            + rows("stroke", "review", 5, 5, 400) + rows("neurology", "review", 5, 5, 500)       # other designs are not compared
            + rows("cardiology", "trial", 4, 1, 600))                                           # no other research: no gap
    out = analysis.field_tables(pd.DataFrame(data))
    assert list(out.columns) == analysis.FIELD_COMPARISON_COLUMNS
    assert set(out.comparison_field) == {"neurology", "cardiology"} and set(out.design) == {"trial", "other", "trial minus other"}
    t = out[(out.period == "2022-2025") & (out.measure == "full_text")].set_index(["comparison_field", "design"])
    trial, other, gap = t.loc[("neurology", "trial")], t.loc[("neurology", "other")], t.loc[("neurology", "trial minus other")]
    assert (trial.stroke_k, trial.stroke_n, trial.field_k, trial.field_n) == (8, 10, 5, 10)      # 5 of 10, not 15 of 20
    assert trial.field_articles_also_in_stroke_left_out == 10
    assert trial.stroke_minus_field == pytest.approx(0.3)
    assert (trial.lo, trial.hi) == pytest.approx(analysis.newcombe(8, 10, 5, 10)[1:])
    assert other.stroke_minus_field == pytest.approx(0.05)
    # the gap trials minus other: 0.8 - 0.1 in stroke, 0.5 - 0.05 in neurology
    assert (gap.stroke_rate, gap.field_rate, gap.stroke_minus_field) == pytest.approx((0.7, 0.45, 0.25))
    s_gap, n_gap = analysis.newcombe(8, 10, 2, 20), analysis.newcombe(5, 10, 1, 20)
    assert gap.lo == pytest.approx(0.25 - math.sqrt((s_gap[0] - s_gap[1]) ** 2 + (n_gap[2] - n_gap[0]) ** 2))
    assert gap.hi == pytest.approx(0.25 + math.sqrt((s_gap[2] - s_gap[0]) ** 2 + (n_gap[0] - n_gap[1]) ** 2))
    assert gap.lo < trial.stroke_minus_field - other.stroke_minus_field < gap.hi and math.isnan(gap.stroke_k)
    # the interval of a difference of gaps is wider than that of either gap
    assert gap.hi - gap.lo > max(s_gap[2] - s_gap[1], n_gap[2] - n_gap[1])
    # the abstract signal uses the articles with an abstract
    a = out[(out.period == "2022-2025") & (out.measure == "abstract")].set_index(["comparison_field", "design"])
    assert (a.loc[("neurology", "trial"), "stroke_k"], a.loc[("neurology", "trial"), "field_k"]) == (4, 2)
    # a field without other research articles: the trial difference is given, the gap is not estimable
    assert t.loc[("cardiology", "trial"), "stroke_minus_field"] == pytest.approx(0.8 - 0.25)
    assert math.isnan(t.loc[("cardiology", "other"), "stroke_minus_field"]) and math.isnan(t.loc[("cardiology", "trial minus other"), "stroke_minus_field"])
    # both periods are reported; without stroke there is nothing to compare
    assert set(out.period) == set(analysis.PERIODS)
    assert analysis.field_tables(pd.DataFrame(rows("neurology", "trial", 3, 1, 0))).empty


def test_difference_of_differences_is_the_square_and_add_interval():
    d, lo, hi = analysis.difference_of_differences(0.5, 0.4, 0.7, 0.2, 0.1, 0.25)
    assert d == pytest.approx(0.3)
    assert lo == pytest.approx(0.3 - math.sqrt(0.1 ** 2 + 0.05 ** 2)) and hi == pytest.approx(0.3 + math.sqrt(0.2 ** 2 + 0.1 ** 2))
    # applied to two Wilson intervals it is Newcombe's interval
    assert analysis.difference_of_differences(*analysis.wilson(8, 10), *analysis.wilson(5, 10)) == pytest.approx(analysis.newcombe(8, 10, 5, 10))


def test_load_field_full_text_that_failed_on_three_days_is_unavailable(tmp_path):
    frame = write_synthetic_frame(tmp_path)
    write_jsonl(tmp_path / "stroke_fulltext_v4.jsonl", [
        {"pmcid": "PMC1", "http": "error", "failed_days": ["2026-12-01", "2026-12-02", "2026-12-03"]},
        {"pmcid": "PMC2", "http": 404}])
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.fulltext_unavailable.tolist() == [True, True, False]


@pytest.mark.parametrize("records", [[], [{"pmcid": "PMC1", "http": 503}],
                                    [{"pmcid": "PMC1", "http": "error", "failed_days": ["2026-12-01", "2026-12-02"]}],
                                    [{"pmcid": "PMC1", "http": 200, "parse_error": True}],
                                    [{"pmcid": "PMC1", "http": 200, "registry_ids": []}]])
def test_load_field_incomplete_collection_cannot_be_called_unavailable(tmp_path, records):
    frame = write_synthetic_frame(tmp_path)
    write_jsonl(tmp_path / "stroke_fulltext_v4.jsonl", records)
    with pytest.raises(ValueError, match="incomplete or invalid full-text collection"):
        analysis.load_field("stroke", frame, tmp_path)


def test_load_field_skips_interrupted_append_after_confirmed_terminal_records(tmp_path):
    frame = write_synthetic_frame(tmp_path)
    cache = tmp_path / "stroke_fulltext_v4.jsonl"
    write_jsonl(cache, [{"pmcid": "PMC1", "http": 404}, {"pmcid": "PMC2", "http": 410}])
    with cache.open("a") as handle:
        handle.write('{"pmcid":')
    df = analysis.load_field("stroke", frame, tmp_path)
    assert df.fulltext_unavailable.sum() == 2


@pytest.mark.parametrize("cache", [None, {"trial": []}, {"trial": "not-a-list"}])
def test_load_field_requires_complete_pubmed_design_cache(tmp_path, cache):
    frame = write_synthetic_frame(tmp_path)
    cache_path = tmp_path / "stroke_pubmed_design_dois.json"
    if cache is None:
        cache_path.unlink()
    else:
        cache_path.write_text(json.dumps({"dois": cache}))
    with pytest.raises(ValueError, match="incomplete PubMed design cache"):
        analysis.load_field("stroke", frame, tmp_path)


def test_registry_report_contains_counts_and_wilson_intervals():
    df = trial_frame(["NCT00000001|OSF.IO/ABCDE", "NCT00000002", "CRD42012345678"])
    row = analysis.registries(df).iloc[0]
    assert row.registered_trials == 3
    assert row["ClinicalTrials.gov"] == 2 / 3
    assert row["ClinicalTrials.gov_n"] == 2
    assert (row["ClinicalTrials.gov_lo"], row["ClinicalTrials.gov_hi"]) == analysis.wilson(2, 3)[1:]
    assert row["OSF_n"] == 1
    assert row["PROSPERO_n"] == 1


def test_eu_ct_registry_is_counted_before_later_identifiers():
    df = trial_frame(["2024-512345-12-00|NCT00000001|OSF.IO/ABCDE"])
    row = analysis.registries(df).iloc[0]
    assert row["Other trial registry_n"] == 1
    assert row["ClinicalTrials.gov_n"] == 1


def validation_population():
    rows = []
    for field, n in zip(analysis.FIELDS, [26, 26, 24, 24]):
        for design, flag in analysis.VALIDATION_CELLS:
            rows.extend({"field": field, "study_design": design, "is_trial": design == "trial", "pubmed_trial": design == "trial",
                         "audited": True, "ft_reg": flag} for _ in range(n))
    rows.extend({"field": "stroke", "study_design": "systematic_review", "is_trial": False, "pubmed_trial": False,
                 "audited": True, "ft_reg": True} for _ in range(40))     # not part of the hand check
    for i, row in enumerate(rows):
        row.update({"doi": f"10.0000/fixture{i}", "title": "Synthetic article", "abstract": "x" * 60,
                    "year": 2024, "das_pmcid": f"PMC{i}", "registry_ids": "NCT00000001" if row["ft_reg"] else ""})
    return pd.DataFrame(rows)


def test_validation_draws_200_full_texts_by_design_and_flag_and_keeps_the_output_out_of_the_sheets(tmp_path):
    analysis.validation_sheets(validation_population(), tmp_path)
    key = pd.read_csv(tmp_path / "validation_KEY.csv")
    assert len(key) == 200 and key.das_pmcid.is_unique
    assert key.groupby(["study_design", "ft_reg"]).size().to_dict() == {
        ("other", False): 50, ("other", True): 50, ("trial", False): 50, ("trial", True): 50}
    assert key.groupby("field").size().to_dict() == {"stroke": 52, "neurology": 52, "neuroscience": 48, "cardiology": 48}
    assert np.allclose(key.sampling_fraction * key.sampling_weight, 1)
    assert np.allclose(key.sample_n / key.population_n, key.sampling_fraction)
    sheet = pd.read_csv(tmp_path / "validation_rater1.csv")
    for column in analysis.RATED + ["registry_id", "notes"]:
        assert sheet[column].isna().all()
    for column in ("study_design", "ft_reg", "registry_ids", "pubmed_trial", "stratum", "sampling_fraction"):
        assert column not in sheet
    assert (tmp_path / "validation_rater1.csv").read_bytes() == (tmp_path / "validation_rater2.csv").read_bytes()


def test_validation_sheets_are_drawn_once_and_never_overwritten(tmp_path):
    df = validation_population()
    assert analysis.validation_sheets(df, tmp_path) is True
    sheet = pd.read_csv(tmp_path / "validation_rater1.csv", dtype=str)
    sheet["is_trial"] = "yes"                                  # the rater has started
    sheet.to_csv(tmp_path / "validation_rater1.csv", index=False)
    assert analysis.validation_sheets(df, tmp_path) is False   # the same data: nothing is rewritten
    assert (pd.read_csv(tmp_path / "validation_rater1.csv", dtype=str).is_trial == "yes").all()
    other = df[df.das_pmcid != pd.read_csv(tmp_path / "validation_KEY.csv").das_pmcid.iloc[0]]   # one sampled article is gone
    with pytest.raises(ValueError, match="different hand-check sample"):
        analysis.validation_sheets(other, tmp_path)
    assert (pd.read_csv(tmp_path / "validation_rater1.csv", dtype=str).is_trial == "yes").all()
    (tmp_path / "validation_KEY.csv").rename(tmp_path / "KEY_put_aside.csv")      # the key was moved away for blinding
    with pytest.raises(ValueError, match="without validation_KEY.csv"):
        analysis.validation_sheets(df, tmp_path)
    assert (pd.read_csv(tmp_path / "validation_rater1.csv", dtype=str).is_trial == "yes").all()


def test_validation_shortage_does_not_silently_shrink_sample(tmp_path):
    df = validation_population()
    df = df[~((df.field == "neurology") & (df.study_design == "trial") & df.ft_reg)]
    out = tmp_path / "validation"
    with pytest.raises(ValueError, match="neurology_trial_registration_1 needs 13.*no smaller sample"):
        analysis.validation_sheets(df, out)
    assert not out.exists()


def test_validation_article_in_two_fields_is_on_the_first_fields_list_only(tmp_path):
    df = validation_population()
    cell = (df.study_design == "other") & df.ft_reg
    # all 26 flagged "other" full texts of stroke were also retrieved in cardiology, 10 of them as trials there
    shared = df[cell & (df.field == "stroke")].assign(field="cardiology")
    shared.iloc[:10, shared.columns.get_loc("study_design")] = "trial"
    shared.iloc[:10, shared.columns.get_loc("is_trial")] = True
    df = pd.concat([shared, df], ignore_index=True)          # row order must not matter, only the order of the fields
    analysis.validation_sheets(df, tmp_path)
    key = pd.read_csv(tmp_path / "validation_KEY.csv")
    assert len(key) == 200 and key.das_pmcid.is_unique
    in_stroke = set(shared.das_pmcid)
    assert not (set(key.das_pmcid[key.field == "cardiology"]) & in_stroke)       # never drawn as cardiology articles
    assert (key.study_design[key.das_pmcid.isin(in_stroke)] == "other").all()   # they keep stroke's design class
    # the lists do not overlap, so each stratum's own size is the exact basis of the weight
    assert (key[key.stratum == "cardiology_other_registration_1"].population_n == 24).all()
    assert (key[key.stratum == "cardiology_trial_registration_1"].population_n == 24).all()
    assert (key[key.stratum == "stroke_other_registration_1"].population_n == 26).all()
    assert np.allclose(key.sampling_weight, key.population_n / key.sample_n)
    assert key.groupby("stratum").population_n.first().sum() == 400            # 16 lists of distinct articles


def write_ratings(folder, key, answers1, answers2=None, consensus=None):
    """answers: {id: (is_trial, registration_stated, original_human)} as yes/no words."""
    key.to_csv(folder / "validation_KEY.csv", index=False)
    for name, answers in (("validation_rater1.csv", answers1), ("validation_rater2.csv", answers2 or answers1),
                          ("validation_consensus.csv", consensus)):
        if answers is not None:
            pd.DataFrame([{"id": i, **dict(zip(analysis.RATED, a))} for i, a in answers.items()]).to_csv(folder / name, index=False)


def scoring_key():
    # two strata with different weights: flagged trials (weight 2) and unflagged other articles (weight 10)
    rows = [{"id": f"V{i}", "study_design": "trial", "is_trial": True, "ft_reg": True, "stratum": "a", "sampling_weight": 2.0} for i in range(4)]
    rows += [{"id": f"V{i}", "study_design": "other", "is_trial": False, "ft_reg": False, "stratum": "b", "sampling_weight": 10.0} for i in range(4, 8)]
    return pd.DataFrame(rows)


def test_validation_scoring_weights_the_sample_back_to_the_population(tmp_path):
    key = scoring_key()
    answers = {f"V{i}": ("yes", "yes", "yes") for i in range(4)}
    answers.update({f"V{i}": ("no", "no", "yes") for i in range(4, 8)})
    answers["V4"] = ("yes", "yes", "no")       # one "other" article is a registered trial the rules missed
    write_ratings(tmp_path, key, answers)
    out = analysis.score_validation(tmp_path, n_boot=40).set_index(["measure", "group", "statistic"])
    estimate = lambda *k: out.loc[k, "estimate"]
    # true trials: 4 flagged x weight 2 found, 1 missed x weight 10
    assert estimate("trial rule", "trials and other research articles", "sensitivity") == pytest.approx(8 / 18)
    assert estimate("trial rule", "trials and other research articles", "ppv") == 1
    assert estimate("trial rule", "trials and other research articles", "npv") == pytest.approx(30 / 40)
    assert estimate("registration rule", "other research articles", "npv") == pytest.approx(0.75)
    assert estimate("registration rule", "trials", "ppv") == 1
    assert estimate("original research in humans", "other research articles", "share") == pytest.approx(0.75)
    assert estimate("agreement between raters", "is_trial", "kappa") == 1
    assert estimate("sample", "articles the raters differed on", "n") == 0
    interval = out.loc[("trial rule", "trials and other research articles", "sensitivity")]
    assert interval.lo < 8 / 18 < interval.hi
    # own registration by the raters' reading: all 4 trials (8 articles) and 1 of 4 others (10 of 40 articles)
    assert estimate("own registration stated, hand check", "trials", "share") == 1
    assert estimate("own registration stated, hand check", "other research articles", "share") == pytest.approx(0.25)
    assert estimate("own registration stated, hand check", "trials minus other research articles", "difference") == pytest.approx(0.75)
    assert estimate("registration statement detected by the rule", "trials", "share") == 1
    assert estimate("registration statement detected by the rule", "other research articles", "share") == 0
    assert estimate("agreement between raters", "is_trial", "articles the raters differed on") == 0


def test_validation_intervals_stay_informative_when_the_raters_find_no_error(tmp_path):
    key = scoring_key()
    answers = {f"V{i}": ("yes", "yes", "yes") for i in range(4)}
    answers.update({f"V{i}": ("no", "no", "yes") for i in range(4, 8)})        # the raters agree with both rules everywhere
    write_ratings(tmp_path, key, answers)
    out = analysis.score_validation(tmp_path, n_boot=20).set_index(["measure", "group", "statistic"])
    for k in (("trial rule", "trials and other research articles", "ppv"),
              ("trial rule", "trials and other research articles", "sensitivity"),
              ("registration rule", "trials and other research articles", "npv")):
        assert out.loc[k, "estimate"] == 1 and out.loc[k, "hi"] == 1
        assert out.loc[k, "lo"] < 0.95, k                                    # four articles cannot show a rule is perfect
    # one missed trial among the heavily weighted "other" articles would halve sensitivity: the interval must say so
    assert out.loc[("trial rule", "trials and other research articles", "sensitivity"), "lo"] < 0.5
    stated = out.loc[("own registration stated, hand check", "other research articles", "share")]
    assert stated.estimate == 0 and stated.lo == 0 and stated.hi > 0.05
    rule = out.loc[("registration statement detected by the rule", "other research articles", "share")]
    assert rule.estimate == 0 and math.isnan(rule.lo)


def test_validation_scoring_compares_the_rules_first_identifier_with_the_raters(tmp_path):
    key = scoring_key().assign(registry_ids=["NCT00000001|NCT00000009", "NCT00000002|ISRCTN12345678", "EUDRACT2015-001234-56", "NCT00000004", "", "", "", ""])
    answers = {f"V{i}": ("yes", "yes", "yes") for i in range(4)}
    answers["V3"] = ("yes", "no", "yes")                       # the raters say V3 names a cited trial, not its own registration
    answers.update({f"V{i}": ("no", "no", "yes") for i in range(4, 8)})
    write_ratings(tmp_path, key, answers)
    recorded = {1: ["NCT-00000009", "NCT00000002; ISRCTN12345678", "2015-001234-56", "cited trial NCT00000004", "none given", "", "", ""],
                2: ["nct 00000009", "ISRCTN12345678, https://clinicaltrials.gov/study/NCT00000002", "EudraCT 2015-001234-56", "cited trial NCT00000004", "unclear", "", "", ""]}
    for r, ids in recorded.items():
        sheet = pd.read_csv(tmp_path / f"validation_rater{r}.csv", dtype=str)
        sheet["registry_id"] = ids
        sheet.to_csv(tmp_path / f"validation_rater{r}.csv", index=False)
    out = analysis.score_validation(tmp_path, n_boot=5).set_index(["measure", "group", "statistic"])
    count = lambda group: out.loc[("first identifier (RQ4)", group, "n"), "estimate"]
    assert count("flagged trials that state their own registration by the reference") == 3        # not V3
    assert count("of these, both raters recorded an identifier") == 3
    # V0: the rule's first identifier is not the one the raters recorded; V1 and V2: it is, whatever the order or the typing
    assert count("of these, the rule's first identifier is one both raters recorded") == 2
    assert not analysis._holds_identifier("none given") and not analysis._holds_identifier("unclear")
    assert analysis._holds_identifier("osf.io/abcde") and analysis._holds_identifier("2015-001234-56")


def test_validation_scoring_rejects_a_key_whose_strata_mix_rule_outputs(tmp_path):
    key = scoring_key()
    key.loc[0, "ft_reg"] = False
    answers = {f"V{i}": ("yes", "yes", "yes") for i in range(8)}
    write_ratings(tmp_path, key, answers)
    with pytest.raises(ValueError, match="mixes rule outputs"):
        analysis.score_validation(tmp_path, n_boot=5)


def test_validation_scoring_needs_the_agreed_answer_where_raters_differ(tmp_path):
    key = scoring_key()
    first = {f"V{i}": ("yes", "yes", "yes") for i in range(8)}
    second = dict(first, V7=("no", "yes", "yes"))
    write_ratings(tmp_path, key, first, second)
    with pytest.raises(ValueError, match="raters differ on 1 articles"):
        analysis.score_validation(tmp_path, n_boot=10)
    write_ratings(tmp_path, key, first, second, consensus={"V7": ("no", "yes", "yes")})
    out = analysis.score_validation(tmp_path, n_boot=10).set_index(["measure", "group", "statistic"])
    assert out.loc[("sample", "articles the raters differed on", "n"), "estimate"] == 1
    assert out.loc[("agreement between raters", "is_trial", "kappa"), "estimate"] < 1
    # the agreed "not a trial" for V7 is what the rule is scored against
    assert out.loc[("trial rule", "trials and other research articles", "npv"), "estimate"] == pytest.approx(10 / 40)


def test_validation_scoring_rejects_blank_answers(tmp_path):
    key = scoring_key()
    answers = {f"V{i}": ("yes", "yes", "yes") for i in range(8)}
    answers["V3"] = ("", "yes", "yes")
    write_ratings(tmp_path, key, answers)
    with pytest.raises(ValueError, match="is_trial is blank or not yes/no for V3"):
        analysis.score_validation(tmp_path, n_boot=10)


def test_year_weighted_rate_uses_each_years_articles_and_covers_the_primary_period():
    rows = [{"field": "stroke", "study_design": "other", "year": 2022, "audited": i < 10, "ft_reg": i < 5 if i < 10 else None} for i in range(100)]
    rows += [{"field": "stroke", "study_design": "other", "year": 2023, "audited": i < 10, "ft_reg": i < 1 if i < 10 else None} for i in range(300)]
    out = analysis.weighted_rate(pd.DataFrame(rows)).set_index("period")
    assert set(out.index) == {"2022-2025", "2015-2025"}
    row = out.loc["2022-2025"]
    assert row.rate == pytest.approx((100 * 0.5 + 300 * 0.1) / 400)      # unweighted would be 6 / 20
    assert row.lo < row.rate < row.hi and row["n"] == 20 and row.articles == 400
    assert row.analysis == analysis.YEAR_STANDARDISED


def test_year_standardised_interval_does_not_collapse_and_counts_only_years_with_audited_articles():
    rows = [{"field": "stroke", "study_design": "trial", "year": year, "audited": i < 5, "ft_reg": True if i < 5 else None}
            for year in (2022, 2023) for i in range(40)]
    rows += [{"field": "stroke", "study_design": "trial", "year": 2024, "audited": False, "ft_reg": None} for _ in range(400)]
    row = analysis.weighted_rate(pd.DataFrame(rows)).set_index("period").loc["2022-2025"]
    assert row.rate == 1 and row.hi == 1 and row.lo < 0.9          # 10 of 10 does not show that every trial is registered
    assert row.articles == 80 and row.years_without_audited_articles == 1 and (row["n"], row.k) == (10, 10)


def test_trial_protocols_and_design_papers_are_named_by_the_title():
    titles = pd.Series(["Aspirin after stroke: protocol for a randomised trial", "Rationale and design of the ABC trial",
                        "The ABC trial: design and rationale", "Aspirin after stroke: a randomised trial",
                        "Per-protocol analysis is not in this title"])
    assert titles.str.contains(analysis.PROTOCOL_TITLE).tolist() == [True, True, True, False, True]


@pytest.mark.parametrize("title,abstract,secondary", [
    ("Secondary prevention after stroke: a randomised trial", "Patients were randomly assigned to two groups.", False),
    ("Thrombectomy in the late window: a randomised trial", "Prespecified subgroup analyses showed no heterogeneity. The trial was stopped early.", False),
    ("Pooled cohort equations and stroke risk in a randomised trial population", "", False),
    ("An exploratory randomised study of mirror therapy", "This exploratory study randomised 40 patients.", False),
    ("Blood pressure and outcome: a post hoc analysis of the ENCHANTED trial", "", True),
    ("Sex differences in a thrombolysis trial: prespecified subgroup analysis", "", True),
    ("The ABC imaging substudy", "", True),
    ("Secondary data analysis of the ENCHANTED trial", "", True),
    ("Blood pressure variability and outcome after thrombolysis", "This is a prespecified secondary analysis of the ENCHANTED trial.", True),
    ("Blood pressure variability and outcome after thrombolysis", "In this post-hoc analysis, 2,000 participants were included.", True),
    ("Blood pressure variability and outcome after thrombolysis", "We performed an exploratory analysis of data from a randomized trial.", True),
    ("Blood pressure variability and outcome after thrombolysis", "Design: secondary analysis of the ABC randomized controlled trial.", True),
    # a primary report that mentions its own subgroup or exploratory analyses is not a secondary analysis
    ("Aspirin after stroke: a randomised trial", "We performed prespecified subgroup analyses by age and sex.", False),
    ("Aspirin after stroke: a randomised trial", "In this trial exploratory analyses showed a benefit in women.", False),
    ("Aspirin after stroke: a randomised trial", "Our pooled analysis plan was prespecified. Patients were randomly assigned.", False),
    ("Aspirin after stroke", "We conducted a post hoc analysis of the CHANCE trial.", True),
])
def test_secondary_analyses_are_named_by_the_title_or_by_the_abstracts_own_description(title, abstract, secondary):
    assert analysis.is_secondary_analysis(pd.Series([title]), pd.Series([abstract])).iloc[0] == secondary


def test_abstract_rate_is_compared_between_audited_and_other_articles():
    rows = [{"field": "stroke", "study_design": "trial", "year": 2024, "has_abstract": True, "audited": i < 4, "abstract_reg": i < 3} for i in range(10)]
    out = analysis.abstract_rate_by_audit(pd.DataFrame(rows))
    out = out[out.period == "2022-2025"].set_index("group")
    assert (out.loc["audited full text", "k"], out.loc["audited full text", "n"]) == (3, 4)
    assert (out.loc["no audited full text", "k"], out.loc["no audited full text", "n"]) == (0, 6)


def test_logistic_trend_unestimable_design_does_not_crash():
    assert all(math.isnan(x) for x in analysis.logit_trend(np.repeat(2024, 20), np.tile([0, 1], 10)))
    assert all(math.isnan(x) for x in analysis.logit_trend(np.repeat([2023, 2024], 20), np.repeat([0, 1], 20)))


def test_analysis_and_scoring_run_end_to_end_on_synthetic_frames(tmp_path, monkeypatch):
    import sys
    args, ctgov = ["analysis.py", "--out", str(tmp_path)], []
    for f_i, field in enumerate(analysis.FIELDS):
        rows, records, i = [], [], 0
        for design, flag in analysis.VALIDATION_CELLS:
            for year in (2021, 2022, 2023, 2024):
                for _ in range(5):                       # 20 audited full texts per design x flag
                    nct, pmcid = f"NCT{f_i}{i:07d}", f"PMC{f_i}{i:05d}"
                    rows.append({"doi_norm": f"10.{f_i}000/x{i}", "year": year, "in_article_corpus": True,
                                 "title": f"A randomized trial of drug {i}" if design == "trial" else f"Neural markers in a cohort {i}",
                                 "abstract": "a" * 60, "work_type": "article", "registration_signal": flag,
                                 "das_available": True, "das_pmcid": pmcid, "term": field,
                                 "first_author_country": ["US", "CN", "IN", ""][i % 4]})
                    records.append({"pmcid": pmcid, "http": 200, "registry_ids": [nct] if flag else [], "registry_ids_order": "article",
                                    "flags": {"flags_version": analysis.P.DAS_FLAGS_VERSION, "mentions_trial_registration": flag}})
                    if flag:
                        ctgov.append({"nct": nct, "http": 200, "first_submitted": "2019-01-05", "start": "2019-03", "start_type": "ACTUAL"})
                    i += 1
        rows += [{"doi_norm": f"10.{f_i}000/n{j}", "year": 2023, "in_article_corpus": True, "title": f"Brain cohort {j}",
                  "abstract": "a" * 60, "work_type": "article", "registration_signal": False, "das_available": False,
                  "das_pmcid": None, "term": field, "first_author_country": "US"} for j in range(10)]
        frame = tmp_path / f"{field}.csv"
        pd.DataFrame(rows).to_csv(frame, index=False)
        write_jsonl(tmp_path / f"{field}_fulltext_v4.jsonl", records)
        (tmp_path / f"{field}_pubmed_design_dois.json").write_text(json.dumps(
            {"dois": {k: [] for k in {"trial", *analysis.P.PUBMED_DESIGN_FILTERS}}}))
        args += ["--frame", f"{field}={frame}"]
    write_jsonl(tmp_path / "ctgov.jsonl", ctgov)
    res = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", args + ["--validation-sheets"])          # first run: the rating sheets and nothing else
    analysis.main()
    assert (tmp_path / "validation" / "validation_KEY.csv").exists() and not list(res.glob("*"))
    drawn = (tmp_path / "validation" / "validation_rater1.csv").read_bytes()
    monkeypatch.setattr(sys, "argv", args)
    analysis.main()
    assert (tmp_path / "validation" / "validation_rater1.csv").read_bytes() == drawn   # the full run leaves the sheets alone
    for name in ("rates_by_design.csv", "difference_trial_minus_other.csv", "trend_per_year.csv", "trial_registries.csv",
                 "registration_timing.csv", "rates_by_income_group.csv", "difference_by_income_group.csv",
                 "difference_stroke_minus_field.csv", "sensitivity.csv", "abstract_rate_audited_vs_not.csv", "design_counts.csv",
                 "figure_registration_by_design.png"):
        assert (res / name).exists(), name
    labels = set(pd.read_csv(res / "sensitivity.csv").analysis)
    assert labels == {"trials PubMed-typed only", "trials without secondary analyses", "trials without protocols and design papers",
                      "without articles also retrieved for stroke", "neuroscience without neural-only titles", analysis.YEAR_STANDARDISED}
    income = pd.read_csv(res / "rates_by_income_group.csv")
    assert set(income.income_group) == set(analysis.INCOME_ORDER) and set(income.design) == {"trial", "other"}
    assert income[(income.field == "stroke") & (income.period == "2015-2025") & (income.measure == "full_text")].n.sum() == 80
    between = pd.read_csv(res / "difference_stroke_minus_field.csv")
    assert set(between.comparison_field) == set(analysis.FIELDS) - {"stroke"} and len(between) == 3 * 2 * 2 * 3
    diff = pd.read_csv(res / "difference_trial_minus_other.csv")
    assert len(diff) == 16
    assert (diff[diff.measure == "full_text"].trial_minus_other == 0).all()   # equal full-text rates by construction
    key = pd.read_csv(tmp_path / "validation" / "validation_KEY.csv")
    assert len(key) == 200
    word = {True: "yes", False: "no"}
    for r in (1, 2):                                                    # both raters agree with both rules
        sheet = pd.read_csv(tmp_path / "validation" / f"validation_rater{r}.csv", dtype=str)
        sheet["is_trial"] = key.is_trial.map(word)
        sheet["registration_stated"] = key.ft_reg.map(word)
        sheet["original_human"] = "yes"
        sheet.to_csv(tmp_path / "validation" / f"validation_rater{r}.csv", index=False)
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--out", str(tmp_path), "--score-validation"])
    analysis.main()
    scored = pd.read_csv(res / "validation_results.csv").set_index(["measure", "group", "statistic"])
    assert scored.loc[("registration rule", "other research articles", "ppv"), "estimate"] == 1
    assert scored.loc[("trial rule", "trials and other research articles", "sensitivity"), "estimate"] == 1
    assert scored.loc[("registration rule", "other research articles", "ppv"), "lo"] < 1     # 50 articles, no error seen
    timing = pd.read_csv(res / "registration_timing.csv")
    assert set(timing.unit) == {"trial reports", "unique NCT numbers"}
