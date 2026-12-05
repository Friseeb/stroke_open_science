# OSF Preregistration: registration by study design

Laid out in the order of the OSF Preregistration form; each heading is a field. Draft of 5 December 2026.

## Study information

**Title.** Registration of trials and of other research in stroke, neurology, neuroscience and cardiology, 2015–2025: a cross-sectional meta-research study

**Authors.** Sebastian Fridman (Western University, London, Canada); second rater to be named.

**Description.** ICMJE member journals have required clinical-trial registration as a condition of publication since 2005; the ICMJE encourages registration of non-trial research but does not require it ([ICMJE recommendations](https://www.icmje.org/recommendations/browse/publishing-and-editorial-issues/clinical-trial-registration.html)). In a manually assessed sample of biomedical research articles, protocol registration was reported in 67% of clinical trials and 3% of the remaining research articles ([Serghiou 2021](https://doi.org/10.1371/journal.pbio.3001107)). This study will estimate registration by field, study design and year using full texts.

Research questions:
- RQ1: In each field, what proportion of trial reports, and of other research articles, state the study's own registration? "Other research articles" are the articles that are not a trial, systematic review, case report, animal study, correspondence or narrative review.
- RQ2: How did these proportions change from 2015 to 2025?
- RQ3: Which of the journals that publish most stroke research offer a route for preregistering non-trial studies?
- RQ4 (secondary): Among trial reports whose first stated registry identifier is an NCT number, what proportion were registered no later than the month enrolment started?

**Hypotheses.**
- H1: In each field, registration is stated less often in other research articles than in trials. The difference in proportions (trials minus other) is above zero in 2022–2025. For stroke this has in effect been observed already (see Existing data), so stroke is a re-estimate with the final rule; neurology, neuroscience and cardiology are the test.
- Expectation (estimated, not tested): the gap is present throughout 2015–2025. The trend is reported for each design.

## Design plan

**Study type.** Observational study (cross-sectional meta-research of published articles).

**Blinding.** No blinding is involved in the main study.

**Is there any additional blinding in this study?** In the hand check, the two raters work independently and do not see the output of either rule or each other's ratings.

**Study design.** Cross-sectional analysis of an existing bibliographic corpus in four fields: stroke, neurology, neuroscience and cardiology. Each article is classified by study design, and the outcome is whether it states its own registration. There is no intervention.

**Randomization.** None. The hand-check sample is drawn at random with a fixed seed (2026).

## Sampling plan

**Existing data.** Authors have observed the data. The prior analyses and observations are disclosed below.

**Explanation of existing data.** The corpus already exists: the Stroke Open-Science Benchmark run of 13 October 2026 (github.com/Friseeb/stroke_open_science). Before registration, the authors had seen:
- abstract-level registration by design (trials vs all other papers) for all four fields, on the public dashboard;
- for stroke only, full-text registration read with a preliminary version of the rule: all 1,605 audited trials, 400 sampled other studies and 157 systematic reviews;
- an exploratory policy check of 14 stroke and neurology journals.

PubMed publication-type lists used to classify study design were downloaded on 19 November 2026 (they cover publication years 2015 to 2026). They classify papers and contain no outcome. No full-text result has been seen for neurology, neuroscience or cardiology. The final full-text rule has not been run on any field. The re-reading of all full texts, the ClinicalTrials.gov lookups, the journal audit and every analysis below will be run after registration.

On 4 December 2026, after a review of this plan and before registration, the two rules were tightened:
- Full-text rule: it no longer counts Dutch ethics-committee numbers, or OSF links without a cue about preregistration. The change was tested on invented sentences only; no full text was read.
- Trial rule: it no longer counts "trial" as one repetition of an experiment (single-trial, trial-by-trial), phases that are not trial phases, or a randomised order of stimuli or tests. The change was checked on titles and abstracts only, in an earlier local copy of the corpus (files of 11 October 2026, 119,000 to 128,000 articles per field). It moved 24 of 8,287 stroke trials, 22 of 3,912 neurology trials, 52 of 3,186 neuroscience trials and 32 of 5,677 cardiology trials to other research articles. No registration data were read.

Before registration, tests on synthetic data identified implementation errors in identifier ordering, retry handling, denominators and validation outputs. The corrected collection and analysis code is in commit 4d34c10 (see Other). No study collection or outcome analysis was run during these corrections.

**Data collection procedures.**
- Corpus: OpenAlex journal articles and reviews with a DOI, published 2015–2025, retrieved by title terms:
  - stroke: stroke, ischemic stroke, hemorrhagic stroke, transient ischemic attack, cerebrovascular accident, cerebral infarction;
  - neurology: neurology, neurological disorder, epilepsy, movement disorder, multiple sclerosis;
  - neuroscience: neuroscience, brain, neural, synaptic, neuroimaging;
  - cardiology: cardiology, cardiovascular, myocardial infarction, heart failure, atrial fibrillation.
- Full-text sample: every article in the benchmark's Europe PMC audit, a deterministic sample of up to 1,500 open-access full texts per field and year. Each is read again from Europe PMC with the final rule (full-text flags version 3). The primary outcome therefore exists only for open-access articles with full text in Europe PMC, and the results describe those articles.
- Trial registration dates: from the ClinicalTrials.gov API (first submitted date, start date, and whether the start date is actual or estimated).
- Journal policies: from each journal's author instructions and editorial-policy pages, and the publisher's policy page when the journal's instructions link to it, saved to the Wayback Machine on the day of access. SF codes all journals. For every item coded yes, the supporting sentence is quoted in the supplement with the archive link, so the coding can be checked.
- Collection code: `letters/registration_by_design/collect.py` at commit 4d34c10.

**Sample size.**

| Field | Articles | Audited open-access full texts |
|---|---|---|
| Stroke | 140,281 | 16,362 |
| Neurology | 129,644 | 16,035 |
| Neuroscience | 509,973 | 16,365 |
| Cardiology | 312,703 | 16,443 |

Hand check: 200 audited full texts across the four fields.

**Sample size rationale.** Fixed by the available data; no power calculation. Expected 95% interval half-widths in 2022–2025, at a registration rate near 70% in trials: about ±4 to ±5 percentage points for trials in stroke and cardiology, ±6 in neurology and ±9 in neuroscience. These assume about 6,000 audited full texts per field with the corpus's share of trials (about 7%, 6%, 4% and 2%). For other research articles the half-width is under ±1 in each field.

**Stopping rule.** Not applicable (fixed corpus).

## Variables

**Manipulated variables.** None.

**Measured variables.**

*Study design* (rules in `scripts/search_stroke_dois.py` at commit 4d34c10: rule base ea8ab04 with the changes of 4 December 2026). Each article gets one class, in this order of precedence:
1. trial: reports of interventional trials, trial protocols and secondary analyses of trial data;
2. systematic review or meta-analysis;
3. case report;
4. animal study;
5. correspondence: letters, editorials and comments;
6. narrative review;
7. other research articles: every article not in classes 1 to 6; the main comparison group. The class is a residual and is not screened for being original research in humans; the hand check reports the share that is.

Each class is PubMed's publication type or MeSH (one query per field, design and year on the field's title terms) united with a title rule and, for trials, an abstract rule. The text counts as a trial when it says randomised, trial, a trial phase, placebo- or sham-controlled, blinded, participants randomly assigned, or an analysis of data from a trial. It does not count "trial" as one repetition of an experiment (single-trial, trial-by-trial), phases that are not trial phases (sleep phase 2, phase II cardiac rehabilitation), or a randomised order of stimuli or tests. Registry numbers are not used, so registration cannot determine design.

*Primary outcome.* The open-access full text states the study's own registration: a registry identifier with a registration cue within 250 characters before it or 80 after, outside the reference list (full-text flags version 3).
- Identifiers: ClinicalTrials.gov, ISRCTN, ChiCTR, ANZCTR, CTRI, IRCT, UMIN, DRKS, jRCT, CRIS (KCT), TCTR, PACTR, EudraCT and EU CT, NTR/NL, SLCTR, ReBEC, PROSPERO, INPLASY, Research Registry, OSF, AsPredicted, preclinicaltrials.eu and the Animal Study Registry.
- Cue words: registered, registration, registry, register, identifier, clinicaltrials.gov, PROSPERO, preregistered.
- OSF links mostly point to data and code, so an OSF link counts only with a cue about preregistration: preregistered, registered report, or registered / registration in the same clause as OSF.
- Dutch ethics-committee numbers (NL12345.018.16) are not registry numbers and do not count.
- For a secondary analysis of a trial, the parent trial's registration counts as the study's own.
- Known limit: the rule cannot tell a study's own identifier from that of another study named in the text with a cue. The hand check measures how often this happens.

*Secondary outcomes.*
1. Registration signal in the title or abstract (the benchmark's abstract rule), for articles with an abstract: a trial-registry identifier, the words clinicaltrials.gov, EudraCT or PROSPERO, a PROSPERO number, an OSF link, or the wording preregistered, registered report, prospectively registered or registered protocol. It is a wider and less specific signal than the full-text rule.
2. For trials stating a registration, the registry named.
3. For trials whose first stated identifier is an NCT number: registered in or before the month of the study start date (ClinicalTrials.gov first submitted date vs start date). The start date is used as recorded; trials whose start date is marked estimated are kept and their number is reported.

*Journal policy (RQ3).*
- Journal set: the 20 journals with the most stroke articles in the corpus, plus, if not already included, Stroke, International Journal of Stroke, European Stroke Journal, Journal of Stroke and Cerebrovascular Diseases, Stroke and Vascular Neurology, Journal of Stroke, Cerebrovascular Diseases, Translational Stroke Research, Journal of Cerebral Blood Flow and Metabolism, Neurology, JAMA Neurology, Lancet Neurology, Annals of Neurology and Frontiers in Neurology.
- Items coded yes or no:
  - offers Registered Reports: the journal lists Registered Reports as an article type it accepts;
  - accepts protocols of non-trial studies: the journal publishes study protocols and does not limit them to clinical trials;
  - requires registration of observational studies: the instructions say observational studies must be registered (a recommendation is coded no here and yes under the next item);
  - mentions preregistration of non-trial studies: the instructions mention, encourage or recommend registering studies other than clinical trials.
- A requirement that applies only to systematic reviews (PROSPERO) does not count for these items and is noted separately.

**Indices.** None; outcomes are proportions.

## Analysis plan

**Statistical models.** Code: `letters/registration_by_design/analysis.py` at commit 4d34c10.
1. **Rates.** Proportions with Wilson 95% intervals, by field, design and period. Primary period 2022–2025; secondary 2015–2025.
2. **Primary comparison.** In each field, trials minus other research articles, with Newcombe hybrid-score 95% intervals: full text, 2022–2025.
3. **Trend.** Logistic regression of the outcome on publication year, separately for trials and for other research articles in each field, reported as the odds ratio per year with a 95% interval.
4. **RQ3 and RQ4.** Registries used by trials and prospective registration as counts and proportions with Wilson intervals. Journal policies as counts, without intervals, because the journal set is complete and not a sample.
5. **Hand check.** Two raters, working independently and blinded to the output of both rules, read the same 200 audited open-access full texts.
   - Sample: 50 full texts in each of four groups: classified as trial and flagged as registered; trial and not flagged; other research article and flagged; other research article and not flagged. Within each group, 13, 13, 12 and 12 come from stroke, neurology, neuroscience and cardiology. The other design classes are not sampled.
   - Sampling unit: the article within a field. Each field's audited articles form their own lists, so an article retrieved in two fields is in both. The lists are drawn in the order above; an article already drawn from an earlier list is skipped and the next article in the list's random order is taken, so the raters read 200 different articles.
   - Each rater records, for every article: whether it is a trial; whether it states its own registration, and the identifier; whether it is original research in humans.
   - Reference definitions. A trial is a study that prospectively assigns people to a health-related intervention to evaluate its effect on health outcomes (the ICMJE definition), including trial protocols and secondary analyses of trial data. A stated registration is the article naming its own registry entry anywhere except the references; for a secondary analysis, the parent trial's entry counts. Original research in humans has two properties. In humans: the study was done in people or with their data or records; animal and in-vitro studies, and modelling or methods papers without participant data, are not. Original: the authors collected or analysed the data themselves (observational, diagnostic, prognostic and qualitative studies, and analyses of registries or health records, included), or the article is the protocol of such a study; reviews, guidelines and opinion pieces, which summarise or comment on other studies, are not.
   - Reference: the raters' common answer; where they differ, the answer they agree on after discussion.
   - Report, weighted back to the audited trials and other research articles by the sampling weights: sensitivity, specificity and predictive values of the trial rule; the same for the registration rule, overall and separately for trials and for other research articles; the share of other research articles that are original research in humans; Cohen's kappa between the raters for each of the three answers, before discussion.
   - Intervals: 2.5th and 97.5th percentiles of a bootstrap that resamples articles within each sampling group (2,000 resamples, seed 2026). Predictive values are the main accuracy measures; sensitivity and specificity rest on a few articles with large weights and will have wide intervals.

**Transformations.** None.

**Inference criteria.** H1 is supported in a field when the lower limit of the 95% interval for the difference (trials minus other research articles, full text, 2022–2025) is above zero. Stroke is reported the same way but is not a test (see Hypotheses). No p-values; no adjustment for multiple comparisons, because the study is descriptive and each field is reported separately.

**Data exclusion.** Articles outside 2015–2025 or outside the benchmark's article corpus (journal articles and reviews with a DOI and OpenAlex metadata) are excluded. Full texts that Europe PMC no longer returns (not found, or failing to download on three separate days) are excluded from the full-text outcome and counted in the supplement.

**Missing data.** Articles without an abstract (under 50 characters) are excluded from the abstract outcome. Trials whose first NCT identifier has no retrievable ClinicalTrials.gov record (not found, or failing to download on three separate days), lacks a first submitted date or a start date, or lacks month-level date precision are excluded from RQ4 and counted separately. No later NCT identifier is substituted. Missing study-design information does not arise: every article gets a class.

**Exploratory analysis.**
- Sensitivity analyses:
  - trials limited to PubMed-typed trials;
  - trials without secondary analyses;
  - rates weighted by each year's number of articles, for both periods and with 95% intervals, because the audit draws equal numbers per year;
  - neuroscience without the articles whose title contains "neural" and none of the field's other search terms. This is title-based because retrieval was by title and the full query history of each article is not kept;
  - selection: abstract-level rates for trials and other research articles with and without an audited full text, to show how the open-access full texts differ from the rest of the field.
- Any other analysis will be labelled exploratory.

## Other

**Other.**
- Data and code: GitHub (github.com/Friseeb/stroke_open_science, branch letter/registration-by-design). The rules, the collection code, the analysis code and their tests are fixed at commit 4d34c10d2714094ad73572d9bc2c9d2a84741ebe; the tests use synthetic data and no study outcomes. Data and code will be archived on Zenodo with a DOI at submission. Per-article design classes and outcomes will be shared as CSV.
- Deviations from this plan will be reported in the supplement.
- Funding: none.
- Competing interests: none.
