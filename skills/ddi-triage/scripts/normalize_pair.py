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
    payload = json.loads(sys.argv[1])
    first = " ".join(str(payload["drug_a"]).lower().strip().split())
    second = " ".join(str(payload["drug_b"]).lower().strip().split())
    if first not in ALIASES or second not in ALIASES:
        raise ValueError("Пара вне учебного словаря")
    if ALIASES[first] == ALIASES[second]:
        raise ValueError("Нужны два разных препарата")
    print(json.dumps({"drug_a": ALIASES[first], "drug_b": ALIASES[second],
                      "source": "skills/ddi-triage/scripts/normalize_pair.py"},
                     ensure_ascii=False))
except (KeyError, ValueError, json.JSONDecodeError) as error:
    print(json.dumps({"error": str(error)}, ensure_ascii=False))
    sys.exit(2)
