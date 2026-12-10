"""A reading page for the hand check: one HTML file per rater. Run only after the rating sheets are drawn.

    python letters/registration_by_design/rating_page.py --sheet DIR/validation/validation_rater1.csv
        [--out FILE] [--xml-dir DIR] [--no-highlights] [--no-fetch]

The page shows one article at a time: what the rating sheet holds (id, field, year, title, links), the article's
full text from Europe PMC, the three questions with yes / no buttons, the identifier and a notes box. Answers are
kept in the browser and downloaded as a CSV with the sheet's own columns and file name, which the analysis reads
(analysis.py --score-validation).

Blinding. The page is built from a rater's sheet only and refuses any file with other columns, so the key cannot
be fed to it. This script imports nothing from the pipeline, so neither rule can run here. The yellow marks are
a plain word search (HIGHLIGHT_WORDS), the same for every article and switched off in the reference list.

Full texts are saved as <xml-dir>/<PMCID>.xml (default: fulltext_xml/ next to the sheet) and read from there on
the next run. An article whose full text cannot be loaded gets a notice and keeps its Europe PMC link.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import requests

EUROPEPMC_FULLTEXT = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
TEMPLATE = Path(__file__).with_name("rating_page_template.html")

# The columns of a rater's sheet, in the order analysis.validation_sheets writes them.
SHEET_COLUMNS = ["id", "field", "das_pmcid", "doi", "year", "title", "url",
                 "is_trial", "registration_stated", "registry_id", "original_human", "notes"]
ANSWER_COLUMNS = ["is_trial", "registration_stated", "registry_id", "original_human", "notes"]

# The reference definitions, word for word as in the plan (Statistical models, 5).
DEFINITIONS = [
    ("Trial",
     "A trial is a study that prospectively assigns people to a health-related intervention to evaluate its effect "
     "on health outcomes (the ICMJE definition), including trial protocols and secondary analyses of trial data."),
    ("Stated registration",
     "A stated registration is the article naming its own registry entry anywhere except the references; for a "
     "secondary analysis, the parent trial's entry counts."),
    ("Original research in humans",
     "Original research in humans has two properties. In humans: the study was done in people or with their data "
     "or records; animal and in-vitro studies, and modelling or methods papers without participant data, are not. "
     "Original: the authors collected or analysed the data themselves (observational, diagnostic, prognostic and "
     "qualitative studies, and analyses of registries or health records, included), or the article is the protocol "
     "of such a study; reviews, guidelines and opinion pieces, which summarise or comment on other studies, are not."),
]

# What the page marks in yellow: the words a reader would search for by hand. Not either rule's patterns.
HIGHLIGHT_WORDS = {
    "anywhere in a word": ["regist", "prospero", "clinicaltrials", "clinical trials.gov", "osf.io",
                           "open science framework", "aspredicted", "inplasy"],
    "registry prefixes, at the start of a word": ["NCT + digit", "ISRCTN", "ChiCTR", "UMIN", "ACTRN", "ANZCTR",
                                                  "EudraCT", "EUCTR", "DRKS", "CTRI", "IRCT", "jRCT", "JPRN",
                                                  "KCT + digit", "NTR + digit", "PACTR", "RBR-", "TCTR", "SLCTR",
                                                  "CRD4", "OSF"],
}
HIGHLIGHT_RE = re.compile(
    r"\w*regist\w*|prospero|clinical\s?trials\.gov|clinicaltrials|osf\.io|open science framework|aspredicted|inplasy"
    r"|\b(?:NCT\s?\d+|KCT\s?\d+|NTR\s?\d+|CRD\s?4\d*|RBR-\w+|jRCT\w*"
    # a registry prefix, with the number that follows it when there is one
    r"|(?:ISRCTN|ChiCTR|UMIN|ACTRN|ANZCTR|EudraCT|EUCTR|DRKS|CTRI|IRCT|JPRN|PACTR|TCTR|SLCTR|OSF)(?![A-Za-z])"
    r"(?:[\s:]{0,2}\d[\w/-]*|[-/][\w/-]+)?)",
    re.IGNORECASE)

XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
_HTML_TAGS = {"list": "ul", "list-item": "li", "table": "table", "thead": "thead", "tbody": "tbody",
              "tfoot": "tfoot", "tr": "tr", "td": "td", "th": "th", "italic": "i", "bold": "b", "sup": "sup",
              "sub": "sub", "title": "h4"}
_BLOCK_TAGS = {
    "abstract", "ack", "address", "app", "app-group", "array", "attrib", "author-notes", "award-group", "back",
    "bio", "body", "boxed-text", "caption", "corresp", "custom-meta", "custom-meta-group", "def", "def-item",
    "def-list", "disp-formula", "disp-formula-group", "disp-quote", "fig", "fig-group", "floats-group", "fn",
    "fn-group", "front-stub", "funding-group", "funding-statement", "glossary", "kwd-group", "notes", "p",
    "preformat", "ref", "related-article", "related-object", "response", "sec", "sig-block", "speech", "statement",
    "sub-article", "supplementary-material", "table-wrap", "table-wrap-foot", "table-wrap-group", "term",
    "trans-abstract", "verse-group"}
_NO_TEXT_TAGS = {"graphic", "inline-graphic", "media", "object-id", "tex-math", "col", "colgroup"}
# article-meta children that hold no statement by the authors (identifiers, names, dates, pages, licence)
_FRONT_SKIP = {"article-id", "article-version", "article-categories", "title-group", "contrib-group", "aff",
               "aff-alternatives", "pub-date", "pub-date-not-available", "volume", "volume-id", "volume-series",
               "issue", "issue-id", "issue-title", "issue-sponsor", "issue-part", "supplement", "fpage", "lpage",
               "page-range", "elocation-id", "history", "pub-history", "permissions", "self-uri", "counts", "isbn",
               "product", "abstract", "trans-abstract"}


def _tag(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""


def _kids(el: ET.Element | None, name: str) -> list[ET.Element]:
    return [] if el is None else [child for child in el if _tag(child) == name]


def _kid(el: ET.Element | None, name: str) -> ET.Element | None:
    found = _kids(el, name)
    return found[0] if found else None


def _text(text: str | None, marks: bool) -> str:
    """Escaped text; with marks, the highlight words are wrapped in <mark>."""
    escaped = html.escape(text or "", quote=False)
    return HIGHLIGHT_RE.sub(lambda m: f"<mark>{m.group(0)}</mark>", escaped) if marks else escaped


def _inner(el: ET.Element, marks: bool, refs: list[str]) -> str:
    parts = [_text(el.text, marks)]
    for child in el:
        parts.append(_element(child, marks, refs))
        parts.append(_text(child.tail, marks))
    return "".join(parts)


def _link(el: ET.Element, marks: bool, refs: list[str]) -> str:
    """A link with its label; the destination is printed after the label when the label does not show it,
    because a registry link often shows only the registry's name."""
    label_text = "".join(el.itertext()).strip()
    href = (el.get(XLINK_HREF) or label_text).strip()
    label = _inner(el, marks, refs) or _text(href, marks)
    shown = re.sub(r"^https?://(www\.)?", "", href, flags=re.I).rstrip("/").lower()
    dest = "" if not href or shown in label_text.lower() else f' <span class="dest">[link to: {_text(href, marks)}]</span>'
    if re.match(r"https?://", href, re.I):
        return f'<a href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>{dest}'
    return label + dest


def _element(el: ET.Element, marks: bool, refs: list[str]) -> str:
    """One JATS element as HTML. Text is never dropped: an element this function does not know is printed as
    plain inline text. Reference lists are moved to ``refs`` and printed apart, without marks."""
    tag = _tag(el)
    if not tag or tag in _NO_TEXT_TAGS:
        return ""
    if tag == "ref-list":
        refs.append(f'<div class="j-ref-list">{_inner(el, False, refs)}</div>')
        return ""
    if tag in ("ext-link", "uri", "self-uri"):
        return _link(el, marks, refs)
    if tag == "break":
        return "<br>"
    inner = _inner(el, marks, refs)
    if tag in ("td", "th"):
        spans = "".join(f' {name}="{el.get(name)}"' for name in ("colspan", "rowspan") if (el.get(name) or "").isdigit())
        return f"<{tag}{spans}>{inner}</{tag}>"
    if tag in _HTML_TAGS:
        return f"<{_HTML_TAGS[tag]}>{inner}</{_HTML_TAGS[tag]}>"
    if tag == "label":
        return f'<span class="j-label">{inner}</span> '
    if tag == "meta-name":
        return f"<b>{inner}:</b> "
    if tag == "kwd":
        return f'<span class="j-kwd">{inner}</span>'
    if tag in _BLOCK_TAGS:
        return f'<div class="j-{tag}">{inner}</div>'
    return f"<span>{inner}</span>"


def _has_text(fragment: str) -> bool:
    return bool(re.sub(r"<[^>]+>", "", fragment).strip())


def _part(heading: str, fragment: str) -> str:
    return f'<section class="part"><h3>{heading}</h3>{fragment}</section>' if _has_text(fragment) else ""


def article_html(xml_text: str, highlights: bool = True) -> dict:
    """The article's text as HTML, in the order of the article: abstract, notes on the first page, main text,
    figures and tables, what follows the main text, attached documents, and the reference list (closed, unmarked).
    Raises ValueError when the text is not a JATS article."""
    try:
        root = ET.fromstring(xml_text)
    except (ET.ParseError, TypeError) as exc:
        raise ValueError(f"not readable XML: {exc}") from exc
    if _tag(root) != "article":
        raise ValueError("not a JATS article")
    refs: list[str] = []
    front = _kid(root, "front")
    meta = _kid(front, "article-meta")
    title_el = _kid(_kid(meta, "title-group"), "article-title")
    journal = next(("".join(el.itertext()).strip() for el in (front.iter() if front is not None else [])
                    if _tag(el) == "journal-title"), "")
    abstracts = "".join(_element(el, highlights, refs) for name in ("abstract", "trans-abstract") for el in _kids(meta, name))
    first_page = "".join(_element(el, highlights, refs) for el in (meta if meta is not None else [])
                         if _tag(el) not in _FRONT_SKIP)
    first_page += "".join(_element(el, highlights, refs) for el in _kids(front, "notes"))
    body = "".join(_inner(el, highlights, refs) for el in _kids(root, "body"))
    floats = "".join(_inner(el, highlights, refs) for el in _kids(root, "floats-group"))
    back = "".join(_inner(el, highlights, refs) for el in _kids(root, "back"))
    attached = "".join(_element(el, highlights, refs) for name in ("sub-article", "response") for el in _kids(root, name))
    parts = [
        f"<h2>{_inner(title_el, False, refs)}</h2>" if title_el is not None else "",
        _part("Abstract", abstracts),
        _part("Notes on the first page", first_page),
        _part("Main text", body),
        _part("Figures and tables", floats),
        _part("After the main text", back),
        _part("Attached documents", attached),
    ]
    if any(_has_text(ref) for ref in refs):
        parts.append('<details class="part refs"><summary>Reference list. Identifiers in the reference list do '
                     f'not count; nothing is marked here.</summary>{"".join(refs)}</details>')
    return {"html": "".join(parts), "journal": journal}


def load_xml(pmcid: str, xml_dir: Path, session: requests.Session | None = None, fetch: bool = True) -> str | None:
    """The article's full-text XML from <xml_dir>/<PMCID>.xml, or from Europe PMC (then saved there)."""
    if not re.fullmatch(r"PMC\d+", pmcid or ""):
        return None
    path = xml_dir / f"{pmcid}.xml"
    if path.exists():
        return path.read_text(encoding="utf-8")
    if not fetch:
        return None
    session = session or requests.Session()
    for attempt in range(4):
        try:
            resp = session.get(EUROPEPMC_FULLTEXT.format(pmcid=pmcid), timeout=40)
        except requests.RequestException:
            time.sleep(2 + 3 * attempt)
            continue
        if resp.status_code == 200:
            resp.encoding = resp.encoding or "utf-8"
            xml_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(resp.text, encoding="utf-8")
            time.sleep(0.1)
            return resp.text
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(5 + 3 * attempt)
            continue
        return None
    return None


def read_sheet(path: Path) -> pd.DataFrame:
    """A rater's sheet, every cell as written. A file with any other columns is refused, so the key (which holds
    the rules' output) can never be turned into a page."""
    sheet = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(sheet.columns) != SHEET_COLUMNS:
        raise ValueError(f"{path.name} is not a rater's sheet: its columns are {list(sheet.columns)}, "
                         f"a rater's sheet has {SHEET_COLUMNS}")
    if sheet.id.duplicated().any() or (sheet.id == "").any():
        raise ValueError(f"{path.name}: every row needs its own id")
    return sheet


def build_page(sheet: pd.DataFrame, xml_by_pmcid: dict[str, str | None], file_name: str, highlights: bool = True) -> tuple[str, list[str]]:
    """The page as one HTML string, and the ids of the articles whose full text could not be shown."""
    articles, missing = [], []
    for row in sheet.to_dict("records"):
        text = {"html": "", "journal": ""}
        try:
            text = article_html(xml_by_pmcid.get(row["das_pmcid"]) or "", highlights)
        except ValueError:
            missing.append(row["id"])
        articles.append({"id": row["id"], "sheet": row, "journal": text["journal"], "html": text["html"]})
    sample = hashlib.sha1("\n".join(f"{a['id']}|{a['sheet']['das_pmcid']}" for a in articles).encode()).hexdigest()[:10]
    data = {"file": file_name, "sample": sample, "columns": SHEET_COLUMNS, "answers": ANSWER_COLUMNS,
            "highlights": highlights, "definitions": DEFINITIONS, "articles": articles}
    # "<" is written as < so that no text of an article can close the script element that holds the data
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    page = TEMPLATE.read_text(encoding="utf-8")
    return page.replace("__FILE__", html.escape(file_name)).replace("__DATA__", payload), missing


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--sheet", type=Path, required=True, help="a rater's sheet (validation_rater1.csv or validation_rater2.csv)")
    ap.add_argument("--out", type=Path, help="the page to write (default: the sheet's name with .html)")
    ap.add_argument("--xml-dir", type=Path, help="where the full texts are kept (default: fulltext_xml/ next to the sheet)")
    ap.add_argument("--no-highlights", action="store_true", help="do not mark the search words")
    ap.add_argument("--no-fetch", action="store_true", help="use only the full texts already in --xml-dir")
    args = ap.parse_args()
    sheet = read_sheet(args.sheet)
    xml_dir = args.xml_dir or args.sheet.parent / "fulltext_xml"
    session = requests.Session()
    xml = {pmcid: load_xml(pmcid, xml_dir, session, fetch=not args.no_fetch) for pmcid in sheet.das_pmcid.unique()}
    page, missing = build_page(sheet, xml, args.sheet.name, highlights=not args.no_highlights)
    out = args.out or args.sheet.with_suffix(".html")
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out}: {len(sheet)} articles, {len(missing)} without full text on the page"
          + (f" ({', '.join(missing[:10])}{' ...' if len(missing) > 10 else ''})" if missing else ""))


if __name__ == "__main__":
    main()
