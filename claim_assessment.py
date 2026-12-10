"""Determine policy eligibility and explain corroboration and risk from observations."""

from collections import defaultdict
from decimal import Decimal, localcontext
import re

from decision_integrity import evidence_ids
from document_facts import plain_text


SCOPE_TERMS = {
    "side": r"side|lateral(?:e)?|cote|gauche|droit(?:e)?|left|right",
    "left": r"gauche|left",
    "right": r"droit(?:e)?|right",
    "front": r"avant|front|face",
    "rear": r"arriere|rear|back",
    "door": r"porte|portiere|door",
    "fender": r"aile|fender|wing",
    "bumper": r"pare.chocs|bumper",
    "engine": r"moteur|engine|mechanical",
    "glass": r"vitre|pare.brise|glass|windshield",
}
DISJOINT = (("left", "right"), ("front", "rear"))
VEHICLE_KEYS = {"vin", "registration", "vehicle_id", "make", "model", "year"}
HIGH_RISK = Decimal("0.65")
TIMING_WEIGHT = Decimal("0.75")
AMOUNT_WEIGHT = Decimal("0.65")
MIN_AMOUNT_GAP = Decimal("250")
MIN_RELATIVE_GAP = Decimal("0.25")


def value(fact):
    return fact["attributes"]["value"] if fact else None


def by_field(facts):
    grouped = defaultdict(list)
    for fact in facts:
        grouped[fact["attributes"]["field"]].append(fact)
    return grouped


def first(facts):
    return next(iter(facts), None)


def money_precision(*amounts):
    whole_places = max(0, *(number.adjusted() for number in amounts))
    fractional_places = max(0, *(-number.as_tuple().exponent for number in amounts))
    return whole_places + fractional_places + 3


def canonical(text):
    return " ".join(re.findall(r"[a-z0-9]+", plain_text(str(text)).casefold()))


def unit_identifiers(items):
    grouped = defaultdict(set)
    for key, label in items:
        if not isinstance(label, (str, int, float)) or isinstance(label, bool):
            continue
        token = canonical(label).replace(" ", "")
        if token:
            grouped[key].add(token)
    conflicts = {key for key, labels in grouped.items() if len(labels) > 1}
    result = {key: next(iter(labels)) for key, labels in grouped.items() if key not in conflicts}
    if {"make", "model"} <= result.keys() and "vehicle" not in result:
        result["vehicle"] = result["make"] + result["model"]
    return result, conflicts


def vehicles_from_form(facts):
    items = []
    for fact in facts:
        key = fact["attributes"]["location"]["json_pointer"].rsplit("/", 1)[-1]
        if key in VEHICLE_KEYS | {"vehicle"}:
            items.append((key, value(fact)))
    return unit_identifiers(items)


def vehicle_from_policy(policy):
    vehicle = policy.get("vehicle")
    fields = [(key, policy.get(key)) for key in VEHICLE_KEYS if key in policy]
    if isinstance(vehicle, dict):
        fields.extend((key, label) for key, label in vehicle.items() if key in VEHICLE_KEYS)
    elif isinstance(vehicle, str):
        fields.append(("vehicle", vehicle))
    return unit_identifiers(fields)


def vehicles_from_quote(facts):
    labels = []
    for fact in facts:
        passage = canonical(fact["attributes"]["original_passage"])
        key = "vehicle"
        if passage.startswith("vin "):
            key = "vin"
        elif passage.startswith(("immatriculation ", "registration ")):
            key = "registration"
        labels.append((key, value(fact)))
    return unit_identifiers(labels)


def vehicle_relation(left, right):
    common = left.keys() & right.keys()
    if any(left[key] != right[key] for key in common):
        return "mismatch"
    if common:
        # A matching model alone cannot verify a VIN, registration, or vehicle ID.
        identifiers = {"vin", "registration", "vehicle_id"}
        if (left.keys() | right.keys()) & identifiers and not common & identifiers:
            return "unverified"
        return "matched"
    return "unverified" if left or right else "not_recorded"


def policy_selection(fields, incident):
    identifier = value(first(fields["policy_id"]))
    versions = {value(fact) for fact in fields["declared_policy_version"]}
    declared_vehicle, vehicle_conflicts = vehicles_from_form(fields["vehicle"])
    quote_vehicle_facts = fields["estimate_vehicle"]
    quote_vehicles = [vehicles_from_quote(facts["estimate_vehicle"]) for facts in quote_groups(fields).values()]
    known_quote_vehicles = [known for known, conflicts in quote_vehicles if known and not conflicts]
    quote_vehicle = {}
    if known_quote_vehicles and all(known == known_quote_vehicles[0] for known in known_quote_vehicles):
        quote_vehicle = known_quote_vehicles[0]
    other_vehicle = declared_vehicle or quote_vehicle
    selection_facts = [*fields["policy_id"], *fields["incident_date"], *fields["declared_policy_version"],
                       *(fields["vehicle"] or quote_vehicle_facts)]
    candidates, active, expired = [], [], []
    for fact in fields["policy_candidate"]:
        policy = value(fact)
        if policy["policy_id"] != identifier:
            continue
        candidate_version = policy.get("version") or policy.get("policy_version")
        insured_vehicle, insured_conflicts = vehicle_from_policy(policy)
        vehicle_status = vehicle_relation(insured_vehicle, other_vehicle) if insured_vehicle else "not_recorded"
        if insured_conflicts:
            vehicle_status = "unverified"
        start, end = policy.get("effective_from"), policy.get("effective_to")
        version_status = "not_declared"
        if versions:
            version_status = ("conflicting_declaration" if len(versions) != 1 else
                              "unverified" if not candidate_version else
                              "matched" if str(candidate_version) in versions else "mismatch")
        period = "unverified" if not start or not end else "active" if start <= incident <= end else "outside_period"
        possible_identity = vehicle_status != "mismatch" and version_status != "mismatch"
        verified_identity = (possible_identity and vehicle_status != "unverified" and not vehicle_conflicts
                             and version_status not in {"unverified", "conflicting_declaration"})
        if period != "outside_period" and possible_identity:
            active.append((fact, period == "active" and verified_identity))
        elif period == "outside_period" and verified_identity:
            expired.append(fact)
        candidates.append({"evidence_id": fact["evidence_id"], "policy_id": identifier, "version": candidate_version,
                           "effective_from": start, "effective_to": end, "period_status": period,
                           "vehicle_status": vehicle_status, "version_status": version_status,
                           "evidence_ids": evidence_ids([fact, *selection_facts])})
    selected = active[0][0] if len(active) == 1 and active[0][1] else None
    if selected:
        status = "selected"
    elif len(active) > 1:
        status = "multiple_plausible_versions"
    elif not active and expired and len(expired) == len(candidates):
        status = "outside_period"
    else:
        status = "identity_or_period_unverified"
    return selected, {"status": status, "selected_evidence_id": selected["evidence_id"] if selected else None,
                      "candidates": candidates}, expired


def scope_profile(text):
    text = plain_text(text or "").lower()
    return {key for key, expression in SCOPE_TERMS.items() if re.search(r"\b(?:" + expression + r")\b", text)}


def scope_relation(left, right):
    if not left or not right:
        return "unverified"
    for a, b in DISJOINT:
        if ({a, b} & left and {a, b} & right and not ({a, b} & left & right)):
            return "mismatch"
    if ("engine" in left) != ("engine" in right):
        return "mismatch"
    return "compatible" if left & right else "unverified"


def declared_event(fields):
    kind = value(first(fields["damage_nature"])) or ""
    description = plain_text(value(first(fields["damage_description"])) or "").lower()
    explicit_exclusion = re.search(r"\b(?:without (?:an? )?(?:insured )?collision|sans collision|no collision)\b",
                                   description)
    mechanical = kind == "mechanical_failure" or re.search(r"\b(?:panne (?:mecanique|moteur)|engine failure|mechanical failure)\b",
                                                         description)
    if mechanical and explicit_exclusion and kind in {"", "mechanical_failure"}:
        return "mechanical_exclusion"
    if kind == "collision" and not explicit_exclusion:
        return "collision"
    if not kind and not explicit_exclusion and re.search(r"\b(?:collision|impact|choc)\b", description):
        return "collision"
    return "unverified"


def quote_groups(fields):
    groups = {}
    for kind, observations in fields.items():
        if kind.startswith("estimate_"):
            for fact in observations:
                groups.setdefault(fact["source_ref"], defaultdict(list))[kind].append(fact)
    return groups


def distinct_date(group):
    recorded = group["estimate_date"]
    return first(recorded) if len({value(fact) for fact in recorded}) == 1 else None


def unique_scope(facts):
    return first(facts) if len({canonical(value(fact)) for fact in facts}) == 1 else None


def signal(rule, contribution, facts, explanation, verification):
    return {"rule": rule, "contribution": float(contribution), "evidence_ids": evidence_ids(facts),
            "explanation": explanation, "verification_requested": verification}


def compare_quote(fields, group, incident, ref, event):
    total = first(group["estimate_total_ttc"])
    quote_date = distinct_date(group)
    quote_scope = unique_scope(group["estimate_repair_scope"])
    description = first(fields["damage_description"])
    declared_scope = unique_scope(fields["declared_repair_scope"])
    form_amount = first(fields["declared_amount"]) if len({(Decimal(value(item)["amount"]), value(item)["currency"])
                          for item in fields["declared_amount"]}) == 1 else None
    form_vehicle, conflicts = vehicles_from_form(fields["vehicle"])
    quote_vehicle, quote_conflicts = vehicles_from_quote(group["estimate_vehicle"])
    vehicle = "conflicting_identifiers" if conflicts or quote_conflicts else vehicle_relation(form_vehicle, quote_vehicle)
    scope = scope_relation(scope_profile(value(declared_scope) or value(description)), scope_profile(value(quote_scope)))
    if fields["declared_repair_scope"] and not declared_scope:
        scope = "unverified"
    fee_facts = group["estimate_additional_fee"] + group["estimate_included_fee"]
    same_currency = bool(total and form_amount and value(total)["currency"] == value(form_amount)["currency"])
    exact_scope = bool(declared_scope and quote_scope and canonical(value(declared_scope)) == canonical(value(quote_scope)))
    timing = ("unverified" if not quote_date else "predates_incident"
              if value(quote_date) < value(incident) else "on_or_after_incident")
    role_facts = group["estimate_role"]
    role_values = {value(fact) for fact in role_facts}
    role = next(iter(role_values)) if len(role_values) == 1 else "uncertain"
    comparison_facts = [incident, *group["estimate_date"], *fields["declared_amount"], total, description,
                        *fields["declared_repair_scope"], *group["estimate_repair_scope"],
                        *fields["vehicle"], *group["estimate_vehicle"], *fee_facts, *role_facts]
    review = {
        "source_ref": ref, "incident_date": value(incident), "estimate_date": value(quote_date),
        "declared_amounts": [value(fact) for fact in fields["declared_amount"]], "estimate_total": value(total),
        "currency_check": "same_currency" if same_currency else "different_or_unverified",
        "vehicle_check": vehicle, "scope_check": scope, "timing_check": timing,
        "additional_fees": [{"field": fact["attributes"]["field"], "amount": value(fact),
                             "evidence_id": fact["evidence_id"]} for fact in fee_facts],
        "amount_comparison": "not_comparable", "amount_comparison_reasons": [],
        "evidence_ids": evidence_ids(comparison_facts),
    }
    if role_facts:
        review["estimate_role"] = role
        if role == "historical":
            review["role_explanation"] = "This estimate identifies itself as historical reference only."
            review["amount_comparison_reasons"].append("The quote is historical and does not establish the current repair base.")
        elif role == "uncertain":
            review["role_explanation"] = "The stated purpose of this estimate is unclear or conflicting."
            review["amount_comparison_reasons"].append("The scope of use of this quote for the current claim is unverified.")
    if not same_currency:
        review["amount_comparison_reasons"].append("The currencies are different or unverified.")
    if vehicle not in {"matched", "not_recorded"}:
        review["amount_comparison_reasons"].append("The vehicle link is different or unverified.")
    if not exact_scope:
        review["amount_comparison_reasons"].append("Both amounts are not documented for the same repair scope.")
    if timing != "on_or_after_incident":
        review["amount_comparison_reasons"].append("The estimate date is earlier than the incident or unverified.")
    if fee_facts:
        review["amount_comparison_reasons"].append("The declared amount and estimate may differ in fee treatment.")
    if not form_amount or not total:
        review["amount_comparison_reasons"].append("A unique amount is unavailable on one side.")
    date_signal, amount_signal = None, None
    if (event == "collision" and total and timing == "predates_incident" and role != "historical"
            and vehicle not in {"mismatch", "conflicting_identifiers"} and scope != "mismatch"):
        verification = "Verify both dates and check whether the estimate belongs to this incident or to earlier repairs."
        if role_facts and role == "uncertain":
            verification += " Confirm the purpose stated on this estimate."
        date_signal = signal(
            "estimate_predates_incident", TIMING_WEIGHT, [incident, quote_date, description, quote_scope, *role_facts],
            f"The submitted estimate is dated {value(quote_date)} and the declared incident is dated {value(incident)}. "
            "An estimate already issued could describe earlier damage.",
            verification,
        )
    if not review["amount_comparison_reasons"]:
        declared, quoted = (Decimal(value(item)["amount"]) for item in (form_amount, total))
        with localcontext() as context:
            context.prec = money_precision(declared, quoted)
            gap = abs(declared - quoted)
            material = gap >= MIN_AMOUNT_GAP and gap >= max(declared, quoted) * MIN_RELATIVE_GAP
        review.update(amount_comparison="material_difference" if material else "comparable",
                      absolute_gap=format(gap, "f"))
        if event == "collision" and material:
            amount_signal = signal(
                "material_comparable_amount_difference", AMOUNT_WEIGHT, comparison_facts,
                f"The compared EUR amounts differ by {format(gap, 'f')} for a documented common repair scope.",
                "Reconcile the amount on the claim with the itemized estimate and check for approved supplements.",
            )
    return review, date_signal, amount_signal


def risk_review(fields, groups, incident, event):
    comparisons, timing_signals, amount_signals = [], [], []
    for source, group in groups.items():
        comparison, timing, amount = compare_quote(fields, group, incident, source, event)
        comparisons.append(comparison)
        if timing:
            timing_signals.append(timing)
        if amount:
            amount_signals.append(amount)
    # Repeated estimates never multiply a single discrepancy.
    return comparisons, timing_signals[:1] + amount_signals[:1]
