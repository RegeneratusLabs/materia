"""Deterministic clinical layer: findings -> patterns.

This module is deliberately not a model. It normalises a lab report into canonical
findings, applies cited pattern rules, and returns a hypothesis with its supporting and
conflicting evidence. The recommendation layer consumes the pattern; the model only
explains it.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

RULES_DIR = Path(__file__).resolve().parent / "rules"

# Severity order used for sorting and for the "most important first" output.
SEVERITY_RANK = {"critical": 4, "high": 3, "moderate": 2, "low": 1, "unknown": 0}


# --------------------------------------------------------------------------- intake

MED_CONTEXTS = {
    "warfarin": "anticoagulant",
    "apixaban": "anticoagulant",
    "rivaroxaban": "anticoagulant",
    "dabigatran": "anticoagulant",
    "edoxaban": "anticoagulant",
    "clopidogrel": "antiplatelet",
    "aspirin": "antiplatelet",
    "levothyroxine": "thyroid_hormone",
    "thyroxine": "thyroid_hormone",
    "carbamazepine": "antiepileptic",
    "valproate": "antiepileptic",
    "lamotrigine": "antiepileptic",
    "phenytoin": "antiepileptic",
    "methotrexate": "immunosuppression",
    "cyclosporin": "immunosuppression",
    "tacrolimus": "immunosuppression",
    "azathioprine": "immunosuppression",
    "prednisolone": "immunosuppression",
    "metformin": "diabetes",
    "insulin": "diabetes",
    "gliclazide": "diabetes",
    "sertraline": "ssri",
    "fluoxetine": "ssri",
    "escitalopram": "ssri",
    "citalopram": "ssri",
    "paroxetine": "ssri",
    "venlafaxine": "ssri",
    "phenelzine": "ssri",
    "tranylcypromine": "ssri",
    "omeprazole": "ppi",
    "esomeprazole": "ppi",
    "lansoprazole": "ppi",
    "pantoprazole": "ppi",
    "hydrochlorothiazide": "thiazide",
    "hctz": "thiazide",
    "chlorthalidone": "thiazide",
    "indapamide": "thiazide",
}

CONDITION_CONTEXTS = {
    "hemochromatosis": "iron_overload",
    "haemochromatosis": "iron_overload",
    "iron overload": "iron_overload",
    "hypercalcemia": "hypercalcaemia",
    "hypercalcaemia": "hypercalcaemia",
    "high calcium": "hypercalcaemia",
    "kidney stone": "kidney_stones",
    "renal stone": "kidney_stones",
    "nephrolithiasis": "kidney_stones",
    "fish allergy": "fish_allergy",
    "shellfish allergy": "fish_allergy",
    "bleeding disorder": "bleeding_disorder",
    "ragweed": "ragweed_allergy",
    "chrysanthemum": "ragweed_allergy",
    "daisy allergy": "ragweed_allergy",
    "diabetes": "diabetes",
    "liver disease": "liver_disease",
    "fatty liver": "liver_disease",
    "hepatitis": "liver_disease",
    "kidney disease": "kidney_disease",
    "renal impairment": "kidney_disease",
    "epilepsy": "antiepileptic",
    "hypothyroid": "thyroid_hormone",
    "transplant": "transplant",
    "cancer": "cancer_therapy",
    "chemotherapy": "cancer_therapy",
}


@dataclass
class Intake:
    age: int | None = None
    sex: str | None = None
    contexts: set[str] = field(default_factory=set)
    medications: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    symptoms: list[str] = field(default_factory=list)
    raw: str = ""
    missing: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "age": self.age,
            "sex": self.sex,
            "contexts": sorted(self.contexts),
            "medications": self.medications,
            "conditions": self.conditions,
            "symptoms": self.symptoms,
            "missing": self.missing,
        }


def _add_contexts(text: str, intake: Intake) -> None:
    low = text.lower()
    for word, ctx in MED_CONTEXTS.items():
        if re.search(rf"\b{re.escape(word)}\b", low):
            intake.contexts.add(ctx)
    for phrase, ctx in CONDITION_CONTEXTS.items():
        if phrase in low:
            intake.contexts.add(ctx)
    if re.search(r"\bpregnan|\bexpecting\b", low):
        intake.contexts.add("pregnancy")
    if re.search(r"breastfeed|breast-feed|nursing|lactat", low):
        intake.contexts.add("breastfeeding")
    if re.search(r"\bsurgery\b|\boperation\b", low):
        intake.contexts.add("surgery")


def parse_intake(*, text: str = "", data: dict | None = None) -> Intake:
    """Structured intake first, free text second. Never invents a field."""
    data = data or {}
    intake = Intake(
        age=data.get("age"),
        sex=(data.get("sex") or "").lower() or None,
        raw=text or "",
    )
    if intake.age is not None:
        try:
            intake.age = int(intake.age)
        except (TypeError, ValueError):
            intake.age = None
    for key in ("medications", "conditions", "symptoms"):
        value = data.get(key) or []
        if isinstance(value, str):
            value = [value]
        setattr(intake, key, [str(v).strip() for v in value if str(v).strip()])
    for ctx in data.get("contexts") or []:
        intake.contexts.add(str(ctx).strip().lower())

    blob = " ".join([
        text or "",
        " ".join(intake.medications),
        " ".join(intake.conditions),
        " ".join(intake.symptoms),
        str(data.get("notes") or ""),
    ])
    _add_contexts(blob, intake)
    if intake.age is not None and intake.age < 12:
        intake.contexts.add("child")

    if intake.age is None:
        intake.missing.append("age")
    if not intake.sex:
        intake.missing.append("sex")
    if not intake.contexts:
        intake.missing.append("medications/conditions/pregnancy status")
    return intake


# --------------------------------------------------------------------------- catalog

@dataclass
class Analyte:
    id: str
    name: str
    aliases: list[str]
    unit: str
    units: dict[str, float]
    ref: dict[str, list[float]]
    ref_source: str = ""
    critical: dict[str, float] = field(default_factory=dict)


_CATALOG: list[Analyte] | None = None
_ALIASES: dict[str, Analyte] | None = None


def load_catalog() -> list[Analyte]:
    global _CATALOG, _ALIASES
    if _CATALOG is not None:
        return _CATALOG
    raw = yaml.safe_load((RULES_DIR / "analytes.yaml").read_text())
    catalog: list[Analyte] = []
    aliases: dict[str, Analyte] = {}
    for item in raw:
        a = Analyte(
            id=item["id"], name=item["name"], aliases=item.get("aliases") or [],
            unit=item["unit"], units={str(k): float(v) for k, v in (item.get("units") or {}).items()},
            ref={str(k): [float(x) for x in v] for k, v in (item.get("ref") or {}).items()},
            ref_source=item.get("ref_source") or "",
            critical={str(k): float(v) for k, v in (item.get("critical") or {}).items()},
        )
        catalog.append(a)
        for alias in {a.id, a.name.lower(), *(x.lower() for x in a.aliases)}:
            aliases[alias] = a
    _CATALOG, _ALIASES = catalog, aliases
    return catalog


def _aliases() -> dict[str, Analyte]:
    load_catalog()
    assert _ALIASES is not None
    return _ALIASES


def canonicalize(name: str) -> Analyte | None:
    key = re.sub(r"\s+", " ", (name or "").strip().lower())
    key = key.replace("µ", "u").replace("μ", "u")
    aliases = _aliases()
    if key in aliases:
        return aliases[key]
    # Try without a parenthetical suffix and without a trailing colon.
    key2 = re.sub(r"\s*\([^)]*\)", "", key).strip(" :")
    if key2 in aliases:
        return aliases[key2]
    return None


def convert(value: float, from_unit: str, to_unit: str, analyte: Analyte | None) -> float | None:
    if analyte is None:
        return value
    src = (from_unit or "").strip()
    dst = (to_unit or "").strip()
    if not src or not dst or src == dst:
        return value
    factors = analyte.units
    if src not in factors or dst not in factors:
        return None
    # factors are relative to the canonical unit; convert through it
    return value * factors[src] / factors[dst]


# --------------------------------------------------------------------------- findings

@dataclass
class Finding:
    analyte: str
    canonical: str
    value: float | None
    unit: str
    ref_low: float | None
    ref_high: float | None
    direction: str
    severity: str
    page: int | None = None
    # ">" or "<" when the lab printed a bound (">128", "<0.5") instead of a measurement.
    # The true value is then unknown on one side, so a comparison may only assert what
    # the bound already guarantees. See _match_criterion.
    limit: str | None = None
    raw: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "analyte": self.analyte,
            "canonical": self.canonical,
            "value": self.value,
            "unit": self.unit,
            "ref_low": self.ref_low,
            "ref_high": self.ref_high,
            "direction": self.direction,
            "severity": self.severity,
            "limit": self.limit,
            "page": self.page,
        }


def _ref_for(analyte: Analyte, sex: str | None) -> tuple[float | None, float | None]:
    key = "female" if (sex or "").lower().startswith("f") else "male" if sex else "female"
    ref = analyte.ref.get(key) or analyte.ref.get("female") or analyte.ref.get("male")
    if not ref:
        return None, None
    return float(ref[0]), float(ref[1])


def make_finding(row: dict, intake: Intake | None = None) -> Finding | None:
    """One report row -> canonical Finding, or None when there is no usable number."""
    name = str(row.get("analyte") or row.get("name") or "").strip()
    if not name:
        return None
    value = row.get("value")
    limit: str | None = None
    if value is None:
        value_text = str(row.get("value_text") or "").strip()
        m = re.fullmatch(r"([<>])\s*(\d+(?:\.\d+)?)", value_text)
        if not m:
            return None
        # A limit is a bound, not a measurement: "Active B12 >128" is not "B12 = 128".
        # Keep the bound so the row can be shown and compared, but remember that the real
        # value lies beyond it in one direction. The lab's own H/L marker is still used
        # when it printed one; the bound alone never invents a direction.
        limit = m.group(1)
        value = float(m.group(2))
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    analyte = canonicalize(name)
    canonical = analyte.id if analyte else re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    unit = str(row.get("unit") or "").strip()
    ref_low = row.get("ref_low")
    ref_high = row.get("ref_high")
    if analyte:
        if not unit:
            unit = analyte.unit
        if ref_low is None and ref_high is None:
            ref_low, ref_high = _ref_for(analyte, intake.sex if intake else None)
        # Put value and interval in the canonical unit. If the printed unit is not in
        # the catalog, keep the printed value and unit rather than relabelling it.
        cv = convert(value, unit, analyte.unit, analyte)
        if cv is not None:
            value = cv
            if ref_low is not None:
                converted = convert(float(ref_low), unit, analyte.unit, analyte)
                if converted is not None:
                    ref_low = converted
            if ref_high is not None:
                converted = convert(float(ref_high), unit, analyte.unit, analyte)
                if converted is not None:
                    ref_high = converted
            unit = analyte.unit

    lab_flag = str(row.get("flag") or "").strip().upper()
    if lab_flag in ("L", "H"):
        direction = "low" if lab_flag == "L" else "high"
    elif limit == ">":
        # Only a lower bound that already clears the top of the interval proves "high".
        direction = "high" if (ref_high is not None and value > ref_high) else "normal"
    elif limit == "<":
        direction = "low" if (ref_low is not None and value < ref_low) else "normal"
    elif ref_low is not None and value < ref_low:
        direction = "low"
    elif ref_high is not None and value > ref_high:
        direction = "high"
    else:
        direction = "normal"

    severity = "low"
    if direction != "normal":
        severity = "moderate"
    if analyte and analyte.critical:
        if analyte.critical.get("low") is not None and value <= analyte.critical["low"]:
            severity = "critical"
        if analyte.critical.get("high") is not None and value >= analyte.critical["high"]:
            severity = "critical"
    return Finding(
        analyte=name, canonical=canonical, value=value, unit=unit,
        ref_low=ref_low, ref_high=ref_high, direction=direction, severity=severity,
        page=row.get("page"), limit=limit, raw=dict(row),
    )


def findings_from_rows(rows: list[dict], intake: Intake | None = None) -> list[Finding]:
    out = []
    for row in rows:
        f = make_finding(row, intake)
        if f is not None:
            out.append(f)
    return out


# --------------------------------------------------------------------------- patterns

@dataclass
class PatternAssessment:
    id: str
    label: str
    category: str
    severity: str
    confidence: float
    status: str
    matched: list[dict]
    supporting: list[dict]
    against: list[dict]
    confirm: list[str]
    citations: list[str]
    severity_note: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id, "label": self.label, "category": self.category,
            "severity": self.severity, "confidence": round(self.confidence, 3),
            "status": self.status, "matched": self.matched,
            "supporting": self.supporting, "against": self.against,
            "confirm": self.confirm, "citations": self.citations,
            "severity_note": self.severity_note,
        }


def _finding_map(findings: list[Finding]) -> dict[str, Finding]:
    out: dict[str, Finding] = {}
    for f in findings:
        # Keep the most abnormal finding for an analyte if the report repeats it.
        prev = out.get(f.canonical)
        if prev is None or SEVERITY_RANK.get(f.severity, 0) > SEVERITY_RANK.get(prev.severity, 0):
            out[f.canonical] = f
    return out


def _threshold_in_unit(criterion: dict, f: Finding) -> float | None:
    value = criterion.get("value")
    if value is None:
        return None
    unit = criterion.get("unit")
    analyte = canonicalize(f.analyte)
    if unit and unit != f.unit and analyte:
        return convert(float(value), unit, f.unit, analyte)
    return float(value)


def _match_criterion(criterion: dict, index: dict[str, Finding]) -> tuple[bool, str]:
    if not isinstance(criterion, dict):
        return False, "malformed criterion"
    if "all" in criterion or "any" in criterion or "not" in criterion:
        return _match_node(criterion, index)
    analyte_id = criterion.get("analyte")
    if not analyte_id:
        return False, "criterion has no analyte"
    f = index.get(analyte_id)
    if criterion.get("present") is False:
        # "this report does not print it": decide on absence, not on a value.
        return f is None, f"{analyte_id} {'absent' if f is None else 'present'}"
    if f is None:
        return False, f"{analyte_id} not on this report"
    if f.value is None:
        return False, f"{analyte_id} has no numeric value"
    if "ref" in criterion:
        ref = criterion["ref"]
        if ref == "low":
            if f.limit == ">":
                return False, f"{analyte_id} only known to be above {f.value:g} {f.unit}"
            ok = f.ref_low is not None and f.value < f.ref_low
        elif ref == "high":
            if f.limit == "<":
                return False, f"{analyte_id} only known to be below {f.value:g} {f.unit}"
            ok = f.ref_high is not None and f.value > f.ref_high
        elif ref == "normal":
            # "Normal" cannot be proven when the unknown side of the bound is unbounded.
            if f.limit == ">" and f.ref_high is not None:
                return False, f"{analyte_id} is only a lower bound; it may exceed the interval"
            if f.limit == "<" and f.ref_low is not None:
                return False, f"{analyte_id} is only an upper bound; it may fall below the interval"
            ok = (f.ref_low is None or f.value >= f.ref_low) and (f.ref_high is None or f.value <= f.ref_high)
        else:
            return False, f"unknown ref {ref!r}"
        return ok, f"{analyte_id} {'below' if ref == 'low' else 'above' if ref == 'high' else 'within'} range"
    if "op" in criterion:
        threshold = _threshold_in_unit(criterion, f)
        if threshold is None:
            return False, f"{analyte_id}: cannot convert threshold to {f.unit}"
        op = criterion["op"]
        if op not in ("<", "<=", ">", ">=", "=="):
            return False, f"unknown op {op!r}"
        # A bound may satisfy a comparison only if every value it admits does. ">128"
        # can prove ">100" and can never prove "<219"; "<0.5" can prove "<1.9" only
        # because 0.5 < 1.9 already.
        if f.limit == ">":
            if op in ("<", "<=") or op == "==":
                return False, f"{analyte_id} is a lower bound ({f.limit}{f.value:g}); cannot be shown {op} {threshold:g} {f.unit}"
            ok = f.value >= threshold if op in (">", ">=") else False
        elif f.limit == "<":
            if op in (">", ">=") or op == "==":
                return False, f"{analyte_id} is an upper bound ({f.limit}{f.value:g}); cannot be shown {op} {threshold:g} {f.unit}"
            ok = f.value <= threshold if op in ("<", "<=") else False
        else:
            ops = {
                "<": f.value < threshold, "<=": f.value <= threshold,
                ">": f.value > threshold, ">=": f.value >= threshold,
                "==": abs(f.value - threshold) < 1e-9,
            }
            ok = ops[op]
        return ok, f"{analyte_id} {f.value:g} {f.unit} {op} {threshold:g} {f.unit}"
    # No operator and no ref: treat as presence.
    return True, f"{analyte_id} present"


def _match_node(node: Any, index: dict[str, Finding]) -> tuple[bool, str]:
    if isinstance(node, list):
        results = [_match_criterion(c, index) for c in node]
        ok = all(r[0] for r in results)
        return ok, "; ".join(r[1] for r in results)
    if not isinstance(node, dict):
        return False, "malformed rule"
    if "all" in node:
        results = [_match_criterion(c, index) for c in node["all"]]
        return all(r[0] for r in results), "; ".join(r[1] for r in results)
    if "any" in node:
        results = [_match_criterion(c, index) for c in node["any"]]
        if any(r[0] for r in results):
            return True, next(r[1] for r in results if r[0])
        return False, "; ".join(r[1] for r in results)
    if "not" in node:
        ok, reason = _match_criterion(node["not"], index)
        return (not ok), f"not ({reason})"
    return _match_criterion(node, index)


_PATTERNS: list[dict] | None = None


def load_patterns() -> list[dict]:
    """The cited pattern rules from clinical_patterns.yaml.

    Cached at module level (same pattern as _CRITICAL and _REACH): the file parses in
    ~58 ms, and a 51-case review pass calls this 51 times. Call clear_rule_reach_cache()
    after editing the rule file. The returned list is shared; callers must not mutate it.
    """
    global _PATTERNS
    if _PATTERNS is None:
        _PATTERNS = yaml.safe_load((RULES_DIR / "clinical_patterns.yaml").read_text())["patterns"]
    return _PATTERNS


def clear_patterns_cache() -> None:
    """Drop the cached pattern list, so a test or a rule edit sees the file as it is now."""
    global _PATTERNS
    _PATTERNS = None


def _explain(node, index: dict, names: dict[str, str], negated: bool = False) -> list[dict]:
    """The criteria that decided a `when` node, with the nearest-miss branch for `any`.

    For `any`, the branch the report came closest to satisfying is the one that explains
    the non-match; listing every branch's misses would show comparisons the engine never
    needed to make.
    """
    if isinstance(node, list):
        out: list[dict] = []
        for item in node:
            out.extend(_explain(item, index, names, negated))
        return out
    if not isinstance(node, dict):
        return []
    if "any" in node:
        branches = [_explain(child, index, names, negated) for child in node["any"]]
        branches = [branch for branch in branches if branch] or [[]]
        return min(branches, key=lambda branch: sum(0 if e["ok"] else 1 for e in branch))
    if "all" in node:
        out = []
        for child in node["all"]:
            out.extend(_explain(child, index, names, negated))
        return out
    if "not" in node:
        return _explain(node["not"], index, names, not negated)
    return [_explain_leaf(node, index, names, negated)]


def explain_rule(rule: dict, findings: list["Finding"]) -> list[dict]:
    """The criteria that decided a rule's `when` block, each with a readable sentence.

    The match itself is decided by `_match_criterion` / `_match_node`, so an explanation can
    never disagree with the decision. What this adds is the number, the interval and the
    printed analyte name: a coverage row that says only "rule checked, no match" leaves the
    practitioner guessing what was compared and with what.
    """
    index = _finding_map(findings)
    names = {analyte.id: analyte.name for analyte in load_catalog()}
    return _explain(rule.get("when") or {}, index, names)


def _explain_leaf(criterion: dict, index: dict, names: dict[str, str], negated: bool) -> dict:
    analyte_id = criterion.get("analyte")
    name = names.get(analyte_id) or str(analyte_id or "criterion").replace("_", " ")
    finding = index.get(analyte_id) if analyte_id else None
    # The sentence describes the comparison itself, so under `not` it is the inner test
    # that decides the wording while `ok` stays the rule's answer.
    inner_ok, _reason = _match_criterion(criterion, index)
    ok = (not inner_ok) if negated else inner_ok
    return {
        "analyte": analyte_id,
        "name": name,
        "ok": bool(ok),
        "negated": negated,
        "missing": bool(analyte_id) and finding is None,
        "value": None if finding is None else finding.value,
        "unit": None if finding is None else finding.unit,
        "sentence": _criterion_sentence(criterion, finding, name, bool(inner_ok)),
    }


def _criterion_sentence(criterion: dict, finding: "Finding | None", name: str, ok: bool) -> str:
    """What the criterion asked for, and what the report actually printed.

    Phrased for the outcome, not only for a miss: the coverage payload is readable by
    anything, and a criterion that matched must not arrive as "is not below".
    """
    if criterion.get("present") is False:
        return f"{name} is {'present' if finding is not None else 'not on this report'}"
    if finding is None:
        return f"{name} is not on this report"
    if finding.value is None:
        return f"{name} has no numeric value"
    value = f"{finding.value:g} {finding.unit}".strip()
    verb = "is" if ok else "is not"
    if "ref" in criterion:
        ref = criterion["ref"]
        if ref == "low":
            if finding.ref_low is None:
                return f"{name} has no low limit to compare with"
            return f"{name} {value} {verb} below {finding.ref_low:g} {finding.unit}".strip()
        if ref == "high":
            if finding.ref_high is None:
                return f"{name} has no high limit to compare with"
            return f"{name} {value} {verb} above {finding.ref_high:g} {finding.unit}".strip()
        return f"{name} {value} {verb} inside the lab interval"
    if "op" in criterion:
        return f"{name} {value} {verb} {criterion.get('op')} {criterion.get('value')}"
    return f"{name} is on this report"


def _collect_analytes(node, out: set[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _collect_analytes(item, out)
    elif isinstance(node, dict):
        analyte = node.get("analyte")
        if isinstance(analyte, str):
            out.add(analyte)
        for key in ("all", "any", "not"):
            if key in node:
                _collect_analytes(node[key], out)


def pattern_analytes(pattern: dict) -> set[str]:
    """Every analyte id a pattern can speak about, trigger or modifier.

    Used by the coverage report: an analyte that appears nowhere in this set has no rule
    at all, which is a different thing from a rule that was checked and did not match.
    """
    out: set[str] = set()
    _collect_analytes(pattern.get("when"), out)
    for key in ("supporting", "against"):
        for item in pattern.get(key) or []:
            _collect_analytes(item.get("when"), out)
    return out


_REACH: dict[str, list[str]] | None = None


def rule_reach() -> dict[str, list[str]]:
    """analyte id -> pattern ids that reference it.

    Cached at module level (same pattern as _CRITICAL): every coverage report asks for
    it, and re-parsing clinical_patterns.yaml once per assessment cost ~3 s on the
    51-case review endpoint. Call clear_rule_reach_cache() after editing the rule file.
    The returned dict is shared; callers must not mutate it.
    """
    global _REACH
    if _REACH is None:
        reach: dict[str, list[str]] = {}
        for pattern in load_patterns():
            for analyte in pattern_analytes(pattern):
                reach.setdefault(analyte, []).append(pattern["id"])
        _REACH = reach
    return _REACH


def clear_rule_reach_cache() -> None:
    """Drop the cached rules and reach map, so a test or a rule edit sees the file now."""
    global _REACH
    _REACH = None
    clear_patterns_cache()


def assess(findings: list[Finding], intake: Intake | None = None) -> list[PatternAssessment]:
    index = _finding_map(findings)
    results: list[PatternAssessment] = []
    for rule in load_patterns():
        ok, reason = _match_node(rule["when"], index)
        if not ok:
            continue
        confidence = float(rule.get("base_confidence", 0.6))
        matched = [{"criterion": rule["when"], "detail": reason}]
        supporting: list[dict] = []
        against: list[dict] = []
        for item in rule.get("supporting") or []:
            hit, why = _match_criterion(item["when"], index)
            if hit:
                confidence += float(item.get("weight", 0.0))
                supporting.append({"detail": why, "note": item.get("note", ""),
                                   "weight": item.get("weight", 0.0)})
        for item in rule.get("against") or []:
            hit, why = _match_criterion(item["when"], index)
            if hit:
                confidence -= float(item.get("weight", 0.0))
                against.append({"detail": why, "note": item.get("note", ""),
                                "weight": item.get("weight", 0.0)})
        confidence = max(0.05, min(0.95, confidence))

        severity = rule.get("severity", "moderate")
        severity_note = ""
        for override in rule.get("severity_rules") or []:
            hit, why = _match_criterion(override["when"], index)
            if hit:
                severity = override["severity"]
                severity_note = override.get("note", why)
                break

        status = "likely" if confidence >= 0.75 else "possible"
        results.append(PatternAssessment(
            id=rule["id"], label=rule["label"], category=rule.get("category", "other"),
            severity=severity, confidence=confidence, status=status,
            matched=matched, supporting=supporting, against=against,
            confirm=list(rule.get("confirm") or []), citations=list(rule.get("citations") or []),
            severity_note=severity_note,
        ))
    results.sort(key=lambda p: (SEVERITY_RANK.get(p.severity, 0), p.confidence), reverse=True)
    return results


_CRITICAL: list[dict] | None = None


def load_critical_values() -> list[dict]:
    global _CRITICAL
    if _CRITICAL is None:
        raw = yaml.safe_load((RULES_DIR / "critical_values.yaml").read_text())
        _CRITICAL = raw.get("values") or []
    return _CRITICAL


def critical_alerts(findings: list[Finding], *, age: int | None = None) -> list[dict]:
    """Values outside the cited critical limits, with the action and source.

    Newborn limits are used when age < 1; otherwise the adult limits. The lab's own
    critical-value policy still wins.
    """
    index = _finding_map(findings)
    alerts: list[dict] = []
    newborn = age is not None and age < 1
    child = age is not None and 1 <= age < 12
    for rule in load_critical_values():
        f = index.get(rule["analyte"])
        if f is None or f.value is None:
            continue
        limits = rule.get("newborn") or {} if newborn else {}
        low = limits.get("low", rule.get("low"))
        high = limits.get("high", rule.get("high"))
        direction = None
        if low is not None and f.value <= float(low):
            direction = "low"
        elif high is not None and f.value >= float(high):
            direction = "high"
        if direction is None:
            continue
        citation = rule.get("newborn_citation") if newborn and rule.get("newborn_citation") else rule.get("citation", "")
        alerts.append({
            "analyte": f.analyte, "canonical": f.canonical, "value": f.value,
            "unit": f.unit, "direction": direction,
            "limit": low if direction == "low" else high,
            "age_group": "newborn" if newborn else "child" if child else "adult",
            "age_note": ("Adult critical limits used; the lab's paediatric policy wins."
                         if child else ""),
            "action": rule.get("action", "Urgent clinical assessment."),
            "citation": citation,
        })
    return alerts


def summarise(findings: list[Finding]) -> dict:
    return {
        "findings": [f.as_dict() for f in findings],
        "abnormal": [f.as_dict() for f in findings if f.direction != "normal"],
        "missing": [f.analyte for f in findings if f.value is None],
    }


def load_json(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def match_criterion(criterion: dict, findings: list[Finding]) -> tuple[bool, str]:
    """Public wrapper used by the recommendation safety layer."""
    return _match_criterion(criterion, _finding_map(findings))
