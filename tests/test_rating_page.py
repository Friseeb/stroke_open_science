"""The hand check's reading page, on invented articles; no study data, no network, no browser."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

FOLDER = Path(__file__).resolve().parents[1] / "letters" / "registration_by_design"


def load(name):
    spec = importlib.util.spec_from_file_location(f"registration_{name}", FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


page = load("rating_page")
analysis = load("analysis")

ARTICLE = """<article xmlns:xlink="http://www.w3.org/1999/xlink">
<front>
  <journal-meta><journal-title-group><journal-title>Invented Journal of Stroke</journal-title></journal-title-group></journal-meta>
  <article-meta>
    <article-id pub-id-type="doi">10.1234/invented.1</article-id>
    <title-group><article-title>Early mobilisation after stroke: a randomised trial</article-title></title-group>
    <contrib-group><contrib><name><surname>Registrar</surname></name></contrib></contrib-group>
    <author-notes><fn><p>Trial registration: ISRCTN12345678.</p></fn></author-notes>
    <abstract><sec><title>Methods</title><p>Patients were randomly assigned. A &lt;b&gt; B &amp; C.</p></sec></abstract>
    <custom-meta-group><custom-meta><meta-name>Registry</meta-name><meta-value>UMIN000012345</meta-value></custom-meta></custom-meta-group>
  </article-meta>
</front>
<body>
  <sec><title>Methods</title>
    <p>The protocol was registered at <ext-link xlink:href="https://clinicaltrials.gov/ct2/show/NCT01234567">ClinicalTrials.gov</ext-link>
       before enrolment<xref ref-type="bibr">1</xref>. Aluminium was not used<list><list-item><p>one item</p></list-item></list></p>
    <p>See <ext-link xlink:href="javascript:alert(1)">this page</ext-link> and <uri>https://osf.io/abcde</uri>.</p>
    <table-wrap><label>Table 1</label><table><tr><td colspan="2" onclick="x">cell</td></tr></table></table-wrap>
    <unknown-element>text in an element nobody listed</unknown-element>
  </sec>
</body>
<back>
  <notes><p>This analysis was preregistered.</p></notes>
  <ref-list><title>References</title><ref><mixed-citation>Another trial, NCT99999999, registered elsewhere.</mixed-citation></ref></ref-list>
</back>
</article>"""


def marked(fragment):
    return re.findall(r"<mark>(.*?)</mark>", fragment)


def filled_sheet(n=3):
    rows = [{"id": f"V{i + 1:03d}", "field": "stroke", "das_pmcid": f"PMC{i + 1}", "doi": f"10.1234/invented.{i + 1}",
             "year": "2021", "title": f'Title {i + 1}, with a comma and a "quote"', "url": f"https://europepmc.org/article/PMC/PMC{i + 1}",
             "is_trial": "", "registration_stated": "", "registry_id": "", "original_human": "", "notes": ""} for i in range(n)]
    return pd.DataFrame(rows, columns=page.SHEET_COLUMNS)


def test_the_page_reads_the_columns_the_analysis_writes(tmp_path):
    rows = [{"field": field, "study_design": design, "ft_reg": flag, "audited": True, "das_pmcid": f"PMC{len(field)}{design}{int(flag)}{i}",
             "doi": f"10.1/{field}.{design}.{int(flag)}.{i}", "year": 2020, "title": "t", "registry_ids": [], "is_trial": design == "trial"}
            for field in analysis.FIELDS for design in ("trial", "other") for flag in (True, False) for i in range(13)]
    analysis.validation_sheets(pd.DataFrame(rows), tmp_path)
    sheet = page.read_sheet(tmp_path / "validation_rater1.csv")
    assert list(sheet.columns) == page.SHEET_COLUMNS and len(sheet) == 200
    assert set(analysis.RATED) | {"registry_id", "notes"} == set(page.ANSWER_COLUMNS)


def test_the_key_cannot_be_turned_into_a_page(tmp_path):
    key = filled_sheet().assign(study_design="trial", ft_reg=True, registry_ids="NCT01234567")
    key.to_csv(tmp_path / "validation_KEY.csv", index=False)
    with pytest.raises(ValueError, match="not a rater's sheet"):
        page.read_sheet(tmp_path / "validation_KEY.csv")
    filled_sheet().drop(columns="notes").to_csv(tmp_path / "short.csv", index=False)
    with pytest.raises(ValueError, match="not a rater's sheet"):
        page.read_sheet(tmp_path / "short.csv")


def test_the_page_script_takes_nothing_from_the_pipeline_or_the_analysis():
    source = (FOLDER / "rating_page.py").read_text()
    imports = re.findall(r"^\s*(?:import|from)\s+([\w.]+)", source, flags=re.M)
    assert not {"search_stroke_dois", "analysis", "collect"} & {name.split(".")[0] for name in imports}


def test_every_part_of_the_article_is_on_the_page_and_the_reference_list_stands_apart():
    out = page.article_html(ARTICLE)
    text, refs = re.sub("</?mark>", "", out["html"]).split('<details class="part refs">')
    assert out["journal"] == "Invented Journal of Stroke"
    for words in ("Early mobilisation after stroke", "Patients were randomly assigned", "ISRCTN12345678", "UMIN000012345",
                  "before enrolment", "one item", "cell", "text in an element nobody listed", "This analysis was preregistered"):
        assert words in text
    for heading in ("Abstract", "Notes on the first page", "Main text", "After the main text"):
        assert f"<h3>{heading}</h3>" in text
    assert "Registrar" not in out["html"] and "10.1234/invented.1" not in out["html"]      # names and identifiers of the record
    assert "NCT99999999" in refs and "NCT99999999" not in text
    assert "<mark>" not in out["html"].split('<details class="part refs">')[1]


def test_marks_are_the_search_words_and_nothing_else():
    text = page.article_html(ARTICLE)["html"]
    assert marked(text) == ["registration", "ISRCTN12345678", "Registry", "UMIN000012345", "registered", "ClinicalTrials.gov",
                            "clinicaltrials.gov", "NCT01234567", "osf.io", "preregistered"]
    words = "Registered in PROSPERO (CRD42020123456), ChiCTR-IOR-17013487, jRCTs031180001, EudraCT 2015-001234-56, " \
            "ACTRN12616000000000, the Open Science Framework, OSF and a stroke registry."
    assert marked(page._text(words, True)) == ["Registered", "PROSPERO", "CRD42020123456", "ChiCTR-IOR-17013487", "jRCTs031180001",
                                               "EudraCT 2015-001234-56", "ACTRN12616000000000", "Open Science Framework", "OSF",
                                               "registry"]
    assert marked(page._text("CTRI/2018/01/011234; OSF (2019); UMIN-CTR: UMIN 000012345", True)) == [
        "CTRI/2018/01/011234", "OSF", "UMIN-CTR", "UMIN 000012345"]
    assert marked(page._text("Aluminium, luminal narrowing, a control group and the UMINO score.", True)) == []
    assert "<mark>" not in page.article_html(ARTICLE, highlights=False)["html"]


def test_a_link_shows_where_it_leads_when_its_label_does_not():
    text = page.article_html(ARTICLE)["html"]
    assert 'href="https://clinicaltrials.gov/ct2/show/NCT01234567"' in text
    assert '[link to: https://<mark>clinicaltrials.gov</mark>/ct2/show/<mark>NCT01234567</mark>]' in text
    assert text.count("[link to:") == 2                      # the registry link and the refused one; the bare address shows itself
    assert '<a href="https://osf.io/abcde"' in text


def test_article_text_cannot_bring_markup_or_scripts_into_the_page():
    text = page.article_html(ARTICLE)["html"]
    assert "A &lt;b&gt; B &amp; C." in text
    assert 'href="javascript' not in text and "onclick" not in text and '<td colspan="2">cell</td>' in text
    built, _ = page.build_page(filled_sheet(1), {"PMC1": ARTICLE.replace("one item", "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;")}, "validation_rater1.csv")
    payload = built.split('<script id="data" type="application/json">')[1].split("</script>")[0]
    assert "<" not in payload
    assert "&lt;/script&gt;&lt;script&gt;alert(1)" in json.loads(payload)["articles"][0]["html"]


def test_the_page_holds_the_sheet_the_text_and_the_plans_definitions():
    sheet = filled_sheet()
    built, missing = page.build_page(sheet, {"PMC1": ARTICLE, "PMC2": "<html>not an article</html>"}, "validation_rater2.csv")
    data = json.loads(built.split('<script id="data" type="application/json">')[1].split("</script>")[0])
    assert missing == ["V002", "V003"]                       # one is not an article, one has no file
    assert [a["id"] for a in data["articles"]] == ["V001", "V002", "V003"]
    assert data["articles"][1]["html"] == "" and "Patients were randomly assigned" in data["articles"][0]["html"]
    assert data["columns"] == page.SHEET_COLUMNS and data["file"] == "validation_rater2.csv"
    assert all(set(a["sheet"]) == set(page.SHEET_COLUMNS) for a in data["articles"])
    assert "<title>Hand check: validation_rater2.csv</title>" in built and "__DATA__" not in built
    plan = (FOLDER / "preregistration.md").read_text()
    for _, definition in page.DEFINITIONS:
        assert definition in plan


def test_a_saved_full_text_is_read_from_the_folder_and_nothing_is_fetched(tmp_path):
    (tmp_path / "PMC1.xml").write_text(ARTICLE, encoding="utf-8")
    assert page.load_xml("PMC1", tmp_path, fetch=False) == ARTICLE
    assert page.load_xml("PMC2", tmp_path, fetch=False) is None
    assert page.load_xml("../PMC1", tmp_path, fetch=False) is None


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_downloaded_file_is_one_the_analysis_reads(tmp_path):
    """The page's own code writes the ratings file; the analysis's own code reads it."""
    template = (FOLDER / "rating_page_template.html").read_text()
    pure = template.split("/* pure:start */")[1].split("/* pure:end */")[0]
    sheet = filled_sheet()
    articles = [{"id": row["id"], "sheet": row} for row in sheet.to_dict("records")]
    answers = {"V001": {"is_trial": "yes", "registration_stated": "yes", "registry_id": "NCT01234567; ISRCTN12345678",
                        "original_human": "yes", "notes": 'two lines\nand a "quote", a comma'},
               "V002": {"is_trial": "no", "registration_stated": "no", "registry_id": "", "original_human": "no", "notes": ""},
               "V003": {"is_trial": "no", "registration_stated": "yes", "registry_id": "0001234", "original_human": "yes", "notes": ""}}
    script = pure + f"""
const articles = {json.dumps(articles)}, answers = {json.dumps(answers)};
const csv = toCsv({json.dumps(page.SHEET_COLUMNS)}, sheetRows(articles, answers, {json.dumps(page.ANSWER_COLUMNS)}));
const back = parseCsv(csv);
if (back.length !== 3 || back[0].notes !== answers.V001.notes || back[0].title !== articles[0].sheet.title) throw new Error('round trip');
if (yesNo(' Yes ') !== 'yes' || yesNo('N') !== 'no' || yesNo('maybe') !== '' || isRated(answers.V002) !== true || isRated({{is_trial: 'yes'}})) throw new Error('answers');
process.stdout.write(csv);
"""
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    path = tmp_path / "validation_rater1.csv"
    path.write_text(out, encoding="utf-8")
    written = page.read_sheet(path)
    assert written.drop(columns=page.ANSWER_COLUMNS).equals(sheet.drop(columns=page.ANSWER_COLUMNS))
    assert analysis._answers(path).to_dict("index") == {
        "V001": {"is_trial": True, "registration_stated": True, "original_human": True},
        "V002": {"is_trial": False, "registration_stated": False, "original_human": False},
        "V003": {"is_trial": False, "registration_stated": True, "original_human": True}}
    typed = analysis._recorded_identifiers(path, pd.Index(["V001", "V002", "V003"]))
    assert typed.tolist() == ["NCT01234567; ISRCTN12345678", "", "0001234"]
    # an unfinished file is refused by the analysis, as a hand-filled sheet would be
    unfinished = subprocess.run(["node", "-e", pure + f"process.stdout.write(toCsv({json.dumps(page.SHEET_COLUMNS)}, "
                                 f"sheetRows({json.dumps(articles)}, {{}}, {json.dumps(page.ANSWER_COLUMNS)})));"],
                                capture_output=True, text=True, check=True).stdout
    path.write_text(unfinished, encoding="utf-8")
    with pytest.raises(ValueError, match="blank or not yes/no"):
        analysis._answers(path)
