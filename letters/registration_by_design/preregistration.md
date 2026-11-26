# OSF Preregistration: registration by study design

Laid out in the order of the OSF Preregistration form; each heading is a field. Draft of 26 November 2026.

## Study information

**Title.** Registration of trials and of other research in stroke, neurology, neuroscience and cardiology, 2015–2025: a cross-sectional meta-research study

**Authors.** Sebastian Fridman (Western University, London, Canada); second rater to be named.

**Description.** The International Committee of Medical Journal Editors (ICMJE) has required registration of clinical trials since 2005. For other designs it encourages registration but does not require it. Across biomedicine, a registered protocol was found in 67% of clinical trials and 3% of other research (Serghiou 2021, doi:10.1371/journal.pbio.3001107). No estimate exists for stroke or its neighbouring fields, by year, or verified in the full text.

Research questions:
- RQ1: In each field, what proportion of trial reports, and of human primary research other than trials, state the study's own registration?
- RQ2: How did these proportions change from 2015 to 2025?
- RQ3: Which of the journals that publish most stroke research offer a route for preregistering non-trial studies?
- RQ4 (secondary): Among trials registered on ClinicalTrials.gov, what proportion were registered no later than the month enrolment started?

**Hypotheses.**
- H1: In each field, registration is stated less often in other human primary research than in trials. The difference in proportions (trials minus other) is above zero in 2022–2025.
- H2: The gap persists across 2015–2025. This is estimated, not tested: the trend is reported for each design.

## Design plan

**Study type.** Observational study (cross-sectional meta-research of published articles).

**Blinding.** No blinding is involved in the main study.

**Is there any additional blinding in this study?** In the validation substudy, the two raters work independently and do not see the classifier's output or each other's ratings.

**Study design.** Cross-sectional analysis of an existing bibliographic corpus in four fields: stroke, neurology, neuroscience and cardiology. Each article is classified by study design, and the outcome is whether it states its own registration. There is no intervention.

**Randomization.** None. The validation samples are drawn at random with a fixed seed (2026).

## Sampling plan

**Existing data.** Registration following analysis of the data.

**Explanation of existing data.** The corpus already exists: the Stroke Open-Science Benchmark run of 13 October 2026 (github.com/Friseeb/stroke_open_science). Before registration, the authors had seen:
- abstract-level registration by design (trials vs all other papers) for all four fields, on the public dashboard;
- for stroke only, full-text registration read with a preliminary version of the rule: all 1,605 audited trials, 400 sampled other studies and 157 systematic reviews;
- an exploratory policy check of 14 stroke and neurology journals.

PubMed publication-type lists used to classify study design were downloaded on 19 November 2026. They classify papers and contain no outcome. No full-text result has been seen for neurology, neuroscience or cardiology. The final full-text rule has not been run on any field. The re-reading of all full texts, the ClinicalTrials.gov lookups, the journal audit and every analysis below will be run after registration.

**Data collection procedures.**
- Corpus: OpenAlex journal articles and reviews with a DOI, published 2015–2025, retrieved by title terms:
  - stroke: stroke, ischemic stroke, hemorrhagic stroke, transient ischemic attack, cerebrovascular accident, cerebral infarction;
  - neurology: neurology, neurological disorder, epilepsy, movement disorder, multiple sclerosis;
  - neuroscience: neuroscience, brain, neural, synaptic, neuroimaging;
  - cardiology: cardiology, cardiovascular, myocardial infarction, heart failure, atrial fibrillation.
- Full-text sample: every article in the benchmark's Europe PMC audit, a deterministic sample of up to 1,500 open-access full texts per field and year. Each is read again from Europe PMC with the final rule (code version ea8ab04).
- Trial registration dates: from the ClinicalTrials.gov API.
- Journal policies: from each journal's author instructions, saved to the Wayback Machine on the day of access.
- Collection code: `letters/registration_by_design/collect.py`, commit 02ece3e.

**Sample size.**

| Field | Articles | Audited open-access full texts |
|---|---|---|
| Stroke | 140,281 | 16,362 |
| Neurology | 129,644 | 16,035 |
| Neuroscience | 509,973 | 16,365 |
| Cardiology | 312,703 | 16,443 |

**Sample size rationale.** Fixed by the available data; no power calculation. Expected 95% interval half-widths in 2022–2025 are about ±4 percentage points for trials and under ±1 for other research in each field.

**Stopping rule.** Not applicable (fixed corpus).

## Variables

**Manipulated variables.** None.

**Measured variables.**

*Study design* (code version ea8ab04). Each article gets one class, in this order of precedence:
1. trial: interventional trial reports, protocols and secondary analyses;
2. systematic review or meta-analysis;
3. case report;
4. animal study;
5. correspondence: letters, editorials and comments;
6. narrative review;
7. other human primary research: the main comparison group.

Each class is PubMed's publication type or MeSH (one query per field, design and year on the field's title terms) united with a title rule and, for trials, an abstract rule. Registry numbers are not used, so registration cannot determine design.

*Primary outcome.* The open-access full text states the study's own registration: a registry identifier with a registration cue within 250 characters before it or 80 after, outside the reference list.
- Identifiers: ClinicalTrials.gov, ISRCTN, ChiCTR, ANZCTR, CTRI, IRCT, UMIN, DRKS, jRCT, CRIS (KCT), TCTR, PACTR, EudraCT and EU CT, NTR/NL, SLCTR, ReBEC, PROSPERO, INPLASY, Research Registry, OSF, AsPredicted, preclinicaltrials.eu and the Animal Study Registry.
- Cue words: registered, registration, registry, identifier, clinicaltrials.gov, PROSPERO, preregistered.

*Secondary outcomes.*
1. A registry identifier in the title or abstract (the benchmark's abstract rule), for articles with an abstract.
2. For trials stating a registration, the registry named.
3. For trials whose first stated identifier is an NCT number: registered in or before the month of the study start date (ClinicalTrials.gov first submitted date vs start date).

*Journal policy (RQ3).*
- Journal set: the 20 journals with the most stroke articles in the corpus, plus, if not already included, Stroke, International Journal of Stroke, European Stroke Journal, Journal of Stroke and Cerebrovascular Diseases, Stroke and Vascular Neurology, Journal of Stroke, Cerebrovascular Diseases, Translational Stroke Research, Journal of Cerebral Blood Flow and Metabolism, Neurology, JAMA Neurology, Lancet Neurology, Annals of Neurology and Frontiers in Neurology.
- Items coded:
  - offers Registered Reports;
  - accepts protocols of non-trial studies;
  - requires registration of observational studies;
  - mentions preregistration of non-trial studies.

**Indices.** None; outcomes are proportions.

## Analysis plan

**Statistical models.** Code: `letters/registration_by_design/analysis.py`, commit 02ece3e.
1. **Rates.** Proportions with Wilson 95% intervals, by field, design and period. Primary period 2022–2025; secondary 2015–2025.
2. **Primary comparison.** In each field, trials minus other human primary research, with Newcombe hybrid-score 95% intervals: full text, 2022–2025.
3. **Trend.** Logistic regression of the outcome on publication year, separately for trials and for other human primary research in each field, reported as the odds ratio per year with a 95% interval.
4. **RQ3 and RQ4.** Registries used by trials, prospective registration, and journal policies as counts and proportions with Wilson intervals.
5. **Validation.** Two raters, working independently and blinded to the classifier output:
   - Trial classifier: 200 stroke articles, 100 classified as trials and 100 not, rated from title, abstract and full text where needed.
   - Full-text rule: 100 audited articles across the four fields, 50 flagged and 50 not.
   - Reference definitions. A trial is a prospective study in which the investigators assign an intervention, including protocols and secondary analyses of trial data. A stated registration is the article naming its own registry entry anywhere except the references.
   - Report: sensitivity, specificity and predictive values, weighted back to the population by the sampling fractions, with 95% intervals; Cohen's kappa between raters. Disagreements are resolved by discussion.

**Transformations.** None.

**Inference criteria.** H1 is supported in a field when the lower limit of the 95% interval for the difference is above zero. No p-values; no adjustment for multiple comparisons, because the study is descriptive and each field is reported separately.

**Data exclusion.** Articles outside 2015–2025 or outside the benchmark's article corpus (journal articles and reviews with a DOI and OpenAlex metadata) are excluded. Full texts that Europe PMC no longer returns are excluded from the full-text outcome and counted in the supplement.

**Missing data.** Articles without an abstract (under 50 characters) are excluded from the abstract outcome. Trials whose ClinicalTrials.gov record lacks a first submitted date or a start date are excluded from RQ4. Missing study-design information does not arise: every article gets a class.

**Exploratory analysis.**
- Sensitivity analyses:
  - trials limited to PubMed-typed trials;
  - trials without secondary analyses;
  - rates weighted by each year's number of articles, because the audit draws equal numbers per year;
  - neuroscience without the records retrieved only by the term "neural".
- Any other analysis will be labelled exploratory.

## Other

**Other.**
- Data and code: GitHub (branch letter/registration-by-design; commits ea8ab04 and 02ece3e), archived on Zenodo with a DOI at submission. Per-article design classes and outcomes will be shared as CSV.
- Deviations from this plan will be reported in the supplement.
- Funding: none.
- Competing interests: none.
