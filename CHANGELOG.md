# Changelog

## 1.1.0 — 2026-12-03

Everything below shipped between 1.0.0 and this release. The practitioner-facing summary is
`docs/release-notes-1.1.0.md`; this file is the detailed record, kept in the order the work
landed.

### 2026-12-02 — vocabulary: name every analyte, cite every abnormality

Vocabulary push: a result the catalogue cannot name is a result the engine cannot interpret.

- **Catalogue +19 analytes** (71 total): sodium, potassium, chloride, bicarbonate, anion gap,
  urea (BUN), total protein, globulin, alkaline phosphatase, haematocrit, red cell count, white
  cell count, the five white-cell differentials, lipase and LDH. The real NPAAC panel printed 30
  names the catalogue did not know; 13 remain (urinalysis indices, the hormone panel, the
  haemolysis index) and the coverage panel still says so instead of staying quiet.
- **Corpus +9 public-domain articles** (MedlinePlus): ALP, BUN, CO2, chloride, total protein,
  basic metabolic panel, blood differential, lipase and LDH. 413 documents / 5,275 chunks; every
  new rule cites a chunk that resolves.
- **11 new cited patterns and 11 referral options** (39 patterns / 46 options): sodium,
  potassium (severity high), chloride, bicarbonate, urea, ALP, total protein, white cells, red
  cells, lipase and LDH. Each triggers on the interval the report itself printed, so no threshold
  was invented; where the source states an interval, it is recorded as the fallback for a report
  that prints no range.
- **The sources disagree on two analytes** — chloride 98–107 mEq/L on the dedicated page versus
  96–106 on the metabolic panel, and sodium 135–145 versus 136–144 on the same pair. The catalogue
  keeps the dedicated page's interval for each, the lab's printed interval still wins, and both
  divergences are recorded rather than averaged into a number neither source states.
- **Seven contract vignettes were updated, not weakened.** The critical-limit cases for potassium
  and bicarbonate used to expect no pattern, because those analytes had no rule at all. They now
  expect their cited referral, and the critical-value gate still withholds every supplement and
  herb option (asserted separately). 73/73 contract checks.
- 193 tests.

**Hormone and metabolic axis (same day, second batch).** The panel a real report also prints —
FSH, LH, oestradiol, progesterone, testosterone, SHBG, DHEAS, cortisol, insulin, calculated free
testosterone — could be named by nothing and interpreted by nothing.

- **Catalogue +10 analytes (81 total)** with the real unit conversions (pg/mL to pmol/L for
  oestradiol, ng/dL to nmol/L for testosterone, µg/dL to nmol/L for cortisol, µg/dL to µmol/L for
  DHEAS). Deliberately no fallback `ref:` for the sex-, age- or cycle-specific ones: the report's
  own interval carries that context, and a single population range would be wrong for half of
  anybody.
- **Corpus +10 documents (423 documents / 5,342 chunks).** Eight encyclopedia articles (FSH, LH,
  estradiol, progesterone, testosterone, DHEAS, cortisol, absolute eosinophils) and — a new URL
  scheme in the adapter — two `/lab-tests/` health-topic pages for SHBG and fasting insulin, which
  have no encyclopedia article at all but do carry a citable "What do the results mean?" section.
- **5 new cited patterns / 5 referral options (44 patterns / 51 options):** gonadal hormone
  outside range, adrenal hormone outside range, raised insulin, SHBG outside range, raised
  eosinophils. All triggered by the printed interval; the eosinophil count is the one differential
  with a published absolute range (`< 500 cells/mcL`), so it is the one that gets a fallback.
- **Deliberately not interpreted:** progesterone (cannot be read without the cycle day) and
  absolute neutrophil/lymphocyte counts (MedlinePlus publishes percentages and no absolute
  interval; the two concepts are not interchangeable, so the gap is left visible).
- 196 tests.

### 2026-12-01 — every report page, and coverage that explains itself

Follow-up to the 2026-11-28 round, closing the two gaps it named as unfinished.

- **Every page of a report is viewable.** Extraction renders only the pages that carry a
  table, and the page endpoint answered any other page with page 1, so a 16-page report
  looked like a one-page report. The session now keeps the uploaded file and renders a
  requested page on demand (pymupdf, no model), clamping a page number outside the report
  instead of quietly substituting a different page.
- **Page navigation in the report card.** Previous/Next with "Page N of 16", disabled at
  both ends. Browsing wins until a value is selected, which jumps back to the page that
  value was read from, and a row highlight is not drawn on a page it does not belong to.
- **"Rule checked, no match" now says what was compared.** The coverage row carries the
  criteria that decided the non-match with the number and the lab interval, plus a curator
  note where the reason is not obvious: urine iodine is reported per litre, so the
  uncorrected 399 µg/L is deliberately not used when a corrected 155 µg/L is printed. The
  sentences come from the same matcher that made the decision, and only the branch the
  report came closest to satisfying is shown.
- **Coverage sentences are true for matches too.** A criterion that matched no longer
  carries failure phrasing ("is not below") in the assessment payload, and a `present:
  false` criterion is described by presence rather than by a number.
- **Coverage explanations cite the branch that mattered, and confirm lines are next steps.** For
  an `any` rule only the branch the report came closest to satisfying is shown, rather than every
  branch's misses. A pattern's `confirm:` text is not gated against evidence the way a safety note
  is, so those lines are written as next steps ("repeat the potassium on a sample without red cell
  breakdown") — a physiological assertion there moved into a gated safety note.
- **Source conflicts recorded:** chloride (98–107 vs 96–106) and sodium (135–145 vs 136–144)
  between the dedicated pages and the metabolic panel. The dedicated page supplies the catalogue
  fallback, the printed interval still wins, and neither number is averaged.
- **Navigation is not corpus content.** MedlinePlus `/lab-tests/` pages end their sections with
  "Learn more about <link>"; that link text was becoming a chunk tagged *reference interval*, and
  the testosterone-interpretation chunk was missing from the gonadal referral. Both fixed, with
  regression tests.
- 191 tests, 73/73 contract checks.

### 2026-11-28 — the real-report fixes

Driven by a real 16-page NPAAC/Sonic Dx report (67 results) run through the web UI.

- **Fixed a false-positive safety bug.** A printed limit (`Active B12 >128 pmol/L`) was
  read as the number 128, matched `b12_deficiency` (`< 219`), and produced a 2 mg/day
  oral B12 recommendation while the lab printed "B12 deficiency is unlikely". A limit is
  now carried as a bound (`Finding.limit`) and a comparison may only assert what the
  bound guarantees; the parser's existing "a limit is not a number" test now holds all
  the way through the engine.
- **Fixed an inverted rule primitive.** `present: false` returned True when the analyte
  *was* present and could never mean "absent".
- **Extraction: 67/67 results.** Headerless single-result blocks (a value printed under
  the page footer with no `Test Name` row) are now recovered, still requiring name,
  value, unit and interval in order so comment prose cannot become a row.
- **Reconnected the rules to real lab names.** `Zinc-plasma`, `Glucose fasting`,
  `Non HDLC`, `Copper-serum`, `Thyroid Peroxidase Ab`, `Thyroglobulin Ab`,
  `Creat Corr. Iodine` and `Free T3` did not canonicalise, so several patterns were
  unreachable dead code on Australian reports. Catalogue entries and aliases added.
- **Interpretation coverage.** Every out-of-range result is now reported as
  interpreted / covered-but-not-matched / no-rule-exists. "We checked and found nothing"
  and "we have no rule for this" no longer look the same.
- **Four new cited patterns**, 28 patterns / 35 options total: low serum copper,
  thyroid autoimmunity (TPO/Tg), low iodine intake (creatinine-corrected where printed)
  and a lipid panel outside the reference range (total and non-HDL). `elevated_ldl` now
  triggers on the lab's own interval instead of an absolute 2.6 mmol/L target.
- **Corpus +3 public-domain sources** (MedlinePlus `Copper in diet`, `Iodine in diet`,
  `Chronic thyroiditis (Hashimoto disease)`): 404 documents / 5,222 chunks.
- **UI:** interpretation coverage panel; age/sex/DOB read from the report header and
  pre-filled; one-click confirm for the values that read cleanly; option notes show the
  curated sentence with its chunk instead of a repeated monograph paragraph.
- **Chat** answers questions about a named analyte (interpreted, not matched, or not
  covered) instead of repeating an unrelated option summary.
- 186 tests, 73/73 contract checks.

## 1.0.0 — 2026-11-06

First local product release.

- Cited recommendation engine: 24 patterns / 31 options (10 supplement-herb, 5 lifestyle, 16 referral).
- 401-document, 5,207-chunk licence-clear corpus.
- Lab review → interpretation → Plan → grounded chat → clinician review.
- Critical-value gate (adult and newborn), medication flags, lab-derived kidney/liver/bleeding safety.
- CPU-only chat: MiniCPM5-2B Q4 (1.5 GB) and Q8 (2.7 GB), no GPU.
- Default synthetic nutrient/lipid sample; amino-acid coverage-gap demo.
- 164 tests, 73/73 contract checks, 29/29 single-turn and 17/17 multi-turn chat contracts.
- Review packet, web review mode, CLI, CSV import/export, rule audit and validation dossier.
- PDF uploads: text layer first, OCR fallback when no table parses.
- Self-contained `release/materia-1.0.0-local.tar.gz`.

## 0.2.0 — 2026-10-30

Practitioner feedback build: web UI, lab pipeline, first Plan, local feedback.
