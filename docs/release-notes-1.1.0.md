# materia 1.1.0 — every result named, every non-match explained

Released 2026-12-03. Local, open weights only, cited clinical decision support. This release is
about the part of the job that has nothing to do with prose: whether the engine can even *name*
what a laboratory printed, and whether it says honestly what it did with each result.

Every number here is either reproduced from the repository's own files (rules, corpus, tests,
contract set) or comes from running one local laboratory report through the app. The report itself
is a clinical upload and is **not shipped in the repository**; §*The report this release was built
against* says how to reproduce those figures. There is still **no clinical accuracy claim** and
**0 clinician-labelled cases** — see *What this release does not claim*.

## The short version

| | 1.0.0 | 1.1.0 |
|---|---|---|
| Analytes the catalogue can resolve | 44 | **81** |
| Cited patterns · options | 24 · 31 | **44 · 51** |
| Corpus | 401 docs / 5,207 chunks | **423 / 5,342** |
| Tests | 164 | **196** |
| Contract checks | 73/73 | **73/73** (same set) |
| Rule audit | 0 issues | **0 issues, 0 stale** |

On the 16-page NPAAC report that drove this release — 67 printed results — the engine resolved
**36 → 63** distinct analyte names and had a cited rule for **34 → 54** of them. Of the 67 results,
**12 still have no interpretation**: 3 printed names the catalogue cannot resolve (haemolysis index,
urine creatinine ratio, total-cholesterol/HDL ratio) and 9 analytes with no rule. Both lists are
shown in the coverage panel rather than passed over in silence.

## What a practitioner will notice

**A report is browsable, not a single page.** Extraction only renders the pages that carry a table,
and the page endpoint answered every other page with page 1 — so a 16-page report looked like a
one-page report. Any page is now rendered on demand, with Previous/Next and "Page N of 16"; choosing
a value jumps back to the page it was read from, and the row highlight is not drawn on a page it
does not belong to.

**"Rule checked, no match" now says what was compared.** The coverage row carries the criteria that
decided the non-match, with the number and the lab's own interval, from the same matcher that made
the decision. Where the reason is not obvious there is a curator note: urine iodine is reported per
litre, so a corrected 155 µg/L is used and the uncorrected 399 µg/L deliberately is not.

**Every out-of-range result is accounted for** as *interpreted*, *checked against a rule that did
not match*, or *no rule exists yet*. Coverage is now an engine object (`assessment.coverage`), not a
UI inference.

**Two safety defects fixed.** A printed limit (`Active B12 >128 pmol/L`) was being read as the
number 128, matching a B12-deficiency rule and producing a 2 mg/day oral B12 option while the lab
printed "deficiency unlikely". Limits are carried as bounds now, and a comparison may only assert
what the bound guarantees. `present: false` also returned True when the analyte *was* present, so it
could never mean "absent".

**The rules speak the language of real reports.** `Zinc-plasma`, `Glucose fasting`, `Non HDLC`,
`Copper-serum`, `Thyroid Peroxidase Ab`, `Thyroglobulin Ab`, `Creat Corr. Iodine`, `Free T3`,
`Sodium`, `ALP`, `Haematocrit`, `White cell count` and the hormone panel did not canonicalise, so
several patterns were unreachable dead code on Australian panels. A real low zinc of 5.0 and a
diabetic glucose of 7.4 produced nothing at all.

**Ages and sex are read, not retyped.** Date of birth and sex come from the report header and
pre-fill the intake, with a note saying where they came from. One click confirms the values that
read cleanly — 58 of 67 on the test panel — leaving only the exceptions for a human.

## Engine and rules

**Catalogue: 44 → 81 analytes.** Electrolytes and renal (sodium, potassium, chloride, bicarbonate,
anion gap, urea), proteins (total protein, globulin), liver (ALP), haematology (haematocrit, red
cell count, white cell count, the five differentials), pancreas and cell turnover (lipase, LDH), and
the hormone panel (FSH, LH, oestradiol, progesterone, testosterone, SHBG, DHEAS, cortisol, insulin,
calculated free testosterone). Unit conversions are the real ones — mg/dL BUN to mmol/L urea, %
haematocrit to L/L, cells/mcL to 10⁹/L, pg/mL oestradiol to pmol/L.

**Patterns: 24 → 44; options: 31 → 51.** Every new rule triggers on the interval the report itself
printed, so no threshold is invented. Where a public-domain page states a range, it is recorded as
the fallback for a report that prints none, with the chunk id as `ref_source`.

- Four new cited patterns in the 11-28 round: low serum copper, thyroid autoimmunity, low iodine
  (creatinine-corrected where printed) and a lipid pattern on total and non-HDL. `elevated_ldl`
  now uses the lab's own interval instead of an absolute 2.6 mmol/L target, which is what made a
  normal LDL look elevated.
- Eleven electrolyte, renal, liver, protein and haematology patterns: sodium, potassium (severity
  high), chloride, bicarbonate, urea, ALP, total protein, white cells, red cells, lipase, LDH.
- Five hormone and metabolic patterns: gonadal hormone, adrenal hormone, raised insulin, SHBG,
  raised eosinophils.
- **Sources disagree and both are shown, never averaged.** Chloride is 98–107 mEq/L on the
  dedicated page and 96–106 on the metabolic panel; sodium is 135–145 versus 136–144. The
  catalogue keeps the dedicated page, the printed interval always wins, and the divergence is
  recorded in `docs/clinical-engine.md`.

**Deliberately not interpreted,** because the sources do not carry it: progesterone (needs the
cycle day), absolute neutrophil/lymphocyte/monocyte/basophil counts (MedlinePlus publishes
percentages, no absolute interval — the two are not interchangeable), free T3, transferrin,
globulin and anion gap.

## Corpus

401 → 423 documents, 5,207 → 5,342 chunks. All redistributable, all recorded with licence, review
date, retrieval date, next-review date and checksum.

- 20 new public-domain MedlinePlus encyclopedia documents: copper, iodine, Hashimoto, ALP, BUN, CO2, chloride,
  total protein, basic metabolic panel, blood differential, lipase, LDH, FSH, LH, estradiol,
  progesterone, testosterone, DHEAS, cortisol, absolute eosinophils.
- A second URL scheme in the adapter for MedlinePlus `/lab-tests/` health-topic pages, used for
  **SHBG** and **fasting insulin**, which have no encyclopedia article at all but do carry a
  citable "What do the results mean?" section. Navigation link text is filtered out so it cannot
  become corpus content.

## Web app

- Interpretation coverage panel with three distinguishable states and the reason for a non-match.
- Report page navigation, and any page of a multi-page PDF viewable on demand.
- Age/sex pre-filled from the report header; one-click confirm for clean values.
- Option notes show the curated sentence with its chunk instead of a repeated monograph paragraph.
- Chat answers a question about a named analyte: what it means, that a rule was checked and did not
  match, or that no rule exists.

## Compatibility

- **Additive.** `assessment.coverage` items gain `why` (checked rules and the criteria that decided
  the non-match); new analytes, patterns and options are added, none are removed or renamed.
- `GET /api/lab/session/<id>/page?page=N` renders any page on demand; an out-of-range page falls
  back to the report's own page instead of erroring.
- No database migration. Rebuild the corpus index after upgrading if you carry a local corpus
  (`python -m materia.corpus.index`).

## Verification

- **196 tests pass** (was 164), including regressions for the printed-limit bug, `present: false`,
  real printed names, header parsing, headerless extraction, unitless results, bulk confirm, all
  three coverage states, report-page rendering, and the coverage explanation.
- **73/73 contract checks** on the synthetic vignette set — pattern match, top-option agreement,
  withheld options, safety flags, gaps, severity, citations — unchanged in count and result.
  Seven critical-limit vignettes were updated because potassium and bicarbonate gained a rule: the
  cases, inputs and alert expectations are unchanged, and the critical-value gate still withholds
  every supplement and herb option (asserted separately).
- **Rule audit: 44 patterns / 51 options / 9 critical values, 0 issues, 0 stale evidence.**
- The 16-page report runs end to end in a browser with a clean console, and the iodine coverage row
  reads: *"Low iodine intake pattern was checked and did not match. Creatinine-corrected urine
  iodine 155 µg/L is not below 100 µg/L. A urine iodine result is reported per litre, so a dilute
  sample understates it…"*

## The report this release was built against

The driving artifact is a 16-page Sonic/NPAAC panel with 67 results, uploaded locally; it is a
clinical document and is not in the repository. To reproduce the figures above, upload any report
of similar shape and read the coverage panel, or run the same panel through
`materia recommend <case.json>`; the rules, catalogue and corpus that produce them are all
committed. Nothing in the release depends on the specific patient data.

## What this release does not claim

- **No clinical accuracy.** The vignette set is self-authored and synthetic; **no clinician has
  labelled a case yet**. These are contract-level guarantees.
- **Not every analyte is covered.** 9 analytes on the test report have no rule and 3 printed names
  still do not canonicalise (haemolysis index, urine creatinine ratio, total-cholesterol/HDL ratio).
  The coverage panel reports both.
- **The chat layer is a contract, not a prose model.** Its grounded-chat contracts are unchanged
  from 1.0.0 — 29/29 single-turn and 17/17 multi-turn — and it now answers questions about a named
  analyte. Fine-tuning is not part of this release.
