"""Словарь автодополнения для редактора миссий: классы Playwright, их методы и аргументы.

Собирается из установленного пакета, поэтому всегда совпадает с его версией. Кроме имён
в нём возвращаемые типы (по ним редактор понимает цепочки вроде page.get_by_role(...).first.)
и допустимые значения аргументов: роли get_by_role, состояния wait_for, события page.on и т. п.
"""

import collections.abc
import configparser
import inspect
import re
import typing
from functools import cache
from importlib.metadata import version
from pathlib import Path

import pytest
from playwright.sync_api import _generated as api

# С этих классов начинается обход: всё, что возвращают их методы, попадает в словарь тоже
ROOTS = ("Page", "Locator", "BrowserContext", "Browser", "Playwright", "APIRequestContext", "APIResponse",
         "PageAssertions", "LocatorAssertions", "APIResponseAssertions", "Route", "Request", "Response",
         "Dialog", "Download", "FileChooser", "ConsoleMessage", "WebSocket", "WebSocketRoute")
# Низкоуровневые хэндлы в тестах не нужны и только засоряют подсказки
SKIP = {"ElementHandle", "JSHandle", "CDPSession"}

# Порядок подсказок: сначала самое ходовое (методы, аргументы, роли), остальное — по алфавиту.
# Действия стоят выше get_by_*: у локатора их зовут чаще, а у page они устаревшие и всё равно уходят в конец.
POPULAR = """
goto reload click fill press check uncheck select_option hover first last nth filter
get_by_role get_by_text get_by_label get_by_placeholder get_by_test_id get_by_alt_text get_by_title
locator frame_locator content_frame and_ or_ all count dblclick clear
press_sequentially set_checked focus blur drag_to set_input_files
scroll_into_view_if_needed inner_text all_inner_texts text_content all_text_contents input_value get_attribute
bounding_box screenshot evaluate is_visible is_hidden is_enabled is_disabled is_checked wait_for wait_for_url
wait_for_load_state wait_for_function expect_response expect_request expect_popup expect_download
expect_file_chooser expect_event route unroute route_from_har fulfill abort continue_ fetch json status ok
text url on once accept dismiss context request keyboard mouse clock add_cookies cookies storage_state
add_init_script add_locator_handler set_viewport_size emulate_media new_context new_page close
to_have_text to_contain_text to_have_count to_have_value to_have_values to_have_attribute to_have_class
to_contain_class to_have_css to_have_id to_have_url to_have_title to_be_visible to_be_hidden to_be_enabled
to_be_disabled to_be_checked to_be_editable to_be_empty to_be_focused to_be_attached to_be_in_viewport
to_have_accessible_name to_have_accessible_description to_have_role to_match_aria_snapshot to_be_ok
not_to_be_visible not_to_have_count not_to_be_checked not_to_be_attached not_to_have_text not_to_have_url
name exact has_text has_not_text has has_not visible label index state use_inner_text ignore_case timeout
button link textbox checkbox radio heading combobox option listitem list row cell columnheader table dialog
alert tab tabpanel img navigation menu menuitem switch slider spinbutton searchbox status progressbar
response console popup download pageerror
""".split()

# Действия и чтение по селектору прямо у page — устаревший стиль (вместо них локаторы),
# а wait_for_timeout — источник нестабильных тестов. В подсказках они в конце и приглушены.
BY_SELECTOR = {
    "check", "click", "dblclick", "dispatch_event", "drag_and_drop", "eval_on_selector", "eval_on_selector_all",
    "fill", "focus", "get_attribute", "hover", "inner_html", "inner_text", "input_value", "is_checked",
    "is_disabled", "is_editable", "is_enabled", "is_hidden", "is_visible", "press", "query_selector",
    "query_selector_all", "select_option", "set_checked", "set_input_files", "tap", "text_content", "type",
    "uncheck", "wait_for_selector", "wait_for_timeout",
}
DISCOURAGED = {
    "Page": BY_SELECTOR,
    "Frame": BY_SELECTOR,
    "Locator": {"type", "dispatch_event", "element_handle", "element_handles"},
}

# Значения для аргумента key у press(): Playwright понимает любые клавиши, здесь самые нужные
KEYS = ["Enter", "Tab", "Escape", "Backspace", "Delete", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight",
        "Home", "End", "PageDown", "PageUp", "Space", "Shift+Tab", "ControlOrMeta+A", "ControlOrMeta+C",
        "ControlOrMeta+V", "F5"]

# Встроенные маркеры: pytest.mark создаёт их на лету, своих сигнатур у них нет
MARKS = {
    "parametrize": lambda argnames, argvalues, *, ids=None, indirect=False, scope=None: None,
    "skip": lambda reason="": None,
    "skipif": lambda condition, *, reason="": None,
    "xfail": lambda condition=None, *, reason="", raises=None, run=True, strict=False: None,
    "usefixtures": lambda *names: None,
    "filterwarnings": lambda warning: None,
}
MODULES = {
    "re": ("compile", "search", "match", "fullmatch", "findall", "finditer", "sub", "split", "escape",
           "IGNORECASE", "MULTILINE", "DOTALL"),
    "pytest": ("fixture", "raises", "param", "approx", "skip", "fail", "importorskip"),
}

_RANK = {name: i for i, name in enumerate(POPULAR)}


def _by_rank(names):
    return sorted(names, key=lambda n: (_RANK.get(n, len(_RANK)), n))


def _literals(ann) -> list[str]:
    """Строковые значения из Literal[...] — в том числе внутри Optional и Sequence."""
    if typing.get_origin(ann) is typing.Literal:
        return [a for a in typing.get_args(ann) if isinstance(a, str)]
    return [v for a in typing.get_args(ann) for v in _literals(a)]


def _type(ann, names) -> str:
    """Тип для цепочек: класс Playwright, «Класс[]» для списков, «Event:Класс» для with expect_*()."""
    if isinstance(ann, typing.ForwardRef):
        ann = ann.__forward_arg__
    if isinstance(ann, str):
        ann = ann.strip("'\"")
        return ann if ann in names or ann == "str" else ""
    if ann is str:
        return "str"
    if inspect.isclass(ann):
        return ann.__name__ if ann.__name__ in names else ""
    origin = typing.get_origin(ann)
    args = [a for a in typing.get_args(ann) if a is not type(None)]
    if origin is typing.Union:
        return _type(args[0], names) if len(args) == 1 else ""
    inner = _type(args[0], names) if len(args) == 1 else ""
    if inner and inner != "str":
        if origin in (list, collections.abc.Sequence):
            return inner + "[]"
        if getattr(origin, "__name__", "") == "EventContextManager":
            return "Event:" + inner
    return ""


def _params(fn, events=()) -> list[dict]:
    """Аргументы: kw — только по имени, d — есть значение по умолчанию, v — допустимые значения."""
    out = []
    for p in inspect.signature(fn).parameters.values():
        if p.name == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        item = {"n": p.name}
        if p.kind is p.KEYWORD_ONLY:
            item["kw"] = 1
        elif p.default is not p.empty:
            item["d"] = 1
        values = _by_rank(_literals(p.annotation)) or (KEYS if p.name == "key" else events if p.name == "event" else [])
        if values:
            item["v"] = values
        out.append(item)
    # Именованные — по популярности (name и exact раньше checked), порядок позиционных менять нельзя
    positional = [p for p in out if "kw" not in p]
    return positional + sorted((p for p in out if "kw" in p), key=lambda p: _RANK.get(p["n"], len(_RANK)))


def _function(name, fn) -> dict:
    try:
        return {"n": name, "p": _params(fn)}
    except (TypeError, ValueError):  # у некоторых объектов pytest сигнатуру не достать
        return {"n": name, "p": []}


def _class_members(cls, names) -> list[dict]:
    # Имена событий page.on("…") есть только в перегрузках on()
    overloads = typing.get_overloads(cls.on) if hasattr(cls, "on") else []
    events = _by_rank({v for f in overloads for v in _literals(inspect.signature(f).parameters["event"].annotation)})
    old = DISCOURAGED.get(cls.__name__, set())
    members, seen = [], set()
    for klass in cls.__mro__:
        if klass.__module__ != api.__name__:
            continue
        for name, attr in vars(klass).items():
            if name.startswith("_") or name in seen:
                continue
            seen.add(name)
            if isinstance(attr, property):
                item = {"n": name, "r": _type(inspect.signature(attr.fget).return_annotation, names)}
            elif inspect.isfunction(attr):
                item = {"n": name, "r": _type(inspect.signature(attr).return_annotation, names),
                        "p": _params(attr, events)}
            else:
                continue
            if not item["r"]:
                del item["r"]
            if name in old:
                item["old"] = 1
            members.append(item)
    return sorted(members, key=lambda m: (m.get("old", 0), _RANK.get(m["n"], len(_RANK)), m["n"]))


def _ini_markers() -> list[str]:
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(Path(__file__).with_name("pytest.ini"), encoding="utf-8")
    lines = ini.get("pytest", "markers", fallback="").splitlines()
    return [line.split(":")[0].strip() for line in lines if line.strip()]


@cache
def completion_data() -> dict:
    classes = {name: cls for name, cls in vars(api).items()
               if inspect.isclass(cls) and cls.__module__ == api.__name__ and name not in SKIP}
    types, queue = {}, list(ROOTS)
    while queue:
        name = queue.pop()
        if name in types:
            continue
        types[name] = _class_members(classes[name], set(classes))
        queue += [m["r"].removeprefix("Event:").removesuffix("[]") for m in types[name] if m.get("r", "str") != "str"]

    types["re"] = [_function(n, f) if callable(f := getattr(re, n)) else {"n": n} for n in MODULES["re"]]
    types["pytest"] = [_function(n, getattr(pytest, n)) for n in MODULES["pytest"]] + [{"n": "mark", "r": "pytest.mark"}]
    types["pytest.mark"] = [_function(n, f) for n, f in MARKS.items()] + [{"n": n} for n in _ini_markers()]
    return {
        "version": version("playwright"),
        "types": types,
        # Имена, доступные без точки: классы для аннотаций и импорта, expect, модули
        "globals": sorted(n for n in types if n[0].isupper()) + ["expect", "sync_playwright", "re", "pytest"],
        "popular": POPULAR,
    }
