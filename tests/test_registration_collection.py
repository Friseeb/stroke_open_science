"""Synthetic checks for the registration letter's collector; no external requests."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


target = Path(__file__).resolve().parents[1] / "letters" / "registration_by_design" / "collect.py"
spec = importlib.util.spec_from_file_location("registration_collect", target)
collect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collect)


class FakeResponse:
    def __init__(self, status_code=200, text="", payload=None):
        self.status_code = status_code
        self.text = text
        self.payload = payload if payload is not None else {}

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def get(self, url, **kwargs):
        self.calls.append(url)
        return self.responses.pop(0)


def _write_records(path, records):
    path.write_text("".join(json.dumps(record) + "\n" for record in records))


def test_identifiers_preserve_article_order_deduplicate_and_exclude_references():
    xml = """<article><body>
      <p>Registered ISRCTN87654321, NCT09999999, and NCT01111111.</p>
      <p>Registration also states nct 09999999.</p>
      </body><back><ref-list><ref>Registered NCT02222222.</ref></ref-list></back></article>"""
    assert collect.own_registry_ids(xml) == ["ISRCTN87654321", "NCT09999999", "NCT01111111"]


def test_identifier_named_only_in_a_link_destination_is_found_in_article_order():
    xml = """<article xmlns:xlink="http://www.w3.org/1999/xlink"><body>
      <p>The trial was registered at <ext-link xlink:href="https://clinicaltrials.gov/ct2/show/NCT01111111">ClinicalTrials.gov</ext-link>
      and later in the ISRCTN registry (ISRCTN87654321).</p>
      <p>Our study was not preregistered; materials are at <ext-link xlink:href="https://osf.io/abcde">this link</ext-link>.</p>
      </body></article>"""
    assert collect.own_registry_ids(xml) == ["NCT01111111", "ISRCTN87654321"]


def test_identifiers_still_require_nearby_registration_cue():
    xml = "<article><body><p>Registered " + "x" * 300 + " NCT01111111.</p></body></article>"
    assert collect.own_registry_ids(xml) == []


def test_namespaced_reference_list_is_excluded():
    xml = """<article xmlns='urn:jats'><body><p>Registered NCT09999999.</p></body>
      <back><ref-list><ref>Registered NCT01111111.</ref></ref-list></back></article>"""
    assert collect.own_registry_ids(xml) == ["NCT09999999"]


@pytest.mark.parametrize("bad_xml", ["", "<article>broken", "<error>Unavailable</error>", "<html><body>Error</body></html>"])
def test_invalid_success_response_is_retried_without_becoming_a_negative(monkeypatch, bad_xml):
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    session = FakeSession([
        FakeResponse(text=bad_xml),
        FakeResponse(text="<article><body><p>Registered NCT09999999.</p></body></article>"),
    ])
    result = collect.fetch_fulltext(session, "PMC1")
    assert len(session.calls) == 2
    assert result["http"] == 200
    assert result["registry_ids"] == ["NCT09999999"]
    assert result["registry_ids_order"] == "article"
    assert result["flags"]["mentions_trial_registration"] is True
    assert "error" not in result


def test_repeated_invalid_xml_remains_retryable(monkeypatch):
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    session = FakeSession([FakeResponse(text="<invalid>") for _ in range(4)])
    result = collect.fetch_fulltext(session, "PMC1")
    assert len(session.calls) == 4
    assert result["http"] == "error"
    assert "registry_ids_order" not in result


def test_fulltext_resume_refetches_legacy_and_transient_records(monkeypatch, tmp_path):
    path = tmp_path / "stroke_fulltext_v4.jsonl"
    _write_records(path, [
        {"pmcid": "PMC_legacy", "http": 200, "registry_ids": ["NCT01111111", "NCT09999999"]},
        {"pmcid": "PMC_current", "http": 200, "registry_ids_order": "article", "registry_ids": [],
         "flags": {"flags_version": collect.P.DAS_FLAGS_VERSION, "mentions_trial_registration": False}},
        {"pmcid": "PMC_gone", "http": 404},
        {"pmcid": "PMC_retry", "http": 503},
    ])
    monkeypatch.setattr(collect, "audited_pmcids", lambda _: ["PMC_legacy", "PMC_current", "PMC_gone", "PMC_retry"])
    calls = []

    def fetch(session, pmcid):
        calls.append(pmcid)
        return {"pmcid": pmcid, "http": 200, "registry_ids_order": "article", "registry_ids": []}

    monkeypatch.setattr(collect, "fetch_fulltext", fetch)
    collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)
    assert set(calls) == {"PMC_legacy", "PMC_retry"}


def test_fulltext_resume_separates_truncated_tail_before_appending(monkeypatch, tmp_path):
    path = tmp_path / "stroke_fulltext_v4.jsonl"
    path.write_text('{"pmcid":')
    monkeypatch.setattr(collect, "audited_pmcids", lambda _: ["PMC1"])
    monkeypatch.setattr(collect, "fetch_fulltext", lambda *_: {
        "pmcid": "PMC1", "http": 200, "registry_ids_order": "article", "registry_ids": [],
    })
    collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)
    assert json.loads(path.read_text().splitlines()[-1])["pmcid"] == "PMC1"


def test_fulltext_transient_failure_stops_collection(monkeypatch, tmp_path):
    monkeypatch.setattr(collect, "audited_pmcids", lambda _: ["PMC1"])
    monkeypatch.setattr(collect, "fetch_fulltext", lambda *_: {"pmcid": "PMC1", "http": "error"})
    with pytest.raises(SystemExit, match="run again on another day"):
        collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)
    record = json.loads((tmp_path / "stroke_fulltext_v4.jsonl").read_text())
    assert record["http"] == "error" and len(record["failed_days"]) == 1
    assert not collect.unavailable(record)


def test_fulltext_failing_on_three_days_becomes_unavailable_and_stops_blocking(monkeypatch, tmp_path):
    path = tmp_path / "stroke_fulltext_v4.jsonl"
    _write_records(path, [{"pmcid": "PMC1", "http": "error", "failed_days": ["2026-12-01", "2026-12-02"]}])
    monkeypatch.setattr(collect, "audited_pmcids", lambda _: ["PMC1"])
    calls = []
    monkeypatch.setattr(collect, "fetch_fulltext", lambda _, pmcid: calls.append(pmcid) or {"pmcid": pmcid, "http": 502})
    collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)   # third failed day: no SystemExit
    record = json.loads(path.read_text().splitlines()[-1])
    assert len(record["failed_days"]) == 3 and collect.unavailable(record)
    collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)
    assert calls == ["PMC1"]                                                          # not fetched a fourth time


def test_two_failures_on_the_same_day_count_once():
    first = collect.failed_record("pmcid", "PMC1", {"http": 503}, {})
    second = collect.failed_record("pmcid", "PMC1", {"http": 503}, first)
    assert second["failed_days"] == first["failed_days"] and len(second["failed_days"]) == 1


def test_ctgov_resume_retries_transient_status_but_keeps_terminal_results(monkeypatch, tmp_path):
    _write_records(tmp_path / "stroke_fulltext_v4.jsonl", [
        {"registry_ids": ["NCT01111111", "NCT02222222", "NCT03333333", "NCT04444444"]},
    ])
    path = tmp_path / "ctgov.jsonl"
    _write_records(path, [
        {"nct": "NCT01111111", "http": 200},
        {"nct": "NCT01111111", "http": 503},
        {"nct": "NCT02222222", "http": 200},
        {"nct": "NCT03333333", "http": 404},
        {"nct": "NCT04444444", "http": 410},
    ])
    session = FakeSession([FakeResponse(payload={"protocolSection": {"statusModule": {
        "studyFirstSubmitDate": "2020-01-01", "startDateStruct": {"date": "2020-02"},
    }}})])
    monkeypatch.setattr(collect.requests, "Session", lambda: session)
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    collect.collect_ctgov(tmp_path)
    assert len(session.calls) == 1
    assert session.calls[0].endswith("/NCT01111111")
    assert json.loads(path.read_text().splitlines()[-1])["http"] == 200


def test_ctgov_transient_failure_stops_without_caching_completion(monkeypatch, tmp_path):
    _write_records(tmp_path / "stroke_fulltext_v4.jsonl", [{"registry_ids": ["NCT01111111"]}])
    session = FakeSession([FakeResponse(status_code=503) for _ in range(4)])
    monkeypatch.setattr(collect.requests, "Session", lambda: session)
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    with pytest.raises(SystemExit, match="run again on another day"):
        collect.collect_ctgov(tmp_path)
    assert len(session.calls) == 4
    record = json.loads((tmp_path / "ctgov.jsonl").read_text())
    assert record["nct"] == "NCT01111111" and record["http"] == "error" and len(record["failed_days"]) == 1


def test_ctgov_record_failing_on_three_days_becomes_unavailable(monkeypatch, tmp_path):
    _write_records(tmp_path / "stroke_fulltext_v4.jsonl", [{"registry_ids": ["NCT01111111"]}])
    _write_records(tmp_path / "ctgov.jsonl", [{"nct": "NCT01111111", "http": "error", "failed_days": ["2026-12-01", "2026-12-02"]}])
    session = FakeSession([FakeResponse(status_code=503) for _ in range(4)])
    monkeypatch.setattr(collect.requests, "Session", lambda: session)
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    collect.collect_ctgov(tmp_path)
    assert collect.unavailable(json.loads((tmp_path / "ctgov.jsonl").read_text().splitlines()[-1]))


def test_ctgov_ignores_interrupted_fulltext_cache_lines(monkeypatch, tmp_path):
    (tmp_path / "stroke_fulltext_v4.jsonl").write_text(
        '{"broken":\nnull\n' + json.dumps({"registry_ids": ["NCT01111111"]}) + "\n")
    session = FakeSession([FakeResponse(status_code=404)])
    monkeypatch.setattr(collect.requests, "Session", lambda: session)
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    collect.collect_ctgov(tmp_path)
    assert len(session.calls) == 1
    assert json.loads((tmp_path / "ctgov.jsonl").read_text())["http"] == 404


@pytest.mark.parametrize("bad_record", [
    {"flags": {}},
    {"flags": {"flags_version": 1, "mentions_trial_registration": False}},
    {"flags": {"flags_version": collect.P.DAS_FLAGS_VERSION, "mentions_trial_registration": "false"}},
    {"registry_ids": [None]},
])
def test_fulltext_resume_refetches_marked_but_invalid_records(monkeypatch, tmp_path, bad_record):
    record = {"pmcid": "PMC1", "http": 200, "registry_ids_order": "article", "registry_ids": [],
              "flags": {"flags_version": collect.P.DAS_FLAGS_VERSION, "mentions_trial_registration": False}}
    record.update(bad_record)
    _write_records(tmp_path / "stroke_fulltext_v4.jsonl", [record])
    monkeypatch.setattr(collect, "audited_pmcids", lambda _: ["PMC1"])
    calls = []

    def fetch(session, pmcid):
        calls.append(pmcid)
        return {"pmcid": pmcid, "http": 404}

    monkeypatch.setattr(collect, "fetch_fulltext", fetch)
    collect.collect_fulltext("stroke", tmp_path / "unused.csv", tmp_path, workers=1)
    assert calls == ["PMC1"]


@pytest.mark.parametrize("bad_payload", [ValueError("Malformed JSON"), [], {"error": "Unavailable"}])
def test_ctgov_invalid_success_json_is_retried(monkeypatch, tmp_path, bad_payload):
    _write_records(tmp_path / "stroke_fulltext_v4.jsonl", [{"registry_ids": ["NCT01111111"]}])
    session = FakeSession([
        FakeResponse(payload=bad_payload),
        FakeResponse(payload={"protocolSection": {"statusModule": {
            "studyFirstSubmitDate": "2020-01-01", "startDateStruct": {"date": "2020-02", "type": "ACTUAL"},
        }}}),
    ])
    monkeypatch.setattr(collect.requests, "Session", lambda: session)
    monkeypatch.setattr(collect.time, "sleep", lambda _: None)
    collect.collect_ctgov(tmp_path)
    assert len(session.calls) == 2
    record = json.loads((tmp_path / "ctgov.jsonl").read_text())
    assert record["http"] == 200
    assert record["start"] == "2020-02"
    assert record["start_type"] == "ACTUAL"
    assert "error" not in record


def test_pubmed_collection_uses_registered_years(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(collect.P, "fetch_pubmed_design_dois", lambda cfg, *_: seen.extend(cfg.years) or {})
    collect.collect_pubmed("stroke", tmp_path, ["stroke"])
    assert seen == list(range(2015, 2026))


@pytest.mark.parametrize("contents", ["{broken", '{"dois": {"trial": []}}'])
def test_pubmed_collection_retries_incomplete_cache(monkeypatch, tmp_path, contents):
    (tmp_path / "stroke_pubmed_design_dois.json").write_text(contents)
    seen = []
    monkeypatch.setattr(collect.P, "fetch_pubmed_design_dois", lambda cfg, *_: seen.append(cfg.discipline) or {})
    collect.collect_pubmed("stroke", tmp_path, ["stroke"])
    assert seen == ["stroke"]


def test_pubmed_collection_reuses_matching_complete_cache(monkeypatch, tmp_path):
    designs = {"trial", *collect.P.PUBMED_DESIGN_FILTERS}
    cached = {"discipline": "stroke", "terms": ["stroke"], "dois": {design: [] for design in designs},
              "years": {design: {str(year): {} for year in range(2015, 2026)} for design in designs}}
    (tmp_path / "stroke_pubmed_design_dois.json").write_text(json.dumps(cached))
    monkeypatch.setattr(collect.P, "fetch_pubmed_design_dois", lambda *_: pytest.fail("Matching cache should be reused"))
    collect.collect_pubmed("stroke", tmp_path, ["stroke"])


def test_pubmed_collection_reuses_cache_that_covers_more_than_the_plan_years(monkeypatch, tmp_path):
    # The lists downloaded on 19 November 2026 cover 2015-2026; the plan uses them as they are.
    designs = {"trial", *collect.P.PUBMED_DESIGN_FILTERS}
    cached = {"discipline": "stroke", "terms": ["stroke"], "dois": {design: [] for design in designs},
              "years": {design: {str(year): {} for year in range(2015, 2027)} for design in designs}}
    (tmp_path / "stroke_pubmed_design_dois.json").write_text(json.dumps(cached))
    monkeypatch.setattr(collect.P, "fetch_pubmed_design_dois", lambda *_: pytest.fail("A cache covering the plan years should be reused"))
    collect.collect_pubmed("stroke", tmp_path, ["stroke"])


def test_pubmed_collection_refreshes_cache_missing_a_plan_year(monkeypatch, tmp_path):
    designs = {"trial", *collect.P.PUBMED_DESIGN_FILTERS}
    cached = {"discipline": "stroke", "terms": ["stroke"], "dois": {design: [] for design in designs},
              "years": {design: {str(year): {} for year in range(2015, 2025)} for design in designs}}
    (tmp_path / "stroke_pubmed_design_dois.json").write_text(json.dumps(cached))
    seen = []
    monkeypatch.setattr(collect.P, "fetch_pubmed_design_dois", lambda cfg, *_: seen.extend(cfg.years) or {})
    collect.collect_pubmed("stroke", tmp_path, ["stroke"])
    assert seen == list(range(2015, 2026))
