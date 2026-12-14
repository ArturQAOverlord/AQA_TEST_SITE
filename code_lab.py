"""Общая модель практикумов «с вводом ответа»: в треке «Теория AQA» — Python (py_lab.py) и CI/CD (ci_lab.py),
в треке Manual QA — Git (git_lab.py), Postman/Newman/cURL (postman_lab.py), Linux (linux_lab.py) и ручное
тестирование (manual_lab.py).

Задание — текст, поле ввода (строка, многострочный редактор или форма), необязательный «материал»
(лог, вывод команды) и проверка на сервере: check(task, answer) -> вердикт
{"ok": bool, "message": str | None, ...}; у формы ответ — строка JSON {поле: значение}.
Эталон уходит на страницу только по кнопке «Решение».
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
    input: str = "code"            # code — многострочный редактор, line — одна строка, form — форма (поля в form)
    starter: str = ""              # что лежит в редакторе изначально
    material: str = ""             # текст для чтения (лог), показывается как есть
    language: str = "python"       # подпись редактора: python, yaml, shell, text
    data: dict = field(default_factory=dict, compare=False, repr=False)  # параметры проверки
    form: tuple = field(default=(), compare=False)  # поля формы: {"name", "label", "kind": text|textarea|select, ...}
    timer: int = 0                 # минут на задание (исследовательская сессия): таймер на странице

    def public(self) -> dict:
        """Что уходит на страницу: без эталона и параметров проверки."""
        return {"id": self.id, "title": self.title, "text": self.text, "hint": self.hint, "input": self.input,
                "starter": self.starter, "material": self.material, "language": self.language,
                "form": list(self.form), "timer": self.timer}


MAX_ANSWER_SIZE = 20_000


def check(task: CodeTask, answer: str) -> dict:
    if not answer.strip():
        return {"ok": False, "message": "Пусто — сначала напиши ответ."}
    return task.checker(task, answer)
