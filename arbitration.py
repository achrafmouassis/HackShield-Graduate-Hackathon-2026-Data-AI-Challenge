"""Produce an automobile coverage decision exclusively from a validated EvidenceStore."""

from decimal import Decimal, localcontext
from hashlib import sha256

from claim_assessment import (
    HIGH_RISK, by_field, declared_event, first, money_precision, policy_selection, quote_groups, risk_review, value,
)
from decision_integrity import ArbitrationError, check_references, evidence_ids, validated_index
from document_facts import plain_text


# Each rule is bound to the exact supported contract passage.
CLAUSE_HASHES = {
    "C-01": "38c11f9325ee2fe44803ab7f60c59efafa3c84637c8d6575d6d1160b83067732",
    "C-02": "04c9b91fc903ff835e3cc82f3129673d20b19a6b115d3e2a9728423f8c1d0dec",
    "C-03": "a8b15808bf3050d43d9df4faf96761be59d0c3f4f73bb6edb1551f691f301937",
    "C-04": "7734a7d0338a5a8b09ab4acf87f30b791f793e6ac548da56f83fbad0f2794941",
    "C-05": "3b6099323cee9374a04c6582846aab47d714b4b6b39a1f899883b70e86237fdb",
}


def condition(reason, *facts):
    return {"reason": reason, "evidence_ids": evidence_ids(facts)}


def clause_application(clauses, identifier, status, conditions):
    fact = clauses.get(identifier)
    if not fact:
        raise ArbitrationError(f"The supporting contract clause {identifier} is missing.")
    passage = fact["attributes"]["original_passage"]
    if sha256(passage.encode("utf-8")).hexdigest() != CLAUSE_HASHES[identifier]:
        raise ArbitrationError(f"The supplied passage for {identifier} does not match the implemented rule.")
    return {"clause_id": identifier, "clause_evidence_id": fact["evidence_id"], "passage": passage,
            "source_ref": fact["source_ref"], "location": fact["attributes"]["location"],
            "status": status, "conditions": conditions}


def collision_benefit(policy):
    benefits = value(policy)["coverage"]
    if isinstance(benefits, str):
        return plain_text(benefits).lower() == "dommages collision"
    return "collision_damage" in benefits


def review_requirements(fields, comparisons, groups, inventory, policy):
    requests = []
    items = value(inventory)
    checks = {comparison["source_ref"]: comparison for comparison in comparisons}
    quote_totals = [fact for fact in fields["estimate_total_ttc"]
                    if checks[fact["source_ref"]].get("estimate_role") != "historical"]
    for item in items:
        name = item["reference"]
        source = item["source_ref"]
        group = groups.get(source, {})
        role = checks.get(source, {}).get("estimate_role")
        if role == "historical":
            requests.append(condition(
                f"Confirm the applicable estimate for this incident and retain {name} as historical reference only.",
                inventory, first(fields["incident_date"]), *group["estimate_role"],
                *group["estimate_date"], *group["estimate_total_ttc"], *quote_totals,
            ))
            continue
        if role == "uncertain":
            requests.append(condition(
                f"Confirm whether {name} supports this incident or is supplied for reference.",
                inventory, *group["estimate_role"], *group["estimate_date"],
            ))
        guidance = {
            "missing": f"Provide the missing repair estimate {name}.",
            "unreadable": f"Provide a readable copy of {name} so its date, scope and total can be checked.",
            "incomplete": f"Provide a dated, itemized version of {name} with a tax-inclusive total and currency.",
            "ambiguous": f"Identify the applicable tax-inclusive total in {name}.",
        }.get(item["status"])
        if guidance:
            requests.append(condition(guidance, inventory, *[fact for facts in group.values() for fact in facts]))
    if not quote_totals and not requests:
        unreadable = [item["reference"] for item in items if item["status"] == "unreadable_image"]
        message = "Provide a dated, itemized repair estimate with the damaged parts, tax-inclusive total and currency."
        if unreadable:
            message = f"Provide readable copies of the unreadable images if they contain the estimate ({', '.join(unreadable)}). " + message
        requests.append(condition(message, inventory, first(fields["damage_description"]),
                                  *fields["illustration_description"]))
    if len(quote_totals) > 1:
        requests.append(condition("Identify the applicable estimate and any approved supplements. "
                                  "Alternative estimate totals are not added together.", inventory, *quote_totals))
    if len(quote_totals) == 1:
        quote = quote_totals[0]
        matching = checks[quote["source_ref"]]
        group = groups[quote["source_ref"]]
        if matching["scope_check"] != "compatible":
            requests.append(condition("Match the quoted repair scope to the damage declared for this incident.",
                                      first(fields["damage_description"]), *fields["declared_repair_scope"],
                                      quote, *group["estimate_repair_scope"]))
        if matching["timing_check"] != "on_or_after_incident":
            requests.append(condition("Verify the applicable issue date of the repair estimate.",
                                      first(fields["incident_date"]), quote, *group["estimate_date"]))
        insured_vehicle = (value(policy).get("vehicle") or value(policy).get("vin")
                           or value(policy).get("registration") or value(policy).get("vehicle_id"))
        if (matching["vehicle_check"] in {"mismatch", "conflicting_identifiers"}
                or (matching["vehicle_check"] == "unverified" and (fields["vehicle"] or insured_vehicle))):
            requests.append(condition("Verify that the repair estimate is for the insured vehicle.",
                                      quote, policy, *fields["vehicle"], *group["estimate_vehicle"]))
        if value(quote)["currency"] != "EUR":
            requests.append(condition("Confirm an eligible EUR repair base and the applicable conversion.",
                                      quote, policy))
        fees = group["estimate_additional_fee"] + group["estimate_included_fee"]
        if any(Decimal(value(fee)["amount"]) > 0 for fee in fees):
            requests.append(condition("Confirm fee inclusion and eligibility before fixing the repair base.",
                                      quote, *fees))
    amounts = {(Decimal(value(fact)["amount"]), value(fact)["currency"]) for fact in fields["declared_amount"]}
    if len(amounts) > 1:
        requests.append(condition("Reconcile the two amounts declared in the form.", *fields["declared_amount"]))
    return requests


def indemnity(total, policy):
    base = Decimal(value(total)["amount"])
    deductible = Decimal(value(policy)["deductible_eur"])
    with localcontext() as context:
        context.prec = money_precision(base, deductible)
        payment = max(Decimal(0), base - deductible)
    return {"currency": "EUR", "eligible_base": format(base, "f"),
            "deductible": format(deductible, "f"), "payment": format(payment, "f")}


def arbitrate(store):
    """Return the policy, route, and reasoning without loading any raw or reference files."""
    index = validated_index(store)
    fields = by_field(index.values())
    incident = first(fields["incident_date"])
    description = first(fields["damage_description"])
    nature = first(fields["damage_nature"])
    inventory = first(fields["attachment_inventory"])
    if not incident or not description or not inventory or not fields["policy_id"] or not fields["policy_candidate"]:
        raise ArbitrationError("Required claim, policy, or attachment evidence is missing.")
    clauses = {}
    for fact in fields["contract_clause"]:
        identifier = value(fact)["clause_id"]
        if identifier in clauses:
            raise ArbitrationError(f"The EvidenceStore contains duplicate clause {identifier}.")
        clauses[identifier] = fact
    policy, policy_result, expired = policy_selection(fields, value(incident))
    event = declared_event(fields)
    groups = quote_groups(fields)
    comparisons, signals = risk_review(fields, groups, incident, event)
    score = min(Decimal("1"), sum((Decimal(str(item["contribution"])) for item in signals), Decimal("0")))

    applications, requests = [], []
    coverage, route, level = "undetermined", "human_review", "unknown"
    explanation = "The available evidence does not establish an automatic coverage outcome."
    payment = None
    basic_collision = condition("A collision is declared and the selected policy includes collision damage "
                                "on the incident date.", incident, nature, description, policy,
                                *fields["policy_id"], *fields["declared_policy_version"], *fields["vehicle"])
    if score >= HIGH_RISK:
        route, level = "fraud_review", "high"
        explanation = "A material discrepancy needs investigation. " + signals[0]["explanation"]
        if policy and collision_benefit(policy) and event == "collision":
            applications.append(clause_application(clauses, "C-01", "consistency_unresolved", [basic_collision]))
        signal_conditions = []
        for item in signals:
            signal_conditions.append({"reason": item["explanation"], "evidence_ids": item["evidence_ids"]})
            requests.append({"reason": item["verification_requested"], "evidence_ids": item["evidence_ids"]})
        applications.append(clause_application(clauses, "C-04", "review_required", signal_conditions))
    elif policy and event == "mechanical_exclusion":
        coverage, route, level = "not_covered", "automatic", "low"
        explanation = "The declaration describes mechanical failure without an insured collision."
        applications.append(clause_application(clauses, "C-02", "excluded", [
            condition(explanation, incident, nature, description, policy),
        ]))
    elif event == "collision" and expired and all(collision_benefit(fact) for fact in expired):
        coverage, route, level = "not_covered", "automatic", "low"
        explanation = "The declared collision is outside the verified policy period."
        applications.append(clause_application(clauses, "C-01", "conditions_not_met", [
            condition(explanation, incident, nature, description, *expired),
        ]))
    elif policy and event == "collision" and not collision_benefit(policy):
        coverage, route, level = "not_covered", "automatic", "low"
        explanation = "The active policy lists no collision damage benefit for the declared collision."
        applications.append(clause_application(clauses, "C-01", "conditions_not_met", [
            condition(explanation, incident, nature, description, policy),
        ]))
    elif policy and event == "collision":
        requests.extend(review_requirements(fields, comparisons, groups, inventory, policy))
        if requests:
            applications.append(clause_application(clauses, "C-03", "review_required", requests))
            explanation = requests[0]["reason"]
        else:
            total = fields["estimate_total_ttc"][0]
            group = groups[total["source_ref"]]
            scope = first(group["estimate_repair_scope"])
            coverage, route, level = "covered", "automatic", "low"
            payment = indemnity(total, policy)
            applications.extend([
                clause_application(clauses, "C-01", "conditions_met", [
                    basic_collision,
                    condition("The quoted repair scope is compatible with the declared damage and the dated "
                              "estimate supports the loss.", description, incident, *fields["declared_repair_scope"],
                              scope, *group["estimate_date"], total, *group["estimate_vehicle"]),
                ]),
                clause_application(clauses, "C-05", "applied", [
                    condition("Use the eligible repair estimate and subtract the deductible on the selected policy.",
                              total, policy),
                ]),
            ])
            explanation = (f"The collision is covered. The eligible base is {payment['eligible_base']} EUR, "
                           f"the deductible is {payment['deductible']} EUR, and the payment is {payment['payment']} EUR.")
    else:
        if policy_result["status"] == "multiple_plausible_versions":
            explanation = "Multiple policy records remain plausible on the incident date. Confirm the operative version."
        elif not policy:
            explanation = "The applicable policy period, version or vehicle could not be verified."
        else:
            explanation = "Verify the nature of the incident and whether an insured collision occurred."
        requests.append(condition(explanation, incident, nature, description, *fields["policy_candidate"],
                                  *fields["declared_policy_version"], *fields["vehicle"]))

    cited = []
    for item in applications:
        cited.append(item["clause_evidence_id"])
        for item_condition in item["conditions"]:
            check_references(item_condition["evidence_ids"], index)
            cited.extend(item_condition["evidence_ids"])
    for item in requests + signals + comparisons + policy_result["candidates"]:
        check_references(item["evidence_ids"], index)
        cited.extend(item["evidence_ids"])
    citations = list(dict.fromkeys(cited))
    check_references(citations, index)
    return {
        "claim_id": store["claim_id"], "coverage_decision": coverage, "route": route,
        "fraud_risk": level, "fraud_score": float(score), "fraud_signals": signals,
        "needs_human_review": route != "automatic", "policy_selection": policy_result,
        "clauses": applications, "payment": payment, "eligible_amount_eur": payment["payment"] if payment else None,
        "estimate_checks": comparisons, "review_requests": requests, "citations": citations,
        "confidence": min(index[identifier]["confidence"] for identifier in citations),
        "explanation": explanation,
    }
