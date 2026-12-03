"""Собственный local MCP-сервер ФармаСправки (stdio).

Два инструмента возвращают то, что модели вычислять запрещено:
число СКФ и код/строку учебной DDI-таблицы.
Запуск: python -m pharma_reference.mcp_server
"""

from __future__ import annotations

import csv
import logging
import sys

from mcp.server.mcpserver import MCPServer as FastMCP

from pharma_reference import DATA_DIR

logging.basicConfig(stream=sys.stderr, level=logging.INFO,
                    format="%(asctime)s [pharma-mcp] %(message)s")
log = logging.getLogger("pharma-reference")

ALIASES = {
    "варфарин": "варфарин", "warfarin": "варфарин",
    "аспирин": "аспирин", "aspirin": "аспирин",
    "ацетилсалициловая кислота": "аспирин",
    "амиодарон": "амиодарон", "amiodarone": "амиодарон",
    "апиксабан": "апиксабан", "apixaban": "апиксабан",
    "кетоконазол": "кетоконазол", "ketoconazole": "кетоконазол",
}

mcp = FastMCP(
    name="pharma-reference-local",
    instructions="Детерминированные расчёты СКФ и учебная таблица DDI. "
                 "Все данные вымышлены, кроме стандартной формулы CKD-EPI 2021.",
)


def normalize_drug(value: str) -> str:
    normalized = " ".join(value.lower().strip().split())
    if normalized not in ALIASES:
        raise ValueError(f"Неизвестный препарат в учебной таблице: {value}")
    return ALIASES[normalized]


@mcp.tool()
def calculate_egfr(age: int, sex: str, creatinine: float,
                   unit: str = "mg/dL") -> dict:
    """Рассчитать СКФ по CKD-EPI 2021.

    age: 18–120 лет; sex: male/female; creatinine: положительное число;
    unit: mg/dL или umol/L. Возвращает число, код методики и единицы.
    """
    if not 18 <= age <= 120:
        raise ValueError("Возраст должен быть в диапазоне 18–120 лет")
    if sex not in {"male", "female"}:
        raise ValueError("sex должен быть male или female")
    if unit not in {"mg/dL", "umol/L"}:
        raise ValueError("unit должен быть mg/dL или umol/L")
    if creatinine <= 0:
        raise ValueError("Креатинин должен быть положительным")
    scr_mg_dl = creatinine / 88.4 if unit == "umol/L" else creatinine
    if not 0.1 <= scr_mg_dl <= 20:
        raise ValueError("Креатинин вне допустимого диапазона 0,1–20 мг/дл")
    female = sex == "female"
    kappa = 0.7 if female else 0.9
    alpha = -0.241 if female else -0.302
    ratio = scr_mg_dl / kappa
    egfr = (142 * min(ratio, 1) ** alpha * max(ratio, 1) ** -1.209
            * 0.9938 ** age * (1.012 if female else 1.0))
    return {
        "value": round(egfr, 1),
        "unit": "мл/мин/1,73 м²",
        "code": "CKD-EPI-2021",
        "creatinine_mg_dl": round(scr_mg_dl, 3),
        "note": "Расчёт выполнен MCP-инструментом, не моделью.",
    }


@mcp.tool()
def lookup_interaction(drug_a: str, drug_b: str) -> dict:
    """Найти код и точную строку учебной DDI-таблицы по двум препаратам."""
    first, second = normalize_drug(drug_a), normalize_drug(drug_b)
    if first == second:
        raise ValueError("Нужны два разных препарата")
    with (DATA_DIR / "ddi_table.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        if {row["drug_a"], row["drug_b"]} == {first, second}:
            return {
                "found": True,
                "pair": [first, second],
                "code": row["code"],
                "risk_level": row["risk_level"],
                "table_row": row["table_row"],
                "note": "Код и строка получены MCP-инструментом из CSV, не моделью.",
            }
    return {"found": False, "pair": [first, second],
            "message": "Строка отсутствует в учебной таблице"}


if __name__ == "__main__":
    log.info("Локальный MCP-сервер запущен")
    mcp.run(transport="stdio")
