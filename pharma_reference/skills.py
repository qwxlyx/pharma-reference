"""Каталог навыков и безопасный запуск только их собственных scripts/."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from pharma_reference import SKILLS_DIR


class SkillError(ValueError):
    pass


def _skill_dir(name: str) -> Path:
    if not name or name not in {p.name for p in SKILLS_DIR.iterdir() if p.is_dir()}:
        raise SkillError(f"Неизвестный навык: {name}")
    path = (SKILLS_DIR / name).resolve()
    if path.parent != SKILLS_DIR.resolve():
        raise SkillError("Навык вне разрешённого каталога")
    return path


def _parse_skill(path: Path) -> dict:
    raw = (path / "SKILL.md").read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        raise SkillError(f"Нет frontmatter: {path.name}")
    _, header, body = raw.split("---", 2)
    metadata = {}
    for line in header.strip().splitlines():
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip()
    return {"name": metadata["name"], "description": metadata["description"],
            "body": body.strip(), "path": str(path)}


def scan() -> list[dict]:
    """Уровень открытия 0: только name + description."""
    result = []
    for path in sorted(SKILLS_DIR.iterdir()):
        if path.is_dir() and (path / "SKILL.md").exists():
            skill = _parse_skill(path)
            result.append({"name": skill["name"],
                           "description": skill["description"]})
    return result


def catalog() -> list[dict]:
    """Каталог: метаданные и список детерминированных скриптов."""
    result = []
    for item in scan():
        path = _skill_dir(item["name"])
        scripts = sorted(p.name for p in (path / "scripts").glob("*.py"))
        result.append({**item, "scripts": scripts})
    return result


def read_skill(name: str, level: int = 1) -> dict:
    """Уровень 1 — метаданные; уровень 2 — полное тело SKILL.md."""
    skill = _parse_skill(_skill_dir(name))
    if level == 1:
        return {"name": skill["name"], "description": skill["description"],
                "level": 1}
    if level == 2:
        return {"name": skill["name"], "body": skill["body"], "level": 2}
    raise SkillError("level должен быть 1 или 2")


def run_script(skill_name: str, script_name: str, arguments: dict) -> dict:
    """Запустить Python-скрипт строго из scripts/ указанного навыка."""
    directory = (_skill_dir(skill_name) / "scripts").resolve()
    script = (directory / script_name).resolve()
    if script.parent != directory or script.suffix != ".py" or not script.exists():
        raise SkillError("Разрешены только существующие .py из scripts/ этого навыка")
    # payload и результат передаём через временные файлы: в некоторых
    # окружениях (embedded-шимы, re-exec цепочки) stdout дочернего
    # python не доходит до родителя, а файловый обмен работает всегда.
    import os
    import tempfile
    payload_path = result_path = None
    try:
        fd, payload_path = tempfile.mkstemp(
            suffix=".json", prefix="pharma_skill_")
        with os.fdopen(fd, "wb") as handle:
            handle.write(json.dumps(
                arguments or {}, ensure_ascii=False).encode("utf-8"))
        fd2, result_path = tempfile.mkstemp(
            suffix=".json", prefix="pharma_result_")
        os.close(fd2)
        completed = subprocess.run(
            [sys.executable, str(script), payload_path, result_path],
            capture_output=True, text=True, encoding="utf-8", timeout=90,
            cwd=directory, check=False)
    except Exception as error:
        raise SkillError(f"Не удалось запустить скрипт: {error}")
    finally:
        if payload_path:
            try:
                os.unlink(payload_path)
            except OSError:
                pass
    output = ""
    if result_path and os.path.exists(result_path):
        try:
            with open(result_path, "rb") as handle:
                output = handle.read().decode("utf-8").strip()
        except OSError:
            output = ""
        finally:
            try:
                os.unlink(result_path)
            except OSError:
                pass
    if not output:
        output = ((completed.stdout or "").strip()
                  or (completed.stderr or "").strip())
    if completed.returncode:
        raise SkillError(f"Скрипт завершился с ошибкой: {output}")
    return json.loads(output)
