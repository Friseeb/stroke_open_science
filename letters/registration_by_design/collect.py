"""Data collection for the registration-by-design letter. Run only after the OSF registration.

    python letters/registration_by_design/collect.py --frame stroke=PATH --frame neurology=PATH \
        --frame neuroscience=PATH --frame cardiology=PATH [--out DIR] [--workers 8]

PATH is a field's fully_enriched.csv from the 2026-10-13 benchmark run. Three steps, each resumable:
1. PubMed design DOIs per field (search_stroke_dois.fetch_pubmed_design_dois): <out>/<field>_pubmed_design_dois.json
2. The field's audited open-access full texts (das_available, das_pmcid) read again with the pipeline's extractor
   (full-text flags version 4), plus the registry identifiers that carry a registration cue:
   <out>/<field>_fulltext_v4.jsonl, one record per PMCID in das_cache format, so the records can also seed the
   pipeline's das_cache.jsonl.
3. ClinicalTrials.gov records (first submitted date, start date and whether it is actual or estimated) for every
   NCT number found in step 2: <out>/ctgov.jsonl

A full text or registry record that cannot be fetched is tried again on the next run. One that fails on
FAILED_DAYS_LIMIT separate days is recorded as unavailable, so a broken record cannot block the analysis.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import search_stroke_dois as P  # noqa: E402

YEARS = list(range(2015, 2026))
FAILED_DAYS_LIMIT = 3


def fulltext_path(out: Path, field: str) -> Path:
    """The field's full-text records; the file name carries the version of the full-text rule."""
    return out / f"{field}_fulltext_v{P.DAS_FLAGS_VERSION}.jsonl"


def unavailable(rec: dict) -> bool:
    """The source no longer has the record (404 / 410), or fetching it failed on FAILED_DAYS_LIMIT separate days."""
    return rec.get("http") in (404, 410) or (
        rec.get("http") == "error" and len(set(rec.get("failed_days") or [])) >= FAILED_DAYS_LIMIT)


def failed_record(key: str, value: str, rec: dict, previous: dict) -> dict:
    """The record written for a failed fetch: today is added to the days on which this record already failed."""
    days = set(previous.get("failed_days") or []) if previous.get("http") == "error" else set()
    return {key: value, "http": "error", "error": str(rec.get("error") or f"HTTP {rec.get('http')}")[:200],
            "failed_days": sorted(days | {dt.date.today().isoformat()})}


def jsonl_records(path: Path) -> Iterator[dict]:
    """Read completed JSONL objects, tolerating an interrupted append."""
    with path.open() as handle:
        for line in handle:
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                yield rec


def own_registry_ids(xml_text: str) -> list[str]:
    """The identifiers the article states as its own registration (the pipeline's rule), deduplicated, in article
    order, outside the reference list."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    for parent in list(root.iter()):
        for child in list(parent):
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] == "ref-list":
                parent.remove(child)
    return P.fulltext_registry_ids(P._jats_text_with_links(root))


def fetch_fulltext(session: requests.Session, pmcid: str) -> dict:
    rec: dict = {"kind": "fetch", "pmcid": pmcid, "http": "error"}
    url = f"{P.EUROPEPMC_REST_BASE}/{pmcid}/fullTextXML"
    for attempt in range(4):
        try:
            resp = session.get(url, timeout=40)
        except Exception as exc:  # network hiccup: retry
            rec["error"] = str(exc)[:200]
            time.sleep(2 + 3 * attempt)
            continue
        if resp.status_code == 200:
            try:
                article = ET.fromstring(resp.text)
            except (ET.ParseError, TypeError):
                article = None
            if (article is None or not isinstance(article.tag, str)
                    or article.tag.rsplit("}", 1)[-1] != "article"):
                rec["error"] = "Empty, invalid, or non-article full-text XML"
                time.sleep(2 + 3 * attempt)
                continue
            extracted = P.extract_das_statements(resp.text)
            rec.update(extracted)
            rec["http"] = 200
            rec["registry_ids"] = own_registry_ids(resp.text)
            rec["registry_ids_order"] = "article"
            rec.pop("error", None)
            return rec
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(5 + 3 * attempt)
            continue
        rec["http"] = resp.status_code
        return rec
    return rec


def audited_pmcids(frame: Path) -> list[str]:
    cols = ["das_pmcid", "das_available", "in_article_corpus", "year"]
    keep = set()
    for chunk in pd.read_csv(frame, usecols=cols, dtype=str, chunksize=200_000):
        ok = (chunk.in_article_corpus.str.lower().eq("true") & chunk.das_available.str.lower().eq("true")
              & chunk.das_pmcid.notna() & chunk.year.isin([str(y) for y in range(2015, 2026)]))
        keep.update(chunk.loc[ok, "das_pmcid"])
    return sorted(keep)


def collect_fulltext(field: str, frame: Path, out: Path, workers: int) -> None:
    path = fulltext_path(out, field)
    cached = {}
    if path.exists():
        for rec in jsonl_records(path):
            if isinstance(rec.get("pmcid"), str):
                cached[rec["pmcid"]] = rec
    done = {pmcid for pmcid, rec in cached.items()
            if unavailable(rec)
            or (rec.get("http") == 200 and not rec.get("parse_error")
                and rec.get("registry_ids_order") == "article"
                and isinstance(rec.get("registry_ids"), list)
                and all(isinstance(identifier, str) for identifier in rec["registry_ids"])
                and isinstance(rec.get("flags"), dict)
                and rec["flags"].get("flags_version") == P.DAS_FLAGS_VERSION
                and isinstance(rec["flags"].get("mentions_trial_registration"), bool))}
    todo = [p for p in audited_pmcids(frame) if p not in done]
    logging.info("%s: %d audited full texts, %d to fetch", field, len(done) + len(todo), len(todo))
    lock = threading.Lock()
    session = requests.Session()
    session.headers.update({"User-Agent": "stroke-open-science/letter"})
    pending = 0
    with path.open("a") as handle, ThreadPoolExecutor(workers) as pool:
        if path.stat().st_size:
            with path.open("rb") as existing:
                existing.seek(-1, os.SEEK_END)
                if existing.read(1) != b"\n":
                    handle.write("\n")
        futures = [pool.submit(fetch_fulltext, session, p) for p in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            rec = fut.result()
            if rec.get("http") not in (200, 404, 410):
                rec = {"kind": "fetch", **failed_record("pmcid", rec["pmcid"], rec, cached.get(rec["pmcid"], {}))}
                pending += not unavailable(rec)   # fetched again on the next run until it has failed on enough days
            with lock:
                handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if i % 1000 == 0:
                handle.flush()
                logging.info("%s: %d of %d", field, i, len(todo))
    if pending:
        raise SystemExit(f"{field}: {pending} full texts could not be fetched today; run again on another day before "
                         f"analysis (after {FAILED_DAYS_LIMIT} failed days a full text is recorded as unavailable)")


def collect_pubmed(field: str, out: Path, terms: list[str]) -> None:
    path = out / f"{field}_pubmed_design_dois.json"
    if path.exists():
        try:
            cached = json.loads(path.read_text())
            designs = {"trial", *P.PUBMED_DESIGN_FILTERS}
            years = {str(year) for year in YEARS}
            if (cached.get("discipline") == field and cached.get("terms") == terms
                    and isinstance(cached.get("dois"), dict) and designs <= cached["dois"].keys()
                    and all(isinstance(cached["dois"][design], list) for design in designs)
                    and all(set(cached.get("years", {}).get(design, {})) >= years for design in designs)):
                return
        except (json.JSONDecodeError, AttributeError, TypeError):
            pass  # incomplete or incompatible caches must be collected again
    cfg = SimpleNamespace(discipline=field, terms=terms, years=YEARS, pubmed_email="",
                          pubmed_api_key=os.getenv("NCBI_API_KEY", ""), pubmed_tool="stroke_open_science",
                          pubmed_timeout_seconds=60, pubmed_max_attempts=6, pubmed_delay_seconds=0.4)
    if P.fetch_pubmed_design_dois(cfg, requests.Session(), path) is None:
        raise SystemExit(f"PubMed lookup failed for {field}; run again")


def collect_ctgov(out: Path) -> None:
    ids = set()
    for path in out.glob(fulltext_path(out, "*").name):
        for rec in jsonl_records(path):
            if isinstance(rec.get("registry_ids"), list):
                ids.update(i for i in rec["registry_ids"] if isinstance(i, str) and i.startswith("NCT"))
    path = out / "ctgov.jsonl"
    cached = {}
    if path.exists():
        cached = {rec["nct"]: rec for rec in jsonl_records(path) if isinstance(rec.get("nct"), str)}
    done = {nct for nct, rec in cached.items() if rec.get("http") == 200 or unavailable(rec)}
    todo = sorted(ids - done)
    logging.info("ClinicalTrials.gov: %d NCT numbers, %d to fetch", len(ids), len(todo))
    session = requests.Session()
    fields = "NCTId,StudyFirstSubmitDate,StartDate,StartDateType,OverallStatus,StudyType"
    pending = 0
    with path.open("a") as handle:
        if path.stat().st_size:
            with path.open("rb") as existing:
                existing.seek(-1, os.SEEK_END)
                if existing.read(1) != b"\n":
                    handle.write("\n")
        for nct in todo:
            rec = {"nct": nct, "http": "error"}
            for attempt in range(4):
                try:
                    resp = session.get(f"https://clinicaltrials.gov/api/v2/studies/{nct}", params={"fields": fields}, timeout=30)
                except Exception:
                    time.sleep(2 + 3 * attempt)
                    continue
                rec["http"] = resp.status_code
                if resp.status_code == 200:
                    try:
                        payload = resp.json()
                        section = payload.get("protocolSection") if isinstance(payload, dict) else None
                        if not isinstance(section, dict):
                            raise ValueError("Missing protocolSection")
                        status = section.get("statusModule", {})
                        design = section.get("designModule", {})
                        if not isinstance(status, dict) or not isinstance(design, dict):
                            raise ValueError("Invalid protocol modules")
                        start = status.get("startDateStruct") or {}
                        if not isinstance(start, dict):
                            raise ValueError("Invalid study start date structure")
                    except (ValueError, TypeError):
                        rec["http"] = "error"
                        rec["error"] = "Invalid ClinicalTrials.gov JSON response"
                        time.sleep(3 + 3 * attempt)
                        continue
                    rec.update({"first_submitted": status.get("studyFirstSubmitDate"),
                                "start": start.get("date"), "start_type": start.get("type"),
                                "status": status.get("overallStatus"), "study_type": design.get("studyType")})
                    rec.pop("error", None)
                if resp.status_code in (200, 404, 410):
                    break
                time.sleep(3 + 3 * attempt)
            if rec["http"] not in (200, 404, 410):
                rec = failed_record("nct", nct, rec, cached.get(nct, {}))
                pending += not unavailable(rec)
            handle.write(json.dumps(rec) + "\n")
            time.sleep(0.15)
    if pending:
        raise SystemExit(f"ClinicalTrials.gov: {pending} records could not be fetched today; run again on another day "
                         f"before analysis (after {FAILED_DAYS_LIMIT} failed days a record is recorded as unavailable)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frame", action="append", required=True, metavar="FIELD=PATH")
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "letters" / "registration_by_design")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--skip-pubmed", action="store_true")
    ap.add_argument("--skip-fulltext", action="store_true")
    ap.add_argument("--skip-ctgov", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    args.out.mkdir(parents=True, exist_ok=True)
    presets = json.loads((ROOT / "configs" / "discipline_presets.json").read_text())
    for item in args.frame:
        field, frame = item.split("=", 1)
        terms = presets[field]["terms"] if isinstance(presets[field], dict) else presets[field]
        if not args.skip_pubmed:
            collect_pubmed(field, args.out, terms)
        if not args.skip_fulltext:
            collect_fulltext(field, Path(frame), args.out, args.workers)
    if not args.skip_ctgov:
        collect_ctgov(args.out)


if __name__ == "__main__":
    main()
