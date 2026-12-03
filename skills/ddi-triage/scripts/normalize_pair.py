"""Детерминированная нормализация двух названий для MCP lookup_interaction."""
import json
import os
import sys

ALIASES = {
    "варфарин": "варфарин", "warfarin": "варфарин",
    "аспирин": "аспирин", "aspirin": "аспирин",
    "ацетилсалициловая кислота": "аспирин",
    "амиодарон": "амиодарон", "amiodarone": "амиодарон",
    "апиксабан": "апиксабан", "apixaban": "апиксабан",
    "кетоконазол": "кетоконазол", "ketoconazole": "кетоконазол",
}


def _read_payload():
    # читаем только бинарно: в некоторых окружениях текстовый open()
    # наследует сломанные настройки кодеков родителя, а rb + decode надёжен
    def _load(path):
        with open(path, "rb") as handle:
            return json.loads(handle.read().decode("utf-8"))

    if len(sys.argv) > 1:
        candidate = sys.argv[1]
        if os.path.exists(candidate):
            return _load(candidate)
        return json.loads(candidate) if candidate.strip() else {}
    raw = sys.stdin.buffer.read()
    return json.loads(raw.decode("utf-8")) if raw.strip() else {}


def _emit(result):
    """Ответ — и в stdout, и в файл из argv[2] (надёжный канал для harness)."""
    text = json.dumps(result, ensure_ascii=False)
    print(text)
    if len(sys.argv) > 2:
        try:
            with open(sys.argv[2], "wb") as handle:
                handle.write(text.encode("utf-8"))
        except OSError:
            pass


try:
    payload = _read_payload()
    first = " ".join(str(payload.get("drug_a") or "").lower().strip().split())
    second = " ".join(str(payload.get("drug_b") or "").lower().strip().split())
    if not first or not second:
        raise ValueError("Нужны оба препарата: drug_a и drug_b")
    if first not in ALIASES or second not in ALIASES:
        raise ValueError("Пара вне учебного словаря")
    if ALIASES[first] == ALIASES[second]:
        raise ValueError("Нужны два разных препарата")
    _emit({"drug_a": ALIASES[first], "drug_b": ALIASES[second],
           "source": "skills/ddi-triage/scripts/normalize_pair.py"})
except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
    _emit({"error": str(error)})
    sys.exit(2)
