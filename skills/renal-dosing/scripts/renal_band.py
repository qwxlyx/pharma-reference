"""Детерминированная категория готовой СКФ; формулы здесь намеренно нет."""
import json
import os
import sys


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
    _emit({"egfr": egfr, "band_code": code, "band": label,
           "source": "skills/renal-dosing/scripts/renal_band.py"})
except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
    _emit({"error": str(error)})
    sys.exit(2)
