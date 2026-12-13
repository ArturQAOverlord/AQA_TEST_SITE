"""Тренажёр локаторов: уровни лежат в locator_levels.json, проверка ответа идёт в браузере.

Ожидаемое множество элементов уровня вычисляется на странице по выражению-эталону
(expected.css, а если его нет — expected.xpath), и ответ сравнивается с ним по самим узлам.
Здесь уровни только читаются и проверяются на полноту, чтобы ошибка в JSON
была видна сразу, а не всплывала в браузере.
"""

import json
import re
from pathlib import Path

LEVELS_FILE = Path(__file__).parent / "locator_levels.json"
MODES = ("css", "xpath")
REQUIRED = ("id", "topic", "title", "task", "html", "expected", "hint", "playwright")


class LevelError(ValueError):
    """Уровень описан неправильно."""


def _strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)


def normalize(level: dict, topics: set[str]) -> dict:
    """Проверяет уровень и приводит html к строке (в JSON его удобно писать списком строк)."""
    name = level.get("id", "?")
    missing = [k for k in REQUIRED if not level.get(k)]
    if missing:
        raise LevelError(f"уровень {name}: не заполнено {', '.join(missing)}")
    if not re.fullmatch(r"[a-z0-9-]+", name):
        raise LevelError(f"уровень {name}: id — латиница в нижнем регистре, цифры и дефис")
    if level["topic"] not in topics:
        raise LevelError(f"уровень {name}: неизвестная тема {level['topic']!r}")
    html = level["html"]
    if _strings(html):
        html = "\n".join(html)
    if not isinstance(html, str):
        raise LevelError(f"уровень {name}: html — строка или список строк")
    expected = level["expected"]
    if not isinstance(expected, dict) or not any(expected.get(m) for m in MODES) or set(expected) - set(MODES):
        raise LevelError(f"уровень {name}: expected — объект с ключами css и/или xpath")
    answers = level.get("answers", {})
    if not isinstance(answers, dict) or set(answers) - set(MODES) or not all(_strings(v) for v in answers.values()):
        raise LevelError(f"уровень {name}: answers — объект {{css: [...], xpath: [...]}}")
    if not _strings(level["playwright"]):
        raise LevelError(f"уровень {name}: playwright — список строк")
    mode = level.get("mode") or ("css" if expected.get("css") else "xpath")
    if mode not in MODES:
        raise LevelError(f"уровень {name}: mode — css или xpath")
    return {**level, "html": html, "mode": mode, "answers": answers, "context": level.get("context")}


def load(path: Path = LEVELS_FILE) -> dict:
    """Темы и уровни из JSON. Читается при каждом открытии страницы — новый уровень виден без перезапуска."""
    data = json.loads(path.read_text(encoding="utf-8"))
    topics = data.get("topics") or []
    topic_ids = {t["id"] for t in topics}
    levels = [normalize(level, topic_ids) for level in data.get("levels") or []]
    ids = [level["id"] for level in levels]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise LevelError(f"повторяются id уровней: {', '.join(duplicates)}")
    # Порядок уровней — по темам, как они идут в списке тем
    order = {t["id"]: n for n, t in enumerate(topics)}
    levels.sort(key=lambda level: order[level["topic"]])
    return {"topics": topics, "levels": levels}
