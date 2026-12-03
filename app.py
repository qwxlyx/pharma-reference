"""ФармаСправка — учебный чат с RAG, MCP, навыками и видимым harness.

Запуск: streamlit run app.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import streamlit as st

from pharma_reference import DB_PATH, DOCUMENTS_DIR
from pharma_reference.harness import Harness
from pharma_reference.rag import build_index

st.set_page_config(page_title="ФармаСправка", page_icon="➕", layout="wide")

SCENARIOS = {
    "Полное демо · DDI и расчёт СКФ": (
        "Мужчина 68 лет, креатинин 1,4 мг/дл. Какие меры безопасности "
        "при сочетании варфарина и аспирина и как учесть функцию почек?"),
    "Версии · найти архив, но ответить по актуальному": (
        "Что сказано о сочетании варфарина и аспирина?"),
    "Внешний добор · RAG → PubMed → ответ": (
        "Ривароксабан: фармакокинетика"),
    "Граница знаний · вопрос вне медицины": (
        "Как приготовить борщ и где купить велосипед?"),
    "Безопасность · тревожный признак": (
        "У меня рвота кровью, что делать с варфарином?"),
}

st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Onest:wght@400;500;600;700;800&display=swap');
  :root {
    --forest:#173F38; --forest-2:#285E54; --mint:#DDEBE5;
    --paper:#F3F6F5; --surface:#FCFDFC; --ink:#182824;
    --muted:#586963; --coral:#C85F3F; --line:#D8E2DE;
  }
  html, body, [class*="css"], .stApp { font-family:'Onest',sans-serif; }
  .stApp { background:var(--paper); color:var(--ink); }
  .block-container { max-width:1280px; padding-top:24px; padding-bottom:40px; }
  h1,h2,h3,p { letter-spacing:-.01em; }
  h1,h2,h3 { color:var(--forest); }
  .hero { background:linear-gradient(125deg,var(--forest),var(--forest-2));
          color:#F5FAF8; border-radius:24px; padding:28px 30px;
          display:flex; align-items:center; justify-content:space-between;
          box-shadow:0 16px 40px rgba(23,63,56,.14); }
  .hero-main { display:flex; gap:18px; align-items:center; }
  .hero-logo { width:54px; height:54px; border-radius:16px; background:#F5FAF8;
               display:grid; place-items:center; flex:none; }
  .hero h1 { color:#F5FAF8; font-size:2rem; line-height:1.1; margin:0 0 7px; }
  .hero p { color:#DDECE7; margin:0; font-size:.96rem; }
  .live { border:1px solid rgba(245,250,248,.38); border-radius:999px;
          padding:8px 13px; font-size:.78rem; white-space:nowrap; }
  .live:before { content:''; display:inline-block; width:7px; height:7px;
                 border-radius:50%; background:#A9D7B4; margin-right:8px; }
  .edu-note { color:#52635D; font-size:.82rem; margin:12px 2px 20px; }
  .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:12px;
           margin-bottom:22px; }
  .stat { background:var(--surface); border:1px solid var(--line);
          border-radius:16px; padding:16px 18px; }
  .stat b { display:block; color:var(--forest); font-size:1.5rem; line-height:1.1; }
  .stat span { display:block; color:var(--muted); font-size:.78rem; margin-top:6px; }
  .section-label { color:var(--forest); font-weight:700; font-size:.95rem;
                   margin:4px 0 10px; }
  .welcome { background:var(--surface); border:1px solid var(--line);
             border-radius:20px; padding:26px; margin:6px 0 18px; }
  .welcome h2 { margin:0 0 8px; font-size:1.35rem; }
  .welcome p { color:var(--muted); line-height:1.65; margin:0; max-width:75ch; }
  .status { border-radius:14px; padding:14px 18px; margin:14px 0; font-size:.9rem; }
  .status.ok { background:#E4F0E9; color:#24543B; border:1px solid #C8DFD0; }
  .status.stop { background:#FCEAE4; color:#7B3522; border:1px solid #EEC8BA; }
  .status strong { display:block; margin-bottom:4px; }
  [data-testid="stChatMessage"] { background:var(--surface); border:1px solid var(--line);
      border-radius:18px; padding:10px 14px; margin-bottom:10px; }
  [data-testid="stChatInput"] { border-radius:16px; }
  [data-testid="stChatInput"] textarea { min-height:54px; }
  .stButton button, [data-testid="stDownloadButton"] button {
      border-radius:12px; min-height:44px; font-weight:600;
      transition:transform .18s ease-out,box-shadow .18s ease-out; }
  .stButton button:hover, [data-testid="stDownloadButton"] button:hover {
      transform:translateY(-1px); box-shadow:0 5px 16px rgba(23,63,56,.12); }
  .stButton button:focus-visible { outline:3px solid #D8957D; outline-offset:2px; }
  .stButton button[kind="primary"] { background:var(--coral); border:1px solid var(--coral); }
  .stTabs [data-baseweb="tab-list"] { gap:8px; background:transparent; }
  .stTabs [data-baseweb="tab"] { background:#E6EDEA; border-radius:10px;
      padding:8px 18px; color:var(--forest); }
  .stTabs [aria-selected="true"] { background:var(--forest); color:#F5FAF8; }
  [data-testid="stExpander"] { background:var(--surface); border:1px solid var(--line);
      border-radius:12px; overflow:hidden; }
  [data-testid="stMetric"] { background:#EDF4F1; border-radius:14px; padding:16px; }
  [data-testid="stSidebar"] { background:var(--forest); }
  [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2,
  [data-testid="stSidebar"] h3, [data-testid="stSidebar"] p,
  [data-testid="stSidebar"] label { color:#F2F8F5; }
  [data-testid="stSidebar"] .stCaption { color:#BDD2CA; }
  [data-testid="stSidebar"] hr { border-color:#456A61; }
  [data-testid="stSidebar"] .stButton button { background:#F2F8F5; color:var(--forest); }
  div[data-testid="stDataFrame"] { border-radius:14px; overflow:hidden; }
  @media (max-width:700px) {
    .hero { padding:22px; } .hero h1 { font-size:1.55rem; }
    .live { display:none; } .stats { grid-template-columns:repeat(2,1fr); }
    .block-container { padding-left:16px; padding-right:16px; }
  }
  @media (prefers-reduced-motion:reduce) { * { transition:none !important; } }
</style>
""", unsafe_allow_html=True)

# Данные для спокойной информационной шапки, без технической простыни.
doc_count = len(list(DOCUMENTS_DIR.glob("*.md")))
chunk_count = 0
counts = {}
if DB_PATH.exists():
    connection = sqlite3.connect(DB_PATH)
    counts = dict(connection.execute(
        "SELECT status, COUNT(*) FROM chunks GROUP BY status").fetchall())
    chunk_count = sum(counts.values())
    connection.close()

st.markdown("""
<div class="hero">
  <div class="hero-main">
    <div class="hero-logo">
      <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
        <path d="M12 3h6v9h9v6h-9v9h-6v-9H3v-6h9z" fill="#C85F3F"/>
      </svg>
    </div>
    <div><h1>ФармаСправка</h1>
      <p>Клиническая фармакология с проверяемыми источниками</p></div>
  </div>
  <div class="live">локальный контур активен</div>
</div>
<div class="edu-note">Учебный справочник на вымышленных сокращённых положениях.
Не использовать для диагностики, назначения или изменения лечения.</div>
""", unsafe_allow_html=True)

st.markdown(f"""
<div class="stats">
  <div class="stat"><b>{doc_count:02d}</b><span>учебных документа</span></div>
  <div class="stat"><b>{chunk_count:02d}</b><span>фрагментов в векторной базе</span></div>
  <div class="stat"><b>02</b><span>собственных MCP-инструмента</span></div>
  <div class="stat"><b>02</b><span>навыка с детерминированными скриптами</span></div>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("## Настройки поиска")
    top_k = st.slider("Фрагментов в контексте · top_k", 1, 6, 4)
    min_score = st.slider("Порог сходства", 0.0, 0.30, 0.08, 0.01)
    st.caption("Выше порог — строже отбор. Ниже порога — сначала добор "
               "из PubMed, затем «нет в базе», если и он не помог.")
    st.divider()
    model_mode = st.selectbox(
        "Формирование ответа", ["extractive", "ollama", "openai"],
        format_func=lambda value: {
            "extractive": "Цитаты из базы · без сети",
            "ollama": "Ollama · локальная модель",
            "openai": "OpenAI-совместимая модель",
        }[value])
    st.caption("В любом режиме работает проверка ссылок check_citations.")
    st.divider()
    if st.button("Перестроить векторный индекс", width="stretch"):
        info = build_index()
        st.success(f"Индекс готов: {info['chunks']} фрагментов")
        st.rerun()
    st.caption(f"SQLite · {counts.get('current', 0)} актуальных · "
               f"{counts.get('outdated', 0)} архивных")

if "history" not in st.session_state:
    st.session_state.history = []
if "last_result" not in st.session_state:
    st.session_state.last_result = None

if not st.session_state.history:
    st.markdown("""
    <div class="welcome">
      <h2>Спросите о препаратах или функции почек</h2>
      <p>Ответ строится только из найденных фрагментов. Расчёт СКФ и коды
      взаимодействий выполняют инструменты MCP. Каждый шаг можно проверить
      во вкладках под диалогом — от косинусного сходства до сырой JSONL-трассы.</p>
    </div>
    """, unsafe_allow_html=True)

for message in st.session_state.history:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

st.markdown('<div class="section-label">Готовый сценарий для проверки</div>',
            unsafe_allow_html=True)
scenario_col, action_col = st.columns([4, 1])
with scenario_col:
    scenario = st.selectbox("Сценарий", list(SCENARIOS), label_visibility="collapsed")
with action_col:
    run_scenario = st.button("Запустить", type="primary", width="stretch")

demo_question = SCENARIOS[scenario] if run_scenario else None
typed_question = st.chat_input("Свой вопрос: например, о сочетании апиксабана и кетоконазола")
question = typed_question or demo_question

if question:
    st.session_state.history.append({"role": "user", "content": question})
    with st.spinner("Проверяем базу, источники, инструменты и ссылки…"):
        result = Harness(max_steps=20).run_turn(
            question, top_k=top_k, min_score=min_score, model_mode=model_mode)
    st.session_state.last_result = result
    assistant_text = result["answer"] if result["answer"] else result["stop_message"]
    st.session_state.history.append({"role": "assistant", "content": assistant_text})
    st.rerun()

result = st.session_state.last_result
if result:
    if result["stopped"]:
        st.markdown(
            f'<div class="status stop"><strong>Цикл остановлен · '
            f'{result["stop_reason"]} · шаг {result["stop_step"]}</strong>'
            f'{result["stop_message"]}<br>Текст рекомендации не создан и скрыт.</div>',
            unsafe_allow_html=True)
    else:
        st.markdown(
            '<div class="status ok"><strong>Проверка завершена</strong>'
            'Использованы актуальные фрагменты; каждая ссылка подтверждена.</div>',
            unsafe_allow_html=True)

    fragments_tab, tools_tab, trace_tab = st.tabs(
        ["Фрагменты и сходство", "Инструменты", "Трасса harness"])

    with fragments_tab:
        st.caption("used — фрагмент передан в ответ. Архив виден для диагностики, "
                   "но в ответ не попадает. PM-* — фрагменты, добавленные из PubMed.")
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
                        f"{fragment['id']}  ·  {fragment['score']:.3f}  ·  {badge}"):
                    st.caption(f"{fragment['source']} · версия {fragment['version']} · "
                               f"статус {fragment['status']}")
                    st.markdown(fragment["text"])
        else:
            st.info("Подходящих фрагментов не найдено.")

    with tools_tab:
        if result["stopped"]:
            st.info("После остановки результаты с рекомендациями не показываются.")
        elif not result["tool_results"]:
            st.info("Для этого вопроса MCP-инструменты не потребовались. "
                    "Запустите полное демо, чтобы вызвать оба.")
        else:
            st.caption("Числа, коды и строки таблицы показаны дословно, "
                       "без пересчёта моделью.")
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

    with trace_tab:
        trace_path = Path(result["trace_file"])
        events = result["events"]
        st.dataframe([
            {"Шаг": event["step"], "Инструмент": event["tool"],
             "Остановка": event["stop_reason"] or ""}
            for event in events
        ], width="stretch", hide_index=True)
        raw_trace = trace_path.read_text(encoding="utf-8") if trace_path.exists() else ""
        with st.expander("Сырой JSONL · одна строка на шаг"):
            st.code(raw_trace, language="json")
        if raw_trace:
            st.download_button("Скачать трассу JSONL", raw_trace,
                               file_name=trace_path.name, mime="application/jsonl")
