# Changelog

## Unreleased — 2026-11-28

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
