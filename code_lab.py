"""Общая модель практикумов «с кодом» трека «Теория AQA»: Python для тестировщика (py_lab.py)
и CI/CD (ci_lab.py).

Задание — текст, поле ввода (строка или многострочный редактор), необязательный «материал»
(лог CI, который нужно прочитать) и проверка на сервере: check(task, answer) -> вердикт
{"ok": bool, "message": str | None, ...}. Эталон уходит на страницу только по кнопке «Решение».
"""

from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class CodeTask:
    id: str
    title: str
    text: str                      # HTML задания — наш контент
    hint: str
    solution: str
    checker: Callable[["CodeTask", str], dict] = field(compare=False, repr=False)
    input: str = "code"            # code — многострочный редактор, line — одна строка
    starter: str = ""              # что лежит в редакторе изначально
    material: str = ""             # текст для чтения (лог), показывается как есть
    language: str = "python"       # подпись редактора: python, yaml, shell, text
    data: dict = field(default_factory=dict, compare=False, repr=False)  # параметры проверки

    def public(self) -> dict:
        """Что уходит на страницу: без эталона и параметров проверки."""
        return {"id": self.id, "title": self.title, "text": self.text, "hint": self.hint, "input": self.input,
                "starter": self.starter, "material": self.material, "language": self.language}


MAX_ANSWER_SIZE = 20_000


def check(task: CodeTask, answer: str) -> dict:
    if not answer.strip():
        return {"ok": False, "message": "Пусто — сначала напиши ответ."}
    return task.checker(task, answer)
