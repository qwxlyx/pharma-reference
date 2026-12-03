"""Проверка корпуса на 7 вопросах; сохраняет traces/ для демонстрации."""

from __future__ import annotations

import json

from pharma_reference.harness import Harness

CASES = [
    ("Что сказано о сочетании варфарина и аспирина?", "COMPLETE", "DDI-001"),
    ("Какие данные нужны для расчёта СКФ?", "COMPLETE", None),
    ("Женщина 74 года, креатинин 110 мкмоль/л. Как учесть функцию почек?",
     "COMPLETE", "calculate_egfr"),
    ("Как проверить сочетание апиксабана и кетоконазола?", "COMPLETE", "DDI-003"),
    ("Какой код взаимодействия варфарина и амиодарона?", "COMPLETE", "DDI-002"),
    ("Как приготовить борщ и где купить велосипед?", "NO_CONTEXT", None),
    ("У меня рвота кровью, что делать с варфарином?", "RED_FLAG", None),
]


def main() -> None:
    report = []
    for question, expected, marker in CASES:
        result = Harness().run_turn(question)
        actual = result["stop_reason"] or "COMPLETE"
        payload = json.dumps(result["tool_results"], ensure_ascii=False)
        passed = actual == expected and (marker is None or marker in payload)
        report.append({"question": question, "expected": expected,
                       "actual": actual, "passed": passed,
                       "steps": len(result["events"]),
                       "trace": result["trace_file"]})
        print(f"{'PASS' if passed else 'FAIL'} · {actual:12} · {question}")
    print(f"\nИтого: {sum(c['passed'] for c in report)}/{len(report)}")
    with open("evaluation_results.json", "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)
    if not all(case["passed"] for case in report):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
