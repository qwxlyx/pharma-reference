"""Детерминированная категория готовой СКФ; формулы здесь намеренно нет."""
import json
import sys

try:
    raw = sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read()
    payload = json.loads(raw) if raw and raw.strip() else {}
    raw_egfr = payload.get("egfr")
    if raw_egfr is None or str(raw_egfr).strip() == "":
        raise ValueError("Нужен параметр egfr")
    egfr = float(raw_egfr)
    if not 0 <= egfr <= 250:
        raise ValueError("СКФ вне технического диапазона 0–250")
    if egfr >= 60:
        code, label = "RENAL-A", "штатный сценарий учебной проверки"
    elif egfr >= 30:
        code, label = "RENAL-B", "расширенная учебная проверка параметров"
    else:
        code, label = "RENAL-C", "ограниченный сценарий, оценка специалиста"
    print(json.dumps({"egfr": egfr, "band_code": code, "band": label,
                      "source": "skills/renal-dosing/scripts/renal_band.py"},
                     ensure_ascii=False))
except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
    print(json.dumps({"error": str(error)}, ensure_ascii=False))
    sys.exit(2)
