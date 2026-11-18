# Registration of trials and of other research in stroke, neurology, neuroscience and cardiology, 2015–2025

Preregistration for OSF (OSF Preregistration template). Draft of 18 November 2026.
Authors: Sebastian Fridman (Western University); second rater to be named.

## 1. Study information

**Background.** The International Committee of Medical Journal Editors (ICMJE) has required registration of clinical trials since 2005. For other designs it "encourages" registration but does not require it. Across biomedicine, a registered protocol was found in 67% of clinical trials and 3% of other research (Serghiou 2021, doi:10.1371/journal.pbio.3001107). No estimate exists for stroke or its neighbouring fields, by year, or verified in the full text.

**Research questions.**
1. RQ1: In each field, what proportion of trial reports, and of human primary research other than trials, state the study's own registration?
2. RQ2: How did these proportions change from 2015 to 2025?
3. RQ3: Which of the journals that publish most stroke research offer a route for preregistering non-trial studies?
4. RQ4 (secondary): Among trials registered on ClinicalTrials.gov, what proportion were registered no later than the month enrolment started?

**Hypotheses.**
- H1: In each field, registration is stated less often in other human primary research than in trials (difference in proportions above zero, 2022–2025).
- H2: The gap persists across 2015–2025. This is estimated, not tested: we report the trend for each design.

## 2. Design

Cross-sectional meta-research study of an existing bibliographic corpus. There is no intervention, randomisation or blinding, except that raters in the validation substudy are blinded to the classifier output.

## 3. Sampling plan

**Data.** The Stroke Open-Science Benchmark run of 13 October 2026 (github.com/Friseeb/stroke_open_science; outputs in Friseeb/stroke_open_science_outputs).
- OpenAlex journal articles and reviews with a DOI, published 2015–2025, retrieved by title terms: stroke 140,281; neurology 129,644; neuroscience 509,973; cardiology 312,703.
- The full-text sample is every article in the benchmark's Europe PMC audit: a deterministic sample of up to 1,500 open-access full texts per field and year, 65,205 in total (stroke 16,362; neurology 16,035; neuroscience 16,365; cardiology 16,443).

**Existing data and what the authors have seen (before registration).**
- Abstract-level registration by design (trial vs all other papers) for all four fields, from the public dashboard.
- Full-text registration for stroke, read with a preliminary version of the rule: all 1,605 audited stroke trials, 400 sampled other studies and 157 systematic reviews.
- An exploratory policy check of 14 stroke and neurology journals.

No full-text registration result has been seen for neurology, neuroscience or cardiology. The final rule, the re-reading of all 65,205 full texts, and every analysis below will be run after registration.

**Sample size.** Fixed by the available data; no power calculation. Expected 95% interval half-widths for 2022–2025 are about ±4 percentage points for trials and under ±1 for other research in each field.

## 4. Variables

**Study design.** Code version ea8ab04, `apply_study_design_flags`. Each article is assigned one class, in this order of precedence:
1. trial: interventional trial reports, protocols and secondary analyses;
2. systematic review or meta-analysis;
3. case report;
4. animal study;
5. correspondence (letters, editorials, comments);
6. narrative review;
7. other human primary research.

Each class is defined as PubMed's publication type or MeSH (one query per field, design and year on the field's title terms) united with a title rule (and, for trials, an abstract rule). Registry numbers are not used, so registration cannot predict design. The main comparison group is class 7, "other human primary research".

**Primary outcome.** The open-access full text states the study's own registration: a registry identifier with a registration cue within 250 characters before it or 80 after, outside the reference list.
- Identifiers: ClinicalTrials.gov, ISRCTN, ChiCTR, ANZCTR, CTRI, IRCT, UMIN, DRKS, jRCT, CRIS (KCT), TCTR, PACTR, EudraCT and EU CT, NTR/NL, SLCTR, ReBEC, PROSPERO, INPLASY, Research Registry, OSF, AsPredicted, preclinicaltrials.eu and the Animal Study Registry.
- Cue words: registered, registration, registry, identifier, clinicaltrials.gov, PROSPERO, preregistered.
- Code version ea8ab04, `fulltext_states_registration`.

**Secondary outcomes.**
1. A registry identifier in the title or abstract (the benchmark's abstract rule), for all articles with an abstract.
2. For trials stating a registration, the registry named.
3. For trials whose first stated identifier is an NCT number, prospective registration: ClinicalTrials.gov's first submitted date in or before the month of the study start date.

**Journal policy (RQ3).**
- Journal set: the 20 journals with the most stroke articles in the corpus (2015–2025), plus these stroke and general neurology journals if not already included: Stroke, International Journal of Stroke, European Stroke Journal, Journal of Stroke and Cerebrovascular Diseases, Stroke and Vascular Neurology, Journal of Stroke, Cerebrovascular Diseases, Translational Stroke Research, Journal of Cerebral Blood Flow and Metabolism, Neurology, JAMA Neurology, Lancet Neurology, Annals of Neurology and Frontiers in Neurology.
- Items coded from the author instructions, each with the URL and an archived copy:
  - offers Registered Reports;
  - accepts protocols of non-trial studies;
  - requires registration of observational studies;
  - mentions preregistration of non-trial studies.

## 5. Analysis plan

Code version 02ece3e, `letters/registration_by_design/analysis.py`.

1. **Rates.** Proportions with Wilson 95% intervals, by field, design and period. Primary period 2022–2025; secondary 2015–2025.
2. **Primary comparison.** In each field, trials minus other human primary research, with Newcombe hybrid-score 95% intervals: full text, 2022–2025. H1 is supported in a field if the lower limit is above zero. No pooling across fields and no multiplicity adjustment; the study is descriptive.
3. **Trend.** Logistic regression of the outcome on publication year, separately for trials and for other human primary research in each field, reported as the odds ratio per year with a 95% interval.
4. **Registries used by trials, and prospective registration (RQ4).** Proportions with Wilson intervals.
5. **Sensitivity analyses.**
   - trials limited to PubMed-typed trials;
   - trials without secondary analyses;
   - rates weighted by each year's number of articles, because the audit draws equal numbers per year;
   - neuroscience without the records retrieved only by the term "neural";
   - the abstract-level outcome.
6. **Validation.** Two raters, working independently and blinded to the classifier output:
   - Trial classifier: 200 stroke articles, 100 classified as trials and 100 not, rated from title, abstract and full text where needed.
   - Full-text rule: 100 audited articles across the four fields, 50 flagged and 50 not.
   - Reference definitions. A trial is a prospective study in which the investigators assign an intervention, including protocols and secondary analyses of trial data. A stated registration is the article naming its own registry entry anywhere except the references.
   - Report: sensitivity, specificity and predictive values, weighted back to the population by the sampling fractions, with 95% intervals; Cohen's kappa between raters. Disagreements are resolved by discussion.

Any analysis not listed here will be labelled exploratory. Deviations will be reported in the supplement.

## 6. Other

- Data and code: the GitHub repository above (branch letter/registration-by-design; commits ea8ab04 and 02ece3e), archived on Zenodo with a DOI at submission. Per-article design classes and outcomes will be shared as CSV.
- Funding: none.
- Competing interests: none.
