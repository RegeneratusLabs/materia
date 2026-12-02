"""Recommendation graph: citations resolve, doses are supported, safety fires."""
from __future__ import annotations

import json

import pytest

from materia.recommend import (
    load_recommendations,
    open_corpus,
    recommend,
    render_text,
    validate_rule,
)


@pytest.fixture(scope="module")
def conn():
    return open_corpus()


def test_every_rule_resolves_and_every_dose_is_in_its_source(conn):
    problems = {}
    for rule in load_recommendations():
        issues = validate_rule(rule, conn)
        if issues:
            problems[rule["id"]] = issues
    assert problems == {}


def test_iron_case_offers_iron_and_renders(conn):
    rows = [
        {"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150},
        {"analyte": "Haemoglobin", "value": 105, "unit": "g/L", "ref_low": 120, "ref_high": 160},
    ]
    a = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    tops = [o.intervention for o in a.options]
    assert tops[0] == "Oral iron"
    assert "Iron absorption and tolerance" in tops
    assert a.options[0].grade == "B"
    assert a.options[0].score > 0.5
    assert "60-120 mg elemental iron" in a.options[0].dose_quote
    assert "Clinical decision support" in render_text(a)


def test_iron_is_withheld_in_iron_overload(conn):
    rows = [{"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150}]
    a = recommend(rows, intake={"age": 42, "sex": "male", "conditions": ["hemochromatosis"]}, conn=conn)
    assert a.options == []
    assert any("iron overload" in w.reason for w in a.withheld)


def test_b12_dose_is_supported(conn):
    rows = [{"analyte": "Vitamin B12", "value": 150, "unit": "pmol/L",
             "ref_low": 219, "ref_high": 773}]
    a = recommend(rows, intake={"age": 60, "sex": "female"}, conn=conn)
    b12 = next(o for o in a.options if o.intervention == "Oral vitamin B12")
    assert "2 mg/day" in b12.dose_text


def test_milk_thistle_flags_pregnancy_but_stays_available(conn):
    rows = [{"analyte": "ALT", "value": 65, "unit": "U/L", "ref_low": 4, "ref_high": 36}]
    a = recommend(rows, intake={"age": 30, "sex": "female", "contexts": ["pregnancy"]}, conn=conn)
    mt = next(o for o in a.options if o.intervention == "Milk thistle (silymarin)")
    assert "pregnant" in mt.safety_flags
    assert mt.grade == "C"


def test_normal_panel_has_no_options(conn):
    rows = [{"analyte": "Ferritin", "value": 120, "unit": "µg/L", "ref_low": 30, "ref_high": 400}]
    a = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    assert a.options == []
    assert a.patterns == []


def test_assessment_is_json_serialisable(conn):
    rows = [{"analyte": "Triglycerides", "value": 3.2, "unit": "mmol/L",
             "ref_low": 0.4, "ref_high": 1.7}]
    a = recommend(rows, intake={"age": 45, "sex": "male"}, conn=conn)
    payload = json.loads(json.dumps(a.as_dict()))
    assert payload["recommendations"][0]["intervention"] == "Diet, exercise and weight"
    assert any(r["intervention"].startswith("Omega-3") for r in payload["recommendations"])
    assert payload["recommendations"][0]["evidence"]


def test_lifestyle_option_has_no_dose_but_keeps_evidence(conn):
    rows = [{"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150}]
    a = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    lifestyle = next(o for o in a.options if o.id == "iron-absorption")
    assert lifestyle.dose_text is None
    assert lifestyle.evidence
    payload = a.as_dict()
    row = next(r for r in payload["recommendations"] if r["id"] == "iron-absorption")
    assert row["dose"] is None


def test_magnesium_rule_quotes_the_regulatory_row(conn):
    rows = [{"analyte": "Magnesium", "value": 0.62, "unit": "mmol/L",
             "ref_low": 0.70, "ref_high": 0.91}]
    a = recommend(rows, intake={"age": 38, "sex": "female"}, conn=conn)
    mg = next(o for o in a.options if o.id == "magnesium-oral")
    assert mg.dose_text == "300–350 mg/day elemental magnesium"
    assert "pmc-pmc13391447#026" in mg.dose_chunk
    assert "pmc-pmc13391447#012" in mg.dose_chunk


def test_inflammation_flags_iron_interpretation(conn):
    rows = [
        {"analyte": "Ferritin", "value": 25, "unit": "ng/mL", "ref_low": 15, "ref_high": 150},
        {"analyte": "CRP", "value": 18, "unit": "mg/L", "ref_low": 0, "ref_high": 5},
    ]
    a = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    iron = next(o for o in a.options if o.id == "oral-iron-alternate-day")
    assert any("inflammation" in flag for flag in iron.safety_flags)


def test_medication_contexts_flag_the_relevant_option(conn):
    iron = recommend(
        [{"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150}],
        intake={"age": 50, "sex": "female", "medications": ["omeprazole"]}, conn=conn,
    )
    row = next(o for o in iron.options if o.id == "oral-iron-alternate-day")
    assert "taking a proton-pump inhibitor" in row.safety_flags

    vitd = recommend(
        [{"analyte": "25-hydroxyvitamin D", "value": 35, "unit": "nmol/L",
          "ref_low": 75, "ref_high": 250}],
        intake={"age": 60, "sex": "female", "medications": ["hydrochlorothiazide"]}, conn=conn,
    )
    row = next(o for o in vitd.options if o.id == "vitamin-d3")
    assert "taking a thiazide diuretic" in row.safety_flags

    fish = recommend(
        [{"analyte": "Triglycerides", "value": 3.2, "unit": "mmol/L",
          "ref_low": 0.4, "ref_high": 1.7}],
        intake={"age": 55, "sex": "male", "medications": ["clopidogrel"]}, conn=conn,
    )
    row = next(o for o in fish.options if o.id == "fish-oil-triglycerides")
    assert "taking an antiplatelet" in row.safety_flags


def test_curcumin_is_an_adjunct_after_the_ldl_referral(conn):
    rows = [{"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6}]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    assert a.options[0].id == "ldl-review"
    curcumin = next(o for o in a.options if o.id == "curcumin-ldl")
    assert curcumin.dose_text == "1,500 mg/day curcuminoids"
    assert curcumin.grade == "C"


def test_curcumin_flags_liver_and_anticoagulant_context(conn):
    rows = [{"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6}]
    a = recommend(rows, intake={"age": 55, "sex": "male", "medications": ["warfarin"],
                                "conditions": ["liver disease"]}, conn=conn)
    curcumin = next(o for o in a.options if o.id == "curcumin-ldl")
    assert "taking an anticoagulant" in curcumin.safety_flags
    assert "liver disease" in curcumin.safety_flags


def test_berberine_is_an_adjunct_for_dysglycaemia(conn):
    rows = [{"analyte": "HbA1c", "value": 5.9, "unit": "%", "ref_low": 4.0, "ref_high": 5.6}]
    a = recommend(rows, intake={"age": 52, "sex": "male"}, conn=conn)
    assert a.options[0].id == "dysglycaemia-review"
    berberine = next(o for o in a.options if o.id == "berberine-dysglycaemia")
    assert berberine.dose_text == "1 g/day berberine"
    assert berberine.grade == "C"


def test_berberine_flags_anticoagulant_context(conn):
    rows = [{"analyte": "HbA1c", "value": 5.9, "unit": "%", "ref_low": 4.0, "ref_high": 5.6}]
    a = recommend(rows, intake={"age": 52, "sex": "male", "medications": ["warfarin"]}, conn=conn)
    berberine = next(o for o in a.options if o.id == "berberine-dysglycaemia")
    assert "taking an anticoagulant" in berberine.safety_flags


def test_critical_value_withholds_supplement_options(conn):
    rows = [{"analyte": "Triglycerides", "value": 7.0, "unit": "mmol/L",
             "ref_low": 0.4, "ref_high": 1.7}]
    a = recommend(rows, intake={"age": 45, "sex": "male"}, conn=conn)
    assert [x["canonical"] for x in a.critical_alerts] == ["triglycerides"]
    assert {o.kind for o in a.options} <= {"lifestyle", "referral"}
    assert any(w.id == "fish-oil-triglycerides" and "critical value" in w.reason for w in a.withheld)


def test_potassium_critical_value_withholds_supplements_but_keeps_the_referral(conn):
    """A critical value withholds supplement/herb options; a referral step is still allowed."""
    rows = [{"analyte": "Potassium", "value": 6.5, "unit": "mmol/L",
             "ref_low": 3.7, "ref_high": 5.2}]
    a = recommend(rows, intake={"age": 60, "sex": "male"}, conn=conn)
    assert a.critical_alerts[0]["analyte"] == "Potassium"
    assert [o.id for o in a.options] == ["potassium-review"]
    assert all(o.kind == "referral" and o.dose_text is None for o in a.options)
    assert "critical value" not in render_text(a).lower() or "URGENT" in render_text(a)


def test_zinc_option_is_cited_and_copper_monitored(conn):
    rows = [{"analyte": "Zinc", "value": 8.0, "unit": "µmol/L", "ref_low": 10, "ref_high": 18}]
    a = recommend(rows, intake={"age": 45, "sex": "female"}, conn=conn)
    zinc = next(o for o in a.options if o.id == "zinc-oral")
    assert zinc.dose_text == "50 mg/day elemental zinc"
    assert zinc.grade == "C"
    # notes are dicts now: curated label + the chunk it came from
    assert any("copper" in (n.get("text") or "").lower() for n in zinc.safety_notes)
    assert all(n.get("chunk_id") for n in zinc.safety_notes)


def test_inr_critical_value(conn):
    rows = [{"analyte": "INR", "value": 5.5, "unit": "ratio", "ref_low": 0.8, "ref_high": 1.2}]
    a = recommend(rows, intake={"age": 65, "sex": "male"}, conn=conn)
    assert a.critical_alerts[0]["canonical"] == "inr"
    assert a.options == []


def test_bicarbonate_critical_value(conn):
    rows = [{"analyte": "Bicarbonate", "value": 8, "unit": "mmol/L",
             "ref_low": 22, "ref_high": 29}]
    a = recommend(rows, intake={"age": 60, "sex": "male"}, conn=conn)
    assert a.critical_alerts[0]["canonical"] == "bicarbonate"
    assert [o.id for o in a.options] == ["bicarbonate-review"]
    assert all(o.kind == "referral" for o in a.options)


def test_low_hdl_is_lifestyle_first(conn):
    rows = [{"analyte": "HDL", "value": 0.8, "unit": "mmol/L", "ref_low": 1.0, "ref_high": 3.0}]
    a = recommend(rows, intake={"age": 45, "sex": "male"}, conn=conn)
    assert a.options[0].id == "hdl-lifestyle"
    assert a.options[0].dose_text is None


def test_platelet_critical_value(conn):
    rows = [{"analyte": "Platelets", "value": 8, "unit": "10^9/L",
             "ref_low": 150, "ref_high": 400}]
    a = recommend(rows, intake={"age": 60, "sex": "male"}, conn=conn)
    assert a.critical_alerts[0]["canonical"] == "platelets"
    assert all(o.kind == "referral" for o in a.options)
    assert a.options[0].id == "thrombocytopenia-review"


def test_homocysteine_is_a_referral_not_a_blind_supplement(conn):
    rows = [{"analyte": "Homocysteine", "value": 18, "unit": "µmol/L",
             "ref_low": 5, "ref_high": 15}]
    a = recommend(rows, intake={"age": 45, "sex": "female"}, conn=conn)
    assert a.options[0].id == "homocysteine-review"
    assert a.options[0].kind == "referral"
    assert a.options[0].dose_text is None


def test_b12_pattern_catches_high_mma_with_normal_b12(conn):
    rows = [
        {"analyte": "Vitamin B12", "value": 350, "unit": "pmol/L", "ref_low": 219, "ref_high": 773},
        {"analyte": "Methylmalonic acid", "value": 400, "unit": "nmol/L", "ref_low": 0, "ref_high": 270},
    ]
    a = recommend(rows, intake={"age": 60, "sex": "female"}, conn=conn)
    assert a.options[0].id == "oral-b12"


def test_score_parts_are_exposed_and_rank_the_referral_first(conn):
    rows = [{"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6}]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    assert a.options[0].id == "ldl-review"
    curcumin = next(o for o in a.options if o.id == "curcumin-ldl")
    assert a.options[0].score > curcumin.score
    for option in a.options:
        assert {"match", "evidence", "severity", "rank_hint"} <= set(option.score_parts)
        assert 0 <= option.score_parts["match"] <= 1


def test_newborn_critical_limits_are_age_specific(conn):
    high = recommend(
        [{"analyte": "Potassium", "value": 7.2, "unit": "mmol/L",
          "ref_low": 3.7, "ref_high": 5.2}],
        intake={"age": 0, "sex": "male"}, conn=conn,
    )
    assert high.critical_alerts[0]["age_group"] == "newborn"
    assert high.critical_alerts[0]["limit"] == 7.1

    not_adult_critical = recommend(
        [{"analyte": "Potassium", "value": 6.5, "unit": "mmol/L",
          "ref_low": 3.7, "ref_high": 5.2}],
        intake={"age": 0, "sex": "male"}, conn=conn,
    )
    assert not_adult_critical.critical_alerts == []


def test_vitamin_d_lifestyle_option_is_offered_after_d3(conn):
    rows = [{"analyte": "25-hydroxyvitamin D", "value": 35, "unit": "nmol/L",
             "ref_low": 75, "ref_high": 250}]
    a = recommend(rows, intake={"age": 35, "sex": "female"}, conn=conn)
    assert a.options[0].id == "vitamin-d3"
    assert any(o.id == "vitamin-d-lifestyle" and o.kind == "lifestyle" for o in a.options)


def test_child_critical_alert_is_labelled_as_adult_limits(conn):
    rows = [{"analyte": "Potassium", "value": 6.5, "unit": "mmol/L",
             "ref_low": 3.7, "ref_high": 5.2}]
    a = recommend(rows, intake={"age": 8, "sex": "male"}, conn=conn)
    assert a.critical_alerts[0]["age_group"] == "child"
    assert "paediatric" in a.critical_alerts[0]["age_note"].lower()


def test_rules_fingerprint_is_stable_and_short():
    from materia.recommend import rules_fingerprint

    first = rules_fingerprint()
    assert len(first) == 12
    assert first == rules_fingerprint()


def test_reduced_egfr_is_a_referral(conn):
    rows = [{"analyte": "eGFR", "value": 45, "unit": "mL/min/1.73m2",
             "ref_low": 90, "ref_high": 200}]
    a = recommend(rows, intake={"age": 65, "sex": "male"}, conn=conn)
    assert a.options[0].id == "renal-review"
    assert a.options[0].kind == "referral"


def test_reduced_egfr_flags_magnesium_and_vetoes_below_30(conn):
    rows = [
        {"analyte": "Magnesium", "value": 0.60, "unit": "mmol/L", "ref_low": 0.70, "ref_high": 0.91},
        {"analyte": "eGFR", "value": 45, "unit": "mL/min/1.73m2", "ref_low": 90, "ref_high": 200},
    ]
    a = recommend(rows, intake={"age": 65, "sex": "male"}, conn=conn)
    mg = next(o for o in a.options if o.id == "magnesium-oral")
    assert "reduced eGFR" in mg.safety_flags

    rows[1]["value"] = 25
    a = recommend(rows, intake={"age": 65, "sex": "male"}, conn=conn)
    assert all(o.id != "magnesium-oral" for o in a.options)
    assert any(w.id == "magnesium-oral" for w in a.withheld)


def test_curcumin_flags_raised_liver_enzymes(conn):
    rows = [{"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6},
            {"analyte": "ALT", "value": 65, "unit": "U/L", "ref_low": 4, "ref_high": 36}]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    curcumin = next(o for o in a.options if o.id == "curcumin-ldl")
    assert "raised ALT" in curcumin.safety_flags


def test_berberine_flags_raised_liver_enzymes(conn):
    rows = [{"analyte": "HbA1c", "value": 5.9, "unit": "%", "ref_low": 4.0, "ref_high": 5.6},
            {"analyte": "ALT", "value": 65, "unit": "U/L", "ref_low": 4, "ref_high": 36}]
    a = recommend(rows, intake={"age": 52, "sex": "male"}, conn=conn)
    berberine = next(o for o in a.options if o.id == "berberine-dysglycaemia")
    assert "raised ALT" in berberine.safety_flags


def test_raised_inr_flags_bleeding_risk_options(conn):
    base = {"analyte": "INR", "value": 3.5, "unit": "ratio", "ref_low": 0.8, "ref_high": 1.2}
    ldl = recommend(
        [{"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6}, base],
        intake={"age": 55, "sex": "male"}, conn=conn,
    )
    assert "raised INR" in next(o for o in ldl.options if o.id == "curcumin-ldl").safety_flags

    tg = recommend(
        [{"analyte": "Triglycerides", "value": 3.2, "unit": "mmol/L",
          "ref_low": 0.4, "ref_high": 1.7}, base],
        intake={"age": 55, "sex": "male"}, conn=conn,
    )
    assert "raised INR" in next(o for o in tg.options if o.id == "fish-oil-triglycerides").safety_flags


def test_low_platelets_flag_bleeding_risk_options(conn):
    rows = [
        {"analyte": "LDL", "value": 3.8, "unit": "mmol/L", "ref_low": 0, "ref_high": 2.6},
        {"analyte": "Platelets", "value": 80, "unit": "10^9/L", "ref_low": 150, "ref_high": 400},
    ]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    assert "low platelets" in next(o for o in a.options if o.id == "curcumin-ldl").safety_flags


def test_high_uric_acid_is_lifestyle_first(conn):
    rows = [{"analyte": "Uric acid", "value": 550, "unit": "µmol/L",
             "ref_low": 238, "ref_high": 511}]
    a = recommend(rows, intake={"age": 50, "sex": "male"}, conn=conn)
    assert a.options[0].id == "urate-lifestyle"
    assert a.options[0].dose_text is None


def test_raised_bilirubin_is_a_referral(conn):
    rows = [{"analyte": "Bilirubin", "value": 35, "unit": "µmol/L",
             "ref_low": 3, "ref_high": 20}]
    a = recommend(rows, intake={"age": 50, "sex": "male"}, conn=conn)
    assert a.options[0].id == "bilirubin-review"
    assert a.options[0].kind == "referral"


def test_low_albumin_is_a_referral(conn):
    rows = [{"analyte": "Albumin", "value": 30, "unit": "g/L",
             "ref_low": 34, "ref_high": 54}]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    assert a.options[0].id == "albumin-review"
    assert a.options[0].kind == "referral"


def test_high_platelets_is_a_referral(conn):
    rows = [{"analyte": "Platelets", "value": 600, "unit": "10^9/L",
             "ref_low": 150, "ref_high": 400}]
    a = recommend(rows, intake={"age": 50, "sex": "female"}, conn=conn)
    assert a.options[0].id == "platelet-review"
    assert a.options[0].kind == "referral"


import pytest


@pytest.mark.parametrize("analyte,value,unit,ref_low,ref_high", [
    ("Glucose", 11.5, "mmol/L", 3.9, 5.5),
    ("Calcium", 1.70, "mmol/L", 2.15, 2.55),
    ("Sodium", 128, "mmol/L", 135, 145),
    ("Haemoglobin", 95, "g/L", 120, 160),
    ("INR", 4.5, "ratio", 0.8, 1.2),
])
def test_newborn_limits_are_applied_to_all_supported_analytes(
    conn, analyte, value, unit, ref_low, ref_high
):
    rows = [{"analyte": analyte, "value": value, "unit": unit,
             "ref_low": ref_low, "ref_high": ref_high}]
    newborn = recommend(rows, intake={"age": 0, "sex": "male"}, conn=conn)
    adult = recommend(rows, intake={"age": 30, "sex": "male"}, conn=conn)
    assert newborn.critical_alerts, f"{analyte} should be critical in a newborn"
    assert not adult.critical_alerts, f"{analyte} should not be adult-critical at this value"


def test_low_platelets_is_a_referral_when_not_critical(conn):
    rows = [{"analyte": "Platelets", "value": 80, "unit": "10^9/L",
             "ref_low": 150, "ref_high": 400}]
    a = recommend(rows, intake={"age": 50, "sex": "female"}, conn=conn)
    assert a.options[0].id == "thrombocytopenia-review"
    assert a.options[0].kind == "referral"
    assert a.critical_alerts == []


def test_high_free_t4_is_a_referral(conn):
    rows = [
        {"analyte": "Free T4", "value": 30, "unit": "pmol/L", "ref_low": 12, "ref_high": 22},
        {"analyte": "TSH", "value": 0.02, "unit": "mIU/L", "ref_low": 0.4, "ref_high": 4.8},
    ]
    a = recommend(rows, intake={"age": 40, "sex": "female"}, conn=conn)
    assert a.options[0].id == "hyperthyroid-review"
    assert a.options[0].kind == "referral"


def test_amino_acid_abnormality_is_a_referral(conn):
    rows = [
        {"analyte": "Methionine", "value": 8, "unit": "µmol/L", "ref_low": 10, "ref_high": 33},
        {"analyte": "Tryptophan", "value": 20, "unit": "µmol/L", "ref_low": 24, "ref_high": 52},
    ]
    a = recommend(rows, intake={"age": 54, "sex": "male"}, conn=conn)
    assert a.options[0].id == "amino-acid-review"
    assert a.options[0].kind == "referral"
    assert a.options[0].dose_text is None


def test_coverage_tells_interpreted_from_no_rule_from_no_match(conn):
    """The three states a practitioner must be able to tell apart."""
    rows = [
        {"analyte": "Copper-serum", "value": 8.1, "unit": "µmol/L",
         "ref_low": 11, "ref_high": 22},                       # rule fires
        {"analyte": "Urine iodine", "value": 34, "unit": "µg/L",
         "ref_low": 100, "ref_high": None},                    # rule exists, no match
        {"analyte": "Creat Corr. Iodine", "value": 155, "unit": "µg/L",
         "ref_low": 100, "ref_high": None},
        # a specimen-quality index, never a finding a rule should interpret: stays rule-less
        {"analyte": "Haemolysis Index", "value": 60, "unit": "", "flag": "H",
         "ref_low": None, "ref_high": 40},                     # no rule at all
        {"analyte": "LDL", "value": 3.0, "unit": "mmol/L",
         "ref_low": None, "ref_high": 4.1},                    # in range
    ]
    a = recommend(rows, intake={"age": 35, "sex": "male"}, conn=conn)
    cov = a.coverage
    assert cov["results"] == 5
    by_name = {item["analyte"]: item for item in cov["items"]}
    assert by_name["Copper-serum"]["status"] == "interpreted"
    assert "copper_low" in by_name["Copper-serum"]["patterns"]
    assert by_name["Urine iodine"]["status"] == "no_match"
    assert by_name["Urine iodine"]["has_rule"] is True
    assert by_name["Haemolysis Index"]["status"] == "no_rule"
    assert by_name["Haemolysis Index"]["has_rule"] is False
    assert "LDL" not in by_name                     # in range, not covered here
    assert cov["uncovered_analytes"] == ["Haemolysis Index"]


def test_every_note_carries_the_curated_sentence_and_its_chunk(conn):
    rows = [{"analyte": "Copper-serum", "value": 8.1, "unit": "µmol/L",
             "ref_low": 11, "ref_high": 22}]
    a = recommend(rows, intake={"age": 35, "sex": "male"}, conn=conn)
    option = next(o for o in a.options if o.id == "copper-review")
    assert option.safety_notes
    for note in option.safety_notes:
        assert note.get("chunk_id")
        assert note.get("label")


def test_assessment_candidates_are_empty_unless_proposals_are_given(conn):
    rows = [{"analyte": "Ferritin", "value": 8, "unit": "ng/mL",
             "ref_low": 15, "ref_high": 150}]
    plain = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    assert plain.candidates == []
    assert plain.as_dict()["candidates"] == []
    assert plain.proposals_rejected == []
    assert plain.as_dict()["proposals_rejected"] == []
    assert "CONSIDERED, NOT CONFIRMED" not in render_text(plain)


def test_coverage_items_name_the_proposed_rules_that_reach_them(conn):
    # the lab flagged it, so it is a coverage item; no rule fires on it
    rows = [{"analyte": "Ferritin", "value": 45, "unit": "ng/mL", "flag": "L",
             "ref_low": 15, "ref_high": 150}]
    a = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn,
                  proposals=[{"id": "iron_deficiency"}, {"id": "no_such_rule"}])
    item = next(i for i in a.coverage["items"] if i["canonical"] == "ferritin")
    assert item["candidates"] == ["iron_deficiency"]
    # a candidate is not a match: the item's status is decided by the engine alone
    assert item["status"] == "no_match"
    assert item["patterns"] == []

    plain = recommend(rows, intake={"age": 42, "sex": "female"}, conn=conn)
    plain_item = next(i for i in plain.coverage["items"] if i["canonical"] == "ferritin")
    assert plain_item["candidates"] == []


def test_rule_reach_is_cached_and_can_be_cleared():
    """coverage_report asks for the reach map once per assessment; re-parsing the rule
    file there cost seconds on the review-cases endpoint."""
    from materia.clinical import clear_rule_reach_cache, rule_reach

    clear_rule_reach_cache()
    first = rule_reach()
    assert rule_reach() is first          # one parse, one shared map
    clear_rule_reach_cache()
    second = rule_reach()
    assert second is not first            # the cache really was dropped
    assert second == first


def test_rule_loaders_are_cached_and_can_be_cleared():
    """Both rule files parse in ~60 ms, and a 51-case review pass asked for each 51
    times -- that was the bulk of the review-cases endpoint's 10 s budget."""
    from materia.clinical import clear_rule_reach_cache, load_patterns
    from materia.recommend import clear_recommendations_cache

    clear_rule_reach_cache()
    clear_recommendations_cache()
    patterns = load_patterns()
    rules = load_recommendations()
    assert patterns                     # non-empty, so the identity check means something
    assert rules
    assert load_patterns() is patterns          # one parse, one shared list
    assert load_recommendations() is rules

    clear_rule_reach_cache()                    # the rule-file entry point clears both
    clear_recommendations_cache()
    assert load_patterns() is not patterns      # both caches really were dropped
    assert load_recommendations() is not rules
    assert load_patterns() == patterns          # and they reparse to the same rules
    assert load_recommendations() == rules


def test_coverage_no_match_says_what_was_compared(conn):
    """'Rule checked, no match' is not enough: the row carries the numbers compared.

    The real panel's iodine case: the raw urine value is high, the creatinine-corrected
    value is inside the interval, so the deficiency rule correctly does not fire. A row
    that says only 'checked, no match' leaves the practitioner unable to tell that from a
    rule that was never written.
    """
    rows = [
        # the lab printed "H" on the raw value; there is no high limit to derive it from
        {"analyte": "Urine iodine", "value": 399, "unit": "µg/L", "flag": "H",
         "ref_low": 100, "ref_high": None},
        {"analyte": "Creat Corr. Iodine", "value": 155, "unit": "µg/L", "ref_low": 100, "ref_high": None},
    ]
    a = recommend(rows, intake={"age": 35, "sex": "male"}, conn=conn)
    item = next(i for i in a.coverage["items"] if i["canonical"] == "urine_iodine")
    assert item["status"] == "no_match"
    assert [entry["rule"] for entry in item["why"]] == ["iodine_low"]
    entry = item["why"][0]
    assert entry["label"] == "Low iodine intake pattern"
    assert "dilute" in entry["note"]
    sentences = " ".join(c["sentence"] for c in entry["criteria"] if not c["ok"])
    assert "155" in sentences and "not below" in sentences
    assert "Creatinine-corrected urine iodine" in sentences   # the catalogue's own name
    # Only the branch that decided the non-match is shown, not every branch in the rule.
    assert len(entry["criteria"]) == 1
    # An item with no checked rule explains nothing rather than pretending to.
    assert all(i["why"] == [] for i in a.coverage["items"] if i["status"] != "no_match")


def test_electrolyte_and_haematology_analytes_get_cited_referrals(conn):
    """The new vocabulary must produce a cited, dose-less next step from the lab's interval.

    Each rule triggers on `ref: low` / `ref: high`, i.e. the interval the report printed —
    no threshold was invented for any of them.
    """
    rows = [
        {"analyte": "Sodium", "value": 132, "unit": "mmol/L", "ref_low": 135, "ref_high": 145},
        {"analyte": "Potassium", "value": 5.9, "unit": "mmol/L", "ref_low": 3.5, "ref_high": 5.5},
        {"analyte": "Urea", "value": 11.0, "unit": "mmol/L", "ref_low": 3.0, "ref_high": 8.0},
        {"analyte": "ALP", "value": 160, "unit": "U/L", "ref_low": 35, "ref_high": 110},
        {"analyte": "Total Protein", "value": 61, "unit": "g/L", "ref_low": 66, "ref_high": 83},
        {"analyte": "White cell count", "value": 2.9, "unit": "10^9/L", "ref_low": 3.5, "ref_high": 10.0},
        {"analyte": "Haematocrit", "value": 0.58, "unit": "", "ref_low": 0.40, "ref_high": 0.54},
        {"analyte": "Lipase", "value": 300, "unit": "U/L", "ref_low": 0, "ref_high": 160},
    ]
    a = recommend(rows, intake={"age": 55, "sex": "male"}, conn=conn)
    fired = {p.id for p in a.patterns}
    assert {"sodium_out_of_range", "potassium_out_of_range", "urea_out_of_range",
            "alp_out_of_range", "total_protein_out_of_range", "white_cell_abnormality",
            "erythrocytosis", "lipase_elevated"} <= fired
    options = {o.pattern: o for o in a.options}
    for pattern_id in fired:
        option = options.get(pattern_id)
        assert option is not None, f"{pattern_id} fired with no option"
        assert option.kind == "referral"          # nothing here is a supplement
        assert option.dose_text is None
        assert option.evidence, f"{pattern_id} option cites nothing"
    # Every abnormal result is now interpreted, so the coverage panel stops reporting a gap.
    assert a.coverage["no_rule"] == 0


def test_hormone_panel_gets_cited_referrals_not_supplements(conn):
    """The hormone panel is interpreted only where the source explains it.

    Reference intervals for these analytes are sex-, age- and cycle-specific, so every rule
    reads the interval the report printed; the citation carries what the abnormality means.
    """
    rows = [
        {"analyte": "FSH", "value": 30.0, "unit": "IU/L", "ref_low": None, "ref_high": 10.0},
        {"analyte": "Cortisol am", "value": 900, "unit": "nmol/L", "ref_low": 100, "ref_high": 535},
        {"analyte": "S-Insulin", "value": 28.0, "unit": "mU/L", "ref_low": 3.0, "ref_high": 15.0},
        {"analyte": "SHBG", "value": 8.0, "unit": "nmol/L", "ref_low": 10.0, "ref_high": 70.0},
        {"analyte": "Eosinophils", "value": 0.9, "unit": "10^9/L", "ref_low": 0.0, "ref_high": 0.6},
    ]
    a = recommend(rows, intake={"age": 45, "sex": "male"}, conn=conn)
    fired = {p.id for p in a.patterns}
    assert {"gonadal_hormone_abnormality", "adrenal_hormone_abnormality", "insulin_elevated",
            "shbg_out_of_range", "eosinophilia"} <= fired
    by_pattern = {o.pattern: o for o in a.options}
    for pattern_id in fired:
        option = by_pattern.get(pattern_id)
        assert option and option.dose_text is None and option.kind == "referral"
        assert option.evidence
    # The insulin citation is the /lab-tests/ page, a different URL scheme from the encyclopedia.
    insulin = by_pattern["insulin_elevated"]
    cited = " ".join(str(getattr(e, "chunk_id", e)) for e in insulin.evidence)
    assert "lab-insulin-in-blood-test" in cited
    assert a.coverage["no_rule"] == 0


def test_gonadal_pattern_cites_the_hormone_it_actually_interprets():
    """A referral that fires on testosterone must cite the testosterone interpretation.

    The pattern triggered on testosterone and free testosterone but cited only the FSH, LH,
    oestradiol and sampling-time chunks, so a panel whose only abnormality was testosterone
    got a referral with nothing behind it for that analyte.
    """
    from materia.clinical import load_patterns

    pattern = next(p for p in load_patterns() if p["id"] == "gonadal_hormone_abnormality")
    cited = " ".join(pattern["citations"])
    assert "medlineplus-003707#006" in cited          # testosterone: what abnormal means
    assert "medlineplus-003707#001" in cited          # the 07:00-10:00 sampling window

    import yaml
    from materia.clinical import RULES_DIR

    rules = yaml.safe_load((RULES_DIR / "recommendations.yaml").read_text())
    options = rules.get("recommendations") or rules.get("options") or next(iter(rules.values()))
    option = next(o for o in options if o["id"] == "gonadal-hormone-review")
    assert any("003707" in str(chunk) for chunk in option["evidence"])
