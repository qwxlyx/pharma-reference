"""Добор фрагментов из выбранного открытого источника PubMed.

Вызывается только если локальный RAG не дал достаточного сходства.
Полученные аннотации сохраняются в тот же SQLite vector store, получают
ID/источник/год/версию и дальше проходят обычный citation gate.
"""

from __future__ import annotations

import json
import sqlite3
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

import numpy as np

from pharma_reference import DB_PATH
from pharma_reference.embeddings import embed, vector_to_blob
from pharma_reference.rag import normalize_query

QUERY_TERMS = {
    "ривароксабан": "rivaroxaban",
    "апиксабан": "apixaban",
    "варфарин": "warfarin",
    "аспирин": "aspirin",
    "амиодарон": "amiodarone",
    "кетоконазол": "ketoconazole",
    "фармакокинетика": "pharmacokinetics",
    "функция почек": "renal function",
    "кровотечение": "bleeding",
    "противопоказания": "contraindications",
    "противопоказаний": "contraindications",
    "противопоказан": "contraindications",
    "побочные эффекты": "adverse effects",
    "побочные": "adverse effects",
    "побочных": "adverse effects",
    "дозировка": "dosage",
    "доза": "dose",
    "дозирование": "dosing",
    "беременность": "pregnancy",
    "у детей": "children",
    "дети": "pediatric",
    "взаимодействие": "drug interaction",
    "взаимодействия": "drug interaction",
    "безопасность": "safety",
    "почки": "kidney",
    "почек": "kidney",
}


def _get(url: str, timeout: float = 12.0) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "pharma-reference-edu/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _translate_query(query: str) -> str:
    lowered = query.lower()
    translated = []
    for russian, english in QUERY_TERMS.items():
        if russian in lowered and english not in translated:
            translated.append(english)
    return " ".join(translated) if translated else query


def search_pubmed(query: str, limit: int = 3) -> dict:
    """Вернуть до limit аннотаций; сетевой сбой не роняет приложение."""
    term = _translate_query(query)
    params = urllib.parse.urlencode({
        "db": "pubmed", "retmode": "json", "retmax": limit,
        "term": term, "tool": "pharma_reference_edu",
    })
    try:
        search_data = json.loads(_get(
            f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?{params}"))
        pmids = search_data.get("esearchresult", {}).get("idlist", [])
        if not pmids:
            return {"source": "PubMed", "query": term, "fragments": [], "error": None}
        fetch_params = urllib.parse.urlencode({
            "db": "pubmed", "retmode": "xml", "id": ",".join(pmids),
            "tool": "pharma_reference_edu",
        })
        root = ET.fromstring(_get(
            f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?{fetch_params}"))
        fragments = []
        # Внешняя аннотация англоязычная: добавляем переведённые термины
        # в вектор запроса, иначе русский вопрос получит ложно низкое сходство.
        query_vector = embed(normalize_query(query) + " " + term + " " + term)
        for index, article in enumerate(root.findall(".//PubmedArticle"), 1):
            pmid = article.findtext(".//MedlineCitation/PMID", default="")
            title = "".join(article.find(".//ArticleTitle").itertext()) \
                if article.find(".//ArticleTitle") is not None else "Без названия"
            abstract_parts = []
            for node in article.findall(".//Abstract/AbstractText"):
                text = "".join(node.itertext()).strip()
                label = node.attrib.get("Label")
                if text:
                    abstract_parts.append(f"{label}: {text}" if label else text)
            abstract = "\n".join(abstract_parts)
            if not abstract:
                continue
            year_text = article.findtext(".//JournalIssue/PubDate/Year", default="")
            if not year_text:
                medline_date = article.findtext(".//JournalIssue/PubDate/MedlineDate", default="")
                match = __import__("re").search(r"\d{4}", medline_date)
                year_text = match.group(0) if match else str(datetime.now().year)
            year = int(year_text)
            text = f"## {title}\n\n{abstract}"
            fragment = {
                "id": f"PM-{year}-{index:03d}",
                "source": "PubMed (NCBI)",
                "title": title,
                "year": year,
                "version": f"PMID {pmid}; получено {datetime.now():%Y-%m-%d}",
                "status": "current",
                "text": text,
            }
            fragment["score"] = round(float(np.dot(query_vector, embed(text))), 4)
            fragments.append(fragment)
        fragments.sort(key=lambda item: item["score"], reverse=True)
        _save_fragments(fragments)
        return {"source": "PubMed", "query": term,
                "fragments": fragments, "error": None}
    except Exception as error:  # сеть/формат: честный пустой добор
        return {"source": "PubMed", "query": term, "fragments": [],
                "error": f"{type(error).__name__}: {error}"}


def _save_fragments(fragments: list[dict]) -> None:
    """Сохранить внешние фрагменты в своей базе до формирования ответа."""
    if not fragments:
        return
    connection = sqlite3.connect(DB_PATH)
    with connection:
        for fragment in fragments:
            connection.execute(
                "INSERT OR REPLACE INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (fragment["id"], fragment["source"], fragment["title"],
                 fragment["year"], fragment["version"], fragment["status"],
                 fragment["text"], vector_to_blob(embed(fragment["text"]))))
    connection.close()
