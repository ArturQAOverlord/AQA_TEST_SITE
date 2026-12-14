"""Проверка твоих тестов на вариантах песочницы.

Тест, который проходит, ещё не значит, что он что-то проверяет. verify.py
запускает твой тест на других версиях страницы — что именно ожидается,
зависит от типа миссии (см. missions.py):

  мутанты (обычные миссии) — в странице подложен баг, тест должен УПАСТЬ;
  «найди баг»              — тест должен упасть на текущей странице и пройти на исправленной;
  «почини тест»            — страницу «переделали», тест должен ПРОЙТИ на каждой версии.

Для некоторых миссий дополнительно проверяется структура кода
(Page Object, фикстуры, маркеры, отсутствие sleep и т.п.).

Примеры:
    python verify.py                     # все проверяемые миссии, для которых есть твои тесты
    python verify.py text-assertions     # одна миссия
    python verify.py --dir tests         # проверить эталонные решения
"""

import argparse
import ast
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from missions import MISSIONS, MISSIONS_BY_SLUG, Mission

BASE_DIR = Path(__file__).resolve().parent


# ---------- статические проверки ----------

@dataclass
class TestSource:
    func: ast.FunctionDef | None  # None — миссия-«сьют»: проверяется весь файл
    modules: list[ast.Module]  # файл с тестом и conftest.py из той же папки


def find_source(directory: Path, func_name: str, test_file: Path | None = None) -> TestSource | None:
    conftests = [ast.parse(p.read_text(encoding="utf-8")) for p in directory.glob("conftest.py")]
    for path in [test_file] if test_file else sorted(directory.rglob("test_*.py")):
        try:
            module = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for node in module.body:
            if isinstance(node, ast.FunctionDef) and node.name == func_name:
                return TestSource(node, [module, *conftests])
    return None


def suite_source(path: Path) -> TestSource | None:
    try:
        return TestSource(None, [ast.parse(path.read_text(encoding="utf-8"))])
    except (SyntaxError, UnicodeDecodeError, OSError):
        return None


def calls_in(node: ast.AST) -> list[str]:
    return [ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)]


def top_level(src: TestSource, kind):
    return [n for module in src.modules for n in module.body if isinstance(n, kind)]


def is_fixture(node: ast.FunctionDef) -> bool:
    return any(ast.unparse(d).startswith(("pytest.fixture", "fixture")) for d in node.decorator_list)


def check_markers(src: TestSource) -> list[str]:
    marks = [ast.unparse(d) for d in src.func.decorator_list]
    return [] if any(m.startswith("pytest.mark.smoke") for m in marks) else ["тест не помечен @pytest.mark.smoke"]


def check_fixtures(src: TestSource) -> list[str]:
    fixtures = {f.name: f for f in top_level(src, ast.FunctionDef) if is_fixture(f)}
    # Транзитивно: фикстура теста + фикстуры, которые она принимает параметрами
    used, queue = set(), [a.arg for a in src.func.args.args if a.arg in fixtures]
    while queue:
        name = queue.pop()
        if name in used:
            continue
        used.add(name)
        queue += [a.arg for a in fixtures[name].args.args if a.arg in fixtures]
    if not used:
        return ["тест не использует собственную фикстуру (объяви её через @pytest.fixture и прими параметром)"]
    if not any("/api/login" in ast.unparse(fixtures[name]) for name in used):
        return ["фикстура должна входить через API: page.request.post(\"/api/login\", ...)"]
    return []


LOCATOR_METHODS = re.compile(r"\.(get_by_\w+|locator|frame_locator)$")


def check_page_object(src: TestSource) -> list[str]:
    problems = []
    pages = [c.name for c in top_level(src, ast.ClassDef) if c.name.endswith("Page")]
    if len(pages) < 2:
        problems.append("нужно минимум два класса Page Object с именами вида LoginPage, ProductsPage")
    direct = sorted({c for c in calls_in(src.func) if LOCATOR_METHODS.search(c)})
    if direct:
        problems.append("в самом тесте не должно быть локаторов — перенеси их в Page Object: " + ", ".join(direct))
    return problems


def check_allure(src: TestSource) -> list[str]:
    problems = []
    with_steps = sum(1 for n in ast.walk(src.func) if isinstance(n, ast.With)
                     for item in n.items if ast.unparse(item.context_expr).startswith("allure.step("))
    # Шагом считается и with allure.step(...), и вызов функции, помеченной @allure.step
    step_funcs = {f.name for f in top_level(src, ast.FunctionDef)
                  if any(ast.unparse(d).startswith("allure.step") for d in f.decorator_list)}
    decorated_steps = sum(1 for c in calls_in(src.func) if c.split(".")[-1] in step_funcs)
    if with_steps + decorated_steps < 3:
        problems.append(f"нужно минимум 3 шага allure.step (with или декоратор), сейчас {with_steps + decorated_steps}")
    if not any(c == "allure.attach" for c in calls_in(src.func)):
        problems.append("нет вложения allure.attach(...) со скриншотом")
    return problems


def check_allure_report_code(src: TestSource) -> list[str]:
    """Шаги отчёта должны идти из функций с @allure.step — остальное видно только в самом отчёте."""
    decorated = [f for f in top_level(src, ast.FunctionDef)
                 if any(ast.unparse(d).startswith("allure.step") for d in f.decorator_list)]
    decorated += [f for c in top_level(src, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef)
                  and any(ast.unparse(d).startswith("allure.step") for d in f.decorator_list)]
    if not decorated:
        return ["шаги нужны из функций или методов Page Object с @allure.step(...), а не только with allure.step"]
    return []


def _steps(node: dict):
    for step in node.get("steps", []):
        yield step
        yield from _steps(step)


def check_allure_results(results: Path, func_name: str) -> list[str]:
    """Разбор того, что тест записал в --alluredir: метки, шаги, вложения, окружение."""
    found = []
    for path in results.glob("*-result.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("fullName", "").endswith(f"#{func_name}") or data.get("fullName", "").endswith(f".{func_name}"):
            found.append(data)
    if not found:
        return ["в --alluredir нет результата этого теста — запускается ли он вообще?"]
    result = max(found, key=lambda d: d.get("stop", 0))
    labels = {label["name"]: label["value"] for label in result.get("labels", [])}
    problems = []
    for name, decorator in (("feature", "@allure.feature"), ("story", "@allure.story")):
        if name not in labels:
            problems.append(f"нет метки {name} ({decorator})")
    if labels.get("severity") != "critical":
        problems.append("severity должна быть critical (@allure.severity(allure.severity_level.CRITICAL))")
    if result.get("name") == func_name or not result.get("name"):
        problems.append("у теста нет человеческого названия (@allure.title)")
    if not result.get("links"):
        problems.append("нет ссылки на требование или задачу (@allure.link / @allure.issue)")
    steps = list(_steps(result))
    if len(steps) < 3:
        problems.append(f"в отчёте {len(steps)} шагов, нужно минимум 3")
    if not any(s.get("parameters") for s in steps):
        problems.append("нет шага с параметром в названии (@allure.step(\"Войти как {username}\"))")
    if not any(s.get("steps") for s in steps):
        problems.append("нет вложенного шага (шаг внутри шага)")
    types = {a.get("type") for node in (result, *steps) for a in node.get("attachments", [])}
    if "image/png" not in types:
        problems.append("нет скриншота во вложениях (attachment_type.PNG)")
    if "application/json" not in types:
        problems.append("нет вложения JSON (attachment_type.JSON)")
    env = results / "environment.properties"
    pairs = [line for line in env.read_text(encoding="utf-8").splitlines() if "=" in line] if env.exists() else []
    if len(pairs) < 2:
        problems.append("нет environment.properties минимум с двумя параметрами (браузер и адрес стенда)")
    return problems


# Миссии, у которых verify.py разбирает отчёт Allure, записанный тестом на исправной странице
REPORT_CHECKS = {"allure-report": check_allure_results}


def check_no_sleep(src: TestSource) -> list[str]:
    bad = sorted({c for c in calls_in(src.func) if c.endswith(("sleep", "wait_for_timeout", "is_visible"))})
    return ["в тесте остались " + ", ".join(bad) + " — используй web-first expect()"] if bad else []


def check_no_brittle_css(src: TestSource) -> list[str]:
    brittle = []
    for node in ast.walk(src.func):
        if isinstance(node, ast.Call) and ast.unparse(node.func).endswith(".locator") and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and re.search(r"nth-child|#[\w-]|\.[A-Za-z]|>", str(arg.value)):
                brittle.append(str(arg.value))
    return ["хрупкие CSS-селекторы: " + "; ".join(brittle)] if brittle else []


def check_parametrize(src: TestSource) -> list[str]:
    for d in src.func.decorator_list:
        if isinstance(d, ast.Call) and ast.unparse(d.func).endswith("mark.parametrize") and len(d.args) >= 2:
            cases = d.args[1]
            if isinstance(cases, (ast.List, ast.Tuple)) and len(cases.elts) < 3:
                return [f"в parametrize {len(cases.elts)} случая — нужно минимум 3"]
            return []
    return ["тест не параметризован: нужен @pytest.mark.parametrize со случаями неверных данных"]


def used_fixtures(src: TestSource) -> list[ast.FunctionDef]:
    """Собственные фикстуры теста — и те, что они принимают параметрами."""
    fixtures = {f.name: f for f in top_level(src, ast.FunctionDef) if is_fixture(f)}
    used, queue = {}, [a.arg for a in src.func.args.args if a.arg in fixtures]
    while queue:
        name = queue.pop()
        if name not in used:
            used[name] = fixtures[name]
            queue += [a.arg for a in fixtures[name].args.args if a.arg in fixtures]
    return list(used.values())


def check_api_test_data(src: TestSource) -> list[str]:
    fixtures = used_fixtures(src)
    if not fixtures:
        return ["тест не использует собственную фикстуру с данными (объяви её через @pytest.fixture)"]
    for fixture in fixtures:
        statements = list(ast.walk(fixture))
        creates = any(c.endswith("request.post") for c in calls_in(fixture))
        yields = [n for n in statements if isinstance(n, (ast.Yield, ast.YieldFrom))]
        if not (creates and yields):
            continue
        after = max(getattr(n, "lineno", 0) for n in yields)
        deletes = [n for n in statements if isinstance(n, ast.Call) and ast.unparse(n.func).endswith(".delete")
                   and n.lineno > after]
        if deletes:
            return []
        return [f"фикстура {fixture.name} не удаляет товар после yield (DELETE)"]
    return ["нужна фикстура, которая создаёт товар через request.post(...) и отдаёт его через yield"]


# ---------- финальный проект ----------

def page_classes(src: TestSource) -> list[str]:
    return [c.name for c in top_level(src, ast.ClassDef) if c.name.endswith("Page")]


def direct_locators(func: ast.FunctionDef) -> list[str]:
    return sorted({c for c in calls_in(func) if LOCATOR_METHODS.search(c)})


def check_no_locators(src: TestSource) -> list[str]:
    direct = direct_locators(src.func)
    return ["в тесте не должно быть локаторов — они живут в Page Object: " + ", ".join(direct)] if direct else []


def check_capstone_pages(src: TestSource) -> list[str]:
    problems = []
    if len(page_classes(src)) < 3:
        problems.append("нужно минимум три класса Page Object: вход, каталог и корзина (LoginPage, CatalogPage, CartPage)")
    return problems + check_no_locators(src)


def creates_and_cleans(fixture: ast.FunctionDef) -> bool:
    """Фикстура создаёт данные через request.post, отдаёт их через yield и удаляет после yield."""
    nodes = list(ast.walk(fixture))
    yields = [n.lineno for n in nodes if isinstance(n, (ast.Yield, ast.YieldFrom))]
    if not yields or not any(c.endswith("request.post") for c in calls_in(fixture)):
        return False
    return any(isinstance(n, ast.Call) and ast.unparse(n.func).endswith(".delete") and n.lineno > max(yields)
               for n in nodes)


def check_capstone_fixtures(src: TestSource) -> list[str]:
    fixtures = used_fixtures(src)
    problems = []
    texts = {f.name: ast.unparse(f) for f in fixtures}
    combined = "".join(texts.values())  # вход может быть разбит на две фикстуры: токен и localStorage
    if not ("/api/shop/auth" in combined and ("add_init_script" in combined or "localStorage" in combined)):
        problems.append("нужна фикстура входа через API: POST /api/shop/auth и токен в localStorage (add_init_script)")
    if not any(creates_and_cleans(f) for f in fixtures):
        problems.append("нужна фикстура, которая создаёт товар через request.post, отдаёт его через yield "
                        "и удаляет после yield")
    if "/shop/login" in ast.unparse(src.func) + "".join(texts.values()):
        problems.append("тест и его фикстуры не должны открывать форму входа /shop/login — вход только через API")
    return problems + check_no_locators(src)


def check_capstone_checkout(src: TestSource) -> list[str]:
    module = ast.unparse(src.modules[0])
    problems = []
    if "/api/shop/purchases" not in module:
        problems.append("сверь заказ с сервером: запроси его через API (GET /api/shop/purchases)")
    return problems + check_no_locators(src)


def parametrize_cases(func: ast.FunctionDef) -> tuple[int, bool] | None:
    """(число случаев, есть ли у случаев понятные id) для @pytest.mark.parametrize, иначе None."""
    for d in func.decorator_list:
        if isinstance(d, ast.Call) and ast.unparse(d.func).endswith("mark.parametrize") and len(d.args) >= 2:
            cases = d.args[1]
            count = len(cases.elts) if isinstance(cases, (ast.List, ast.Tuple)) else 99
            has_ids = any(k.arg == "ids" for k in d.keywords) or (
                isinstance(cases, (ast.List, ast.Tuple)) and cases.elts and all(
                    isinstance(e, ast.Call) and ast.unparse(e.func).endswith("param")
                    and any(k.arg == "id" for k in e.keywords) for e in cases.elts))
            return count, has_ids
    return None


def check_parametrized(src: TestSource, minimum: int) -> list[str]:
    found = parametrize_cases(src.func)
    if found is None:
        return ["тест не параметризован: нужен @pytest.mark.parametrize"]
    count, has_ids = found
    problems = [f"в parametrize {count} случая — нужно минимум {minimum}"] if count < minimum else []
    if not has_ids:
        problems.append("дай случаям понятные имена: ids=[...] или pytest.param(..., id=...)")
    return problems


def check_capstone_validation(src: TestSource) -> list[str]:
    return check_parametrized(src, 4) + check_no_locators(src)


def check_capstone_boundaries(src: TestSource) -> list[str]:
    return check_parametrized(src, 4) + check_no_locators(src)


def check_capstone_regression(src: TestSource) -> list[str]:
    module = src.modules[0]
    tests = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    problems = []
    if len(tests) < 5:
        problems.append(f"в наборе {len(tests)} тест(а) — нужно минимум 5 отдельных тестов")
    if not any(ast.unparse(d).startswith("pytest.mark.smoke") for t in tests for d in t.decorator_list):
        problems.append("пометь самые важные тесты @pytest.mark.smoke — их гоняют на каждый коммит")
    if len(page_classes(src)) < 3:
        problems.append("нужно минимум три класса Page Object")
    for test in tests:
        if direct := direct_locators(test):
            problems.append(f"{test.name}: локаторы в тесте — перенеси в Page Object: " + ", ".join(direct))
        if bad := sorted({c for c in calls_in(test) if c.endswith(("sleep", "wait_for_timeout"))}):
            problems.append(f"{test.name}: " + ", ".join(bad) + " — используй web-first expect()")
    return problems


# ---------- тестовые данные и БД ----------

def sql_calls(node: ast.AST, verb: str) -> list[ast.Call]:
    """Вызовы execute/executemany, чей SQL (строка-константа) начинается с verb: INSERT, DELETE…"""
    found = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and ast.unparse(n.func).endswith(("execute", "executemany")) and n.args:
            sql = n.args[0]
            if isinstance(sql, ast.Constant) and isinstance(sql.value, str) and sql.value.lstrip().upper().startswith(verb):
                found.append(n)
    return found


def seeds_and_cleans(fixture: ast.FunctionDef) -> bool:
    """INSERT, затем yield, после него — DELETE: данные готовятся в базе и убираются за собой."""
    yields = [n.lineno for n in ast.walk(fixture) if isinstance(n, (ast.Yield, ast.YieldFrom))]
    if not yields or not sql_calls(fixture, "INSERT"):
        return False
    return any(call.lineno > max(yields) for call in sql_calls(fixture, "DELETE"))


def check_db_seed(src: TestSource) -> list[str]:
    if any(seeds_and_cleans(f) for f in used_fixtures(src)):
        return []
    return ["нужна фикстура, которая вставляет данные (execute(\"INSERT …\")), отдаёт их через yield "
            "и удаляет после yield (execute(\"DELETE …\"))"]


def check_data_factory(src: TestSource) -> list[str]:
    problems = []
    factories = [f for f in used_fixtures(src) if seeds_and_cleans(f)
                 and any(isinstance(n, (ast.FunctionDef, ast.Lambda)) for n in ast.walk(f) if n is not f)]
    if not factories:
        problems.append("нужна фикстура-фабрика: внутри — функция, которая вставляет пользователя (INSERT), "
                        "фикстура отдаёт её через yield и удаляет созданное после yield")
    found = parametrize_cases(src.func)
    if found is None or found[0] < 4:
        problems.append("один параметризованный тест минимум на 4 случая: admin, customer, blocked, pending")
    return problems


STATIC_CHECKS = {
    "db-seed": check_db_seed,
    "data-factory": check_data_factory,
    "capstone-pages": check_capstone_pages,
    "capstone-fixtures": check_capstone_fixtures,
    "capstone-checkout": check_capstone_checkout,
    "capstone-validation": check_capstone_validation,
    "capstone-boundaries": check_capstone_boundaries,
    "capstone-regression": check_capstone_regression,
    "api-validation": check_parametrize,
    "api-test-data": check_api_test_data,
    "markers": check_markers,
    "fixtures": check_fixtures,
    "page-object": check_page_object,
    "allure-steps": check_allure,
    "allure-report": check_allure_report_code,
    "fix-sleeps": check_no_sleep,
    "fix-brittle-locators": check_no_brittle_css,
}


# ---------- запуск ----------

def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def collect(test_dir: str) -> dict[str, str]:
    """Имя тестовой функции -> 'путь::функция' (параметризованные случаи запускаются все вместе).

    Если функция объявлена в нескольких файлах (например, в своём и в exercises/web/
    из редактора на сайте), берётся файл, который менялся последним.
    """
    result = subprocess.run(
        [sys.executable, "-m", "pytest", test_dir, "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    tests: dict[str, str] = {}
    for line in result.stdout.splitlines():
        match = re.match(r"^(\S+\.py)::(test_\w+)", line.strip())
        if not match:
            continue
        path, func = match.groups()
        current = tests.get(func)
        if current is None or (BASE_DIR / path).stat().st_mtime > (BASE_DIR / current.split("::")[0]).stat().st_mtime:
            tests[func] = f"{path}::{func}"
    return tests


def run_test(node: str, variant: str | None, extra: tuple[str, ...] = ()) -> int:
    """0 — тест прошёл, 1 — упал, остальное — ошибка запуска."""
    env = {**os.environ, "LAB_MUTANT": variant or "", "LAB_VERIFY": "1", "PYTHONIOENCODING": "utf-8"}
    cmd = [sys.executable, "-m", "pytest", node, "-q", "-x", "-p", "no:cacheprovider",
           "--tracing", "off", "--screenshot", "off", "--video", "off",
           "--base-url", f"http://127.0.0.1:{free_port()}", *extra]
    return subprocess.run(cmd, cwd=BASE_DIR, env=env, capture_output=True).returncode


def verify_mission(mission: Mission, node: str, src: TestSource | None) -> dict:
    report = {"slug": mission.slug, "kind": mission.kind, "node": node, "items": [], "notes": []}
    if mission.static_check:
        report["notes"] = STATIC_CHECKS[mission.slug](src) if src else ["не удалось разобрать исходник теста"]

    if mission.kind == "bug":
        report["baseline"] = run_test(node, f"{mission.slug}:fixed") == 0
        if report["baseline"]:
            code = run_test(node, None)
            report["items"].append({"name": "bug", "description": "Тест падает на текущей версии страницы",
                                    "ok": code == 1, "status": {0: "passed", 1: "failed"}.get(code, "error")})
    elif mission.slug in REPORT_CHECKS:
        with tempfile.TemporaryDirectory() as results:
            report["baseline"] = run_test(node, None, ("--alluredir", results)) == 0
            if report["baseline"]:
                report["notes"] += REPORT_CHECKS[mission.slug](Path(results), node.split("::")[-1])
    else:
        report["baseline"] = run_test(node, None) == 0
        if report["baseline"]:
            # Набор тестов (финальный этап) гоняется на каждом мутанте целиком — запускаем их параллельно
            with ThreadPoolExecutor(max_workers=3 if mission.suite else 1) as pool:
                codes = list(pool.map(lambda m: run_test(node, f"{mission.slug}:{m[0]}"), mission.mutants))
            for (name, description), code in zip(mission.mutants, codes):
                status = {0: "passed", 1: "failed"}.get(code, "error")
                ok = status == ("passed" if mission.kind == "robust" else "failed")
                report["items"].append({"name": name, "description": description, "ok": ok, "status": status})

    report["ok"] = report["baseline"] and all(i["ok"] for i in report["items"]) and not report["notes"]
    return report


BASELINE_ERROR = {
    "normal": "тест не проходит на исправной странице — сначала добейся зелёного прогона",
    "robust": "тест не проходит даже на исходной странице",
    "bug": "тест не проходит на ИСПРАВЛЕННОЙ странице — значит, он проверяет что-то не то",
}
ITEM_MARKS = {
    "normal": {True: "✔ убит  ", False: "✘ ВЫЖИЛ "},
    "robust": {True: "✔ прошёл", False: "✘ УПАЛ  "},
    "bug": {True: "✔ баг найден", False: "✘ тест не падает на версии с багом"},
}


def print_report(report: dict) -> None:
    print(f"\n🧬 {report['slug']}  ({report['node']})")
    if not report["baseline"]:
        print("   ✘ " + BASELINE_ERROR[report["kind"]])
    for item in report["items"]:
        mark = ITEM_MARKS[report["kind"]][item["ok"]]
        label = "" if report["kind"] == "bug" else f" {item['name']}: {item['description']}"
        print(f"   {mark}{label}" + (" (ошибка запуска)" if item["status"] == "error" else ""))
    for note in report["notes"]:
        print(f"   ✘ структура: {note}")
    print("   Итог: " + ("✅ пройдено" if report["ok"] else "❌ есть замечания"))


def main() -> int:
    # В консоли Windows при перенаправлении вывода кодировка может быть cp1251 — без этого упадём на эмодзи
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Проверка тестов на вариантах песочницы")
    parser.add_argument("slugs", nargs="*", help="миссии (по умолчанию все проверяемые, для которых есть тест)")
    parser.add_argument("--dir", default="exercises", help="папка с тестами (по умолчанию exercises)")
    parser.add_argument("--jobs", type=int, default=4, help="сколько миссий проверять параллельно")
    parser.add_argument("--json", action="store_true", help="вывести результат одной строкой JSON")
    args = parser.parse_args()

    unknown = [s for s in args.slugs if s not in MISSIONS_BY_SLUG]
    if unknown:
        parser.error("нет таких миссий: " + ", ".join(unknown))
    not_verifiable = [s for s in args.slugs if not MISSIONS_BY_SLUG[s].verifiable]
    if not_verifiable:
        parser.error("у этих миссий нет проверки verify.py: " + ", ".join(not_verifiable))

    test_dir = (BASE_DIR / args.dir).resolve()
    tests = collect(args.dir)
    targets = [MISSIONS_BY_SLUG[s] for s in args.slugs] if args.slugs else [m for m in MISSIONS if m.verifiable]
    # Миссия-«сьют» сдаётся файлом <func_name>.py целиком (финальный этап проекта)
    for m in targets:
        if m.suite and (suites := sorted(test_dir.rglob(f"{m.func_name}.py"), key=lambda p: p.stat().st_mtime)):
            tests[m.func_name] = suites[-1].relative_to(BASE_DIR).as_posix()
    jobs = [(m, tests[m.func_name], suite_source(BASE_DIR / tests[m.func_name]) if m.suite else
             find_source(test_dir, m.func_name, BASE_DIR / tests[m.func_name].split("::")[0]))
            for m in targets if m.func_name in tests]
    missing = [m for m in targets if m.func_name not in tests]

    if not jobs:
        message = f"Нечего проверять: в {args.dir}/ нет тестов " + (
            ", ".join(m.func_name + ".py" * m.suite for m in missing) if args.slugs else "для проверяемых миссий")
        print(json.dumps([{"error": message}], ensure_ascii=False) if args.json else message)
        return 1
    if not args.json:
        for mission in missing if args.slugs else []:
            what = f"файла {mission.func_name}.py" if mission.suite else f"функции {mission.func_name}"
            print(f"⚠ {mission.slug}: в {args.dir}/ нет {what}")
        print(f"Проверяю миссий: {len(jobs)}. Это займёт пару минут…")

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        reports = list(pool.map(lambda job: verify_mission(*job), jobs))

    save = test_dir == (BASE_DIR / "exercises").resolve()
    if save:
        from app import VERIFIED_FILE, mark_solved, read_json, write_json
        verified = read_json(VERIFIED_FILE)
        for report in reports:
            items = report["items"]
            verified[report["slug"]] = {
                "ok": report["ok"],
                "kind": report["kind"],
                "baseline": report["baseline"],
                "passed": sum(i["ok"] for i in items),
                "total": len(items),
                "failed": [i["name"] for i in items if not i["ok"]],
                "notes": report["notes"],
                "at": datetime.now().isoformat(timespec="seconds"),
            }
            if report["ok"]:
                mark_solved(report["slug"])
        write_json(VERIFIED_FILE, verified)

    if args.json:
        print(json.dumps(reports, ensure_ascii=False))
    else:
        for report in reports:
            print_report(report)
        all_ok = all(r["ok"] for r in reports)
        print("\n" + ("Все проверки пройдены 💪" if all_ok else "Есть замечания — смотри выше."))
    return 0 if all(r["ok"] for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
