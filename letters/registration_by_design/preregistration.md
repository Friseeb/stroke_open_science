# OSF Preregistration: registration by study design

Laid out in the order of the OSF Preregistration form; each heading is a field. Draft of 14 December 2026.

## Study information

**Title.** Registration of trials and of other research in stroke, neurology, neuroscience and cardiology, 2015–2025: a cross-sectional meta-research study

**Authors.** Sebastian Fridman (Western University, London, Canada); Juan Racosta (second rater of the hand check; will also contribute to the draft and the final text of the letter).

**Description.** ICMJE member journals have required clinical-trial registration as a condition of publication since 2005; the ICMJE encourages registration of non-trial research but does not require it ([ICMJE recommendations](https://www.icmje.org/recommendations/browse/publishing-and-editorial-issues/clinical-trial-registration.html)). In a manually assessed sample of biomedical research articles, protocol registration was reported in 67% of clinical trials and 3% of the remaining research articles ([Serghiou 2021](https://doi.org/10.1371/journal.pbio.3001107)). This study will estimate registration by field, study design, year and the income group of the first author's country, using full texts.

Research questions:
- RQ1: In each field, in what proportion of trial reports, and of other research articles, does the full text state a registration? "Other research articles" are the articles that are not a trial, systematic review, case report, animal study, correspondence or narrative review. The statement is detected by a text rule; a hand check estimates how often it is the study's own registration.
- RQ2: How did these proportions change from 2015 to 2025?
- RQ3: What support do the journals that publish most stroke research give to preregistration and to protocol publication for non-trial studies?
- RQ4 (secondary): Among trial reports whose first stated registry identifier is an NCT number, what proportion were registered by the month the study started?
- RQ5 (secondary): In each field, how do these proportions, and the gap between trials and other research articles, differ by the World Bank income group of the first author's country?
- RQ6 (secondary): For trials and for other research articles, how does the proportion with a registration statement in stroke differ from the proportion in neurology, in neuroscience and in cardiology? Is the gap between trials and other research articles in stroke different from the gap in each of those fields?

**Hypotheses.**
- H1: In each field, a registration statement is found less often in the full text of other research articles than of trials. The difference in proportions (trials minus other) is above zero in 2022–2025. The direction has in effect been observed already (see Existing data): for stroke with a preliminary version of the rule, and for all four fields with a cruder indicator on the public dashboard. H1 is therefore a re-estimate with the final rule in every field, not a blind test; what is new is the size of the gap under the final rule and the hand check.
- Expectation (estimated, not tested): the gap is present throughout 2015–2025. The trend is reported for each design.
- RQ3 to RQ6 are estimated; they have no hypothesis. For RQ6, the public dashboard already shows the four fields side by side (see Existing data).

## Design plan

**Study type.** Observational study (cross-sectional meta-research of published articles).

**Blinding.** No blinding is involved in the main study.

**Is there any additional blinding in this study?** In the hand check, the two raters work independently and do not see the output of either rule or each other's ratings. The rating sheets are drawn before any results table is produced. The rules' output for the sampled articles, and the sizes of the lists they were drawn from, are kept in a separate key file that the raters do not open, and the outcome analysis is run only after both raters have finished. One limit: SF is one of the raters and has seen the output of a preliminary version of the rule for the audited stroke trials (see Existing data), so SF is not fully blind for the 26 stroke trials in the sample. The second rater, JR, joined after this plan was written and has seen the public dashboard only (see Existing data).

**Study design.** Cross-sectional analysis of an existing bibliographic corpus in four fields: stroke, neurology, neuroscience and cardiology. Each article is classified by study design, and the outcome is whether its full text states a registration. There is no intervention.

**Randomization.** None. The hand-check sample is drawn at random with a fixed seed (2026).

## Sampling plan

**Existing data.** Authors have observed the data. The prior analyses and observations are disclosed below.

**Explanation of existing data.** The corpus already exists: the Stroke Open-Science Benchmark run of 13 October 2026 (github.com/Friseeb/stroke_open_science). Before registration, the authors had seen:
- the public dashboard of that run (built 20 October 2026), for all four fields. It shows registration signals in the abstract and a cruder full-text indicator: a registry identifier or clinicaltrials.gov anywhere in the full text of the audited articles, reference list included. Both are shown by publication year and can be filtered by trials versus other studies, by the income group of the first author's country and by institution (the institutions of any author). SF has used these views, including by design and by income group;
- for stroke only, full-text registration read with a preliminary version of the rule used here: all 1,605 audited trials, 400 sampled other studies and 157 systematic reviews;
- an exploratory policy check of 14 stroke and neurology journals.

Of these, the second rater, Juan Racosta (JR), who joined the study in December 2026, has seen only the public dashboard.

PubMed publication-type lists used to classify study design were downloaded on 19 November 2026 (they cover publication years 2015 to 2026). They classify papers and contain no outcome. With the rule used here (a registration statement with a cue, outside the reference list), no full-text result has been seen for neurology, neuroscience or cardiology, and the final version has not been run on any field. The re-reading of all full texts, the ClinicalTrials.gov lookups, the journal audit and every analysis below will be run after registration.

On 4 and 5 December 2026, after three reviews of this plan and before registration, the two rules were corrected:
- Full-text rule: it no longer counts Dutch ethics-committee numbers, or OSF links unless the sentence that holds the link speaks of preregistration and does not negate it (not preregistered). It now reads an identifier that a link names only in its destination. The changes were tested on invented sentences only; no full text was read.
- Trial rule: it no longer counts "trial" as one repetition of an experiment (single-trial, trial-by-trial), phases that are not trial phases, a randomised order of stimuli or tests, Mendelian randomisation, target trial emulations and simulated (in-silico) trials, a secondary analysis whose title names an observational source (a registry, cohort, survey or audit), or the word "trial" in a registration statement in the abstract ("Trial registration: ..."). The last correction matters most: before it, a registration statement could decide the design class. The changes were checked on titles and abstracts only, in an earlier local copy of the corpus (files of 11 October 2026, 119,000 to 128,000 articles per field). Together they moved 44 of 8,287 stroke trials, 33 of 3,912 neurology trials, 52 of 3,186 neuroscience trials and 82 of 5,677 cardiology trials to other research articles, and made no article a trial. The check counted changes of design class only; no registration outcome was tabulated.

On 5 December 2026 the first-author country column of the same local copy was counted, and no outcome column was read: OpenAlex gave no first-author country for 12% to 14% of the articles in each field, two articles had a territory the income table does not classify, and five articles carried Namibia's country code (NA), which the analysis code had read as a missing value. The code now reads country codes as text.

The reviews and tests on synthetic data also identified implementation errors: identifier ordering, retry handling, denominators, validation outputs, hand-check weights for articles retrieved in two fields, and intervals that shrank to a single value. The corrected collection and analysis code is in commit da01da4 (see Other). No study collection or outcome analysis was run during these corrections.

**Data collection procedures.**
- Corpus: OpenAlex journal articles and reviews with a DOI, published 2015–2025, retrieved by title terms (below). Publication year 2026 is left out: the corpus was retrieved on 13 October 2026, when the year was incomplete, full texts reach Europe PMC months after publication, and PubMed assigns publication types late. 2026 will be reported later from a subsequent benchmark run, with the same rules and labelled as an update.
  - stroke: stroke, ischemic stroke, hemorrhagic stroke, transient ischemic attack, cerebrovascular accident, cerebral infarction;
  - neurology: neurology, neurological disorder, epilepsy, movement disorder, multiple sclerosis;
  - neuroscience: neuroscience, brain, neural, synaptic, neuroimaging;
  - cardiology: cardiology, cardiovascular, myocardial infarction, heart failure, atrial fibrillation.
- Full-text sample: every article in the benchmark's Europe PMC audit, a deterministic sample of up to 1,500 open-access full texts per field and year. Each is read again from Europe PMC with the final rule (full-text flags version 4). The primary outcome therefore exists only for open-access articles with full text in Europe PMC, and the results describe those articles.
- First author's country: the country OpenAlex gives for the first author. Income group: the World Bank classification as stored by the benchmark on 11 October 2026 (`configs/country_income_groups.csv` at the commit below; Taiwan, Jersey and four French overseas departments were added by hand as high income). This one classification is applied to every publication year, although a country's group may have been different in the year of publication.
- Trial registration dates: from the ClinicalTrials.gov API (first submitted date, start date, and whether the start date is actual or estimated).
- Journal policies: from each journal's author instructions and editorial-policy pages, and the publisher's policy page when the journal's instructions link to it, saved to the Wayback Machine on the day of access. SF codes all journals. For every item coded yes, the supporting sentence is quoted in the supplement with the archive link, so the coding can be checked. A page that cannot be opened is recorded as such.
- Collection code: `letters/registration_by_design/collect.py` at commit da01da4.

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

*Study design* (rules in `scripts/search_stroke_dois.py` at commit da01da4: rule base ea8ab04 with the changes of 4 and 5 December 2026). Each article gets one class:
1. trial: reports of interventional trials, trial protocols and secondary analyses of trial data. An article that PubMed types as a trial is always a trial; an article that only the text rule finds is a trial unless it falls in classes 2 to 6;
2. systematic review or meta-analysis;
3. case report;
4. animal study;
5. correspondence: letters, editorials and comments;
6. narrative review;
7. other research articles: every article not in classes 1 to 6; the main comparison group. Classes 2 to 6 are assigned in the order listed. The class is a residual and is not screened for being original research in humans; the hand check reports the share that is. Its results are reported as registration among other research articles, not as registration among original non-trial research in humans.

Each class is PubMed's publication type or MeSH (one query per field, design and year on the field's title terms) united with a title rule (for narrative reviews, with OpenAlex's review type instead) and, for trials, an abstract rule. The text counts as a trial when it says randomised, trial, a trial phase, placebo- or sham-controlled, blinded, participants randomly assigned, or an analysis of data from a trial. It does not count "trial" as one repetition of an experiment (single-trial, trial-by-trial), phases that are not trial phases (sleep phase 2, phase II cardiac rehabilitation), a randomised order of stimuli or tests, Mendelian randomisation, target trial emulations and simulated (in-silico) trials, or a secondary analysis whose title names an observational source (a registry, cohort, survey or audit). A title printed mostly in capitals is read in lower case. Registry numbers are not used, and the word "trial" in a registration statement ("Trial registration: ...") or in a registry's name is ignored. This removes the usual ways a registration statement could decide the design class; unusual wording can still do so, and the hand check covers it.

*Primary outcome.* A registration statement detected in the open-access full text: a registry identifier with a registration cue within 250 characters before it or 80 after, outside the reference list (full-text flags version 4). The rule reads the text. Where a link names an identifier only in its destination (the label reads "ClinicalTrials.gov" and the number is in the address), that identifier is read after the label. The address itself is not read, so a link cannot supply its own cue.
- Identifiers: ClinicalTrials.gov, ISRCTN, ChiCTR, ANZCTR, CTRI, IRCT, UMIN, DRKS, jRCT, CRIS (KCT), TCTR, PACTR, EudraCT and EU CT, NTR/NL, SLCTR, ReBEC, PROSPERO, INPLASY, Research Registry, OSF, AsPredicted, preclinicaltrials.eu and the Animal Study Registry.
- Cue words: registered, registration, registry, register, identifier, clinicaltrials.gov, PROSPERO, preregistered.
- OSF links mostly point to data and code, so an OSF link counts only when the sentence that holds it speaks of preregistration (within the same limits of 250 characters before the link and 80 after): preregistered, registered report, or registered / registration in the same clause as OSF. Directly negated wording is not a cue: not preregistered, no preregistration, no part of the study was preregistered, preregistration: none. A preregistration named in one sentence with its link in the next is therefore missed. Negation is handled for OSF links only.
- Dutch ethics-committee numbers (NL12345.018.16) are not registry numbers and do not count.
- For a secondary analysis of a trial, the parent trial's registration counts, as the ICMJE asks such articles to cite it. It shows that the trial was registered, not that the secondary analysis was preregistered.
- What the rule does not establish: that the statement is the study's own registration. It cannot tell a study's own identifier from that of another study named in the text with a cue. The rule-based rates are therefore reported as detected registration statements. The hand check gives the predictive values of the rule and the share of trials and of other research articles that state their own registration by two raters' reading (Statistical models, 5).

*Secondary outcomes.*
1. Registration signal in the title or abstract (the benchmark's abstract rule), for articles with an abstract: a trial-registry identifier, the words clinicaltrials.gov, EudraCT or PROSPERO, a PROSPERO number, an OSF link, or the wording preregistered, registered report, prospectively registered or registered protocol. It is a wider and less specific signal than the full-text rule.
2. For trials with a detected registration statement, the registry named.
3. For trials whose first stated identifier is an NCT number: registered by the start month, that is, the record was first submitted to ClinicalTrials.gov in or before the calendar month of the study start date. This is month-level timing, not strict prospective registration. The ICMJE asks for registration at or before the time of first patient consent for enrolment and takes the date the record was first submitted as the date of registration; a trial registered after enrolment began in the same month still passes here. Registered by the start month is the main definition; the stricter count, registered before the start month, is reported next to it as a supplementary measure. The start date is used as recorded; trials whose start date is marked estimated are kept and their number is reported. Counts are given per trial report and per unique NCT number, because several reports of one trial repeat the same answer. The number of included records that ClinicalTrials.gov lists as not interventional is reported. RQ4 takes the first identifier as the trial's own; the hand check counts how often it is.

*Income group (RQ5).* World Bank income group of the first author's country, in three groups: high income; upper-middle income; lower-middle and low income together, because low-income countries have too few articles to stand alone. Articles for which OpenAlex gives no first-author country, or gives a country or territory that the table does not classify, form a fourth group, income group not known, and are reported. It is expected to hold 12% to 14% of the articles, nearly all of them without a country (see Existing data).

*Journal support for preregistration and protocol publication (RQ3).*
- Journal set: the 20 journals with the most stroke articles in the corpus, plus, if not already included, Stroke, International Journal of Stroke, European Stroke Journal, Journal of Stroke and Cerebrovascular Diseases, Stroke and Vascular Neurology, Journal of Stroke, Cerebrovascular Diseases, Translational Stroke Research, Journal of Cerebral Blood Flow and Metabolism, Neurology, JAMA Neurology, Lancet Neurology, Annals of Neurology and Frontiers in Neurology.
- Items, each coded yes, no or unclear:
  - offers Registered Reports: the journal lists Registered Reports as an article type it accepts (a preregistration route);
  - accepts protocols of non-trial studies: the journal publishes study protocols and does not limit them to clinical trials (protocol publication; not by itself a preregistration route);
  - requires registration of observational studies: the instructions say observational studies must be registered (a recommendation is coded no here and yes under the next item);
  - mentions preregistration of non-trial studies: the instructions mention, encourage or recommend registering studies other than clinical trials.
- No means the author instructions and policy pages were read and do not say it. Unclear means the pages could not be opened or their wording does not settle the item. Unclear is reported separately and is not counted as no.
- A requirement that applies only to systematic reviews (PROSPERO) does not count for these items and is noted separately.

**Indices.** None; outcomes are proportions.

## Analysis plan

**Statistical models.** Code: `letters/registration_by_design/analysis.py` at commit da01da4.
1. **Rates.** Proportions with Wilson 95% intervals, by field, design and period. Primary period 2022–2025; secondary 2015–2025.
2. **Primary comparison.** In each field, trials minus other research articles, with Newcombe hybrid-score 95% intervals: registration statements detected in the full text, 2022–2025.
3. **Trend.** Logistic regression of the outcome on publication year, separately for trials and for other research articles in each field, reported as the odds ratio per year with a 95% interval.
4. **RQ3 and RQ4.** Registries used by trials, and registration by the start month, as counts and proportions with Wilson intervals; registration by the start month per trial report and per unique NCT number. Journal policies as counts of yes, no and unclear, without intervals, because the journal set is complete and not a sample.
5. **Hand check.** Two raters, working independently and blinded to the output of both rules, read the same 200 audited open-access full texts.
   - Sample: 50 full texts in each of four groups: classified as trial and flagged as registered; trial and not flagged; other research article and flagged; other research article and not flagged. Within each group, 13, 13, 12 and 12 come from stroke, neurology, neuroscience and cardiology. The other design classes are not sampled.
   - Order of work: the rating sheets and their key are drawn first, by a run that produces no results table, and are never overwritten. The outcome analysis is run after both raters have finished.
   - Sampling unit: the audited full text. An article that is an audited trial or other research article in more than one field is kept in the first of those fields (order: stroke, neurology, neuroscience, cardiology), with the design class it has there. Each article is then on exactly one of the 16 lists (field by design by flag), the raters read 200 different articles, and a list's size divided by the number drawn from it is the exact sampling weight.
   - Each rater records, for every article: whether it is a trial; whether it states its own registration, and that identifier (the study's own only); whether it is original research in humans.
   - Reading page. The raters read each article on a reading page built from its Europe PMC full text. The page shows the rating sheet and the article's text, not the output of either rule. It marks a fixed list of registration words and registry prefixes in every article, outside the reference list; the list is in the code (`letters/registration_by_design/rating_page.py`). The page keeps each article's link to Europe PMC, for a full text it cannot show.
   - Reference definitions. A trial is a study that prospectively assigns people to a health-related intervention to evaluate its effect on health outcomes (the ICMJE definition), including trial protocols and secondary analyses of trial data. A stated registration is the article naming its own registry entry anywhere except the references; for a secondary analysis, the parent trial's entry counts. Original research in humans has two properties. In humans: the study was done in people or with their data or records; animal and in-vitro studies, and modelling or methods papers without participant data, are not. Original: the authors collected or analysed the data themselves (observational, diagnostic, prognostic and qualitative studies, and analyses of registries or health records, included), or the article is the protocol of such a study; reviews, guidelines and opinion pieces, which summarise or comment on other studies, are not.
   - Reference: the raters' common answer; where they differ, the answer they agree on after discussion.
   - Report, weighted back by the sampling weights to the de-duplicated set of audited trials and other research articles: sensitivity, specificity and predictive values of the trial rule; the same for the registration rule, overall and separately for trials and for other research articles; among the articles the rule classes as trials and as other research articles, the share that state their own registration by the raters' reading, and the difference between them, next to the share the rule detects in the same articles; the share of other research articles that are original research in humans; for flagged trials that state their own registration, how often the first identifier the rule finds is one that both raters recorded; Cohen's kappa between the raters for each of the three answers, before discussion, with the number of articles they differed on.
   - How the hand check is used. The rule-based rates are not adjusted. They are reported as detected registration statements, and statements about studies' own registrations rest on the hand-checked shares. All hand-check results are pooled estimates for the de-duplicated set of audited trials and other research articles, all fields and years together. They are not estimates for each field's corpus, where an article retrieved in two fields is counted in both.
   - Intervals: expanded Jeffreys posterior-based uncertainty intervals. In each of the 16 lists, the share of articles with the reference answer yes gets a Jeffreys posterior, Beta(yes + 0.5, no + 0.5) (Brown, Cai and DasGupta, Statistical Science 2001). 10,000 draws from the 16 posteriors are combined with the list sizes into each measure; the interval runs from the 2.5th to the 97.5th percentile of the draws and is expanded to include the estimate (seed 2026). Because of the expansion, these are neither ordinary 95% confidence intervals nor unchanged equal-tailed credible intervals. They stay wide when the raters find no error, where a bootstrap of the rated articles would shrink to a single value. Kappa describes the 200 rated articles; its interval is a percentile bootstrap within lists (2,000 resamples). Predictive values are the main accuracy measures. Sensitivity, specificity and the hand-checked share for other research articles rest on the 50 unflagged articles of each design, which carry large weights, and will have wide intervals: if the raters find no own registration among the 50 unflagged other research articles, the interval for that share will still reach roughly 10 percentage points above the share the rule detects.
6. **Income group (RQ5).** In each field and period, and for each income group: the proportion with a registration statement among trials and among other research articles (Wilson 95% intervals) and the difference between them (Newcombe), for the full text and for the abstract signal. Descriptive: no test between income groups and no precision target; trials from lower-middle and low income countries will be few and their intervals wide. These are unadjusted differences in detected registration statements. The mix of publication years, the share of articles with open-access full text and the accuracy of detection may differ between income groups: the full-text rates describe the audited open-access articles only (the abstract signal covers all articles with an abstract), and the hand check is pooled, so it cannot establish the rule's accuracy separately by income group.
7. **Stroke compared with the other fields (RQ6).** For trials and for other research articles, in each period: the proportion with a registration statement in stroke minus the proportion in each comparison field (Newcombe 95% interval), for the full text and for the abstract signal. Then the gap between trials and other research articles in stroke minus the same gap in the comparison field; its interval combines the two Newcombe intervals by the same square-and-add method (method of variance estimates recovery; Zou and Donner 2008). An article that is also in the stroke corpus is left out of the comparison field, so that the two groups share no article; the number left out is reported. Descriptive: no test between fields and no precision target. These are unadjusted differences in detected registration statements. The mix of publication years, the share of articles with open-access full text, the kinds of study among other research articles (for example, more laboratory studies in neuroscience) and the accuracy of detection may differ between fields, and the pooled hand check cannot establish the rule's accuracy by field.

**Transformations.** None.

**Inference criteria.** H1 is supported in a field when the lower limit of the 95% interval for the difference (trials minus other research articles, registration statements detected in the full text, 2022–2025) is above zero. Because the direction was visible before registration (see Hypotheses), this is a re-estimate in every field and not a blind test. The hand check assesses the pooled difference in own-registration reporting between trials and other research articles; it does not confirm or refute the field-specific H1. A positive pooled difference is supported only when the lower bound of its interval exceeds zero. No p-values; no adjustment for multiple comparisons, because the study is descriptive and each field is reported separately. The differences between income groups (RQ5) and between stroke and the other fields (RQ6) are reported with their intervals and without a test; with this many comparisons, an interval that excludes zero is not taken as confirmation of a difference.

**Data exclusion.** Articles outside 2015–2025 or outside the benchmark's article corpus (journal articles and reviews with a DOI and OpenAlex metadata) are excluded. Full texts that Europe PMC no longer returns (not found, or failing to download on three separate days) are excluded from the full-text outcome and counted in the supplement.

**Missing data.** Articles without an abstract (under 50 characters) are excluded from the abstract outcome. Trials whose first NCT identifier has no retrievable ClinicalTrials.gov record (not found, or failing to download on three separate days), lacks a first submitted date or a start date, or lacks month-level date precision are excluded from RQ4 and counted separately. No later NCT identifier is substituted. Articles without a first-author country, or with a country the income table does not classify, are kept and form their own group in RQ5 (income group not known). Missing study-design information does not arise: every article gets a class.

**Exploratory analysis.**
- Sensitivity analyses:
  - trials limited to PubMed-typed trials;
  - trials without secondary analyses. A trial report is set aside when its title names a secondary, post hoc, ancillary, exploratory, subgroup, pooled or prespecified analysis or a substudy, or when its abstract describes the article as one ("this post hoc analysis", "secondary analysis of the [name] trial"). Secondary analyses that do not say so stay in;
  - trials without protocols and design papers (the title names a protocol, a study design, or a rationale and design), because these nearly always state a registration;
  - neurology, neuroscience and cardiology without the articles that are also in the stroke corpus, because stroke full texts were partly seen before registration;
  - rates standardised to the publication years of the field's whole corpus, for both periods, with expanded Jeffreys posterior-based uncertainty intervals (years as lists; see Statistical models, 5; these are wide when a year has few audited articles). Each year's rate among audited full texts is weighted by the number of articles of that design in the corpus that year, because the audit draws equal numbers per year. This is a standardisation, not an estimate for all articles: it does not correct for the selection of open-access full texts;
  - neuroscience without the articles whose title contains "neural" and none of the field's other search terms. This is title-based because retrieval was by title and the full query history of each article is not kept;
  - selection: abstract-level rates for trials and other research articles with and without an audited full text, to show how the open-access full texts differ from the rest of the field.
- Any other analysis will be labelled exploratory.

## Other

**Other.**
- Data and code: GitHub (github.com/Friseeb/stroke_open_science, branch letter/registration-by-design). The rules, the collection code, the analysis code, the reading page for the hand check and their tests are fixed at commit da01da4f4f0cf73de41950d8376378d9d33151ef; the tests use synthetic data and no study outcomes. Data and code will be archived on Zenodo with a DOI at submission. Per-article design classes and outcomes will be shared as CSV. The hand check will be shared in the same archive: the list of the 200 articles, each rater's answers before discussion, the agreed answers and the key with the rules' output, so that anyone can rebuild the reading page and repeat the check. None of these files is made public before both raters have finished.
- Known limits. Articles are treated as independent, although several reports of one trial, and journals that require a registration statement, make them clustered; intervals for article-level rates are therefore somewhat too narrow (RQ4 is also given per unique NCT number). The hand check pools all years, so a change in the rule's accuracy over time cannot be separated from the trend in RQ2. H1 is expected to be supported in every field; the size of the gap, by field and year, is the result of interest.
- Related work. This letter is the first publication from the Stroke Open-Science Benchmark, which compares stroke with neurology, neuroscience and cardiology. The main benchmark paper (open access, data and code sharing, preprints and data-availability statements in the four fields) will have its own registration in the same OSF project. Its descriptive results are already public on the benchmark's dashboard, and that registration will say so.
- Deviations from this plan will be reported in the supplement.
- Funding: none.
- Competing interests: none.
