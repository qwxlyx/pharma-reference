"""Чанкирование документов, построение SQLite vector store и поиск RAG.

Команды:
  python -m pharma_reference.rag build-index
  python -m pharma_reference.rag search "варфарин аспирин" --include-outdated
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

import numpy as np

from pharma_reference import DB_PATH, DOCUMENTS_DIR
from pharma_reference.embeddings import (
    blob_to_vector,
    embed,
    vector_to_blob,
)

CITATION_RE = re.compile(r"\[([A-Z]{2}-\d{4}-\d{3})\]")
SYNONYMS = {
    "аспирин": "аспирин ацетилсалициловая кислота",
    "варфарин": "варфарин",
    "амиодарон": "амиодарон",
    "апиксабан": "апиксабан",
    "кетоконазол": "кетоконазол",
    "сочетание": "сочетание пара взаимодействие",
    "скф": "скф скорость клубочковой фильтрации функция почек",
    "почки": "почки функция почек креатинин",
    "взаимодействие": "взаимодействие пара сочетание",
}


def normalize_query(text: str) -> str:
    lowered = text.lower()
    additions = [value for key, value in SYNONYMS.items() if key in lowered]
    return " ".join([text, *additions])


def parse_document(path: Path) -> tuple[dict, str]:
    """Разобрать небольшой YAML-подобный frontmatter без внешней зависимости."""
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        raise ValueError(f"Нет frontmatter: {path.name}")
    _, header, body = raw.split("---", 2)
    metadata = {}
    for line in header.strip().splitlines():
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip()
    metadata["year"] = int(metadata["year"])
    if metadata.get("status") not in {"current", "outdated"}:
        raise ValueError(f"Некорректный статус: {path.name}")
    return metadata, body.strip()


def chunk_document(metadata: dict, body: str, max_chars: int = 760) -> list[dict]:
    """Чанкование по Markdown-заголовкам, затем по абзацам с жёстким лимитом."""
    sections = re.split(r"(?m)^##\s+", body)
    chunks = []
    for section in sections:
        section = section.strip()
        if not section or section.startswith(">"):
            continue
        lines = section.splitlines()
        heading = lines[0].strip()
        text = "\n".join(lines[1:]).strip()
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        current = f"## {heading}\n"
        for paragraph in paragraphs:
            candidate = current + "\n" + paragraph
            if len(candidate) > max_chars and len(current) > len(heading) + 5:
                chunks.append({"heading": heading, "text": current.strip()})
                current = f"## {heading}\n{paragraph}"
            else:
                current = candidate
        if current.strip() != f"## {heading}":
            chunks.append({"heading": heading, "text": current.strip()})
    for index, chunk in enumerate(chunks, 1):
        chunk.update({
            "id": f"{metadata['id_prefix']}-{index:03d}",
            "source": metadata["source"],
            "title": metadata["title"],
            "year": metadata["year"],
            "version": metadata["version"],
            "status": metadata["status"],
        })
    return chunks


def build_index(documents_dir: Path = DOCUMENTS_DIR,
                db_path: Path = DB_PATH) -> dict:
    """Перестроить векторную БД из исходных документов."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    connection = sqlite3.connect(db_path)
    with connection:
        connection.execute("""
            CREATE TABLE chunks (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                year INTEGER NOT NULL,
                version TEXT NOT NULL,
                status TEXT NOT NULL,
                text TEXT NOT NULL,
                embedding BLOB NOT NULL
            )
        """)
        connection.execute("CREATE INDEX idx_chunks_status ON chunks(status)")
        total = 0
        files = sorted(documents_dir.glob("*.md"))
        for path in files:
            metadata, body = parse_document(path)
            for chunk in chunk_document(metadata, body):
                connection.execute(
                    "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (chunk["id"], chunk["source"], chunk["title"],
                     chunk["year"], chunk["version"], chunk["status"],
                     chunk["text"], vector_to_blob(embed(chunk["text"]))))
                total += 1
    connection.close()
    return {"documents": len(files), "chunks": total, "db_path": str(db_path)}


def search(query: str, top_k: int = 4, min_score: float = 0.0,
           include_outdated: bool = False,
           db_path: Path = DB_PATH) -> list[dict]:
    """Косинусный поиск; outdated можно показать в диагностике отдельно."""
    if not query.strip():
        return []
    if not db_path.exists():
        build_index(db_path=db_path)
    query_vector = embed(normalize_query(query))
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    rows = connection.execute("SELECT * FROM chunks").fetchall()
    connection.close()
    results = []
    for row in rows:
        score = float(np.dot(query_vector, blob_to_vector(row["embedding"])))
        item = {key: row[key] for key in row.keys() if key != "embedding"}
        item["score"] = round(score, 4)
        results.append(item)
    results.sort(key=lambda item: item["score"], reverse=True)
    if not include_outdated:
        results = [item for item in results if item["status"] == "current"]
    results = [item for item in results if item["score"] >= min_score]
    # Для диагностики возвращаем больше кандидатов: старая редакция должна
    # быть видна, даже если актуальные фрагменты заняли первые top_k мест.
    limit = top_k * 3 if include_outdated else top_k
    return results[:limit]


def check_citations(answer: str, found_ids: set[str]) -> dict:
    """Каждый ID в ответе обязан быть среди найденных допустимых фрагментов."""
    cited = set(CITATION_RE.findall(answer))
    invalid = sorted(cited - found_ids)
    return {
        "valid": bool(cited) and not invalid,
        "cited_ids": sorted(cited),
        "invalid_ids": invalid,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build-index")
    find = sub.add_parser("search")
    find.add_argument("query")
    find.add_argument("--top-k", type=int, default=4)
    find.add_argument("--min-score", type=float, default=0.0)
    find.add_argument("--include-outdated", action="store_true")
    args = parser.parse_args()
    if args.command == "build-index":
        print(json.dumps(build_index(), ensure_ascii=False, indent=2))
    else:
        found = search(args.query, args.top_k, args.min_score,
                       args.include_outdated)
        print(json.dumps(found, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
