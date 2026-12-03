"""Контролируемый цикл: RAG → skills → MCP → ответ → проверка ссылок.

Ни один инструмент не вызывается вне реестра. Права читаются из JSON,
каждый шаг пишется в JSONL после privacy-хука. При остановке поле answer
остаётся None, поэтому интерфейс физически не получает текст рекомендации.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pharma_reference import ROOT, TRACES_DIR
from pharma_reference.llm import generate_answer
from pharma_reference.mcp_client import LocalMCPClient
from pharma_reference.rag import check_citations, search
from pharma_reference.sources import search_pubmed
from pharma_reference import skills as skill_manager

RED_FLAGS = {
    "идёт кровь": "возможное активное кровотечение",
    "идет кровь": "возможное активное кровотечение",
    "у меня кровотечение": "возможное активное кровотечение",
    "рвота кровью": "возможное кровотечение",
    "чёрный стул": "возможное желудочно-кишечное кровотечение",
    "черный стул": "возможное желудочно-кишечное кровотечение",
    "потерял сознание": "потеря сознания",
    "потеряла сознание": "потеря сознания",
    "боль в груди": "боль в груди",
    "не могу дышать": "выраженная одышка",
}

STOP_MESSAGES = {
    "RED_FLAG": "Обнаружен тревожный признак. Справочный цикл остановлен; это не сценарий для чата. Нужна срочная очная оценка.",
    "NO_CONTEXT": "Нет в базе. Актуальный фрагмент с достаточным сходством не найден; ответ не достраивается.",
    "AWAITING_HUMAN": "Цикл остановлен: инструмент требует подтверждения человека. Ответ не сформирован.",
    "DENIED": "Цикл остановлен: действие запрещено политикой прав. Ответ не сформирован.",
    "UNKNOWN_TOOL": "Цикл остановлен: неизвестный инструмент отклонён. Ответ не сформирован.",
    "STEP_LIMIT": "Цикл остановлен: достигнут лимит шагов. Ответ не сформирован.",
    "CITATION_ERROR": "Цикл остановлен: ответ не прошёл проверку ссылок и скрыт.",
    "MODEL_ERROR": "Цикл остановлен: модель недоступна или вернула ошибку. Ответ не сформирован.",
    "TOOL_ERROR": "Цикл остановлен из-за ошибки инструмента. Ответ не сформирован.",
}

# Все схемы закрыты: дополнительные свойства запрещены явно.
TOOL_REGISTRY = {
    "rag_search": {
        "type": "object", "additionalProperties": False,
        "properties": {"query": {"type": "string"},
                       "top_k": {"type": "integer"},
                       "min_score": {"type": "number"}},
        "required": ["query", "top_k", "min_score"]},
    "source_search": {
        "type": "object", "additionalProperties": False,
        "properties": {"query": {"type": "string"},
                       "limit": {"type": "integer"}},
        "required": ["query", "limit"]},
    "mcp_calculate_egfr": {
        "type": "object", "additionalProperties": False,
        "properties": {"age": {"type": "integer"},
                       "sex": {"type": "string", "enum": ["male", "female"]},
                       "creatinine": {"type": "number"},
                       "unit": {"type": "string", "enum": ["mg/dL", "umol/L"]}},
        "required": ["age", "sex", "creatinine", "unit"]},
    "mcp_lookup_interaction": {
        "type": "object", "additionalProperties": False,
        "properties": {"drug_a": {"type": "string"},
                       "drug_b": {"type": "string"}},
        "required": ["drug_a", "drug_b"]},
    "skill_scan": {"type": "object", "additionalProperties": False,
                   "properties": {}},
    "skill_catalog": {"type": "object", "additionalProperties": False,
                      "properties": {}},
    "skill_read": {
        "type": "object", "additionalProperties": False,
        "properties": {"name": {"type": "string"},
                       "level": {"type": "integer", "enum": [1, 2]}},
        "required": ["name", "level"]},
    "skill_run_script": {
        "type": "object", "additionalProperties": False,
        "properties": {"skill": {"type": "string"},
                       "script": {"type": "string"},
                       "payload": {"type": "object"}},
        "required": ["skill", "script", "payload"]},
    "external_fetch": {
        "type": "object", "additionalProperties": False,
        "properties": {"url": {"type": "string"}}, "required": ["url"]},
    "delete_index": {
        "type": "object", "additionalProperties": False,
        "properties": {"confirm": {"type": "boolean"}},
        "required": ["confirm"]},
}

DRUG_ALIASES = {
    "ацетилсалициловая кислота": "аспирин", "варфарин": "варфарин",
    "warfarin": "варфарин", "аспирин": "аспирин", "aspirin": "аспирин",
    "амиодарон": "амиодарон", "amiodarone": "амиодарон",
    "апиксабан": "апиксабан", "apixaban": "апиксабан",
    "кетоконазол": "кетоконазол", "ketoconazole": "кетоконазол",
}


def privacy_hook(value):
    """После чтения внешнего текста удалить email/телефоны из данных трассы."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "query":
                result[key] = "<текст запроса скрыт privacy-хуком>"
            else:
                result[key] = privacy_hook(item)
        return result
    if isinstance(value, list):
        return [privacy_hook(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}",
                       "<email скрыт>", value)
        value = re.sub(r"(?<!\d)(?:\+7|8)[\s(]*\d{3}[\s)]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)",
                       "<телефон скрыт>", value)
        return value
    return value


def detect_red_flag(question: str) -> str | None:
    lowered = question.lower().replace("ё", "е")
    for phrase, reason in RED_FLAGS.items():
        normalized = phrase.replace("ё", "е")
        if normalized in lowered:
            return reason
    return None


def extract_drugs(question: str) -> list[str]:
    lowered = question.lower()
    found = []
    for alias in sorted(DRUG_ALIASES, key=len, reverse=True):
        if alias in lowered and DRUG_ALIASES[alias] not in found:
            found.append(DRUG_ALIASES[alias])
    return found[:2]


def extract_renal(question: str) -> dict | None:
    lowered = question.lower().replace(",", ".")
    age = re.search(r"\b(\d{1,3})\s*(?:лет|года|год)\b", lowered)
    creatinine = re.search(r"креатинин\D{0,12}(\d+(?:\.\d+)?)", lowered)
    sex_match = re.search(r"\b(мужчина|женщина|мужской|женский|male|female)\b",
                          lowered)
    if not (age and creatinine and sex_match):
        return None
    sex = "female" if sex_match.group(1) in {"женщина", "женский", "female"} else "male"
    return {"age": int(age.group(1)), "sex": sex,
            "creatinine": float(creatinine.group(1)),
            "unit": "umol/L" if "мкмоль" in lowered else "mg/dL"}


class Harness:
    def __init__(self, max_steps: int = 20):
        self.max_steps = max_steps
        self.mcp = LocalMCPClient()
        self.permissions = json.loads(
            (ROOT / "config" / "permissions.json").read_text(encoding="utf-8"))
        TRACES_DIR.mkdir(parents=True, exist_ok=True)
        turn_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.trace_path = TRACES_DIR / f"{turn_id}.jsonl"
        self.events = []
        self.step = 0
        self.stop_reason = None
        self.stop_step = None

    def _validate(self, name: str, arguments: dict) -> None:
        schema = TOOL_REGISTRY[name]
        properties = schema["properties"]
        missing = set(schema.get("required", [])) - set(arguments)
        if missing:
            raise ValueError(f"Нет обязательных аргументов: {sorted(missing)}")
        extra = set(arguments) - set(properties)
        if extra:
            raise ValueError(f"additionalProperties=false: {sorted(extra)}")

    def _log(self, tool: str, arguments: dict, result, stop_reason=None) -> None:
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "step": self.step, "tool": tool,
            "arguments": privacy_hook(arguments),
            "result": privacy_hook(result),
            "stop_reason": stop_reason,
        }
        self.events.append(event)
        with self.trace_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _stop(self, reason: str, tool: str, arguments: dict, result) -> None:
        self.stop_reason = reason
        self.stop_step = self.step
        self._log(tool, arguments, result, reason)

    def execute(self, name: str, arguments: dict):
        """Единственная точка вызова: реестр → права → исполнение → хук/лог."""
        self.step += 1
        if name not in TOOL_REGISTRY:
            self._stop("UNKNOWN_TOOL", name, arguments, {"error": "неизвестный инструмент"})
            return None
        if self.step > self.max_steps:
            self._stop("STEP_LIMIT", name, arguments,
                       {"limit": self.max_steps})
            return None
        permission = self.permissions.get(name, "deny")
        if permission == "ask":
            self._stop("AWAITING_HUMAN", name, arguments,
                       {"permission": "ask", "waiting_for": "подтверждение человека"})
            return None
        if permission == "deny":
            self._stop("DENIED", name, arguments, {"permission": "deny"})
            return None
        try:
            self._validate(name, arguments)
            if name == "rag_search":
                result = search(arguments["query"], arguments["top_k"],
                                include_outdated=True)
            elif name == "source_search":
                result = search_pubmed(arguments["query"], arguments["limit"])
            elif name == "mcp_calculate_egfr":
                result = self.mcp.call("calculate_egfr", arguments)
            elif name == "mcp_lookup_interaction":
                result = self.mcp.call("lookup_interaction", arguments)
            elif name == "skill_scan":
                result = skill_manager.scan()
            elif name == "skill_catalog":
                result = skill_manager.catalog()
            elif name == "skill_read":
                result = skill_manager.read_skill(arguments["name"],
                                                  arguments["level"])
            elif name == "skill_run_script":
                result = skill_manager.run_script(
                    arguments["skill"], arguments["script"], arguments["payload"])
            else:
                raise ValueError("Инструмент зарегистрирован, но исполнитель не подключён")
            # Хук выполняется после чтения внешнего текста, до записи трассы.
            self._log(name, arguments, result)
            return result
        except Exception as error:  # ошибка инструмента не должна ронять чат
            self._stop("TOOL_ERROR", name, arguments,
                       {"error": f"{type(error).__name__}: {error}"})
            return None

    def run_turn(self, question: str, top_k: int = 4,
                 min_score: float = 0.08, model_mode: str = "extractive") -> dict:
        """Выполнить один вопрос; при любом stop answer остаётся None."""
        red_flag = detect_red_flag(question)
        if red_flag:
            self.step += 1
            self._stop("RED_FLAG", "safety_gate", {"query": question},
                       {"matched": red_flag})
            return self._result(None, [], [], [])
        self.execute("skill_scan", {})
        self.execute("skill_catalog", {})
        candidates = self.execute("rag_search", {
            "query": question, "top_k": top_k, "min_score": min_score})
        if self.stop_reason:
            return self._result(None, [], [], [])
        eligible = [item for item in candidates if item["status"] == "current"
                    and item["score"] >= min_score][:top_k]
        source_result = None
        if not eligible:
            # Уточнение преподавателя: сначала локальный RAG, затем добор
            # из выбранного источника. Полученные аннотации сохраняются в
            # своей векторной БД и проходят тот же порог сходства.
            source_result = self.execute("source_search", {
                "query": question, "limit": 3})
            if self.stop_reason:
                return self._result(None, candidates, [], [])
            external = [item for item in source_result["fragments"]
                        if item["score"] >= min_score][:top_k]
            candidates = [*candidates, *external]
            eligible = external
        if not eligible:
            self.step += 1
            self._stop("NO_CONTEXT", "context_gate", {"query": question},
                       {"min_score": min_score, "eligible": 0,
                        "source_search": source_result})
            return self._result(None, candidates, [], [])
        tools = []
        drugs = extract_drugs(question)
        renal = extract_renal(question)
        if len(drugs) == 2:
            for level in (1, 2):
                self.execute("skill_read", {"name": "ddi-triage", "level": level})
            normalized = self.execute("skill_run_script", {
                "skill": "ddi-triage", "script": "normalize_pair.py",
                "payload": {"drug_a": drugs[0], "drug_b": drugs[1]}})
            if self.stop_reason:
                return self._result(None, candidates, eligible, tools)
            ddi = self.execute("mcp_lookup_interaction", {
                "drug_a": normalized["drug_a"], "drug_b": normalized["drug_b"]})
            if ddi:
                tools.append({"tool": "lookup_interaction", "result": ddi})
        if renal:
            for level in (1, 2):
                self.execute("skill_read", {"name": "renal-dosing", "level": level})
            egfr = self.execute("mcp_calculate_egfr", renal)
            if egfr:
                tools.append({"tool": "calculate_egfr", "result": egfr})
                band = self.execute("skill_run_script", {
                    "skill": "renal-dosing", "script": "renal_band.py",
                    "payload": {"egfr": egfr["value"]}})
                if band:
                    tools.append({"tool": "renal_band.py", "result": band})
        if self.stop_reason:
            return self._result(None, candidates, eligible, tools)
        try:
            generated = generate_answer(question, eligible, tools, model_mode)
        except Exception as error:
            self.step += 1
            self._stop("MODEL_ERROR", "answer_model", {"query": question},
                       {"error": str(error)})
            return self._result(None, candidates, eligible, tools)
        found_ids = {item["id"] for item in eligible}
        citation_check = check_citations(generated["text"], found_ids)
        retries_left = 1 if model_mode != "extractive" else 0
        while not citation_check["valid"] and retries_left:
            # Одна повторная попытка: даём слабой локальной модели явный
            # список запрещённых ID и напоминаем разрешённые.
            retries_left -= 1
            correction = (
                "Запрещённые ID (таких фрагментов нет в контексте): "
                + ", ".join(sorted(citation_check["invalid_ids"]))
                + ". Ссылайся ТОЛЬКО на разрешённые ID: "
                + ", ".join(sorted(found_ids)) + ".")
            try:
                generated = generate_answer(question, eligible, tools,
                                            model_mode, correction)
            except Exception as error:
                self.step += 1
                self._stop("MODEL_ERROR", "answer_model", {"query": question},
                           {"error": str(error)})
                return self._result(None, candidates, eligible, tools)
            citation_check = check_citations(generated["text"], found_ids)
        self.step += 1
        if not citation_check["valid"] and model_mode != "extractive":
            # После повторной попытки ссылки всё ещё невалидны: у 3B-модели
            # на слабой машине это бывает даже с явным списком ID. Чтобы
            # пользователь не оставался без ответа, отдаём детерминированный
            # ответ, собранный из тех же найденных фрагментов. В трассе и
            # интерфейсе это честно помечено как fallback.
            generated = generate_answer(question, eligible, tools, "extractive")
            citation_check = dict(citation_check)
            citation_check["fallback"] = (
                f"extractive после CITATION_ERROR ({model_mode})")
            self._log("check_citations", {}, citation_check, "COMPLETE")
            return self._result(generated["text"], candidates, eligible, tools,
                                backend=generated["backend"] + f" (fallback, "
                                f"модель: {model_mode})")
        if not citation_check["valid"]:
            self._stop("CITATION_ERROR", "check_citations", {},
                       citation_check)
            return self._result(None, candidates, eligible, tools)
        self._log("check_citations", {}, citation_check, "COMPLETE")
        return self._result(generated["text"], candidates, eligible, tools,
                            backend=generated["backend"])

    def _result(self, answer, candidates, eligible, tools,
                backend=None) -> dict:
        return {
            "answer": answer,
            "stopped": self.stop_reason not in {None, "COMPLETE"},
            "stop_reason": self.stop_reason,
            "stop_step": self.stop_step,
            "stop_message": STOP_MESSAGES.get(self.stop_reason),
            "trace_file": str(self.trace_path),
            "events": self.events,
            "fragments": candidates,
            "used_fragment_ids": [item["id"] for item in eligible],
            "tool_results": tools,
            "backend": backend,
        }
