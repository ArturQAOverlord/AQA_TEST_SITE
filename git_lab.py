"""Git-практикум трека Manual QA: команды, которые тестировщик набирает каждый день, и чтение вывода git.

Команды НЕ выполняются: строка разбирается (shlex) и сравнивается по смыслу с допустимыми вариантами.
Порядок флагов, склейки (-am "…", -n5), --opt=value и --opt value, лишний «--» перед путём, «./» в путях
не важны. Разные команды с одним результатом (git switch -c и git checkout -b, git restore --staged и
git reset HEAD) перечислены в задании как равноправные варианты.

Задание может состоять из нескольких команд подряд — по одной на строке или через &&.
"""

import re
import shlex

from code_lab import CodeTask

# Флаги подкоманд: флаг -> (каноническое имя, принимает ли значение). Синонимы сводятся к одному имени.
OPTIONS = {
    "status": {"-s": ("short", False), "--short": ("short", False), "-b": ("branch", False),
               "--branch": ("branch", False)},
    "switch": {"-c": ("create", False), "--create": ("create", False), "-C": ("force-create", False)},
    "checkout": {"-b": ("new-branch", False), "-B": ("new-branch-force", False)},
    "add": {"-A": ("all", False), "--all": ("all", False), "-u": ("update", False), "-p": ("patch", False),
            "--patch": ("patch", False)},
    "commit": {"-m": ("message", True), "--message": ("message", True), "-a": ("all", False),
               "--all": ("all", False), "--amend": ("amend", False), "--no-edit": ("no-edit", False)},
    "log": {"--oneline": ("oneline", False), "-n": ("max-count", True), "--max-count": ("max-count", True),
            "--graph": ("graph", False), "--all": ("all", False), "-p": ("patch", False), "--patch": ("patch", False),
            "--stat": ("stat", False), "--author": ("author", True), "--since": ("since", True),
            "--grep": ("grep", True), "--follow": ("follow", False)},
    "restore": {"--staged": ("staged", False), "-S": ("staged", False), "--worktree": ("worktree", False),
                "-W": ("worktree", False), "--source": ("source", True), "-s": ("source", True)},
    "reset": {"--soft": ("soft", False), "--hard": ("hard", False), "--mixed": ("mixed", False)},
    "diff": {"--staged": ("staged", False), "--cached": ("staged", False), "--stat": ("stat", False),
             "--name-only": ("name-only", False)},
    "stash": {"-m": ("message", True), "--message": ("message", True), "-u": ("untracked", False),
              "--include-untracked": ("untracked", False)},
    "fetch": {"--all": ("all", False), "--prune": ("prune", False), "-p": ("prune", False)},
    "pull": {"--rebase": ("rebase", False), "-r": ("rebase", False), "--ff-only": ("ff-only", False)},
    "push": {"-u": ("set-upstream", False), "--set-upstream": ("set-upstream", False), "-f": ("force", False),
             "--force": ("force", False), "--force-with-lease": ("force-with-lease", False)},
    "blame": {"-L": ("lines", True)},
    "cherry-pick": {"-x": ("x", False), "-n": ("no-commit", False), "--no-commit": ("no-commit", False)},
    "branch": {"-d": ("delete", False), "-D": ("force-delete", False), "-a": ("all", False),
               "-r": ("remotes", False), "--show-current": ("show-current", False)},
    "revert": {"--no-edit": ("no-edit", False)},
}
UNORDERED_ARGS = {"add", "restore"}  # git add a b == git add b a


class GitError(Exception):
    pass


def _norm_path(arg: str) -> str:
    arg = arg.replace("\\", "/")
    while arg.startswith("./"):
        arg = arg[2:]
    return arg


def _norm_value(name: str, value: str) -> str:
    value = " ".join(value.split())
    if name == "lines":
        value = value.replace(" ", "")
    return value.casefold() if name == "message" else value


def parse(command: str) -> tuple[str, frozenset, tuple]:
    """«git …» -> (подкоманда, флаги {(имя, значение)}, аргументы)."""
    try:
        tokens = shlex.split(command)
    except ValueError as e:
        raise GitError(f"Не получается разобрать строку: {e} (незакрытая кавычка?)")
    if not tokens or tokens[0] != "git":
        raise GitError("Команда должна начинаться с git.")
    if len(tokens) < 2:
        raise GitError("После git нужна подкоманда: status, add, commit, log…")
    sub, args = tokens[1], tokens[2:]
    if sub not in OPTIONS:
        raise GitError(f"Подкоманду git {sub} этот практикум не знает — опечатка? Или здесь нужна другая.")
    known = OPTIONS[sub]
    options, positional = set(), []
    i = 0
    only_args = False
    while i < len(args):
        arg = args[i]
        if only_args or not arg.startswith("-") or arg == "-":
            positional.append(_norm_path(arg))
        elif arg == "--":
            only_args = True
        elif sub == "log" and re.fullmatch(r"-\d+", arg):
            options.add(("max-count", arg[1:]))
        elif arg.startswith("--"):
            flag, eq, value = arg.partition("=")
            if flag not in known:
                raise GitError(f"Флага {flag} у git {sub} нет (или он здесь не нужен).")
            name, takes = known[flag]
            if takes and not eq:
                if i + 1 >= len(args):
                    raise GitError(f"После {flag} нужно значение.")
                value = args[i + 1]
                i += 1
            elif not takes and eq:
                raise GitError(f"Флаг {flag} значения не принимает.")
            options.add((name, _norm_value(name, value) if takes else True))
        else:
            j = 1
            while j < len(arg):
                flag = "-" + arg[j]
                if flag not in known:
                    raise GitError(f"Флага {flag} у git {sub} нет (или он здесь не нужен).")
                name, takes = known[flag]
                if takes:
                    value = arg[j + 1:]
                    if not value:
                        if i + 1 >= len(args):
                            raise GitError(f"После {flag} нужно значение.")
                        value = args[i + 1]
                        i += 1
                    options.add((name, _norm_value(name, value)))
                    break
                options.add((name, True))
                j += 1
        i += 1
    if sub == "stash" and not positional:
        positional = ["push"]  # git stash == git stash push
    args_out = tuple(sorted(positional)) if sub in UNORDERED_ARGS else tuple(positional)
    return sub, frozenset(options), args_out


def split_commands(answer: str) -> list[str]:
    parts = [p.strip() for line in answer.strip().splitlines() for p in line.split("&&")]
    return [p for p in parts if p and not p.startswith("#")]


def _diff(got, want) -> str:
    sub, options, args = got
    _, want_options, want_args = want
    names = lambda opts: {name for name, _ in opts}
    missing = names(want_options) - names(options)
    extra = names(options) - names(want_options)
    if extra:
        return f"Подкоманда верная, но лишний флаг: {', '.join(sorted(extra))}."
    if missing:
        return "Подкоманда верная, но не хватает флага — перечитай задание."
    if options != want_options:
        return "Флаги верные, но значение у одного из них не то — сверь с заданием."
    return "Подкоманда и флаги верные, но аргументы (ветка, файл, коммит) не те — сверь с заданием."


def check_git(task: CodeTask, answer: str) -> dict:
    steps = task.data["steps"]
    commands = split_commands(answer)
    if len(commands) != len(steps):
        need = "одна команда" if len(steps) == 1 else f"{len(steps)} команды — по одной на строке или через &&"
        return {"ok": False, "message": f"Здесь нужна {need}, а у тебя {len(commands)}."}
    for number, (command, variants) in enumerate(zip(commands, steps), 1):
        try:
            got = parse(command)
        except GitError as e:
            return {"ok": False, "error": f"Команда {number}: {e}" if len(steps) > 1 else str(e)}
        wanted = [parse(v) for v in variants]
        if got in wanted:
            continue
        prefix = f"Команда {number}: " if len(steps) > 1 else ""
        same_sub = [w for w in wanted if w[0] == got[0]]
        if not same_sub:
            return {"ok": False, "message": prefix + f"git {got[0]} здесь не подходит — нужна другая подкоманда."}
        return {"ok": False, "message": prefix + _diff(got, same_sub[0])}
    return {"ok": True, "message": None}


def command(id, title, text, steps, hint, material=""):
    """steps — список шагов; шаг — допустимые варианты команды (строкой, если вариант один)."""
    steps = [[s] if isinstance(s, str) else list(s) for s in steps]
    solution = "\n".join(step[0] for step in steps)
    return CodeTask(id, title, text, hint, solution, check_git, input="code" if len(steps) > 1 else "line",
                    material=material, language="shell", data={"steps": steps})


def _items(value: str) -> set[str]:
    return {_norm_path(v).strip("\"'«»`").casefold() for v in re.split(r"[\s,;]+", value.strip()) if v}


def check_set(task: CodeTask, answer: str) -> dict:
    got, want = _items(answer), {v.casefold() for v in task.data["accepted"]}
    if got == want:
        return {"ok": True, "message": None}
    if got < want:
        return {"ok": False, "message": "Не всё: в ответе не хватает части."}
    return {"ok": False, "message": task.data.get("wrong", "Не то — перечитай вывод внимательнее.")}


def answer(id, title, text, material, accepted, hint, wrong=None):
    """Ответ по выводу git: одно значение или несколько через пробел/запятую, порядок не важен."""
    return CodeTask(id, title, text, hint, " ".join(accepted), check_set, input="line", material=material,
                    language="text", data={"accepted": list(accepted), "wrong": wrong or "Не то — перечитай вывод."})


STATUS = """\
$ git status
On branch feature/cart-tests
Changes to be committed:
  (use "git restore --staged <file>..." to unstage)
	modified:   tests/test_cart.py
	new file:   tests/pages/cart_page.py

Changes not staged for commit:
  (use "git add <file>..." to update what will be committed)
  (use "git restore <file>..." to discard changes in working directory)
	modified:   pytest.ini

Untracked files:
  (use "git add <file>..." to include in what will be committed)
	notes.txt"""

LOG = """\
$ git log --oneline
a91c3e2 (HEAD -> main, origin/main) Bump playwright to 1.49
7d40b1f Fix flaky checkout test: wait for total
3f2c1ab Fix cart total rounding for discounts
c08e5d4 Add tests for promo codes
19be7a0 Increase default timeout to 15s
5e2d901 Add Page Object for cart"""

TASKS = (
    command("status-short", "Что изменено — коротко",
            "<p>Посмотри состояние рабочей папки в <b>коротком</b> формате: по строке на файл, с буквами "
            "<code>M</code>, <code>A</code>, <code>??</code>.</p>",
            [["git status -s", "git status --short"]],
            "Обычный <code>git status</code> многословен; у него есть флаг короткого вывода."),
    command("new-branch", "Ветка под баг",
            "<p>Создай ветку <code>bugfix/login-timeout</code> и сразу переключись на неё.</p>",
            [["git switch -c bugfix/login-timeout", "git checkout -b bugfix/login-timeout"]],
            "Новая команда — <code>git switch -c</code>, классическая — <code>git checkout -b</code>. Подойдёт любая."),
    command("commit-test", "Закоммитить новый тест",
            "<p>Добавь в индекс файл <code>tests/test_login.py</code> и закоммить его с сообщением "
            "<code>Add login timeout test</code>. Две команды — по одной на строке.</p>",
            ["git add tests/test_login.py", 'git commit -m "Add login timeout test"'],
            "Сначала <code>git add файл</code>, потом <code>git commit -m \"сообщение\"</code>. "
            "<code>git add .</code> в реальном проекте захватит лишнее — добавляй конкретный файл."),
    command("log-5", "Последние коммиты",
            "<p>Покажи 5 последних коммитов, каждый одной строкой (хеш и сообщение).</p>",
            [["git log --oneline -5", "git log --oneline -n 5"]],
            "<code>--oneline</code> — коммит в одну строку, <code>-5</code> или <code>-n 5</code> — сколько показать."),
    command("unstage", "Убрать файл из индекса",
            "<p>Ты случайно добавил в индекс <code>tests/conftest.py</code>. Убери его из индекса, "
            "<b>не потеряв</b> изменения в самом файле.</p>",
            [["git restore --staged tests/conftest.py", "git reset HEAD tests/conftest.py",
              "git reset tests/conftest.py"]],
            "Подсказку пишет сам git status: <code>use \"git restore --staged &lt;file&gt;...\" to unstage</code>."),
    command("discard", "Откатить правку в файле",
            "<p>В <code>pytest.ini</code> ты поменял настройки для эксперимента. Верни файл к состоянию последнего "
            "коммита — локальные изменения в нём не нужны.</p>",
            [["git restore pytest.ini", "git checkout -- pytest.ini", "git checkout pytest.ini"]],
            "<code>git restore файл</code> (или по-старому <code>git checkout -- файл</code>). Осторожно: изменения "
            "пропадут безвозвратно."),
    command("diff-staged", "Что уйдёт в коммит",
            "<p>Покажи построчную разницу (diff) только для того, что <b>уже добавлено в индекс</b> — "
            "ровно то, что попадёт в следующий коммит.</p>",
            [["git diff --staged", "git diff --cached"]],
            "Просто <code>git diff</code> показывает НЕдобавленное. Для индекса нужен флаг <code>--staged</code> "
            "(он же <code>--cached</code>)."),
    command("stash-switch", "Срочно на main",
            "<p>Ты на середине работы, а нужно срочно проверить баг на <code>main</code>. Спрячь незакоммиченные "
            "изменения и переключись на <code>main</code>. Две команды.</p>",
            [["git stash", "git stash push"], ["git switch main", "git checkout main"]],
            "<code>git stash</code> откладывает изменения «в карман», потом их вернёт <code>git stash pop</code>."),
    command("file-history", "История одного файла",
            "<p>Покажи одной строкой на коммит только те коммиты, которые меняли <code>tests/test_cart.py</code>.</p>",
            [["git log --oneline -- tests/test_cart.py", "git log --oneline tests/test_cart.py"]],
            "После флагов <code>git log</code> можно указать путь (иногда после <code>--</code>)."),
    command("blame", "Кто поменял строки",
            "<p>Тест упал на проверке в строках 40–45 файла <code>tests/test_cart.py</code>. Узнай, кто и в каком "
            "коммите последним менял <b>именно эти строки</b>.</p>",
            [["git blame -L 40,45 tests/test_cart.py"]],
            "<code>git blame</code> показывает автора и коммит каждой строки, <code>-L начало,конец</code> — диапазон."),
    command("cherry-pick", "Перенести исправление",
            "<p>Ты на ветке <code>release/2.4</code>. Перенеси в неё из истории <code>main</code> (ниже) только "
            "коммит с исправлением округления суммы корзины.</p>",
            [["git cherry-pick 3f2c1ab"]],
            "Один коммит из другой ветки берут командой <code>git cherry-pick &lt;хеш&gt;</code>.", material=LOG),
    command("push-upstream", "Первый push ветки",
            "<p>Отправь ветку <code>bugfix/login-timeout</code> на сервер <code>origin</code> впервые и свяжи её "
            "с удалённой, чтобы дальше хватало просто <code>git push</code>.</p>",
            [["git push -u origin bugfix/login-timeout", "git push --set-upstream origin bugfix/login-timeout"]],
            "Связь с удалённой веткой задаёт флаг <code>-u</code> (<code>--set-upstream</code>)."),
    answer("staged-files", "Что попадёт в коммит",
           "<p>Какие файлы попадут в коммит, если сейчас выполнить <code>git commit</code>? Перечисли пути через "
           "пробел или запятую.</p>",
           STATUS, ["tests/test_cart.py", "tests/pages/cart_page.py"],
           "В коммит идёт только секция <b>Changes to be committed</b> — то, что в индексе. "
           "Not staged и Untracked не попадут.",
           wrong="Лишнее: в коммит идут только файлы из «Changes to be committed»."),
    answer("find-commit", "Где поменяли таймаут",
           "<p>После одного из коммитов тесты стали идти заметно дольше: в нём увеличили таймаут по умолчанию. "
           "Введи <b>хеш</b> этого коммита.</p>",
           LOG, ["19be7a0"],
           "Хеш — первая колонка <code>git log --oneline</code>; ищи коммит по сообщению.",
           wrong="Это не тот коммит — ищи сообщение про timeout."),
)
