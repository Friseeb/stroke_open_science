"""Unit tests for OpenAlex work metadata, registration / corpus flags and the DAS audit helpers.

No network: fixtures are plain dicts and small JATS snippets.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import pytest


def _load_pipeline_module():
    existing = sys.modules.get("search_stroke_dois")
    if existing is not None:
        return existing
    root = Path(__file__).resolve().parents[1]
    target = root / "scripts" / "search_stroke_dois.py"
    spec = importlib.util.spec_from_file_location("search_stroke_dois", target)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pipeline = _load_pipeline_module()


# ── fixtures ───────────────────────────────────────────────────────────────────

def _journal_source(name: str = "Stroke", in_doaj: bool = False) -> Dict[str, Any]:
    return {"id": "https://openalex.org/S1", "display_name": name, "type": "journal", "is_in_doaj": in_doaj, "is_oa": False}


def _repository_source(name: str) -> Dict[str, Any]:
    return {"id": "https://openalex.org/S2", "display_name": name, "type": "repository", "is_in_doaj": False}


@pytest.fixture
def article_work() -> Dict[str, Any]:
    return {
        "id": "https://openalex.org/W123",
        "doi": "https://doi.org/10.1161/STROKEAHA.120.030335",
        "title": "Thrombectomy outcomes",
        "publication_year": 2020,
        "type": "article",
        "open_access": {"is_oa": True, "oa_status": "green", "oa_url": "https://europepmc.org/x"},
        "primary_location": {"source": _journal_source("Stroke"), "version": "publishedVersion", "license": None},
        "locations": [
            {"source": _journal_source("Stroke"), "version": "publishedVersion"},
            {"source": _repository_source("medRxiv (Cold Spring Harbor Laboratory)"), "version": "submittedVersion"},
            {"source": _repository_source("Europe PMC (PubMed Central)"), "version": "acceptedVersion"},
        ],
        "authorships": [
            {"author": {"display_name": "A One"}, "countries": ["CA", "US"],
             "institutions": [{"display_name": "Western University"}, {"display_name": "Lawson Health Research Institute"}]},
            {"author": {"display_name": "B Two"}, "countries": ["DE"], "institutions": [{"display_name": "Charité"}]},
            {"author": {"display_name": "C Three"}, "countries": [], "institutions": [{"display_name": "Western University"}]},
        ],
        "is_retracted": False,
        "has_fulltext": True,
        "funders": [{"id": "F1", "display_name": "Heart and Stroke Foundation of Canada"}, {"id": "F2", "display_name": "CIHR"}],
        "cited_by_count": 12,
        "abstract_inverted_index": {"Background": [0], "matters": [1]},
    }


# ── openalex_work_to_record: new metadata columns ──────────────────────────────

def test_openalex_work_to_record_emits_metadata_columns(article_work):
    rec = pipeline.openalex_work_to_record(article_work, term="stroke", discipline="stroke")
    # existing columns unchanged
    assert rec["doi"] == "10.1161/strokeaha.120.030335"
    assert rec["journal"] == "Stroke"
    assert rec["is_oa"] is True
    assert rec["abstract"] == "Background matters"
    # new flat columns
    assert rec["work_type"] == "article"
    assert rec["oa_status"] == "green"
    assert rec["primary_source_type"] == "journal"
    assert rec["primary_source_is_in_doaj"] is False
    assert rec["has_preprint_version"] is True
    assert rec["is_preprint_record"] is False
    assert rec["preprint_servers"] == "medRxiv (Cold Spring Harbor Laboratory)"
    assert rec["first_author_country"] == "CA"
    assert rec["countries"] == "CA|DE|US"
    assert rec["funders"] == "Heart and Stroke Foundation of Canada|CIHR"
    assert rec["is_retracted"] is False
    assert rec["has_fulltext"] is True
    for col in pipeline.OPENALEX_METADATA_COLS:
        assert col in rec


def test_openalex_work_to_record_preprint_record_is_not_a_preprint_version(article_work):
    work = dict(article_work)
    work["type"] = "preprint"
    work["primary_location"] = {"source": _repository_source("medRxiv (Cold Spring Harbor Laboratory)")}
    rec = pipeline.openalex_work_to_record(work, term="stroke", discipline="stroke")
    assert rec["is_preprint_record"] is True
    assert rec["has_preprint_version"] is False
    assert rec["primary_source_type"] == "repository"


def test_openalex_work_to_record_repository_primary_source_counts_as_preprint_record(article_work):
    work = dict(article_work)
    work["type"] = "article"  # OpenAlex sometimes types preprints as articles
    work["primary_location"] = {"source": _repository_source("Research Square (Research Square)")}
    rec = pipeline.openalex_work_to_record(work, term="stroke", discipline="stroke")
    assert rec["is_preprint_record"] is True


def test_openalex_work_to_record_handles_minimal_work():
    rec = pipeline.openalex_work_to_record({"id": "W1", "doi": "10.1/x", "title": "t"}, term="stroke", discipline="stroke")
    assert rec["work_type"] == ""
    assert rec["oa_status"] == ""
    assert rec["has_preprint_version"] is False
    assert rec["is_preprint_record"] is False
    assert rec["preprint_servers"] == ""
    assert rec["countries"] == ""
    assert rec["funders"] == ""
    assert rec["primary_source_is_in_doaj"] is None


def test_metadata_select_fields_include_required_names():
    for name in ("type", "locations", "is_retracted", "has_fulltext", "funders", "open_access", "authorships"):
        assert name in pipeline.OPENALEX_WORK_SELECT_FIELDS.split(",")
        assert name in pipeline.OPENALEX_METADATA_SELECT_FIELDS.split(",")
    assert "grants" not in pipeline.OPENALEX_WORK_SELECT_FIELDS.split(",")


def test_standardize_dataframe_adds_metadata_columns_for_legacy_rows():
    df = pd.DataFrame([{"doi": "10.1/x", "title": "legacy row", "journal": "Stroke"}])
    out = pipeline.standardize_dataframe(df)
    assert out.loc[0, "work_type"] == ""
    assert pd.isna(out.loc[0, "has_preprint_version"])
    assert str(out["has_preprint_version"].dtype) == "boolean"


# ── OpenAlex metadata backfill (batched DOI lookups, resumable cache) ──────────

class FakeResponse:
    def __init__(self, status_code: int, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": dict(params or {})})
        if not self._responses:
            raise AssertionError("FakeSession ran out of scripted responses")
        return self._responses.pop(0)


@pytest.fixture
def no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr(pipeline.time, "sleep", lambda s: slept.append(s))
    return slept


def _meta_work(doi: str, work_type: str = "article", oa_status: str = "gold", preprint: bool = False) -> Dict[str, Any]:
    locations = [{"source": _journal_source("J")}]
    if preprint:
        locations.append({"source": _repository_source("medRxiv (Cold Spring Harbor Laboratory)")})
    return {
        "id": f"https://openalex.org/W-{doi}",
        "doi": f"https://doi.org/{doi}",
        "type": work_type,
        "open_access": {"oa_status": oa_status},
        "primary_location": {"source": _journal_source("J")},
        "locations": locations,
        "authorships": [{"countries": ["GB"]}],
        "funders": [],
    }


def _cfg(tmp_path: Path, **overrides) -> Any:
    import dataclasses

    fields = {f.name: None for f in dataclasses.fields(pipeline.PipelineConfig)}
    fields.update(
        discipline="stroke", terms=["stroke"], years=[2020], query_window_months=12, include_pubmed=False,
        pubmed_email="", pubmed_api_key="", pubmed_tool="t", pubmed_delay_seconds=0, pubmed_timeout_seconds=5,
        pubmed_max_attempts=1, pubmed_batch_size=1, openalex_mailto="me@example.org", openalex_api_key="secret-key",
        openalex_workers=1, openalex_delay_seconds=0.0, openalex_timeout_seconds=5, openalex_max_attempts=2,
        openalex_max_failures_per_query=2, openalex_max_retry_after_seconds=5, max_per_query=0,
        refresh_openalex=False, force=False, unpaywall_snapshot="", crossref_relations="", disable_api_enrich=True,
        disable_dataset_search=True, api_concurrency=1, api_delay_seconds=0, max_api_lookups=0, cache_flush_every=1,
        embedding_top_k=0, embedding_model="", embedding_batch_size=1, embedding_device="cpu", llm_provider="openai",
        llm_max_items=0, llm_model="", llm_temperature=0.0, ollama_base_url="", ollama_model="", llm_use_fulltext=False,
        fulltext_char_limit=1000, llm_max_fulltext_fetch=0, preview_rows=0, journal_metrics_csv="",
        impact_factor_threshold=10.0, citation_percentile_threshold=90.0, verbose=False,
        openalex_budget_wait_max_hours=30.0, backfill_openalex_metadata=True, openalex_metadata_min_budget_remaining=0,
    )
    fields.update(overrides)
    return pipeline.PipelineConfig(**fields)


def _paths(tmp_path: Path) -> Any:
    return pipeline.PipelinePaths(
        output_dir=tmp_path, raw_csv=tmp_path / "raw.csv", preview_csv=tmp_path / "p.csv", full_csv=tmp_path / "f.csv",
        high_impact_csv=tmp_path / "h.csv", enrich_cache=tmp_path / "e.json", llm_cache=tmp_path / "l.json",
        retrieval_slices_dir=tmp_path / "slices", openalex_metadata_cache=tmp_path / "openalex_metadata_cache.jsonl",
        das_cache=tmp_path / "das_cache.jsonl",
    )


def _legacy_df(dois):
    return pipeline.standardize_dataframe(pd.DataFrame([{"doi": d, "title": f"paper {d}", "journal": "J", "year": 2020} for d in dois]))


def test_backfill_waits_on_budget_429_keeps_key_and_caches(tmp_path, no_sleep, monkeypatch):
    monkeypatch.setattr(pipeline, "ensure_openalex_budget_available", lambda cfg, session: None)
    dois = [f"10.1/{i}" for i in range(60)]  # two batches of 50 + 10
    batch1 = sorted(dois)[:50]
    batch2 = sorted(dois)[50:]
    session = FakeSession([
        FakeResponse(200, {"results": [_meta_work(d, preprint=(d == batch1[0])) for d in batch1[:-1]]},
                     headers={"X-RateLimit-Remaining": "5000"}),
        FakeResponse(429, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "120"}),
        FakeResponse(200, {"results": [_meta_work(d, work_type="review", oa_status="closed") for d in batch2]},
                     headers={"X-RateLimit-Remaining": "4998"}),
    ])
    df = _legacy_df(dois)
    out, complete = pipeline.run_openalex_metadata_backfill(df, _cfg(tmp_path), _paths(tmp_path), session)
    assert complete is True
    assert len(session.calls) == 3
    assert all(c["params"].get("api_key") == "secret-key" for c in session.calls), "key must never be dropped"
    assert session.calls[1]["params"]["filter"] == session.calls[2]["params"]["filter"], "429'd batch is retried"
    assert all("select" in c["params"] and "funders" in c["params"]["select"] for c in session.calls)
    assert sum(no_sleep) == pytest.approx(180.0)  # 120 s reset + 60 s margin

    by_doi = out.set_index("doi")
    assert by_doi.loc[batch1[0], "has_preprint_version"] is True or bool(by_doi.loc[batch1[0], "has_preprint_version"])
    assert by_doi.loc[batch1[0], "preprint_servers"] == "medRxiv (Cold Spring Harbor Laboratory)"
    assert by_doi.loc[batch2[0], "work_type"] == "review"
    assert by_doi.loc[batch2[0], "oa_status"] == "closed"
    assert by_doi.loc[batch1[-1], "work_type"] == ""  # not returned by OpenAlex -> stays blank
    assert (out["first_author_country"] == "GB").sum() == 59

    cache = pipeline.load_openalex_metadata_cache(tmp_path / "openalex_metadata_cache.jsonl")
    assert cache[batch1[-1]] is None, "missing DOIs are recorded so they are not re-requested"
    assert cache[batch2[0]]["work_type"] == "review"
    assert len(cache) == 60


def test_backfill_resumes_from_cache_without_requests(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "ensure_openalex_budget_available", lambda cfg, session: None)
    path = tmp_path / "openalex_metadata_cache.jsonl"
    pipeline.append_openalex_metadata_cache(
        path,
        [{"doi_norm": "10.1/a", **pipeline.flatten_openalex_work_metadata(_meta_work("10.1/a"))}],
        ["10.1/b"],
    )
    session = FakeSession([])
    out, complete = pipeline.run_openalex_metadata_backfill(_legacy_df(["10.1/a", "10.1/b"]), _cfg(tmp_path), _paths(tmp_path), session)
    assert complete is True
    assert session.calls == []
    assert out.loc[out["doi"] == "10.1/a", "work_type"].iloc[0] == "article"
    assert out.loc[out["doi"] == "10.1/b", "work_type"].iloc[0] == ""


def test_backfill_cache_is_applied_even_without_the_flag(tmp_path):
    path = tmp_path / "openalex_metadata_cache.jsonl"
    pipeline.append_openalex_metadata_cache(path, [{"doi_norm": "10.1/a", **pipeline.flatten_openalex_work_metadata(_meta_work("10.1/a", oa_status="hybrid"))}], [])
    out, complete = pipeline.run_openalex_metadata_backfill(
        _legacy_df(["10.1/a"]), _cfg(tmp_path, backfill_openalex_metadata=False), _paths(tmp_path), FakeSession([])
    )
    assert complete is True and out.loc[0, "oa_status"] == "hybrid"


def test_backfill_400_falls_back_to_single_doi_lookups(tmp_path, no_sleep, monkeypatch):
    monkeypatch.setattr(pipeline, "ensure_openalex_budget_available", lambda cfg, session: None)
    session = FakeSession([
        FakeResponse(400, {"error": "bad filter"}),
        FakeResponse(200, {"results": [_meta_work("10.1/a")]}),
        FakeResponse(200, {"results": []}),
    ])
    out, complete = pipeline.run_openalex_metadata_backfill(_legacy_df(["10.1/a", "10.1/b"]), _cfg(tmp_path), _paths(tmp_path), session)
    assert complete is True
    assert [c["params"]["filter"] for c in session.calls] == ["doi:10.1/a|10.1/b", "doi:10.1/a", "doi:10.1/b"]
    assert out.loc[out["doi"] == "10.1/a", "work_type"].iloc[0] == "article"


def test_backfill_stops_early_when_budget_wait_exceeds_cap(tmp_path, no_sleep, monkeypatch):
    monkeypatch.setattr(pipeline, "ensure_openalex_budget_available", lambda cfg, session: None)
    session = FakeSession([
        FakeResponse(429, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(10 * 3600)}),
    ])
    out, complete = pipeline.run_openalex_metadata_backfill(
        _legacy_df(["10.1/a"]), _cfg(tmp_path, openalex_budget_wait_max_hours=1.0), _paths(tmp_path), session
    )
    assert complete is False
    assert no_sleep == []
    assert not (tmp_path / "openalex_metadata_cache.jsonl").exists()


# ── registration regex flags ───────────────────────────────────────────────────

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Registered at ClinicalTrials.gov (NCT01234567).", "reg_trial_registry"),
        ("Trial registration ISRCTN12345678", "reg_trial_registry"),
        ("ChiCTR2000031234 registry", "reg_trial_registry"),
        ("EudraCT 2016-001234-56", "reg_trial_registry"),
        ("Protocol registered in PROSPERO (CRD42020123456)", "reg_prospero"),
        ("The analysis plan was pre-registered on osf.io/abc12", "reg_preregistration_wording"),
        ("This prospectively registered cohort", "reg_preregistration_wording"),
    ],
)
def test_registry_patterns_match(text, expected):
    df = pipeline.apply_registration_flags(pd.DataFrame([{"title": "t", "abstract": text}]))
    assert bool(df.loc[0, expected]) is True
    assert bool(df.loc[0, "registered_any"]) is True
    assert bool(df.loc[0, "registration_signal"]) is True


def test_registry_patterns_do_not_fire_on_plain_text():
    df = pipeline.apply_registration_flags(pd.DataFrame([
        {"title": "Registered nurses and stroke care", "abstract": "A survey of 1234 nurses registered with the college."},
    ]))
    assert not df.loc[0, "registered_any"]
    for col in pipeline.REGISTRATION_FLAG_COLS:
        assert col in df.columns


# ── metadata-based preprint flag ───────────────────────────────────────────────

def test_metadata_preprint_flag_fills_only_blank_preprint():
    df = pd.DataFrame([
        {"preprint": "", "has_preprint_version": True, "preprint_servers": "medRxiv (Cold Spring Harbor Laboratory)"},
        {"preprint": "https://www.medrxiv.org/x", "has_preprint_version": True, "preprint_servers": "medRxiv"},
        {"preprint": "", "has_preprint_version": False, "preprint_servers": ""},
        {"preprint": "", "has_preprint_version": True, "preprint_servers": ""},
        {"preprint": "", "has_preprint_version": pd.NA, "preprint_servers": ""},
    ])
    out = pipeline.apply_metadata_preprint_flag(df)
    assert out["preprint"].tolist() == [
        "medRxiv (Cold Spring Harbor Laboratory)", "https://www.medrxiv.org/x", "", "openalex:preprint_version", "",
    ]


# ── in_article_corpus ──────────────────────────────────────────────────────────

def test_in_article_corpus_rules_with_metadata_are_doi_only():
    df = pd.DataFrame([
        {"doi": "10.1/a", "journal": "Stroke", "work_type": "article", "primary_source_type": "journal"},
        {"doi": "10.1/b", "journal": "Lancet Neurology", "work_type": "review", "primary_source_type": "journal"},
        {"doi": "10.1/c", "journal": "medRxiv", "work_type": "preprint", "primary_source_type": "repository"},
        {"doi": "10.1/d", "journal": "Figshare", "work_type": "dataset", "primary_source_type": "repository"},
        {"doi": "10.1/e", "journal": "Stroke", "work_type": "erratum", "primary_source_type": "journal"},
        {"doi": "10.1/f", "journal": "Research Square", "work_type": "article", "primary_source_type": "repository"},
        # metadata says article, but no DOI -> out (metadata is DOI-matched; cannot be trusted)
        {"doi": "", "journal": "Stroke", "work_type": "article", "primary_source_type": "journal"},
        # no metadata at all: previously kept by the journal-name fallback, now out
        {"doi": "10.1/g", "journal": "Journal of Stroke and Cerebrovascular Diseases", "work_type": "", "primary_source_type": ""},
        {"doi": None, "journal": "Stroke", "work_type": None, "primary_source_type": None},
    ])
    out = pipeline.apply_corpus_flag(df)
    assert out["in_article_corpus"].tolist() == [True, True, False, False, False, False, False, False, False]
    assert out["corpus_rule"].unique().tolist() == ["openalex_type_doi_only"]
    assert len(out) == len(df), "rows are flagged, never dropped"


def test_no_doi_stroke_conference_abstract_is_out_of_corpus_when_frame_has_metadata():
    """The journal Stroke publishes thousands of ISC abstracts without a DOI. They never receive OpenAlex
    metadata (joined by DOI), so they must not be kept by the journal name and counted as closed articles."""
    rows = [{"doi": f"10.1161/str.{i}", "journal": "Stroke", "year": 2015, "oa_status": "hybrid",
             "work_type": "article", "primary_source_type": "journal"} for i in range(5)]
    rows.append({"doi": "", "journal": "Stroke", "year": 2015, "title": "Abstract WP123: Thrombectomy outcomes",
                 "is_oa": False, "oa_status": "", "work_type": "", "primary_source_type": ""})
    rows.append({"doi": None, "journal": "Stroke", "year": 2015, "title": "Abstract TP45: Registry data",
                 "is_oa": False, "work_type": None, "primary_source_type": None})
    out = pipeline.apply_corpus_flag(pd.DataFrame(rows))
    assert out["in_article_corpus"].tolist() == [True] * 5 + [False, False]
    assert (out["corpus_rule"] == "openalex_type_doi_only").all()


def test_in_article_corpus_legacy_frame_uses_source_name_fallback():
    df = pd.DataFrame([
        {"journal": "Journal of Stroke and Cerebrovascular Diseases", "work_type": "", "primary_source_type": ""},
        {"journal": "Research Square (Research Square)", "work_type": "", "primary_source_type": ""},
        {"journal": "ProQuest Dissertations", "work_type": None, "primary_source_type": None},
        {"journal": "", "work_type": "", "primary_source_type": ""},
    ])
    out = pipeline.apply_corpus_flag(df)
    assert out["in_article_corpus"].tolist() == [True, False, False, True]
    assert out["corpus_rule"].unique().tolist() == ["source_name_fallback"]
    # a frame without the metadata columns at all is also legacy
    out2 = pipeline.apply_corpus_flag(pd.DataFrame([{"journal": "Stroke"}, {"journal": "medRxiv"}]))
    assert out2["in_article_corpus"].tolist() == [True, False]
    assert (out2["corpus_rule"] == "source_name_fallback").all()


def test_corpus_flag_survives_standardize_dataframe():
    df = pipeline.apply_corpus_flag(pd.DataFrame([{"doi": "10.1/x", "journal": "Stroke", "work_type": "article", "primary_source_type": "journal"}]))
    out = pipeline.standardize_dataframe(df)
    assert str(out["in_article_corpus"].dtype) == "boolean"
    assert bool(out.loc[0, "in_article_corpus"]) is True


# ── DAS audit: JATS extraction ─────────────────────────────────────────────────

JATS_MARKED = """<?xml version="1.0"?>
<article><front><article-meta><title-group><article-title>Trial</article-title></title-group></article-meta></front>
<body>
  <sec sec-type="methods"><title>Methods</title><p>We enrolled 120 patients with acute ischemic stroke. The trial was registered at ClinicalTrials.gov (NCT01234567).</p></sec>
  <sec sec-type="results"><title>Results</title><p>Outcomes improved.</p></sec>
</body>
<back>
  <sec sec-type="data-availability"><title>Data Availability Statement</title>
    <p>De-identified individual participant data and analysis code are deposited in Zenodo
    (<ext-link>https://doi.org/10.5281/zenodo.1234567</ext-link>) and on GitHub (github.com/lab/stroke-trial).</p>
  </sec>
</back></article>"""

JATS_UNMARKED_AHA = """<?xml version="1.0"?>
<article><body>
  <sec><title>Methods</title>
    <p>The data that support the findings of this study are available from the corresponding author upon reasonable request. Patients were recruited at 12 comprehensive stroke centers between 2016 and 2019.</p>
    <p>Statistical analyses were performed in R.</p>
  </sec>
</body></article>"""


def test_extract_das_statements_marked_section():
    out = pipeline.extract_das_statements(JATS_MARKED)
    assert "parse_error" not in out
    assert len(out["statements"]) == 1
    stmt = out["statements"][0]
    assert stmt["how"] == "sec-type"
    assert stmt["label"] == "data-availability"
    assert "zenodo" in stmt["text"].lower()
    assert "Methods" not in stmt["text"]
    assert out["flags"]["mentions_trial_registration"] is True
    assert out["flags"]["mentions_github"] is True


def test_extract_das_statements_unmarked_aha_paragraph():
    out = pipeline.extract_das_statements(JATS_UNMARKED_AHA)
    assert len(out["statements"]) == 1
    stmt = out["statements"][0]
    assert stmt["how"] == "p-sentence"
    assert stmt["text"] == (
        "The data that support the findings of this study are available from the corresponding author upon reasonable request."
    ), "only the DAS sentence is kept, with its first word intact"
    assert out["flags"]["mentions_trial_registration"] is False


def test_extract_das_statements_handles_bad_xml_and_absence():
    assert pipeline.extract_das_statements("<article><body><p>unclosed") == {"parse_error": True}
    out = pipeline.extract_das_statements("<article><body><p>Nothing about sharing here.</p></body></article>")
    assert out["statements"] == []


# ── DAS audit: classification ──────────────────────────────────────────────────

@pytest.mark.parametrize(
    "text, primary",
    [
        ("Data are deposited in Dryad (https://doi.org/10.5061/dryad.abc).", "repository"),
        ("Analysis code is available at github.com/lab/repo.", "repository"),
        ("Restrictions apply to the availability of these data, which were used under license.", "controlled_or_restricted"),
        ("Data are not publicly available due to patient privacy; they are available on reasonable request.", "controlled_or_restricted"),
        ("The datasets analysed during the current study are available from the corresponding author on reasonable request.", "on_request"),
        ("All relevant data are within the paper and its Supplementary Information files.", "in_article"),
        ("Data sharing is not applicable to this article as no datasets were generated or analysed.", "not_available_or_na"),
        ("The authors declare that they have nothing to add.", "other_or_unclear"),
    ],
)
def test_classify_das_text_primary_label(text, primary):
    out = pipeline.classify_das_text(text)
    assert out["primary"] == primary


def test_classify_das_text_is_multilabel():
    out = pipeline.classify_das_text("Code is available on GitHub (github.com/x/y); data are available upon reasonable request.")
    assert out["lab_repository"] and out["lab_on_request"] and out["lab_code_shared"]
    assert out["primary"] == "repository"
    assert set(pipeline.DAS_CATEGORIES) >= {"repository", "public_source", "on_request", "no_statement", "other_or_unclear"}


def test_das_primary_priority_matches_validated_audit():
    assert pipeline.DAS_PRIMARY_PRIORITY == [
        "repository", "public_source", "controlled_or_restricted", "on_request", "in_article", "not_available_or_na",
    ]
    assert pipeline.DAS_CATEGORIES == pipeline.DAS_PRIMARY_PRIORITY + ["other_or_unclear", "no_statement"]


# Cases from the standalone audit validated on 19,637 open-access stroke articles
# (the retired standalone audit script, validated on 19,637 open-access stroke articles).
@pytest.mark.parametrize(
    "text, primary",
    [
        ("The raw data supporting the conclusions of this article will be made available by the authors, without undue reservation.", "on_request"),
        ("Data sharing not applicable to this article as no datasets were generated or analyzed during the current study.", "not_available_or_na"),
        ("We will make the data and methods used in the analysis available to any researcher for purposes of reproducing the results.", "on_request"),
        ("The dataset utilized in this study is publicly available from the official CHARLS website (https://charls.pku.edu.cn/).", "public_source"),
        ("By law, we are not permitted to disclose data to third parties. Requests to access the data set may be sent to Findata.", "controlled_or_restricted"),
        ("All relevant data are within the Supporting Information files.", "in_article"),
        ("No additional data are available.", "not_available_or_na"),
        ("Data are available at https://doi.org/10.5281/zenodo.1234567.", "repository"),
        ("The data that support the findings of this study are available from the corresponding author upon reasonable request.", "on_request"),
        ("Data are available in the UK Biobank to approved researchers.", "public_source"),
        ("The data, analytic methods, and study materials will not be made available to other researchers for purposes of reproducing the results.", "not_available_or_na"),
        ("Data sharing will be restricted to non-commercial and academic purposes only. The centers will have to give permission for re-use.", "controlled_or_restricted"),
        ("Code is available at https://github.com/lab/stroke-seg; data will be shared on request.", "repository"),
    ],
)
def test_classify_das_text_validated_cases(text, primary):
    assert pipeline.classify_das_text(text)["primary"] == primary


@pytest.mark.parametrize(
    "sentence, is_das",
    [
        ("Anonymized data can be provided upon reasonable request to the corresponding author.", True),
        ("All data and materials are publicly available at the NHIS and can be accessed at cdc.gov.", True),
        ("The following information was supplied regarding data availability: The raw measurements are available in the Supplemental File.", True),
        ("We will make the data and methods used in the analysis available to any researcher for purposes of reproducing the results.", True),
        ("There were 39 patients who had MRI data available for analysis.", False),
    ],
)
def test_das_sentence_pattern_detects_unmarked_statements(sentence, is_das):
    assert bool(pipeline.DAS_SENTENCE_PATTERN.search(sentence)) is is_das


JATS_CUSTOM_META_AND_FN = """<?xml version="1.0"?>
<article><front><article-meta>
  <custom-meta-group><custom-meta><meta-name>Data Availability</meta-name>
    <meta-value>The dataset utilized in this study is publicly available from the official CHARLS website.</meta-value>
  </custom-meta></custom-meta-group>
</article-meta></front>
<body><sec><title>Methods</title><p>There were 39 patients who had MRI data available for analysis.</p></sec></body>
<back><fn-group><fn><p>Anonymized data can be provided upon reasonable request to the corresponding author.</p></fn>
<fn><p>The authors report no conflicts of interest.</p></fn></fn-group></back></article>"""


def test_extract_das_statements_custom_meta_name_and_unmarked_fn():
    out = pipeline.extract_das_statements(JATS_CUSTOM_META_AND_FN)
    by_how = {s["how"]: s for s in out["statements"]}
    assert set(by_how) == {"custom-meta", "fn-sentence"}
    assert by_how["custom-meta"]["label"] == "Data Availability"
    assert "CHARLS" in by_how["custom-meta"]["text"]
    assert by_how["fn-sentence"]["text"].startswith("Anonymized data can be provided")
    assert not any("conflicts of interest" in s["text"] for s in out["statements"])


def test_das_substantive_statements_drops_heading_only():
    heading_only = [{"how": "sec-title", "label": "Data Availability Statement", "text": "Data Availability Statement"}]
    assert pipeline.das_substantive_statements(heading_only) == []
    real = [{"how": "sec-type", "label": "data-availability", "text": "Data availability statement. Data are available at https://doi.org/10.5281/zenodo.1."}]
    assert pipeline.das_substantive_statements(real + heading_only + ["not-a-dict"]) == real


# ── DAS audit: end-to-end with a scripted Europe PMC session ───────────────────

class RoutingFakeSession:
    """Routes Europe PMC search / fullTextXML URLs to canned responses and records calls."""

    def __init__(self, articles: Dict[str, Dict[str, Any]], xml_by_pmcid: Dict[str, str]):
        self.articles = articles  # doi -> {"pmcid": ..., "pmid": ...}
        self.xml_by_pmcid = xml_by_pmcid
        self.calls: List[str] = []
        self.search_queries: List[str] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if url.endswith("/search"):
            query = params["query"]
            self.search_queries.append(query)
            assert "HAS_FT:y" in query and "SRC:MED" in query and "OPEN_ACCESS:y" in query
            dois = [m.lower() for m in __import__("re").findall(r'DOI:"([^"]+)"', query)]
            assert len(dois) <= pipeline.EUROPEPMC_DOI_BATCH_SIZE
            hits = [{"doi": d, "pmcid": self.articles[d]["pmcid"], "pmid": self.articles[d]["pmid"], "source": "MED"} for d in dois if d in self.articles]
            return FakeResponse(200, {"hitCount": len(hits), "resultList": {"result": hits}})
        if url.endswith("/fullTextXML"):
            pmcid = url.rsplit("/", 2)[-2]
            xml = self.xml_by_pmcid.get(pmcid)
            resp = FakeResponse(200 if xml else 404)
            resp.text = xml or ""
            return resp
        raise AssertionError(f"unexpected url {url}")




def _corpus_df(n_per_year: int, years=(2020, 2021)) -> pd.DataFrame:
    rows = []
    for year in years:
        for i in range(n_per_year):
            rows.append({"doi": f"10.1/{year}-{i}", "title": "t", "journal": "Stroke", "year": year,
                         "work_type": "article", "primary_source_type": "journal"})
    rows.append({"doi": "10.1/dataset", "title": "d", "journal": "Figshare", "year": 2020, "work_type": "dataset", "primary_source_type": "repository"})
    df = pipeline.apply_corpus_flag(pd.DataFrame(rows))
    return pipeline.standardize_dataframe(df)


def test_run_das_audit_samples_per_year_fetches_and_caches(tmp_path, no_sleep):
    df = _corpus_df(40)
    # every third in-corpus article has full text; the dataset row must never be considered
    articles = {}
    xml = {}
    k = 0
    for doi in df.loc[df["in_article_corpus"].fillna(False), "doi"]:
        k += 1
        if k % 3 == 0:
            pmcid = f"PMC{k:05d}"
            articles[doi] = {"pmcid": pmcid, "pmid": str(k)}
            xml[pmcid] = JATS_MARKED if k % 2 == 0 else JATS_UNMARKED_AHA
    articles["10.1/dataset"] = {"pmcid": "PMC99999", "pmid": "9"}
    xml["PMC99999"] = JATS_MARKED
    session = RoutingFakeSession(articles, xml)
    cfg = _cfg(tmp_path, das_audit_sample_per_year=5, das_audit_workers=2, das_audit_delay_seconds=0.0, das_audit_timeout_seconds=10)
    paths = _paths(tmp_path)

    out = pipeline.run_das_audit(df, cfg, paths, session)

    audited = out[out["das_available"].fillna(False).astype(bool)]
    assert audited.groupby("year").size().to_dict() == {2020: 5, 2021: 5}
    assert "10.1/dataset" not in set(audited["doi"])
    assert set(audited["das_primary"]) <= {"repository", "on_request"}
    assert audited["das_has_statement"].all()
    assert audited["das_text"].str.len().max() <= pipeline.DAS_TEXT_MAX_CHARS
    assert audited["das_pmcid"].str.startswith("PMC").all()
    assert (~out["das_available"].astype(bool)).sum() == len(out) - 10
    assert out.loc[~out["das_available"].astype(bool), "das_primary"].eq("").all()
    assert all(q.count('DOI:"') <= 25 for q in session.search_queries)
    n_fulltext = sum(1 for u in session.calls if u.endswith("/fullTextXML"))
    assert n_fulltext == 10

    resolved, fetched = pipeline.load_das_cache(paths.das_cache)
    assert len(fetched) == 10
    assert all(r["kind"] == "resolve" for r in resolved.values())

    # Resume: same corpus, same seed -> same sample, no new requests
    session2 = RoutingFakeSession(articles, xml)
    out2 = pipeline.run_das_audit(df, cfg, paths, session2)
    assert session2.calls == []
    assert set(out2.loc[out2["das_available"].astype(bool), "doi"]) == set(audited["doi"])


def test_run_das_audit_disabled_adds_empty_columns(tmp_path):
    df = _corpus_df(2)
    out = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_sample_per_year=0), _paths(tmp_path), RoutingFakeSession({}, {}))
    assert out["das_available"].astype(bool).sum() == 0
    for col in pipeline.DAS_TEXT_COLS + pipeline.DAS_BOOL_COLS:
        assert col in out.columns


def test_das_no_statement_label_when_fulltext_has_no_das(tmp_path, no_sleep):
    df = _corpus_df(1, years=(2022,))
    doi = df.loc[df["in_article_corpus"].fillna(False), "doi"].iloc[0]
    session = RoutingFakeSession({doi: {"pmcid": "PMC1", "pmid": "1"}}, {"PMC1": "<article><body><p>No sharing text.</p></body></article>"})
    paths = _paths(tmp_path)
    out = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_sample_per_year=3, das_audit_delay_seconds=0.0), paths, session)
    row = out[out["doi"] == doi].iloc[0]
    assert bool(row["das_available"]) is True
    assert bool(row["das_has_statement"]) is False
    assert row["das_primary"] == "no_statement"


# ── Legacy caches from the retired standalone scripts ─────────────────────────

def test_metadata_cache_accepts_legacy_list_valued_records(tmp_path):
    """The standalone enrich_openalex_work_metadata.py wrote list fields as JSON lists and extra
    columns; its JSONL must load as a pipeline cache and apply as LIST_JOIN-joined strings."""
    cache_path = tmp_path / "openalex_metadata_cache.jsonl"
    legacy = {
        "openalex_id": "https://openalex.org/W1", "doi_norm": "10.1/legacy", "publication_year": 2020,
        "work_type": "article", "oa_is_oa": True, "oa_status": "green", "oa_url": "https://x",
        "primary_source_name": "JAMA", "primary_source_type": "journal", "primary_source_is_in_doaj": False,
        "primary_license": None, "n_locations": 2, "versions": ["acceptedVersion", "publishedVersion"],
        "repository_names": ["PubMed Central"], "preprint_servers": ["medRxiv (Cold Spring Harbor Laboratory)"],
        "has_preprint_version": True, "is_preprint_record": False, "is_retracted": False, "has_fulltext": True,
        "first_author_country": "NL", "countries": ["GB", "NL"], "n_authors": 3, "institutions": ["UvA"],
        "funders": ["Wellcome Trust", "NIHR"], "n_funders": 2,
    }
    cache_path.write_text(json.dumps(legacy) + "\n" + json.dumps({"_missing": ["10.1/absent"]}) + "\n")

    cache = pipeline.load_openalex_metadata_cache(cache_path)
    assert cache["10.1/absent"] is None
    rec = cache["10.1/legacy"]
    assert rec["countries"] == "GB|NL"
    assert rec["funders"] == "Wellcome Trust|NIHR"
    assert rec["preprint_servers"] == "medRxiv (Cold Spring Harbor Laboratory)"
    assert rec["work_type"] == "article"

    df = pipeline.apply_openalex_metadata_cache(_legacy_df(["10.1/legacy", "10.1/absent"]), cache)
    row = df[df["doi"] == "10.1/legacy"].iloc[0]
    assert row["funders"] == "Wellcome Trust|NIHR"
    assert row["countries"] == "GB|NL"
    assert row["oa_status"] == "green"
    assert bool(row["has_preprint_version"]) is True
    assert df[df["doi"] == "10.1/absent"].iloc[0]["work_type"] == ""


def test_das_cache_accepts_legacy_fetch_records_without_kind(tmp_path):
    """statements.jsonl lines from the retired audit script carry pmcid/statements/flags/http but no
    ``kind``; they are full-text records and must not be re-fetched."""
    df = _corpus_df(1, years=(2020,))
    doi = df.loc[df["in_article_corpus"].fillna(False), "doi"].iloc[0]
    path = tmp_path / "das_cache.jsonl"
    legacy = {"pmcid": "PMC1", "statements": [{"how": "notes", "label": "Data Availability", "text": "Data are available on Zenodo."}],
              "flags": {"mentions_github": False}, "http": 200}
    path.write_text(json.dumps(legacy) + "\n" + json.dumps({"pmcid": "PMC2", "http": 404}) + "\n"
                    + json.dumps({"kind": "resolve", "doi": doi, "pmcid": "PMC1", "pmid": "1", "has_ft": True}) + "\n")
    resolved, fetched = pipeline.load_das_cache(path)
    assert set(fetched) == {"PMC1", "PMC2"}
    assert fetched["PMC1"]["kind"] == "fetch"
    assert fetched["PMC1"]["statements"][0]["text"].startswith("Data are available")
    assert resolved[doi]["pmcid"] == "PMC1"

    out = pipeline.apply_das_results(df, {doi: resolved[doi]}, fetched)
    assert out.loc[out["doi"] == doi, "das_primary"].iloc[0] == "repository"


def test_run_das_audit_all_audits_every_fulltext_article(tmp_path, no_sleep):
    df = _corpus_df(30)
    articles, xml = {}, {}
    for k, doi in enumerate(df.loc[df["in_article_corpus"].fillna(False), "doi"], start=1):
        if k % 3 == 0:
            articles[doi] = {"pmcid": f"PMC{k:05d}", "pmid": str(k)}
            xml[f"PMC{k:05d}"] = JATS_MARKED
    session = RoutingFakeSession(articles, xml)
    cfg = _cfg(tmp_path, das_audit_sample_per_year=2, das_audit_all=True, das_audit_refetch_empty=False,
               das_audit_delay_seconds=0.0, das_audit_timeout_seconds=10)
    out = pipeline.run_das_audit(df, cfg, _paths(tmp_path), session)
    audited = out[out["das_available"].fillna(False).astype(bool)]
    assert len(audited) == len(articles)  # the per-year sample size is ignored in census mode
    assert set(audited["doi"]) == set(articles)
    assert sum(1 for u in session.calls if u.endswith("/fullTextXML")) == len(articles)


def test_run_das_audit_refetch_empty_refetches_no_statement_records(tmp_path, no_sleep):
    df = _corpus_df(1, years=(2022,))
    doi = df.loc[df["in_article_corpus"].fillna(False), "doi"].iloc[0]
    articles = {doi: {"pmcid": "PMC1", "pmid": "1"}}
    paths = _paths(tmp_path)
    base = dict(das_audit_sample_per_year=3, das_audit_all=False, das_audit_delay_seconds=0.0, das_audit_timeout_seconds=10)

    first = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_refetch_empty=False, **base), paths,
                                   RoutingFakeSession(articles, {"PMC1": "<article><body><p>No sharing text.</p></body></article>"}))
    assert first[first["doi"] == doi]["das_primary"].iloc[0] == "no_statement"

    # Without the flag the empty record is trusted: no new fetch.
    session2 = RoutingFakeSession(articles, {"PMC1": JATS_MARKED})
    second = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_refetch_empty=False, **base), paths, session2)
    assert not any(u.endswith("/fullTextXML") for u in session2.calls)
    assert second[second["doi"] == doi]["das_primary"].iloc[0] == "no_statement"

    # With the flag it is fetched again and the new record wins on the next load too.
    session3 = RoutingFakeSession(articles, {"PMC1": JATS_MARKED})
    third = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_refetch_empty=True, **base), paths, session3)
    assert sum(1 for u in session3.calls if u.endswith("/fullTextXML")) == 1
    assert third[third["doi"] == doi]["das_primary"].iloc[0] != "no_statement"
    _, fetched = pipeline.load_das_cache(paths.das_cache)
    assert fetched["PMC1"]["statements"]


# ── institutions, country income group, DAS full-text flags, within-year high impact ─────

def test_flatten_metadata_emits_institutions(article_work):
    rec = pipeline.flatten_openalex_work_metadata(article_work)
    assert rec["institutions"] == "Western University|Lawson Health Research Institute|Charité"  # deduplicated, order kept
    assert rec["first_author_institution"] == "Western University"
    assert "institutions" in pipeline.OPENALEX_METADATA_TEXT_COLS
    assert pipeline.flatten_openalex_work_metadata({"authorships": [{"countries": ["GB"]}]})["first_author_institution"] == ""


def test_country_income_group_from_config(tmp_path):
    cfg_csv = tmp_path / "income.csv"
    cfg_csv.write_text("iso2,iso3,country,income_group,region\nKR,KOR,Korea,high,EAP\nin,IND,India,lower_middle,SA\n")
    mapping = pipeline.load_country_income_groups(cfg_csv)
    assert mapping == {"KR": "high", "IN": "lower_middle"}
    df = pd.DataFrame({"first_author_country": ["KR", "in", "", "ZZ", None]})
    out = pipeline.apply_country_income_group(df, mapping)
    assert out["first_author_income_group"].tolist() == ["high", "lower_middle", "", "", ""]
    # missing file / blank path: column exists, stays blank, no error
    assert pipeline.load_country_income_groups("") == {}
    assert pipeline.load_country_income_groups(tmp_path / "nope.csv") == {}
    out2 = pipeline.apply_country_income_group(pd.DataFrame({"first_author_country": ["KR"]}), {})
    assert out2["first_author_income_group"].tolist() == [""]


def test_shipped_country_income_config_covers_major_stroke_countries():
    root = Path(__file__).resolve().parents[1]
    mapping = pipeline.load_country_income_groups(root / "configs" / "country_income_groups.csv")
    assert len(mapping) >= 200
    assert mapping["KR"] == "high" and mapping["TW"] == "high" and mapping["US"] == "high"
    assert mapping["CN"] == "upper_middle" and mapping["IN"] == "lower_middle"
    assert set(mapping.values()) == {"high", "upper_middle", "lower_middle", "low"}


JATS_WITH_CODE_AND_TRIAL = (
    "<article><body><sec><title>Methods</title><p>Registered at clinicaltrials.gov (NCT01234567). "
    "Analysis code is available at https://github.com/lab/stroke-code. See the supplementary material.</p></sec>"
    "<sec sec-type=\"data-availability\"><title>Data availability</title><p>Data are available on Zenodo.</p></sec></body></article>"
)


def test_das_audit_writes_fulltext_flags(tmp_path, no_sleep):
    df = _corpus_df(2, years=(2021,))
    dois = df.loc[df["in_article_corpus"].fillna(False), "doi"].tolist()
    articles = {dois[0]: {"pmcid": "PMC1", "pmid": "1"}, dois[1]: {"pmcid": "PMC2", "pmid": "2"}}
    plain = "<article><body><sec sec-type=\"data-availability\"><title>Data availability</title><p>Data are available from the corresponding author on reasonable request.</p></sec></body></article>"
    xml = {"PMC1": JATS_WITH_CODE_AND_TRIAL, "PMC2": plain}
    out = pipeline.run_das_audit(df, _cfg(tmp_path, das_audit_sample_per_year=5, das_audit_delay_seconds=0.0), _paths(tmp_path), RoutingFakeSession(articles, xml))
    r1 = out[out["doi"] == dois[0]].iloc[0]
    r2 = out[out["doi"] == dois[1]].iloc[0]
    assert bool(r1["das_mentions_github"]) and bool(r1["das_mentions_trial_registration"]) and bool(r1["das_mentions_supplement"])
    assert r1["das_primary"] == "repository"
    assert not bool(r2["das_mentions_github"]) and not bool(r2["das_mentions_trial_registration"])
    not_audited = out[~out["das_available"].astype(bool)]
    assert not_audited["das_mentions_github"].isna().all()
    for col in pipeline.DAS_FULLTEXT_FLAG_COLS:
        assert str(out[col].dtype) == "boolean"


def test_high_impact_citation_percentile_is_within_year():
    rows = []
    for i in range(10):
        rows.append({"doi_norm": f"10.1/old{i}", "year": 2015, "journal_impact_factor": pd.NA, "cited_by_count": 50 + i, "high_impact_flag": False, "high_impact_reason": ""})
        rows.append({"doi_norm": f"10.1/new{i}", "year": 2024, "journal_impact_factor": pd.NA, "cited_by_count": 1 + i, "high_impact_flag": False, "high_impact_reason": ""})
    df = pd.DataFrame(rows)
    import dataclasses
    cfg = _cfg(Path("."), impact_factor_threshold=999.0, citation_percentile_threshold=90.0)
    full, subset = pipeline.build_high_impact_subset(df, cfg)
    flagged = set(subset["doi_norm"])
    # Pooled, no 2024 paper would qualify; within-year, the top 2024 paper does and old mid-pack papers do not.
    assert "10.1/new9" in flagged
    assert "10.1/old9" in flagged
    assert "10.1/old5" not in flagged
    assert "top 10.0% of 2024" in full.loc[full["doi_norm"] == "10.1/new9", "high_impact_reason"].iloc[0]


def test_high_impact_zero_percentile_year_flags_nobody_on_citations():
    rows = [{"doi_norm": f"10.1/u{i}", "year": 2026, "journal_impact_factor": pd.NA, "cited_by_count": 0, "high_impact_flag": False, "high_impact_reason": ""} for i in range(20)]
    rows.append({"doi_norm": "10.1/one", "year": 2026, "journal_impact_factor": pd.NA, "cited_by_count": 1, "high_impact_flag": False, "high_impact_reason": ""})
    cfg = _cfg(Path("."), impact_factor_threshold=999.0, citation_percentile_threshold=90.0)
    full, subset = pipeline.build_high_impact_subset(pd.DataFrame(rows), cfg)
    # 90th percentile of the cohort is 0: uncited papers must not be flagged; the one cited paper is.
    assert set(subset["doi_norm"]) == {"10.1/one"}


def test_high_impact_flags_are_recomputed_not_carried_over():
    df = pd.DataFrame([
        {"doi_norm": "10.1/stale", "year": 2020, "journal_impact_factor": 2.0, "cited_by_count": 1, "high_impact_flag": True, "high_impact_reason": "cited_by_count>=27 (top 10.0%)"},
        {"doi_norm": "10.1/star", "year": 2020, "journal_impact_factor": 2.0, "cited_by_count": 500, "high_impact_flag": False, "high_impact_reason": ""},
    ] + [{"doi_norm": f"10.1/x{i}", "year": 2020, "journal_impact_factor": 2.0, "cited_by_count": i + 2, "high_impact_flag": False, "high_impact_reason": ""} for i in range(18)])
    cfg = _cfg(Path("."), impact_factor_threshold=10.0, citation_percentile_threshold=90.0)
    full, subset = pipeline.build_high_impact_subset(df, cfg)
    # citations 1, 2..19, 500 -> 90th percentile is 18.1: only the 19- and 500-citation papers qualify
    assert set(subset["doi_norm"]) == {"10.1/star", "10.1/x17"}
    stale = full[full["doi_norm"] == "10.1/stale"].iloc[0]
    assert bool(stale["high_impact_flag"]) is False and stale["high_impact_reason"] == ""


@pytest.mark.parametrize("title,abstract,work_type,expected", [
    ("Intravenous tenecteplase in acute stroke: a randomized controlled trial", "", "article", "trial"),
    ("Post hoc analysis of the ESCAPE-NA1 trial", "", "article", "trial"),
    ("Safety of a new neuroprotectant: phase 2b study", "", "article", "trial"),
    ("Remote ischaemic conditioning after stroke", "Patients were randomly assigned to conditioning or sham.", "article", "trial"),
    ("Thrombectomy beyond 24 hours", "Placebo-controlled, double-blind design.", "article", "trial"),
    ("Tenecteplase versus alteplase: a systematic review and meta-analysis of randomised trials", "", "article", "systematic_review"),
    ("Network meta-analysis of antiplatelet regimens", "", "article", "systematic_review"),
    ("Trials in acute stroke: an update", "", "review", "review"),
    ("Outcomes after stroke in a national registry", "Randomized trials have shown benefit; we studied a registry. NCT01234567.", "article", "other"),
    ("Lesion network mapping of post-stroke depression", "", "article", "other"),
    # "trial" as one repetition of an experiment, and phases that are not trial phases, are not clinical trials
    ("Single-trial decoding of visual attention from human EEG", "", "article", "other"),
    ("Trial-by-trial variability in cortical responses", "", "article", "other"),
    ("Inter-trial phase coherence after stroke", "", "article", "other"),
    ("Phase 2 sleep spindles and memory consolidation", "", "article", "other"),
    ("Recovery during phase II cardiac rehabilitation", "", "article", "other"),
    ("Tenecteplase in a phase 1/2 trial", "", "article", "trial"),
    ("Gait after stroke", "The assessment order was randomized.", "article", "other"),
    ("Reward learning in humans", "Data from 200 trials were averaged.", "article", "other"),
    ("Reward learning in humans", "Stimuli were randomly assigned to conditions.", "article", "other"),
    ("Blood pressure after thrombectomy", "We analysed data from the NINDS tPA trial.", "article", "trial"),
    ("Lipids and outcome", "A total of 3124 subjects from the China Antihypertensive Trial in Acute Ischemic Stroke were included.", "article", "trial"),
    # a secondary analysis of an observational source is not a trial; of a named trial it is
    ("Secondary analysis of a stroke registry", "We followed a prospective observational cohort of 2,000 patients.", "article", "other"),
    ("Incontinence after stroke: a secondary analysis of a cohort study", "", "article", "other"),
    ("Noise and stroke: secondary analysis of the National Health Interview Survey, 2014", "", "article", "other"),
    ("Secondary analysis of routinely collected hospital data on atrial fibrillation", "", "article", "other"),
    ("Secondary analysis of ENCHANTED", "", "article", "trial"),
    ("Secondary analysis of data from a cluster-randomised trial embedded in a stroke registry", "", "article", "trial"),
    # a randomised order of stimuli is not a randomised trial, and Mendelian randomisation is not randomisation
    ("Randomised order of brain images does not change ratings", "Healthy volunteers rated images.", "article", "other"),
    ("Randomized presentation of stimuli in an fMRI experiment", "", "article", "other"),
    ("Branched-chain amino acids and epilepsy: a Mendelian randomized study", "", "article", "other"),
    ("Early mobilisation after stroke: a randomised study", "", "article", "trial"),
    ("Randomized-order crossover trial of two walking aids", "", "article", "trial"),
    # a registration statement in the abstract must not decide the design
    ("Blood pressure and outcome after stroke: a cohort study",
     "This was a post hoc analysis of a prospective hospital registry. Trial registration: ClinicalTrials.gov NCT01234567.", "article", "other"),
    ("Blood pressure and outcome after stroke: a cohort study", "We used data from 1204 patients. Clinical Trial Registration: NCT01234567.", "article", "other"),
    ("Blood pressure and outcome after stroke: a cohort study", "We used data from a national health survey. Trial registration: Not applicable.", "article", "other"),
    ("Blood pressure and outcome after stroke: a cohort study", "We included data from 300 patients in the Chinese Clinical Trial Registry.", "article", "other"),
    ("Blood pressure and outcome after stroke: a cohort study", "We followed patients in three hospitals Trial registered retrospectively", "article", "other"),
    ("Blood pressure and outcome after stroke", "This was a post hoc analysis of the ENCHANTED trial. Trial registration: NCT01422616.", "article", "trial"),
    ("Blood pressure and outcome after stroke", "We pooled individual patient data from randomized controlled trials registered in ClinicalTrials.gov.", "article", "trial"),
    ("Blood pressure and outcome after stroke", "We included patients from the Treat Stroke to Target trial.", "article", "trial"),
    ("Blood pressure and outcome after stroke", "This is a post hoc analysis of the ENCHANTED trial registered at ClinicalTrials.gov (NCT01422616).", "article", "trial"),
    ("Blood pressure and outcome after stroke: a cohort study", "We used data from a national health survey. TRIAL REGISTRATION: Not applicable.", "article", "other"),
    ("Blood pressure and outcome after stroke", "This is a post hoc analysis of the ticagrelor vs. aspirin SOCRATES trial.", "article", "trial"),
    ("Blood pressure and outcome after stroke", "We used data from the U.S. Systolic Blood Pressure Intervention Trial.", "article", "trial"),
    # the prefix of "trial" must be a whole word: these are trials named by an acronym
    ("Statins in the elderly: results of the PROSPER trial", "", "article", "trial"),
    ("Cooling after stroke: the WINTER trial", "", "article", "trial"),
    ("Prehospital thrombolysis: the ON-TIME trial", "", "article", "trial"),
    ("Time trial performance after heart failure rehabilitation", "", "article", "other"),
    # titles printed in capitals are read in lower case
    ("SINGLE-TRIAL EEG DECODING OF MOTOR IMAGERY", "", "article", "other"),
    ("SINGLE-TRIAL fMRI DECODING OF MOTOR IMAGERY", "", "article", "other"),       # mostly capitals
    ("PROSPER", "Patients were randomly assigned to pravastatin or placebo.", "article", "trial"),
    ("INTER-TRIAL INTERVAL AND NEURAL ADAPTATION", "", "article", "other"),
    ("INTRAVENOUS TENECTEPLASE IN ACUTE STROKE: A RANDOMIZED CONTROLLED TRIAL", "", "article", "trial"),
    ("MP51-15 MAJOR CARDIOVASCULAR EVENTS FOLLOWING NEPHRECTOMY USING TARGET TRIAL EMULATION", "", "article", "other"),
    ("Secondary analysis of the VISTA trials database", "", "article", "trial"),
    ("Phase II cardiac rehabilitation safety in older adults with heart failure", "", "article", "other"),
    # designs that borrow the vocabulary of trials
    ("Lipids and stroke: a Mendelian-randomized analysis", "", "article", "other"),
    ("Lipoprotein(a) and stroke: a Mendelian randomization study", "Because alleles are randomly allocated at conception, confounding is limited.", "article", "other"),
    ("Genetic proxies for blood pressure lowering and stroke", "Because alleles are randomly allocated at conception, confounding is limited.", "article", "other"),
    ("Statins and dementia: a target trial emulation", "", "article", "other"),
    ("Emulating a target trial of anticoagulation after stroke using registry data", "", "article", "other"),
    ("Anticoagulation timing after stroke: an emulated trial in a national cohort", "Patients in the emulated trial were followed for one year.", "article", "other"),
    ("An in silico trial of thrombectomy devices", "", "article", "other"),
    ("Inclisiran and cardiovascular outcomes: primary results of the in silico SIRIUS trial", "", "article", "other"),
    ("In silico-guided ablation of atrial fibrillation: a randomised trial", "Patients were randomly assigned to guided or standard ablation.", "article", "trial"),
    ("Genetically predicted LDL cholesterol and ischaemic stroke", "Alleles are randomly allocated from parents to offspring.", "article", "other"),
    ("Chronic disease management and survival: a target trial approach using linked registry data", "", "article", "other"),
    ("A treat-to-target trial design for LDL cholesterol after ischaemic stroke", "", "article", "trial"),
    ("The SPS3 blood pressure target trial design and baseline characteristics", "", "article", "trial"),
    ("Treat stroke to target trial design: first trial comparing two LDL targets", "", "article", "trial"),
    ("LDL cholesterol targets after stroke: the Treat Stroke to Target trial", "", "article", "trial"),
    # a text-only trial yields to the other classes
    ("Aspirin after stroke: a randomised trial", "", "review", "review"),
])
def test_study_design_from_title_and_abstract(title, abstract, work_type, expected):
    df = pipeline.apply_study_design_flags(pd.DataFrame([{"title": title, "abstract": abstract, "work_type": work_type}]))
    assert df.loc[0, "study_design"] == expected
    assert bool(df.loc[0, "is_trial"]) == (expected == "trial")


def test_study_design_unions_pubmed_trial_types_with_the_text():
    df = pd.DataFrame([
        {"doi": "10.1/A", "title": "Outcomes after thrombectomy", "abstract": "", "work_type": "article"},          # PubMed only
        {"doi": "10.1/b", "title": "A pilot randomised controlled trial of X", "abstract": "", "work_type": "article"},  # text only
        {"doi": "", "title": "Stroke in a registry", "abstract": "", "work_type": "article"},
    ])
    out = pipeline.apply_study_design_flags(df.copy(), ["https://doi.org/10.1/a"])
    assert out["pubmed_trial"].tolist() == [True, False, False]
    assert out["is_trial"].tolist() == [True, True, False]
    assert out["study_design"].tolist() == ["trial", "trial", "other"]
    assert "pubmed_trial" not in pipeline.apply_study_design_flags(df.copy()).columns


def test_pubmed_trial_query_restricts_title_terms_types_and_year():
    q = pipeline.pubmed_trial_query(["stroke", "transient ischemic attack"], 2021)
    assert '"stroke"[Title] OR "transient ischemic attack"[Title]' in q
    assert '"Randomized Controlled Trial"[Publication Type]' in q and '"Clinical Trial Protocol"[Publication Type]' in q
    assert '"2021/01/01"[Date - Publication] : "2021/12/31"[Date - Publication]' in q


@pytest.mark.parametrize("text,expected", [
    ("Trial registration: ClinicalTrials.gov identifier NCT01234567.", True),
    ("The protocol was registered in PROSPERO (CRD42020123456).", True),
    ("This trial was registered at UMIN-CTR (UMIN000012345).", True),
    ("Registered with the Clinical Research Information Service, KCT0001234.", True),
    ("clinicaltrials.gov identifier: nct01234567", True),
    ("Preregistered analysis plan: https://osf.io/abc12/", True),
    ("Registered in the EU Clinical Trials Register, 2022-500123-12-00.", True),
    ("The preclinical protocol was registered at preclinicaltrials.eu (PCTE0000123).", True),
    ("In the earlier ESCAPE trial (NCT01778335), thrombectomy improved outcome.", False),
    ("We followed the CONSORT statement; no identifiers are given.", False),
    # flags version 3: a Dutch ethics-committee number is not a registry number
    ("The study was approved by the ethics committee (registration number NL59786.018.16).", False),
    ("The trial was registered in the Netherlands Trial Register (NL7654).", True),
    # flags version 3: an OSF link to data or code is not a registration
    ("Patients were identified in the national stroke registry. The analysis code is available at https://osf.io/ab3cd.", False),
    ("Images were registered to MNI space and the maps are on OSF (https://osf.io/ab3cd).", False),
    ("The protocol was registered on the Open Science Framework (https://osf.io/abc12).", True),
    ("Hypotheses were preregistered at aspredicted.org (#12345).", True),
    # flags version 4: a negated cue is not a cue
    ("Our study was not preregistered. Materials are available at osf.io/abcde.", False),
    ("This study was not pre-registered; data and code are at https://osf.io/abcde.", False),
    ("No preregistration was made. Data: osf.io/abcde", False),
    ("The analysis was not formally preregistered (materials: osf.io/abcde).", False),
    ("This was an unregistered study; the data are on the OSF (osf.io/abcde).", False),
    ("The study wasn't preregistered. Code: osf.io/abcde", False),
    # negation is handled for OSF links only; another study's number near a cue remains the rule's known limit
    ("The study was not registered. A related trial is NCT01234567.", True),
    ("This trial was not prospectively registered (NCT01234567).", True),
    ("Not applicable Trial registration ChiCTR1800012345", True),
    ("Not applicable Preregistration https://osf.io/abcde", True),
    ("No part of the study procedures or analyses was pre-registered prior to the research being conducted. Data: osf.io/abcde", False),
    ("None of the experiments was preregistered. Data and code: osf.io/abcde", False),
    ("Preregistration: none. Data are at osf.io/abcde.", False),
    ("Preregistration was not performed. Data and code: osf.io/abcde.", False),
    ("The study was not preregistered. " + "x " * 117 + " osf.io/abcde", False),      # the negation is cut by the 250-character limit
    ("No part of the study procedures was pre-registered prior to the research being conducted; data are at osf.io/abcde.", False),
    ("Preregistration: none; data are at osf.io/abcde.", False),
    ("We did not preregister this study; data: osf.io/abcde", False),
    ("Data are at https://osf.io/abcde Funding none Competing interests none Author contributions AB and CD wrote the paper "
     "The second study was preregistered", False),                                  # more than 80 characters after the link
    # a semicolon or an abbreviation does not end the sentence; only a direct negation removes the cue
    ("The hypotheses and the analysis plan were preregistered; see https://osf.io/abcde.", True),
    ("The study was preregistered on the Open Science Framework (OSF; https://osf.io/abcde).", True),
    ("Both experiments were preregistered (Exp. 1: https://osf.io/abcde; Exp. 2: https://osf.io/fghij).", True),
    ("The study was preregistered on Jan. 5, 2020 (https://osf.io/abcde).", True),
    ("We did not deviate from the preregistered plan (https://osf.io/abcde).", True),
    ("Analyses not included in the preregistration (https://osf.io/abcde) are labelled exploratory.", True),
    ("The data are at https://osf.io/abcde, where the preregistration is also stored.", True),
    # an OSF link needs the cue in its own sentence; wording that only looks like a negation keeps the cue
    ("Preregistration This study was not preregistered. Data availability The data are at https://osf.io/abcde", False),
    ("Preregistration This study was not preregistered and the data are at https://osf.io/abcde", False),
    ("Preregistered No Data available Yes https://osf.io/abcde", False),
    ("A limitation is the lack of preregistration, although all data are shared at osf.io/abcde.", False),
    ("This study was not preregistered but the data are available at osf.io/abcde.", False),
    ("The hypotheses were preregistered. See https://osf.io/abcde.", False),          # accepted miss: the cue is in the sentence before
    ("None of the preregistered hypotheses (https://osf.io/abcde) were supported.", True),
    ("No part of the preregistered analysis plan (osf.io/abcde) was changed after data collection.", True),
    ("Not all analyses were preregistered (see osf.io/abcde for the plan).", True),
    ("Data are at osf.io/zzzzz. The preregistration is available at www.osf.io/abcde.", True),
    ("This study was registered (https://doi.org/10.17605/OSF.IO/ABCDE).", True),
    ("Although not required, the study was preregistered at osf.io/abcde.", True),
    ("The main study was preregistered (osf.io/abcde); the follow-up was not preregistered.", True),
    ("Registration No NCT01234567 registered on 5 May 2015 at ClinicalTrials.gov.", True),
    ("The study was not registered prospectively; it was registered retrospectively as ISRCTN12345678.", True),
])
def test_fulltext_states_own_registration(text, expected):
    assert pipeline.fulltext_states_registration(text) is expected


def test_fulltext_registration_ignores_the_reference_list():
    cited = ("<article><body><p>Outcome was the modified Rankin Scale.</p></body><back><ref-list><ref>"
             "Smith A. A trial registered at ClinicalTrials.gov, NCT01234567. Stroke 2020.</ref></ref-list></back></article>")
    own = cited.replace("<p>Outcome was", "<p>Trial registration: ClinicalTrials.gov NCT07654321. Outcome was")
    assert pipeline.extract_das_statements(cited)["flags"]["mentions_trial_registration"] is False
    out = pipeline.extract_das_statements(own)["flags"]
    assert out["mentions_trial_registration"] is True and out["flags_version"] == pipeline.DAS_FLAGS_VERSION


def test_fulltext_registration_reads_the_destination_of_a_link():
    # flags version 4: the label says "ClinicalTrials.gov" and the identifier is only in the href
    xml = ('<article xmlns:xlink="http://www.w3.org/1999/xlink"><body><p>The trial was registered at '
           '<ext-link ext-link-type="uri" xlink:href="https://clinicaltrials.gov/ct2/show/NCT01234567">ClinicalTrials.gov</ext-link>.'
           '</p></body><back><ref-list><ref>A registered trial: <ext-link xlink:href="https://clinicaltrials.gov/show/NCT09999999">'
           'record</ext-link></ref></ref-list></back></article>')
    root = pipeline.ET.fromstring(xml)
    assert "NCT01234567" not in pipeline._jats_text(root)
    with_links = pipeline._jats_text_with_links(root)
    assert with_links.index("ClinicalTrials.gov") < with_links.index("NCT01234567") < with_links.index("A registered trial")
    assert pipeline.extract_das_statements(xml)["flags"]["mentions_trial_registration"] is True
    unlinked = xml.replace(' xlink:href="https://clinicaltrials.gov/ct2/show/NCT01234567"', "")
    assert pipeline.extract_das_statements(unlinked)["flags"]["mentions_trial_registration"] is False   # the cited trial's link is ignored
    shown = '<p xmlns:xlink="http://www.w3.org/1999/xlink">Data: <ext-link xlink:href="https://osf.io/abcde">https://osf.io/abcde</ext-link></p>'
    assert pipeline._jats_text_with_links(pipeline.ET.fromstring(shown)).count("osf.io/abcde") == 1   # a shown address is not repeated


@pytest.mark.parametrize("body", [
    # another trial's number as a link to its record: the address must not act as the cue
    'Similar effects were seen in the DAWN trial (<ext-link xlink:href="https://clinicaltrials.gov/ct2/show/NCT02142283">NCT02142283</ext-link>).',
    'Similar effects were seen in an earlier study (<ext-link xlink:href="https://clinicaltrials.gov/ct2/show/NCT02142283">record</ext-link>).',
    # figures and supplementary files are not links
    'Trial registration is described elsewhere. <graphic xlink:href="fig_NCT01234567.tif"/> '
    '<supplementary-material xlink:href="protocol_ISRCTN12345678.pdf">Protocol</supplementary-material>',
    'Our study was not preregistered; materials are at <ext-link xlink:href="https://osf.io/abcde">this link</ext-link>.',
])
def test_a_link_adds_only_the_identifier_it_hides_and_never_a_cue(body):
    xml = f'<article xmlns:xlink="http://www.w3.org/1999/xlink"><body><p>{body}</p></body></article>'
    assert pipeline.extract_das_statements(xml)["flags"]["mentions_trial_registration"] is False
    assert "clinicaltrials.gov/ct2" not in pipeline._jats_text_with_links(pipeline.ET.fromstring(xml))


def test_stale_flag_records_are_the_old_successful_fetches():
    fetched = {"PMC1": {"http": 200, "flags": {"mentions_trial_registration": True}},
               "PMC2": {"http": 200, "flags": {"flags_version": pipeline.DAS_FLAGS_VERSION}},
               "PMC3": {"http": 404}}
    assert pipeline.das_stale_flag_records(fetched) == ["PMC1"]


def test_study_design_classes_from_pubmed_and_text():
    df = pd.DataFrame([
        {"doi": "10.1/t", "title": "Outcomes after thrombectomy", "abstract": "", "work_type": "article"},
        {"doi": "10.1/a", "title": "Remote conditioning after ischaemia", "abstract": "Animals were randomly assigned.", "work_type": "article"},
        {"doi": "10.1/c", "title": "Basilar occlusion in a young woman", "abstract": "", "work_type": "article"},
        {"doi": "", "title": "Stroke after COVID-19: a case report", "abstract": "", "work_type": "article"},
        {"doi": "10.1/l", "title": "Thrombolysis in mild stroke", "abstract": "", "work_type": "article"},
        {"doi": "10.1/r", "title": "Post-stroke depression", "abstract": "", "work_type": "article"},
        {"doi": "", "title": "Stroke outcomes in a national registry", "abstract": "", "work_type": "article"},
    ])
    pubmed = {"trial": ["10.1/T"], "animal": ["10.1/a"], "case_report": ["10.1/c"], "correspondence": ["10.1/l"], "review": ["10.1/r"]}
    out = pipeline.apply_study_design_flags(df, pubmed)
    assert out["study_design"].tolist() == ["trial", "animal", "case_report", "case_report", "correspondence", "review", "other"]
    assert out["is_trial"].tolist() == [True, False, False, False, False, False, False]
    assert out["pubmed_trial"].tolist() == [True] + [False] * 6


def test_pubmed_design_query_and_loader(tmp_path):
    q = pipeline.pubmed_design_query(["stroke"], 2020, "case_report")
    assert '"stroke"[Title]' in q and '"Case Reports"[Publication Type]' in q and '"2020/01/01"' in q
    assert "animals[mh] NOT humans[mh]" in pipeline.pubmed_design_query(["stroke"], 2020, "animal")
    old = tmp_path / "trials.json"; old.write_text('{"dois": ["10.1/a"]}')
    new = tmp_path / "designs.json"; new.write_text('{"dois": {"trial": ["10.1/a"], "review": ["10.1/b"]}}')
    assert pipeline.load_pubmed_design_dois(old) == {"trial": ["10.1/a"]}
    assert pipeline.load_pubmed_design_dois(new)["review"] == ["10.1/b"]
