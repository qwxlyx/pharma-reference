"""Детерминированная нормализация двух названий для MCP lookup_interaction."""
import json
import sys

ALIASES = {
    "варфарин": "варфарин", "warfarin": "варфарин",
    "аспирин": "аспирин", "aspirin": "аспирин",
    "ацетилсалициловая кислота": "аспирин",
    "амиодарон": "амиодарон", "amiodarone": "амиодарон",
    "апиксабан": "апиксабан", "apixaban": "апиксабан",
    "кетоконазол": "кетоконазол", "ketoconazole": "кетоконазол",
}

try:
    raw = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    payload = json.loads(raw) if raw and raw.strip() else {}
    first = " ".join(str(payload.get("drug_a") or "").lower().strip().split())
    second = " ".join(str(payload.get("drug_b") or "").lower().strip().split())
    if not first or not second:
        raise ValueError("Нужны оба препарата: drug_a и drug_b")
    if first not in ALIASES or second not in ALIASES:
        raise ValueError("Пара вне учебного словаря")
    if ALIASES[first] == ALIASES[second]:
        raise ValueError("Нужны два разных препарата")
    print(json.dumps({"drug_a": ALIASES[first], "drug_b": ALIASES[second],
                      "source": "skills/ddi-triage/scripts/normalize_pair.py"},
                     ensure_ascii=False))
except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
    print(json.dumps({"error": str(error)}, ensure_ascii=False))
    sys.exit(2)
