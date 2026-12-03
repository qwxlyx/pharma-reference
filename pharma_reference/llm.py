"""Генерация ответа: Ollama/OpenAI-совместимая модель или извлекающий fallback.

Во всех режимах контекст содержит только актуальные RAG-фрагменты.
Числа и таблицы MCP передаются отдельно и не вычисляются моделью.
"""

from __future__ import annotations

import json
import os
import urllib.request


def _prompt(question: str, fragments: list[dict], tool_results: list[dict],
            correction: str | None = None) -> str:
    context = "\n\n".join(f"[{f['id']}] {f['text']}" for f in fragments)
    tools = json.dumps(tool_results, ensure_ascii=False)
    allowed = ", ".join(sorted(f["id"] for f in fragments))
    prompt = (
        "Ты — учебный справочный чат. Отвечай по-русски, кратко, ТОЛЬКО по "
        "приведённым фрагментам. После каждого смыслового пункта ставь ссылку "
        "на его ID в формате [AT-2024-002]. Ссылаться можно ТОЛЬКО на ID из "
        f"этого списка: {allowed}. Никаких других ID не существует. "
        "Не используй память и внешние знания. "
        "Не вычисляй формулы, не изменяй числа, коды и строки таблиц: результаты "
        "MCP уже даны отдельно. Не назначай лечение. Если фрагменты не отвечают "
        "на вопрос, верни ровно: нет в базе.\n\n"
        f"ВОПРОС: {question}\n\nФРАГМЕНТЫ:\n{context}\n\n"
        f"ГОТОВЫЕ РЕЗУЛЬТАТЫ ИНСТРУМЕНТОВ (не пересчитывать): {tools}")
    if correction:
        prompt += ("\n\nВАЖНО: твой предыдущий ответ отклонён системой "
                   "проверки ссылок. " + correction)
    return prompt


def _post_json(url: str, payload: dict, api_key: str | None = None,
               timeout: float = 30.0) -> dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def ollama_model() -> str:
    return os.getenv("OLLAMA_MODEL", "qwen2.5:3b")


def ollama_available(timeout: float = 2.0) -> bool:
    """Быстрая проверка, что локальный сервер Ollama отвечает."""
    try:
        with urllib.request.urlopen(
                f"{ollama_base_url()}/api/tags", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def extractive_answer(fragments: list[dict]) -> str:
    """Детерминированный fallback: цитаты из базы, ноль знаний из памяти."""
    if not fragments:
        return "нет в базе"
    parts = [
        "_(отладочный режим: это дословные цитаты найденных фрагментов, а не "
        "сгенерированная моделью рекомендация)_",
        "По актуальным фрагментам базы:",
    ]
    for fragment in fragments[:2]:
        text = fragment["text"].strip()
        parts.append(f"{text} [{fragment['id']}]")
    parts.append("Результаты MCP и скриптов показаны ниже без изменений.")
    return "\n\n".join(parts)


def generate_answer(question: str, fragments: list[dict],
                    tool_results: list[dict], mode: str = "extractive",
                    correction: str | None = None) -> dict:
    """Вернуть текст и фактически использованный backend.

    correction — текст замечания проверки ссылок при повторной генерации
    (применяется только в режимах с моделью).
    """
    if mode == "extractive":
        return {"text": extractive_answer(fragments), "backend": "extractive"}
    prompt = _prompt(question, fragments, tool_results, correction)
    if mode == "ollama":
        data = _post_json(f"{ollama_base_url()}/api/chat", {
            "model": ollama_model(), "stream": False,
            "keep_alive": "10m",
            "messages": [{"role": "user", "content": prompt}],
            # num_predict ограничивает длину ответа: на слабой машине с
            # нехваткой RAM каждый лишний токен — десятки секунд ожидания.
            "options": {"temperature": 0, "num_predict": 600},
        }, timeout=480.0)
        return {"text": data["message"]["content"].strip(),
                "backend": f"ollama:{ollama_model()}"}
    if mode == "openai":
        base = os.getenv("LLM_BASE_URL")
        key = os.getenv("LLM_API_KEY")
        model = os.getenv("LLM_MODEL")
        if not base or not key or not model:
            raise ValueError("Для облака задайте LLM_BASE_URL, LLM_API_KEY, LLM_MODEL")
        data = _post_json(f"{base.rstrip('/')}/chat/completions", {
            "model": model, "temperature": 0,
            "messages": [{"role": "user", "content": prompt}],
        }, key)
        return {"text": data["choices"][0]["message"]["content"].strip(),
                "backend": f"openai-compatible:{model}"}
    raise ValueError(f"Неизвестный режим модели: {mode}")
