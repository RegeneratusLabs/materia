"""Deterministic clinical layer: units, findings, pattern matching."""
from __future__ import annotations

from materia.clinical import (
    canonicalize,
    convert,
    explain_rule,
    findings_from_rows,
    match_criterion,
    parse_intake,
    assess,
)


def test_alias_and_unit_normalisation():
    a = canonicalize("Serum Ferritin")
    assert a and a.id == "ferritin"
    # ng/mL and ug/L are the same for ferritin
    assert convert(8, "ng/mL", "µg/L", a) == 8
    b = canonicalize("B12")
    assert b and b.id == "vitamin_b12"
    assert round(convert(300, "pg/mL", "pmol/L", b), 1) == 221.3
    d = canonicalize("25-OH Vitamin D")
    assert d and d.id == "vitamin_d"
    assert round(convert(30, "ng/mL", "nmol/L", d), 1) == 74.9


def test_finding_uses_lab_interval_and_converts_units():
    intake = parse_intake(data={"age": 42, "sex": "female"})
    rows = [{"analyte": "Ferritin", "value": 8, "unit": "ng/mL",
             "ref_low": 15, "ref_high": 150}]
    f = findings_from_rows(rows, intake)[0]
    assert f.canonical == "ferritin"
    assert f.value == 8 and f.unit == "µg/L"
    assert f.direction == "low"
    assert f.ref_low == 15


def test_iron_pattern_with_anaemia_is_likely_and_high():
    intake = parse_intake(data={"age": 42, "sex": "female"})
    rows = [
        {"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150},
        {"analyte": "Haemoglobin", "value": 105, "unit": "g/L", "ref_low": 120, "ref_high": 160},
        {"analyte": "MCV", "value": 76, "unit": "fL", "ref_low": 80, "ref_high": 100},
    ]
    patterns = assess(findings_from_rows(rows, intake), intake)
    iron = next(p for p in patterns if p.id == "iron_deficiency")
    assert iron.status == "likely"
    assert iron.severity == "high"
    assert iron.citations


def test_normal_panel_has_no_pattern():
    intake = parse_intake(data={"age": 30, "sex": "male"})
    rows = [
        {"analyte": "Ferritin", "value": 120, "unit": "µg/L", "ref_low": 30, "ref_high": 400},
        {"analyte": "Vitamin B12", "value": 500, "unit": "pmol/L", "ref_low": 219, "ref_high": 773},
        {"analyte": "ALT", "value": 20, "unit": "U/L", "ref_low": 4, "ref_high": 36},
        {"analyte": "Triglycerides", "value": 1.0, "unit": "mmol/L", "ref_low": 0.4, "ref_high": 1.7},
    ]
    assert assess(findings_from_rows(rows, intake), intake) == []


def test_b12_and_liver_patterns():
    intake = parse_intake(data={"age": 60, "sex": "female"})
    rows = [
        {"analyte": "Vitamin B12", "value": 150, "unit": "pmol/L", "ref_low": 219, "ref_high": 773},
        {"analyte": "MCV", "value": 102, "unit": "fL", "ref_low": 80, "ref_high": 100},
    ]
    ids = {p.id for p in assess(findings_from_rows(rows, intake), intake)}
    assert "b12_deficiency" in ids

    rows = [{"analyte": "ALT", "value": 65, "unit": "U/L", "ref_low": 4, "ref_high": 36}]
    ids = {p.id for p in assess(findings_from_rows(rows, intake), intake)}
    assert "liver_enzyme_elevation" in ids


def test_every_pattern_citation_and_option_pattern_resolves():
    from materia.clinical import load_patterns
    from materia.recommend import load_recommendations, open_corpus

    conn = open_corpus()
    for pattern in load_patterns():
        for cid in pattern.get("citations") or []:
            assert conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (cid,)).fetchone(), cid
    pattern_ids = {p["id"] for p in load_patterns()}
    for rule in load_recommendations():
        assert rule["pattern"] in pattern_ids, rule["id"]


def test_b12_reported_in_pg_ml_is_converted_before_matching():
    intake = parse_intake(data={"age": 60, "sex": "female"})
    rows = [{"analyte": "Vitamin B12", "value": 180, "unit": "pg/mL",
             "ref_low": 299, "ref_high": 1054}]
    f = findings_from_rows(rows, intake)[0]
    assert round(f.value, 1) == 132.8
    assert f.unit == "pmol/L"
    patterns = {p.id for p in assess([f], intake)}
    assert "b12_deficiency" in patterns


def test_magnesium_and_thyroid_patterns():
    intake = parse_intake(data={"age": 45, "sex": "female"})
    rows = [{"analyte": "Magnesium", "value": 0.62, "unit": "mmol/L",
             "ref_low": 0.70, "ref_high": 0.91}]
    ids = {p.id for p in assess(findings_from_rows(rows, intake), intake)}
    assert "magnesium_low" in ids

    rows = [
        {"analyte": "TSH", "value": 8.2, "unit": "mIU/L", "ref_low": 0.4, "ref_high": 4.8},
        {"analyte": "Free T4", "value": 8.0, "unit": "pmol/L", "ref_low": 9, "ref_high": 19},
    ]
    patterns = assess(findings_from_rows(rows, intake), intake)
    thyroid = next(p for p in patterns if p.id == "thyroid_underactive")
    assert thyroid.severity == "high"


# --- a printed limit is a bound, not a measurement -------------------------------
# "Active B12 >128 pmol/L" means the value is above 128; it does not mean 128. Treating
# the bound as the value once made a healthy panel produce a B12-deficiency pattern and a
# 2 mg/day B12 recommendation, while the lab's own note said "B12 deficiency is unlikely".


def test_limit_above_never_satisfies_a_lower_threshold():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Active B12", "value": None, "value_text": ">128",
             "unit": "pmol/L", "ref_low": 35, "ref_high": None}]
    findings = findings_from_rows(rows, intake)
    assert findings[0].limit == ">"
    assert findings[0].direction == "normal"      # above the floor, not a deficiency
    assert assess(findings, intake) == []


def test_limit_below_never_satisfies_a_higher_threshold():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Progesterone", "value": None, "value_text": "<0.5",
             "unit": "nmol/L", "ref_low": None, "ref_high": 1.9}]
    f = findings_from_rows(rows, intake)[0]
    assert f.limit == "<"
    assert f.direction == "normal"                # below the ceiling, not deficient
    assert f.severity == "low"


def test_limit_still_proves_what_it_actually_guarantees():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Active B12", "value": None, "value_text": ">128",
             "unit": "pmol/L", "ref_low": 35, "ref_high": None}]
    findings = findings_from_rows(rows, intake)
    ok, _ = match_criterion({"analyte": "vitamin_b12", "op": ">", "value": 100, "unit": "pmol/L"}, findings)
    assert ok
    ok, _ = match_criterion({"analyte": "vitamin_b12", "op": "<", "value": 219, "unit": "pmol/L"}, findings)
    assert not ok


def test_lab_flag_still_sets_direction_on_a_limit():
    # The lab printing its own H/L marker is evidence; the bound alone is not.
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Active B12", "value": None, "value_text": ">128", "flag": "H",
             "unit": "pmol/L", "ref_low": 35, "ref_high": None}]
    assert findings_from_rows(rows, intake)[0].direction == "high"


# --- the real-report names, patterns and coverage --------------------------------
# A real NPAAC/Sonic report printed "Zinc-plasma", "Glucose fasting", "Non HDLC",
# "Copper-serum" and two thyroid antibodies. None canonicalised, so whole patterns were
# unreachable dead code on Australian reports.


def test_printed_lab_names_canonicalise_to_the_ids_the_rules_use():
    assert canonicalize("Zinc-plasma").id == "zinc"
    assert canonicalize("Glucose fasting").id == "glucose"
    assert canonicalize("Non HDLC").id == "non_hdlc"
    assert canonicalize("Copper-serum").id == "copper"
    assert canonicalize("Thyroid Peroxidase Ab").id == "thyroid_peroxidase_ab"
    assert canonicalize("Thyroglobulin Ab").id == "thyroglobulin_ab"
    assert canonicalize("Creat Corr. Iodine").id == "creat_corr_iodine"


def test_low_zinc_now_reaches_the_zinc_pattern():
    intake = parse_intake(data={"age": 45, "sex": "female"})
    rows = [{"analyte": "Zinc-plasma", "value": 5.0, "unit": "µmol/L",
             "ref_low": 9, "ref_high": 19}]
    ids = [p.id for p in assess(findings_from_rows(rows, intake), intake)]
    assert "zinc_deficiency" in ids


def test_low_copper_fires_the_copper_pattern():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Copper-serum", "value": 8.1, "unit": "µmol/L",
             "ref_low": 11, "ref_high": 22}]
    patterns = assess(findings_from_rows(rows, intake), intake)
    copper = next(p for p in patterns if p.id == "copper_low")
    assert copper.citations
    assert copper.status in ("possible", "likely")


def test_positive_thyroid_antibodies_with_normal_tsh_fire_autoimmunity_not_hypothyroid():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [
        {"analyte": "Thyroid Peroxidase Ab", "value": 32.2, "unit": "IU/mL",
         "ref_low": None, "ref_high": 5.6},
        {"analyte": "Thyroglobulin Ab", "value": 74.3, "unit": "IU/mL",
         "ref_low": None, "ref_high": 4.1},
        {"analyte": "TSH", "value": 1.0, "unit": "mIU/L", "ref_low": 0.3, "ref_high": 3.5},
    ]
    ids = [p.id for p in assess(findings_from_rows(rows, intake), intake)]
    assert "thyroid_autoimmunity" in ids
    assert "thyroid_underactive" not in ids


def test_dyslipidaemia_fires_on_the_lab_range_not_a_target():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    # Within the lab's LDL interval, but total and non-HDL are above theirs.
    rows = [
        {"analyte": "Cholesterol", "value": 5.7, "unit": "mmol/L", "ref_low": None, "ref_high": 5.6},
        {"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": None, "ref_high": 4.1},
        {"analyte": "Non HDLC", "value": 4.07, "unit": "mmol/L", "ref_low": None, "ref_high": 3.81},
    ]
    ids = [p.id for p in assess(findings_from_rows(rows, intake), intake)]
    assert "dyslipidaemia" in ids
    assert "elevated_ldl" not in ids          # 3.8 is inside <4.1


def test_iodine_uses_the_corrected_value_when_the_lab_prints_one():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    dilute = [
        {"analyte": "Urine iodine", "value": 34, "unit": "µg/L", "ref_low": 100, "ref_high": None},
        {"analyte": "Creat Corr. Iodine", "value": 155, "unit": "µg/L", "ref_low": 100, "ref_high": None},
    ]
    assert "iodine_low" not in [p.id for p in assess(findings_from_rows(dilute, intake), intake)]
    uncorrected = [{"analyte": "Urine iodine", "value": 34, "unit": "µg/L",
                    "ref_low": 100, "ref_high": None}]
    assert "iodine_low" in [p.id for p in assess(findings_from_rows(uncorrected, intake), intake)]


def test_present_false_means_absent_not_present():
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Sodium", "value": 140, "unit": "mmol/L", "ref_low": 135, "ref_high": 145}]
    findings = findings_from_rows(rows, intake)
    ok, _ = match_criterion({"analyte": "potassium", "present": False}, findings)
    assert ok
    ok, _ = match_criterion({"analyte": "sodium", "present": False}, findings)
    assert not ok


def test_a_matched_criterion_is_not_described_as_a_miss():
    """The coverage payload can be read by anything, so its sentences must be true.

    A rule that matched carries `ok: True`; its sentence must not arrive phrased as the
    unmet case ("is not below") just because the coverage panel only renders misses.
    """
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Sodium", "value": 132, "unit": "mmol/L", "ref_low": 135, "ref_high": 145}]
    findings = findings_from_rows(rows, intake)

    matched = explain_rule({"when": {"any": [{"analyte": "sodium", "ref": "low"}]}}, findings)[0]
    assert matched["ok"] is True
    assert "is below" in matched["sentence"] and "is not below" not in matched["sentence"]

    missed = explain_rule({"when": {"any": [{"analyte": "sodium", "ref": "high"}]}}, findings)[0]
    assert missed["ok"] is False
    assert "is not above" in missed["sentence"]


def test_a_present_analyte_is_described_by_presence_not_by_a_range():
    """`present: false` is decided on presence, so its sentence must say presence."""
    intake = parse_intake(data={"age": 35, "sex": "male"})
    rows = [{"analyte": "Sodium", "value": 140, "unit": "mmol/L", "ref_low": 135, "ref_high": 145}]
    findings = findings_from_rows(rows, intake)
    entry = explain_rule({"when": {"all": [{"analyte": "sodium", "present": False}]}}, findings)[0]
    assert entry["ok"] is False
    assert entry["sentence"].lower() == "sodium is present"


def test_every_name_the_real_report_prints_canonicalises():
    """A printed name the catalogue cannot resolve is a name no rule can ever reach.

    These are the exact strings a 16-page NPAAC report printed; before 2026-12-02 the
    engine received them as raw text, so the coverage report could only say "no rule
    exists" for a sodium, an ALP or a white cell count.
    """
    printed = {
        "Sodium": "sodium", "Potassium": "potassium", "Chloride": "chloride",
        "Bicarbonate": "bicarbonate", "Anion Gap": "anion_gap", "Urea": "urea",
        "Total Protein": "total_protein", "Globulin": "globulin", "ALP": "alp",
        "Haematocrit": "haematocrit", "Red cell count": "rbc", "White cell count": "wbc",
        "Neutrophils": "neutrophils", "Lymphocytes": "lymphocytes",
        "Monocytes": "monocytes", "Eosinophils": "eosinophils", "Basophils": "basophils",
        "Lipase": "lipase", "LDH": "ldh",
        "FSH": "fsh", "LH": "lh", "Oestradiol": "oestradiol", "Progesterone": "progesterone",
        "S-Insulin": "insulin", "DHEAS": "dheas", "Testosterone": "testosterone", "SHBG": "shbg",
        "Calculated Free Testosterone": "free_testosterone", "Cortisol am": "cortisol",
    }
    unresolved = {name: expected for name, expected in printed.items()
                  if canonicalize(name) is None or canonicalize(name).id != expected}
    assert not unresolved
