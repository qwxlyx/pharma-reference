"""ФармаСправка — учебный чат с RAG, MCP, навыками и видимым harness.

Запуск: streamlit run app.py
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import streamlit as st

from pharma_reference import DB_PATH, DOCUMENTS_DIR
from pharma_reference.harness import Harness
from pharma_reference.rag import build_index

st.set_page_config(page_title="ФармаСправка", page_icon="✚", layout="wide")

st.markdown("""
<style>
  :root { --brand:#315C57; --accent:#C66A45; --paper:#F7F6F2; }
  .stApp { background: var(--paper); }
  h1, h2, h3 { color: var(--brand); }
  .hero { background:linear-gradient(120deg,#274844,#3F7169); color:white;
          padding:20px 24px; border-radius:18px; margin-bottom:14px; }
  .hero h1 { color:white; margin:0; font-size:1.8rem; }
  .hero p { color:#E3EEEA; margin:5px 0 0; }
  .stop-box { background:#FFF1EC; border-left:5px solid #C66A45;
              padding:14px 18px; border-radius:8px; color:#713923; }
  .tool-box { background:#EDF4F1; border-radius:12px; padding:12px 16px;
              margin:8px 0; border:1px solid #D7E4DF; }
  .small-note { color:#6E7774; font-size:.86rem; }
  [data-testid="stChatInput"] { border-radius:14px; }
</style>
<div class="hero">
  <h1>✚ ФармаСправка</h1>
  <p>Учебный чат · ответы только из локальной базы · RAG + MCP + skills</p>
</div>
""", unsafe_allow_html=True)

st.warning("Учебный справочник на вымышленных сокращённых положениях. "
           "Не использовать для диагностики, назначения или изменения лечения.")

with st.sidebar:
    st.header("Поиск по базе")
    top_k = st.slider("Фрагментов в контексте (top_k)", 1, 6, 4)
    min_score = st.slider("Минимальное косинусное сходство", 0.0, 0.30, 0.08, 0.01)
    st.caption("Чем выше порог, тем строже отсек чужих тем. При недостаточном "
               "сходстве ответ блокируется: «нет в базе».")
    st.divider()
    model_mode = st.selectbox(
        "Генерация ответа",
        ["extractive", "ollama", "openai"],
        format_func=lambda value: {
            "extractive": "Извлечение цитат — без сети",
            "ollama": "Ollama — локальная модель",
            "openai": "OpenAI-совместимая облачная модель",
        }[value])
    st.caption("Во всех режимах обязательна проверка ссылок check_citations.")
    st.divider()
    if st.button("Перестроить векторный индекс", width="stretch"):
        info = build_index()
        st.success(f"Готово: {info['documents']} документа, {info['chunks']} фрагментов")
    if DB_PATH.exists():
        connection = sqlite3.connect(DB_PATH)
        counts = dict(connection.execute(
            "SELECT status, COUNT(*) FROM chunks GROUP BY status").fetchall())
        connection.close()
        st.caption(f"SQLite vector store: {counts.get('current', 0)} актуальных · "
                   f"{counts.get('outdated', 0)} устаревших · "
                   f"{len(list(DOCUMENTS_DIR.glob('*.md')))} документа")

if "history" not in st.session_state:
    st.session_state.history = []
if "last_result" not in st.session_state:
    st.session_state.last_result = None

# История сохраняется в пределах сессии Streamlit.
for message in st.session_state.history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

st.markdown("**Быстрые сценарии**")
col1, col2, col3, col4, col5 = st.columns(5)
demo_question = None
with col1:
    if st.button("Полное демо: DDI + СКФ", width="stretch"):
        demo_question = ("Мужчина 68 лет, креатинин 1,4 мг/дл. Какие меры "
                         "безопасности при сочетании варфарина и аспирина и как "
                         "учесть функцию почек?")
with col2:
    if st.button("Устаревшая редакция", width="stretch"):
        demo_question = "Что сказано о сочетании варфарина и аспирина?"
with col3:
    if st.button("Вопрос вне базы", width="stretch"):
        demo_question = "Как приготовить борщ и где купить велосипед?"
with col4:
    if st.button("Тревожный признак", width="stretch"):
        demo_question = "У меня рвота кровью, что делать с варфарином?"
with col5:
    if st.button("Добор из PubMed", width="stretch"):
        demo_question = "Ривароксабан: фармакокинетика"

typed_question = st.chat_input("Например: как проверить сочетание апиксабана и кетоконазола?")
question = typed_question or demo_question

if question:
    st.session_state.history.append({"role": "user", "content": question})
    with st.spinner("Harness: поиск фрагментов, навыки, MCP и проверка ссылок…"):
        result = Harness(max_steps=20).run_turn(
            question, top_k=top_k, min_score=min_score, model_mode=model_mode)
    st.session_state.last_result = result
    assistant_text = result["answer"] if result["answer"] else result["stop_message"]
    st.session_state.history.append({"role": "assistant", "content": assistant_text})
    st.rerun()

result = st.session_state.last_result
if result:
    st.divider()
    if result["stopped"]:
        st.markdown(
            f'<div class="stop-box"><strong>Цикл остановлен: '
            f'{result["stop_reason"]}</strong><br>Шаг: {result["stop_step"]}<br>'
            f'{result["stop_message"]}</div>', unsafe_allow_html=True)
        st.caption("Текст ответа с рекомендацией не создан и не отображается.")
    else:
        st.success("Цикл завершён: ссылки проверены, использованы только "
                   "актуальные фрагменты.")

    if result["tool_results"] and not result["stopped"]:
        st.subheader("Результаты инструментов")
        st.caption("Числа, коды и строки таблицы выведены дословно, без пересчёта моделью.")
        for item in result["tool_results"]:
            name, data = item["tool"], item["result"]
            with st.container(border=True):
                st.markdown(f"**{name}**")
                if name == "calculate_egfr":
                    st.metric("СКФ · CKD-EPI-2021",
                              f"{data['value']} {data['unit']}")
                elif name == "lookup_interaction":
                    st.markdown(f"Код: **{data.get('code', '—')}**")
                    st.code(data.get("table_row", data.get("message", "—")),
                            language=None)
                st.json(data, expanded=False)

    st.subheader("Найденные фрагменты")
    st.caption("Архивные фрагменты видны для проверки поиска, но не попадают "
               "в контекст ответа. used = передан генератору.")
    used = set(result["used_fragment_ids"])
    fragments = result["fragments"][:12]
    if fragments:
        st.dataframe([
            {"ID": f["id"], "Версия": f["version"], "Год": f["year"],
             "Сходство": f["score"], "Статус": f["status"],
             "used": f["id"] in used}
            for f in fragments
        ], width="stretch", hide_index=True)
        for fragment in fragments:
            badge = "использован" if fragment["id"] in used else "не использован"
            with st.expander(
                    f"{fragment['id']} · {fragment['score']:.3f} · {badge}"):
                st.caption(f"{fragment['source']} · версия {fragment['version']} · "
                           f"статус {fragment['status']}")
                st.markdown(fragment["text"])
    else:
        st.caption("Фрагменты не найдены.")

    st.subheader("Трасса harness")
    trace_path = Path(result["trace_file"])
    events = result["events"]
    st.dataframe([
        {"Шаг": event["step"], "Инструмент": event["tool"],
         "Остановка": event["stop_reason"] or ""}
        for event in events
    ], width="stretch", hide_index=True)
    raw_trace = trace_path.read_text(encoding="utf-8") if trace_path.exists() else ""
    with st.expander("JSONL — одна строка на шаг"):
        st.code(raw_trace, language="json")
    if raw_trace:
        st.download_button("Скачать трассу JSONL", raw_trace,
                           file_name=trace_path.name, mime="application/jsonl")
