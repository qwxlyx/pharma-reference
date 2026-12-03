"""ФармаСправка: учебный RAG-чат с MCP, навыками и контролируемым harness."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DOCUMENTS_DIR = DATA_DIR / "documents"
DB_PATH = DATA_DIR / "vectors.sqlite"
TRACES_DIR = ROOT / "traces"
SKILLS_DIR = ROOT / "skills"

__all__ = [
    "ROOT", "DATA_DIR", "DOCUMENTS_DIR", "DB_PATH", "TRACES_DIR", "SKILLS_DIR"
]
