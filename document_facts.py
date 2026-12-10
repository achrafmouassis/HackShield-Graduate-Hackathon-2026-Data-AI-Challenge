"""Recognize labelled estimate fields and normalize amounts without binary floats."""

from datetime import date
from decimal import Decimal
import re
import unicodedata


AMOUNT_LABELS = {
    "estimate_subtotal_ht": r"(?:(?:montant\s+)?(?:sous[- ]total|total|montant)\s+(?:h\.?\s*t\.?|hors\s+taxes)|sub[- ]?total(?:\s+excl\.?\s+tax)?|total\s+excl\.?\s+tax)",
    "estimate_tax": r"(?:montant\s+)?(?:tva|vat|tax(?:e|es)?)(?:\s*(?:\(?\d+(?:[.,]\d+)?\s*%\)?))?",
    "estimate_deposit": r"(?:acompte(?:\s+(?:verse|recu))?|deposit(?:\s+paid)?)",
    "estimate_balance": r"(?:solde(?:\s+(?:a\s+payer|du))?|reste\s+a\s+payer|balance(?:\s+due)?|amount\s+due)",
    "estimate_included_fee": r"(?:frais\s+(?:supplementaires|additionnels)\s+inclus|(?:additional|supplemental)\s+fees?\s+included)",
    "estimate_additional_fee": r"(?:frais\s+(?:supplementaires|additionnels)(?:\s+hors\s+total)?|(?:additional|supplemental)\s+fees?(?:\s+(?:excluded|outside\s+total))?)",
    "estimate_total_ttc": (
        r"(?:(?:montant\s+)?total\s+(?:t\.?\s*t\.?\s*c\.?|toutes\s+taxes\s+comprises)|montant\s+ttc"
        r"|(?:grand|invoice|gross|tax[- ]inclusive)\s+total"
        r"|total\s+(?:incl(?:uding|usive)?\.?\s+(?:vat|tax(?:es)?)|with\s+tax"
        r"|(?:vat|tax(?:es)?)\s+included))"
    ),
}
CURRENCY = r"(?:EUR|USD|GBP|CHF|MAD|CAD|AUD|JPY|AED|CNY|DH|US\$|CA\$|AU\$|[€£$])"
CURRENCIES = {"€": "EUR", "£": "GBP", "DH": "MAD", "US$": "USD", "CA$": "CAD", "AU$": "AUD"}
SEPARATOR = r"(?:\s*[:=]\s*|\s+)"
MONEY_VALUE = re.compile(
    rf"(?:(?P<before>{CURRENCY})\s*)?(?P<number>[+-]?[0-9](?:[0-9.,'’ ]*[0-9])?)"
    rf"\s*(?P<after>{CURRENCY})?\.?$", re.IGNORECASE,
)
AMOUNT_PATTERNS = {
    field: re.compile(rf"^(?:{label}){SEPARATOR}(?P<value>.+)$", re.IGNORECASE)
    for field, label in AMOUNT_LABELS.items()
}
TOTAL_LABEL = re.compile(
    rf"^(?:{AMOUNT_LABELS['estimate_total_ttc']})(?=$|[\s:=])"
    r"(?!\s+(?:(?:excl\.?|excluding|without)\s+(?:tax(?:es)?|vat)|(?:tax(?:es)?|vat)\s+not\s+included)\b)",
    re.IGNORECASE,
)
DATE_LINE = re.compile(
    r"^(?:date(?:\s+(?:du\s+devis|d'estimation))?|(?:estimate|quote|invoice)\s+date)"
    rf"{SEPARATOR}([0-9]{{1,4}}[-/.][0-9]{{1,2}}[-/.][0-9]{{2,4}})$", re.IGNORECASE,
)
VEHICLE_LINE = re.compile(
    rf"^\s*(?:v[ée]hicule|vehicle|vin|immatriculation|registration){SEPARATOR}(.+)$", re.IGNORECASE,
)
SCOPE_LINE = re.compile(
    rf"^\s*(?:zone(?:\s+de\s+r[eé]paration)?|p[eé]rim[eè]tre(?:\s+des\s+r[eé]parations)?|"
    rf"(?:repair|work)\s+scope|damage\s+area|repairs){SEPARATOR}(.+)$", re.IGNORECASE,
)
ROLE_LINE = re.compile(
    rf"^(?:estimate|quote|document)\s+(?:role|purpose){SEPARATOR}(.+)$", re.IGNORECASE,
)
HISTORY_ONLY = re.compile(
    r"^(?:historical repair (?:quote|estimate) attached for history only)(?:\.(?:\s|$)|$)",
    re.IGNORECASE,
)
HISTORICAL_ROLE = re.compile(
    r"(?:historical|archive|prior repairs)\s+only|reference only\s*\(prior repairs\)", re.IGNORECASE,
)


def plain_text(line):
    decomposed = unicodedata.normalize("NFKD", line.strip())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def decimal_string(number):
    return format(number, "f")


def parse_number(value):
    """Require consistent grouping and resolve decimal separators by position."""
    sign = ""
    if value.startswith(("+", "-")):
        sign, value = value[0], value[1:]
    last_separator = max(value.rfind("."), value.rfind(","))
    decimal = ""
    if last_separator != -1 and len(value) - last_separator - 1 in (1, 2):
        separator = value[last_separator]
        value, decimal = value[:last_separator], "." + value[last_separator + 1:]
        if separator in value or not decimal[1:].isdigit():
            return None
    if value.isdigit():
        return Decimal(sign + value + decimal)
    grouped = re.fullmatch(r"[0-9]{1,3}([ .,'’])[0-9]{3}(?:\1[0-9]{3})*", value)
    if grouped:
        return Decimal(sign + value.replace(grouped[1], "") + decimal)
    return None


def parse_money(value):
    match = MONEY_VALUE.fullmatch(value.strip())
    if not match:
        return None
    currencies = {CURRENCIES.get(token.upper(), token.upper())
                  for token in (match["before"], match["after"]) if token}
    amount = parse_number(match["number"])
    if len(currencies) > 1 or amount is None or amount < 0:
        return None
    currency = next(iter(currencies), None)
    return {"amount": decimal_string(amount), "currency": None if currency == "$" else currency}


def estimate_date(text):
    parts = re.split(r"[-/.]", text)
    if len(parts[0]) == 4:
        year, month, day = parts
    elif len(parts[2]) == 4 and len(parts[0]) <= 2:
        day, month, year = parts
    else:
        return None
    try:
        return date(int(year), int(month), int(day)).isoformat()
    except ValueError:
        return None


def line_facts(original):
    text = plain_text(original)
    for field, pattern in AMOUNT_PATTERNS.items():
        match = pattern.match(text)
        if match:
            value = parse_money(match["value"])
            return [(field, value)] if value else []
    date_match = DATE_LINE.match(text)
    if date_match:
        value = estimate_date(date_match[1])
        return [("estimate_date", value)] if value else []
    if HISTORY_ONLY.match(text):
        return [("estimate_role", "historical")]
    role = ROLE_LINE.fullmatch(text)
    if role:
        label = role[1].strip().rstrip(".")
        if HISTORICAL_ROLE.fullmatch(label):
            return [("estimate_role", "historical")]
        if label.casefold() in {"current", "current incident", "current repair estimate"}:
            return [("estimate_role", "current")]
        return [("estimate_role", "uncertain")]
    vehicle = VEHICLE_LINE.match(original)
    if vehicle:
        value = vehicle[1].strip()
        return [("estimate_vehicle", value)] if value else []
    scope = SCOPE_LINE.match(original)
    if scope:
        value = scope[1].strip()
        return [("estimate_repair_scope", value)] if value else []
    return []
