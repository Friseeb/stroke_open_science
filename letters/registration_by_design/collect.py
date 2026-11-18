"""Data collection for the registration-by-design letter. Run only after the OSF registration.

    python letters/registration_by_design/collect.py --frame stroke=PATH --frame neurology=PATH \
        --frame neuroscience=PATH --frame cardiology=PATH [--out DIR] [--workers 8]

PATH is a field's fully_enriched.csv from the 2026-10-13 benchmark run. Three steps, each resumable:
1. PubMed design DOIs per field (search_stroke_dois.fetch_pubmed_design_dois): <out>/<field>_pubmed_design_dois.json
2. The field's audited open-access full texts (das_available, das_pmcid) read again with the pipeline's extractor
   (full-text flags version 2), plus the registry identifiers that carry a registration cue:
   <out>/<field>_fulltext_v2.jsonl, one record per PMCID in das_cache format, so the records can also seed the
   pipeline's das_cache.jsonl.
3. ClinicalTrials.gov records (first submitted date, start date) for every NCT number found in step 2:
   <out>/ctgov.jsonl
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import search_stroke_dois as P  # noqa: E402

YEARS = list(range(2015, 2027))


def own_registry_ids(xml_text: str) -> list[str]:
    """Registry identifiers with a registration cue nearby, outside the reference list (the version-2 rule)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    for parent in list(root.iter()):
        for child in list(parent):
            if isinstance(child.tag, str) and child.tag.rsplit("}", 1)[-1] == "ref-list":
                parent.remove(child)
    text = P._jats_text(root)
    ids = set()
    for match in P.FULLTEXT_REGISTRY_ID_RE.finditer(text):
        if P.FULLTEXT_REGISTRATION_CUE_RE.search(text[max(0, match.start() - 250): match.end() + 80]):
            ids.add(re.sub(r"\s", "", match.group(0)).upper())
    return sorted(ids)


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
        if resp.status_code == 200 and resp.text.strip():
            rec.update(P.extract_das_statements(resp.text))
            rec["http"] = 200
            rec["registry_ids"] = own_registry_ids(resp.text)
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
    path = out / f"{field}_fulltext_v2.jsonl"
    done = set()
    if path.exists():
        for line in path.open():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("http") != "error":
                done.add(rec.get("pmcid"))
    todo = [p for p in audited_pmcids(frame) if p not in done]
    logging.info("%s: %d audited full texts, %d to fetch", field, len(done) + len(todo), len(todo))
    lock = threading.Lock()
    session = requests.Session()
    session.headers.update({"User-Agent": "stroke-open-science/letter"})
    with path.open("a") as handle, ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(fetch_fulltext, session, p) for p in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            rec = fut.result()
            if rec.get("http") == "error":
                continue  # transient: fetched again on the next run
            with lock:
                handle.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if i % 1000 == 0:
                handle.flush()
                logging.info("%s: %d of %d", field, i, len(todo))


def collect_pubmed(field: str, out: Path, terms: list[str]) -> None:
    path = out / f"{field}_pubmed_design_dois.json"
    if path.exists():
        return
    cfg = SimpleNamespace(discipline=field, terms=terms, years=YEARS, pubmed_email="",
                          pubmed_api_key=os.getenv("NCBI_API_KEY", ""), pubmed_tool="stroke_open_science",
                          pubmed_timeout_seconds=60, pubmed_max_attempts=6, pubmed_delay_seconds=0.4)
    if P.fetch_pubmed_design_dois(cfg, requests.Session(), path) is None:
        raise SystemExit(f"PubMed lookup failed for {field}; run again")


def collect_ctgov(out: Path) -> None:
    ids = set()
    for path in out.glob("*_fulltext_v2.jsonl"):
        for line in path.open():
            rec = json.loads(line)
            ids.update(i for i in rec.get("registry_ids") or [] if i.startswith("NCT"))
    path = out / "ctgov.jsonl"
    done = {json.loads(line)["nct"] for line in path.open()} if path.exists() else set()
    todo = sorted(ids - done)
    logging.info("ClinicalTrials.gov: %d NCT numbers, %d to fetch", len(ids), len(todo))
    session = requests.Session()
    fields = "NCTId,StudyFirstSubmitDate,StartDate,OverallStatus,StudyType"
    with path.open("a") as handle:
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
                    status = resp.json().get("protocolSection", {}).get("statusModule", {})
                    design = resp.json().get("protocolSection", {}).get("designModule", {})
                    rec.update({"first_submitted": status.get("studyFirstSubmitDate"),
                                "start": (status.get("startDateStruct") or {}).get("date"),
                                "status": status.get("overallStatus"), "study_type": design.get("studyType")})
                if resp.status_code in (200, 404):
                    break
                time.sleep(3 + 3 * attempt)
            if rec["http"] != "error":
                handle.write(json.dumps(rec) + "\n")
            time.sleep(0.15)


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
