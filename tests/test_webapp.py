"""Smoke tests for the local web app. No model is required."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from materia.webapp import server


@pytest.fixture()
def live_server(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "FEEDBACK", tmp_path / "feedback.jsonl")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def get(url: str) -> tuple[int, bytes, str]:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers.get("Content-Type", "")


def post(url: str, payload: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_amino_sample_payload_has_rows_and_lab_flags():
    server.SESSIONS.pop("sample", None)
    payload = server._sample_payload("amino")
    assert payload["session"] == "sample"
    assert payload["doc"]["sample"] is True
    assert len(payload["rows"]) == 12
    flags = [row for row in payload["rows"] if row["flag"]]
    assert {row["analyte"] for row in flags} == {"Methionine", "Tryptophan", "Phenylalanine"}
    assert all(row["conf"] is None for row in payload["rows"])
    assert all(row["status"] == "review" for row in flags)


def test_public_row_derives_range_flag_and_review():
    row = server._public_row(
        {"analyte": "Ferritin", "value": 4, "unit": "µg/L", "ref_low": 15, "ref_high": 150},
        "2026-01-01",
    )
    assert row["flag"] == "L"
    assert row["status"] == "review"
    assert row["issues"] == []

    clean = server._public_row(
        {"analyte": "Ferritin", "value": 80, "unit": "µg/L", "ref_low": 15, "ref_high": 150},
        "2026-01-01",
    )
    assert clean["flag"] is None
    assert clean["status"] == "ready"


def test_date_only_when_printed():
    assert server._iso_date("Date Collected: 01/15/2012") == "2012-01-15"
    assert server._iso_date("no date here") is None


def test_day_first_date_is_read_day_first():
    """An Australian report prints 19/12/2025. Read month-first that is month 19: the
    date came back None and every row was flagged "no collection date"."""
    assert server._iso_date("Collected 19/12/2025 08:02") == "2025-12-19"
    assert server._iso_date("Collected\n19 Dec 2025 08:02") is None      # not the numeric form


def test_ambiguous_date_is_not_guessed():
    # 03/04/2025 could be either order; a wrong collection date is a wrong result.
    assert server._iso_date("Collected 03/04/2025") is None
    # Once the page itself shows a day above 12, the order is settled for every date.
    assert server._iso_date("Collected 03/04/2025\nReceived 19/04/2025") == "2025-04-03"


def test_collection_date_outranks_a_stray_date_in_the_text():
    # A month-first collection date, with a day-first date in the comment prose below it.
    assert server._iso_date("Collected 12/19/2025\nComment: since 15/09/2025") == "2025-12-19"


def test_page_label_describes_what_was_read():
    assert server._page_label([1], 16) == "Page 1 of 16"
    assert server._page_label([1, 2, 3], 3) == "All 3 pages"
    assert server._page_label([1, 2, 3], 16) == "Pages 1–3 of 16"
    assert server._page_label([], None) == "Page 1"


def test_merge_keeps_one_row_per_printed_value():
    pages = [
        (2, [{"analyte": "Cholesterol", "value": 5.7, "unit": "mmol/L", "ref_low": None,
              "ref_high": 5.6, "ref_text": "<5.6", "lab_flag": "H"}]),
        (5, [{"analyte": "Cholesterol", "value": 5.7, "unit": "mmol/L", "ref_low": None,
              "ref_high": 5.6, "ref_text": "<5.6", "lab_flag": "H"},
             {"analyte": "HDL", "value": 1.63, "unit": "mmol/L", "ref_low": 0.89,
              "ref_high": None, "ref_text": ">0.89", "lab_flag": None}]),
    ]
    merged = server._merge_pages(pages)
    assert [r["analyte"] for r in merged] == ["Cholesterol", "HDL"]
    assert merged[0]["page"] == 2       # the page it was first read from
    assert merged[1]["page"] == 5


def test_multi_page_report_is_read_from_the_text_layer(tmp_path, monkeypatch):
    """The whole upload path, with no model, on a digital 2-page report."""
    import pymupdf

    def raise_if_called(image):  # the text layer must be enough
        raise AssertionError(f"OCR was called for {image}")

    monkeypatch.setattr(server, "_run_ocr", raise_if_called)

    header = [
        "Synthetic Pathology Report", "Lab ID 000000000",
        "Collected 19/12/2025 08:02", "These results may be an incomplete extract.",
        "Accredited for compliance with NPAAC standards and ISO 15189",
    ]
    table = ["Test Name", "Result", "Reference", "Interval", "Units"]
    page_two = header + ["Biochemistry"] + table + [
        "Sodium", "140", "135 - 145", "mmol/L",
        "Cholesterol", "5.7 H", "<5.6", "mmol/L",
    ]
    page_five = header + ["Lipid Profile"] + table + [
        "HDL", "1.63", ">0.89", "mmol/L",
    ]
    path = tmp_path / "report.pdf"
    doc = pymupdf.open()
    for lines in (page_two, page_five):
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 16
    doc.save(str(path))
    doc.close()

    payload = server._extract_upload("report.pdf", path.read_bytes(), "application/pdf")
    doc_info = payload["doc"]
    assert doc_info["provenance"] == "Text layer read"
    assert doc_info["collected"] == "2025-12-19"
    assert doc_info["page_count"] == 2
    assert doc_info["pages"] == [1, 2]

    rows = {row["analyte"]: row for row in payload["rows"]}
    assert set(rows) == {"Sodium", "Cholesterol", "HDL"}
    assert rows["Sodium"]["value"] == 140.0
    assert rows["Sodium"]["page"] == 1
    assert rows["HDL"]["page"] == 2
    assert rows["HDL"]["ref_low"] == 0.89 and rows["HDL"]["ref_high"] is None
    assert rows["Cholesterol"]["flag"] == "H"
    assert rows["Cholesterol"]["flag_kind"] == "lab"
    assert rows["Cholesterol"]["status"] == "review"   # the lab flagged it
    assert rows["Sodium"]["status"] == "ready"
    assert rows["HDL"]["status"] == "ready"


def test_index_and_assets(live_server):
    status, body, ctype = get(live_server + "/")
    assert status == 200 and b"materia" in body and "text/html" in ctype
    status, body, ctype = get(live_server + "/app.js")
    assert status == 200 and b"loadSample" in body
    assert "javascript" in ctype


def test_nutrient_sample_payload_reaches_recommendations():
    server.SESSIONS.pop("sample", None)
    payload = server._sample_payload("nutrient")
    assert payload["doc"]["sample"] is True
    assert "nutrient" in payload["doc"]["title"].lower()
    assert len(payload["rows"]) == 12
    flags = {row["analyte"]: row["flag"] for row in payload["rows"] if row["flag"]}
    assert flags["Ferritin"] == "L"
    assert flags["Triglycerides"] == "H"
    assessment = server.build_recommendation(
        payload["rows"], intake={"age": 42, "sex": "female"}
    )
    pattern_ids = {p.id for p in assessment.patterns}
    assert {"iron_deficiency", "b12_deficiency", "vitamin_d_insufficiency",
            "high_triglycerides", "elevated_ldl"} <= pattern_ids
    assert any(o.id == "oral-iron-alternate-day" for o in assessment.options)


def test_sample_endpoint_defaults_to_nutrient(live_server):
    server.SESSIONS.pop("sample", None)
    status, body, _ = get(live_server + "/api/lab/sample")
    assert status == 200
    payload = json.loads(body)
    assert payload["sample"] is True
    assert "nutrient" in payload["doc"]["title"].lower()


def test_sample_page_panels(live_server):
    for panel in ("amino", "nutrient"):
        status, body, ctype = get(f"{live_server}/api/lab/sample/page?panel={panel}")
        assert status == 200
        assert ctype.startswith("image/png")
        assert len(body) > 1000


def test_amino_sample_endpoint(live_server):
    server.SESSIONS.pop("sample", None)
    status, body, _ = get(live_server + "/api/lab/sample?panel=amino")
    assert status == 200
    payload = json.loads(body)
    assert "amino" in payload["doc"]["title"].lower()
    assert len(payload["rows"]) == 12


def test_feedback_writes_jsonl(live_server, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "FEEDBACK", tmp_path / "feedback.jsonl")
    status, payload = post(live_server + "/api/feedback", {"message": "Clear and calm."})
    assert status == 200 and payload["ok"] is True
    lines = (tmp_path / "feedback.jsonl").read_text().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["message"] == "Clear and calm."


def test_static_traversal_is_blocked(live_server):
    status, _, _ = get(live_server + "/../HANDOVER.md")
    assert status == 404


def test_recommend_endpoint_returns_cited_assessment(live_server):
    status, payload = post(f"{live_server}/api/recommend", {
        "intake": {"age": 42, "sex": "female"},
        "rows": [
            {"analyte": "Ferritin", "value": 8, "unit": "ng/mL", "ref_low": 15, "ref_high": 150},
            {"analyte": "Haemoglobin", "value": 105, "unit": "g/L", "ref_low": 120, "ref_high": 160},
        ],
    })
    assert status == 200
    assert payload["patterns"][0]["id"] == "iron_deficiency"
    assert payload["recommendations"][0]["intervention"] == "Oral iron"
    assert payload["recommendations"][0]["evidence"][0]["chunk_id"]
    assert payload["recommendations"][0]["dose"]["chunk_id"] == "pmc-pmc13449291#030"


def test_recommend_endpoint_rejects_empty_rows(live_server):
    status, payload = post(f"{live_server}/api/recommend", {"rows": []})
    assert status == 422
    assert "No lab rows" in payload["error"]


def test_chat_endpoint_is_grounded_in_the_assessment(live_server):
    assessment = {
        "intake": {"age": 42, "sex": "female", "contexts": []},
        "patterns": [{"label": "Iron deficiency pattern", "status": "likely", "confidence": 0.82,
                      "citations": ["pmc-pmc13449291#025"]}],
        "recommendations": [{
            "id": "oral-iron-alternate-day", "intervention": "Oral iron", "grade": "B",
            "goal": "Restore iron stores.",
            "dose": {"text": "60–120 mg elemental iron on alternate days",
                     "chunk_id": "pmc-pmc13449291#030"},
            "evidence": [{"chunk_id": "pmc-pmc13449291#030",
                          "text": "Morning dosing with 60-120 mg elemental iron on alternate days."}],
            "monitoring": {"text": "Recheck ferritin at 8–12 weeks.", "chunk_id": "pmc-pmc13449291#035"},
            "safety": {"flags": [], "notes": []}, "notes": [],
        }],
        "withheld": [], "gaps": [],
    }
    status, payload = post(f"{live_server}/api/chat", {
        "message": "What dose of iron?", "assessment": assessment, "use_model": False,
    })
    assert status == 200
    assert "60–120 mg" in payload["answer"]
    assert payload["grounded"] is True


def test_review_endpoint_writes_a_local_label(live_server, tmp_path, monkeypatch):
    path = tmp_path / "reviews.jsonl"
    monkeypatch.setattr(server, "REVIEWS", path)
    status, payload = post(f"{live_server}/api/review", {
        "session": "sample", "option_id": "oral-iron-alternate-day",
        "decision": "accept", "reason": "Fits the iron pattern.",
    })
    assert status == 200
    assert payload["ok"] is True
    entry = json.loads(path.read_text().strip())
    assert entry["option_id"] == "oral-iron-alternate-day"
    assert entry["decision"] == "accept"
    assert entry["engine_version"]
    assert len(entry["rules_hash"]) == 12

    status, body, _ctype = get(f"{live_server}/api/review/export")
    assert status == 200
    assert b"oral-iron-alternate-day" in body


def test_review_endpoint_rejects_unknown_decision(live_server):
    status, payload = post(f"{live_server}/api/review", {
        "option_id": "x", "decision": "maybe",
    })
    assert status == 422


def test_review_cases_endpoint_returns_assessments(live_server):
    status, body, _ctype = get(f"{live_server}/api/review/cases")
    payload = json.loads(body)
    assert status == 200
    assert len(payload["cases"]) >= 30
    first = payload["cases"][0]
    assert first["id"]
    assert first["assessment"]["patterns"] is not None
    assert "recommendations" in first["assessment"]
    assert "labels" in payload


def test_table_score_prefers_a_lab_table_over_a_cover_page():
    assert server._table_score("Ferritin 18 µg/L 15–150 L") > server._table_score(
        "Sample Report\nOrdering Physician\nDate of Report"
    )


def test_patient_header_is_read_not_retyped():
    """The report prints DOB and sex; the practitioner should not have to type them."""
    payload = server._patient_header(
        "JOSHUA THOMSON\nLab ID 519370997\nDOB 13/08/1990 (35 Yrs MALE)\n"
        "Collected 19/12/2025 08:02\n"
    )
    assert payload["dob"] == "1990-08-13"
    assert payload["sex"] == "male"
    assert payload["age_printed"] == 35
    assert server._age_at(payload["dob"], "2025-12-19") == 35


def test_patient_header_leaves_an_ambiguous_dob_unread():
    assert "dob" not in server._patient_header("DOB 03/04/1990 (36 Yrs FEMALE)")
    assert server._patient_header("DOB 03/04/1990 (36 Yrs FEMALE)")["sex"] == "female"


def test_headerless_single_result_is_read_but_prose_is_not():
    """A value printed under the page footer, with no column header above it."""
    page = (
        "Test Name\nResult\nReference\nInterval\nUnits\n"
        "Thyroid Peroxidase Ab\n32.2 H\n<5.6\nIU/mL\n"
        "Comments\n"
        "Raised levels may occur in prodromal hypothyroidism before TSH elevations occur.\n"
        "EA\n"
        "25-OH Vitamin D\n108\nnmol/L\n50 - 150\n"
        "Comments\nAdequate Vitamin D.\n"
    )
    rows = {row["analyte"]: row for row in server.labtext.extract_rows(page)}
    assert rows["25-OH Vitamin D"]["value"] == 108.0
    assert rows["25-OH Vitamin D"]["unit"] == "nmol/L"
    assert rows["25-OH Vitamin D"]["ref_high"] == 150.0
    # the comment paragraph did not become a result
    assert set(rows) == {"Thyroid Peroxidase Ab", "25-OH Vitamin D"}


def test_bulk_confirm_only_confirms_the_clean_rows(live_server):
    server.SESSIONS["bulk"] = {
        "doc": {"patient": {}},
        "rows": [
            {"analyte": "Sodium", "status": "ready", "review_reason": None},
            {"analyte": "Copper", "status": "review", "review_reason": "outside range"},
        ],
        "dir": None,
    }
    body = json.dumps({"session": "bulk", "plausible": True}).encode()
    req = urllib.request.Request(
        live_server + "/api/lab/confirm", data=body, headers={"Content-Type": "application/json"}
    )
    data = json.loads(urllib.request.urlopen(req, timeout=10).read())
    assert data["confirmed"] == ["Sodium"]
    assert data["count"] == 1
    assert server.SESSIONS["bulk"]["rows"][1]["status"] == "review"


def test_unitless_results_do_not_go_to_review_for_a_missing_unit():
    """eGFR, haematocrit and a ratio are legitimately printed with no unit."""
    for analyte in ("eGFR", "Haematocrit", "Tot Chol/HDL", "Haemolysis Index"):
        row = server._public_row(
            {"analyte": analyte, "value": 1.0, "unit": "", "ref_low": None, "ref_high": 5.0},
            "2026-01-01",
        )
        assert "no unit" not in row["issues"], analyte
        assert not any("unrecognised unit" in issue for issue in row["issues"]), analyte
    # An analyte that should have a unit still asks for one.
    row = server._public_row(
        {"analyte": "Ferritin", "value": 50, "unit": "", "ref_low": 15, "ref_high": 150},
        "2026-01-01",
    )
    assert "no unit" in row["issues"]


def _two_page_report(tmp_path, *, table_on_second_page: bool = False):
    """A 2-page PDF whose second page is a cover, not a table."""
    import pymupdf

    header = [
        "Synthetic Pathology Report", "Lab ID 000000000",
        "Collected 19/12/2025 08:02", "These results may be an incomplete extract.",
    ]
    table = ["Test Name", "Result", "Reference", "Interval", "Units"]
    first = header + ["Biochemistry"] + table + ["Sodium", "140", "135 - 145", "mmol/L"]
    second = header + (["Interpretation"] + ["This page carries no table."] if not table_on_second_page
                       else ["Lipid Profile"] + table + ["HDL", "1.63", ">0.89", "mmol/L"])
    path = tmp_path / "report.pdf"
    doc = pymupdf.open()
    for lines in (first, second):
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_text((72, y), line, fontsize=11)
            y += 16
    doc.save(str(path))
    doc.close()
    return path


def test_a_page_without_a_table_can_still_be_viewed(tmp_path, monkeypatch):
    """Extraction renders only the pages that carry a table; the rest must render on demand.

    Before this, every page request for an unparsed page silently returned page 1, so a
    16-page report appeared to have one page.
    """
    monkeypatch.setattr(server, "_run_ocr", lambda image: (_ for _ in ()).throw(AssertionError("OCR")))
    path = _two_page_report(tmp_path)
    payload = server._extract_upload("report.pdf", path.read_bytes(), "application/pdf")
    session = server.SESSIONS[payload["session"]]
    assert session["doc"]["page_count"] == 2
    assert set(session["images"]) == {1}          # only the parsed page was rendered

    rendered = server._session_page_image(session, 2)
    assert rendered is not None and rendered.exists()
    assert rendered.read_bytes().startswith(b"\x89PNG")
    assert session["images"][2] == rendered       # cached, so a second view is free


def test_page_endpoint_serves_the_requested_page_and_ignores_one_outside_the_report(tmp_path, live_server):
    path = _two_page_report(tmp_path)
    payload = server._extract_upload("report.pdf", path.read_bytes(), "application/pdf")
    sid = payload["session"]

    status, body, kind = get(f"{live_server}/api/lab/session/{sid}/page?page=2")
    assert status == 200 and body.startswith(b"\x89PNG")
    second = body

    status, body, kind = get(f"{live_server}/api/lab/session/{sid}/page?page=1")
    assert status == 200
    assert body != second                          # page 2 really is a different image

    # A page that does not exist falls back to the report's own page rather than failing,
    # and the fallback really is that page rather than whatever was cached first.
    status, fallback, kind = get(f"{live_server}/api/lab/session/{sid}/page?page=99")
    assert status == 200 and fallback.startswith(b"\x89PNG")
    status, first, kind = get(f"{live_server}/api/lab/session/{sid}/page?page=1")
    assert fallback == first
