"""Детерминированная категория готовой СКФ; формулы здесь намеренно нет."""
import json
import sys

try:
    payload = json.loads(sys.argv[1])
    egfr = float(payload["egfr"])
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
