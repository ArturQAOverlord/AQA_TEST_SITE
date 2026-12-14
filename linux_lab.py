"""Linux-практикум трека Manual QA: разбор логов в консоли — grep, tail, sort, uniq, cut, awk, wc.

Команда ученика НЕ выполняется в системе: её исполняет маленький встроенный интерпретатор (ниже) на учебных
файлах в памяти. Поддерживаются конвейеры через | из команд cat, grep, head, tail, wc, sort, uniq, cut, awk
и ls с самыми ходовыми флагами — тем, что тестировщик набирает, разбирая логи. Перенаправлений, ;, && и
подстановок нет.

Проверка сравнивает вывод команды ученика с выводом эталона — значит, подходит любая правильная команда.
Затем обе команды выполняются на втором, скрытом наборе файлов: так ловятся ответы, подогнанные под
видимый лог (например, grep по конкретному номеру заказа вместо условия из задания).
Пробелы в начале строк и повторные пробелы при сравнении не важны (uniq -c и wc выравнивают числа по-разному).
"""

import re
import shlex

from code_lab import CodeTask

MAX_OUTPUT = 4000

APP_LOG = """\
2026-12-01 10:00:01 INFO [auth] user=anna login ok
2026-12-01 10:00:07 DEBUG [cart] user=anna cart loaded items=2
2026-12-01 10:01:12 INFO [search] user=anna query="ноутбук" results=14
2026-12-01 10:02:30 WARN [payment] user=anna retry 1/3: gateway slow
2026-12-01 10:02:41 ERROR [payment] user=anna Timeout after 30s order=1042
2026-12-01 10:03:05 INFO [auth] user=boris login ok
2026-12-01 10:03:09 INFO [auth] user=kate login failed: wrong password
2026-12-01 10:03:15 INFO [auth] user=kate login ok
2026-12-01 10:04:22 DEBUG [search] user=boris query="мышь" results=1
2026-12-01 10:05:40 ERROR [cart] user=boris NullPointer in CartService.total
2026-12-01 10:06:02 INFO [cart] user=kate item added sku=SKU-17
2026-12-01 10:06:45 WARN [search] user=kate slow query 1840ms
2026-12-01 10:07:13 ERROR [payment] user=kate card declined order=1043
2026-12-01 10:08:00 INFO [auth] user=anna logout
2026-12-01 10:09:31 DEBUG [payment] user=kate gateway response code=402
2026-12-01 10:10:02 ERROR [payment] user=boris TIMEOUT waiting for bank order=1044
2026-12-01 10:11:18 INFO [auth] user=oleg login ok
2026-12-01 10:12:40 WARN [auth] user=oleg password expires in 3 days
2026-12-01 10:13:55 INFO [cart] user=oleg item added sku=SKU-03
2026-12-01 10:14:20 ERROR [search] user=oleg index unavailable
2026-12-01 10:15:02 INFO [auth] user=boris logout
2026-12-01 10:15:30 DEBUG [auth] session cleanup removed=3
"""

ACCESS_LOG = """\
10.0.0.5 - - [01/Dec/2026:10:00:01 +0300] "GET /api/products HTTP/1.1" 200 5120 0.034
10.0.0.5 - - [01/Dec/2026:10:00:03 +0300] "GET /api/products/17 HTTP/1.1" 200 812 0.021
10.0.0.8 - - [01/Dec/2026:10:00:09 +0300] "GET /api/products/999 HTTP/1.1" 404 64 0.012
10.0.0.8 - - [01/Dec/2026:10:01:15 +0300] "POST /api/auth HTTP/1.1" 200 233 0.145
10.0.0.8 - - [01/Dec/2026:10:01:20 +0300] "POST /api/orders HTTP/1.1" 500 97 2.310
10.0.0.9 - - [01/Dec/2026:10:02:02 +0300] "GET /favicon.ico HTTP/1.1" 404 0 0.003
10.0.0.9 - - [01/Dec/2026:10:02:05 +0300] "GET /api/cart HTTP/1.1" 200 1450 0.088
10.0.0.9 - - [01/Dec/2026:10:02:40 +0300] "POST /api/cart/items HTTP/1.1" 201 310 0.097
10.0.0.5 - - [01/Dec/2026:10:03:12 +0300] "GET /api/search?q=mouse HTTP/1.1" 200 2048 1.204
10.0.0.5 - - [01/Dec/2026:10:03:30 +0300] "GET /api/old-endpoint HTTP/1.1" 404 64 0.008
10.0.0.7 - - [01/Dec/2026:10:04:01 +0300] "POST /api/payment HTTP/1.1" 500 120 5.002
10.0.0.7 - - [01/Dec/2026:10:04:30 +0300] "GET /api/products HTTP/1.1" 200 5120 0.041
10.0.0.7 - - [01/Dec/2026:10:05:00 +0300] "GET /api/products/3 HTTP/1.1" 200 790 0.019
10.0.0.8 - - [01/Dec/2026:10:05:44 +0300] "GET /api/users/42 HTTP/1.1" 404 64 0.010
"""

USERS_CSV = """\
id,name,city,age
1,Анна,Москва,28
2,Борис,Казань,35
3,Катя,Москва,22
4,Олег,Сочи,41
5,Ира,Казань,30
6,Дима,Москва,19
"""

# Скрытый набор: те же форматы, другие строки и числа
HIDDEN_APP_LOG = """\
2026-12-02 09:00:01 INFO [auth] user=lena login ok
2026-12-02 09:00:40 ERROR [cart] user=lena price is NaN sku=SKU-21
2026-12-02 09:01:02 WARN [payment] user=lena gateway timeout, retrying
2026-12-02 09:01:30 INFO [auth] user=max login ok
2026-12-02 09:02:11 DEBUG [search] user=max query="чехол" results=0
2026-12-02 09:02:12 INFO [auth] user=lena login ok
2026-12-02 09:03:45 ERROR [payment] user=max Timeout after 30s order=2001
2026-12-02 09:04:10 INFO [cart] user=max item added sku=SKU-08
2026-12-02 09:05:00 WARN [auth] user=max too many sessions
2026-12-02 09:06:30 INFO [auth] user=max logout
2026-12-02 09:07:00 ERROR [search] user=lena index unavailable
2026-12-02 09:08:15 DEBUG [auth] session cleanup removed=1
"""

HIDDEN_ACCESS_LOG = """\
10.1.0.2 - - [02/Dec/2026:09:00:01 +0300] "GET /api/products HTTP/1.1" 200 5120 0.030
10.1.0.2 - - [02/Dec/2026:09:00:05 +0300] "GET /api/products/8 HTTP/1.1" 200 640 0.025
10.1.0.3 - - [02/Dec/2026:09:00:30 +0300] "POST /api/checkout HTTP/1.1" 503 80 3.400
10.1.0.3 - - [02/Dec/2026:09:01:10 +0300] "GET /api/cart HTTP/1.1" 200 900 0.070
10.1.0.4 - - [02/Dec/2026:09:02:00 +0300] "GET /api/nope HTTP/1.1" 404 64 0.004
10.1.0.4 - - [02/Dec/2026:09:02:30 +0300] "GET /api/legacy HTTP/1.1" 404 64 0.006
10.1.0.4 - - [02/Dec/2026:09:03:00 +0300] "POST /api/auth HTTP/1.1" 200 233 0.150
10.1.0.2 - - [02/Dec/2026:09:04:00 +0300] "GET /api/search?q=case HTTP/1.1" 200 1500 0.910
10.1.0.3 - - [02/Dec/2026:09:05:00 +0300] "POST /api/refunds HTTP/1.1" 503 70 1.800
10.1.0.5 - - [02/Dec/2026:09:06:00 +0300] "GET /robots.txt HTTP/1.1" 404 0 0.002
"""

HIDDEN_USERS_CSV = """\
id,name,city,age
1,Лена,Самара,26
2,Макс,Пермь,33
3,Ольга,Самара,45
"""

FILES = {"app.log": APP_LOG, "access.log": ACCESS_LOG, "users.csv": USERS_CSV}
HIDDEN_FILES = {"app.log": HIDDEN_APP_LOG, "access.log": HIDDEN_ACCESS_LOG, "users.csv": HIDDEN_USERS_CSV}

COMMANDS = ("cat", "grep", "head", "tail", "wc", "sort", "uniq", "cut", "awk", "ls")


class ShellError(Exception):
    pass


# ---------- разбор строки ----------

def parse_pipeline(command: str) -> list[list[str]]:
    lexer = shlex.shlex(command.strip(), posix=True, punctuation_chars="|&;<>")
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError as e:
        raise ShellError(f"Не получается разобрать строку: {e} (незакрытая кавычка?)")
    stages, current = [], []
    for token in tokens:
        if token == "|":
            if not current:
                raise ShellError("Пустая команда в конвейере: между | должна быть команда.")
            stages.append(current)
            current = []
        elif set(token) <= set("|&;<>"):
            raise ShellError(f"«{token}» здесь не поддерживается: нужен один конвейер через |, без >, ; и &&.")
        else:
            current.append(token)
    if not current:
        raise ShellError("Команда пустая или заканчивается на |.")
    return [*stages, current]


def split_options(args: list[str], with_value: set[str], numeric_short: bool = False):
    """Флаги в любом месте (как у GNU), склейки -rn и -n5, «--» — конец флагов. -> (флаги, аргументы)."""
    flags: dict[str, object] = {}
    rest: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            rest += args[i + 1:]
            break
        if numeric_short and re.fullmatch(r"-\d+", arg):
            flags["n"] = arg[1:]
        elif arg.startswith("--") and len(arg) > 2:
            name, eq, value = arg[2:].partition("=")
            if name in with_value and not eq:
                if i + 1 >= len(args):
                    raise ShellError(f"После --{name} нужно значение.")
                value = args[i + 1]
                i += 1
            flags[name] = value if (eq or name in with_value) else True
        elif arg.startswith("-") and len(arg) > 1:
            j = 1
            while j < len(arg):
                ch = arg[j]
                if ch in with_value:
                    value = arg[j + 1:]
                    if not value:
                        if i + 1 >= len(args):
                            raise ShellError(f"После -{ch} нужно значение.")
                        value = args[i + 1]
                        i += 1
                    if ch == "e":  # grep -e можно повторять: несколько шаблонов
                        flags.setdefault("e*", []).append(value)
                    else:
                        flags[ch] = value
                    break
                flags[ch] = True
                j += 1
        else:
            rest.append(arg)
        i += 1
    return flags, rest


def check_flags(name: str, flags: dict, allowed: str, long_allowed: tuple = ()) -> None:
    for flag in flags:
        key = flag.rstrip("*")
        if (len(key) == 1 and key not in allowed) or (len(key) > 1 and key not in long_allowed):
            shown = f"-{key}" if len(key) == 1 else f"--{key}"
            raise ShellError(f"{name}: флаг {shown} в этом практикуме не поддерживается.")


# ---------- команды ----------

def read_inputs(name: str, files: list[str], stdin: list[str] | None, fs: dict) -> list[tuple[str, list[str]]]:
    if not files:
        if stdin is None:
            raise ShellError(f"{name}: укажи файл — данных на вход нет.")
        return [("", stdin)]
    result = []
    for path in files:
        if path not in fs:
            raise ShellError(f"{name}: {path}: нет такого файла (есть: {', '.join(sorted(fs))}).")
        result.append((path, fs[path].splitlines()))
    return result


POSIX_CLASSES = {"[:digit:]": "0-9", "[:alpha:]": "a-zA-Zа-яА-ЯёЁ", "[:alnum:]": "0-9a-zA-Zа-яА-ЯёЁ",
                 "[:upper:]": "A-ZА-ЯЁ", "[:lower:]": "a-zа-яё", "[:space:]": r"\s"}


def to_python_regex(pattern: str, extended: bool) -> str:
    for cls, repl in POSIX_CLASSES.items():
        pattern = pattern.replace(cls, repl)
    if extended:
        return pattern
    # Базовые регулярки grep: + ? | ( ) { } — обычные символы, а \+ \? \| \( \) — специальные
    out, i = [], 0
    while i < len(pattern):
        ch = pattern[i]
        if ch == "\\" and i + 1 < len(pattern):
            nxt = pattern[i + 1]
            out.append(nxt if nxt in "+?|(){}" else ch + nxt)
            i += 2
            continue
        out.append("\\" + ch if ch in "+?|(){}" else ch)
        i += 1
    return "".join(out)


def cmd_grep(args, stdin, fs):
    flags, rest = split_options(args, {"e", "m"})
    check_flags("grep", flags, "ivcnoEFwhme", ("ignore-case", "invert-match", "count", "line-number",
                                              "only-matching", "extended-regexp", "fixed-strings", "word-regexp"))
    patterns = flags.get("e*") or []
    if not patterns:
        if not rest:
            raise ShellError("grep: не указан шаблон.")
        patterns, rest = [rest[0]], rest[1:]
    ignore = flags.get("i") or flags.get("ignore-case")
    invert = flags.get("v") or flags.get("invert-match")
    count = flags.get("c") or flags.get("count")
    numbers = flags.get("n") or flags.get("line-number")
    only = flags.get("o") or flags.get("only-matching")
    fixed = flags.get("F") or flags.get("fixed-strings")
    extended = flags.get("E") or flags.get("extended-regexp")
    word = flags.get("w") or flags.get("word-regexp")
    parts = [re.escape(p) if fixed else to_python_regex(p, bool(extended)) for p in patterns]
    if word:
        parts = [rf"(?<!\w)(?:{p})(?!\w)" for p in parts]
    try:
        regex = re.compile("|".join(f"(?:{p})" for p in parts), re.IGNORECASE if ignore else 0)
    except re.error as e:
        raise ShellError(f"grep: ошибка в регулярном выражении: {e}")
    inputs = read_inputs("grep", rest, stdin, fs)
    many = len(inputs) > 1 and not flags.get("h")
    out = []
    for name, lines in inputs:
        prefix = f"{name}:" if many else ""
        hits = 0
        for no, line in enumerate(lines, 1):
            matched = bool(regex.search(line)) != bool(invert)
            if not matched:
                continue
            hits += 1
            if count:
                continue
            num = f"{no}:" if numbers else ""
            if only and not invert:
                out += [f"{prefix}{num}{m.group(0)}" for m in regex.finditer(line) if m.group(0)]
            else:
                out.append(f"{prefix}{num}{line}")
        if count:
            out.append(f"{prefix}{hits}")
    return out


def _count(flags, name) -> int:
    value = flags.get("n", flags.get("lines", "10"))
    try:
        return int(str(value).lstrip("+")) if value is not True else 10
    except ValueError:
        raise ShellError(f"{name}: число строк должно быть числом, а не «{value}».")


def cmd_head(args, stdin, fs):
    flags, rest = split_options(args, {"n", "lines"}, numeric_short=True)
    check_flags("head", flags, "n", ("lines",))
    n = _count(flags, "head")
    return [line for _, lines in read_inputs("head", rest, stdin, fs) for line in lines[:n]]


def cmd_tail(args, stdin, fs):
    flags, rest = split_options(args, {"n", "lines"}, numeric_short=True)
    check_flags("tail", flags, "n", ("lines",))
    raw = str(flags.get("n", flags.get("lines", "10")))
    n = _count(flags, "tail")
    out = []
    for _, lines in read_inputs("tail", rest, stdin, fs):
        out += lines[n - 1:] if raw.startswith("+") else (lines[-n:] if n else [])
    return out


def cmd_cat(args, stdin, fs):
    flags, rest = split_options(args, set())
    check_flags("cat", flags, "n")
    lines = [line for _, lines in read_inputs("cat", rest, stdin, fs) for line in lines]
    return [f"{i} {line}" for i, line in enumerate(lines, 1)] if flags.get("n") else lines


def cmd_wc(args, stdin, fs):
    flags, rest = split_options(args, set())
    check_flags("wc", flags, "lwc", ("lines", "words", "bytes"))
    want = [k for k in "lwc" if flags.get(k) or flags.get({"l": "lines", "w": "words", "c": "bytes"}[k])] or list("lwc")
    out = []
    for name, lines in read_inputs("wc", rest, stdin, fs):
        text = "\n".join(lines) + ("\n" if lines else "")
        values = {"l": len(lines), "w": len(text.split()), "c": len(text.encode("utf-8"))}
        out.append(" ".join(str(values[k]) for k in want) + (f" {name}" if name else ""))
    return out


def _fields(line: str, sep: str | None) -> list[str]:
    return line.split(sep) if sep is not None else re.findall(r"\s*\S+", line)


def _number(text: str) -> float:
    match = re.match(r"\s*(-?\d+(?:\.\d+)?)", text)
    return float(match.group(1)) if match else 0.0


def cmd_sort(args, stdin, fs):
    flags, rest = split_options(args, {"k", "t"})
    check_flags("sort", flags, "rnukt", ("reverse", "numeric-sort", "unique"))
    reverse = bool(flags.get("r") or flags.get("reverse"))
    numeric = bool(flags.get("n") or flags.get("numeric-sort"))
    sep = flags.get("t")
    start, end = 1, None
    if "k" in flags:
        spec = str(flags["k"])
        match = re.fullmatch(r"(\d+)([a-z]*)(?:,(\d+)([a-z]*))?", spec)
        if not match:
            raise ShellError(f"sort: не понимаю ключ -k {spec} (пример: -k 2 или -k 2,2).")
        start, end = int(match.group(1)), int(match.group(3)) if match.group(3) else None
        mods = (match.group(2) or "") + (match.group(4) or "")
        numeric = numeric or "n" in mods
        reverse = reverse or "r" in mods
    lines = [line for _, lines in read_inputs("sort", rest, stdin, fs) for line in lines]

    def key_text(line):
        parts = _fields(line, sep)
        chosen = parts[start - 1:end]
        return (sep or "").join(chosen)

    def key(line):
        k = key_text(line)
        return ((_number(k), line) if numeric else (k, line))

    result = sorted(lines, key=key, reverse=reverse)
    if flags.get("u") or flags.get("unique"):
        seen, unique = set(), []
        for line in result:
            k = _number(key_text(line)) if numeric else key_text(line)
            if k not in seen:
                seen.add(k)
                unique.append(line)
        result = unique
    return result


def cmd_uniq(args, stdin, fs):
    flags, rest = split_options(args, set())
    check_flags("uniq", flags, "cdu", ("count",))
    lines = [line for _, lines in read_inputs("uniq", rest, stdin, fs) for line in lines]
    groups: list[list] = []
    for line in lines:
        if groups and groups[-1][0] == line:
            groups[-1][1] += 1
        else:
            groups.append([line, 1])
    if flags.get("d"):
        groups = [g for g in groups if g[1] > 1]
    if flags.get("u"):
        groups = [g for g in groups if g[1] == 1]
    if flags.get("c") or flags.get("count"):
        return [f"{n:7d} {line}" for line, n in groups]
    return [line for line, _ in groups]


def _ranges(spec: str) -> list[tuple[int, int | None]]:
    result = []
    for part in spec.split(","):
        match = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not match or part in ("", "-"):
            raise ShellError(f"cut: не понимаю список полей «{spec}» (пример: -f 2 или -f 1,3 или -f 2-4).")
        if match.group(3):
            n = int(match.group(3))
            result.append((n, n))
        else:
            result.append((int(match.group(1) or 1), int(match.group(2)) if match.group(2) else None))
    return result


def cmd_cut(args, stdin, fs):
    flags, rest = split_options(args, {"d", "f", "c"})
    check_flags("cut", flags, "dfcs", ())
    if "f" not in flags and "c" not in flags:
        raise ShellError("cut: укажи поля -f (с разделителем -d) или символы -c.")
    out = []
    for _, lines in read_inputs("cut", rest, stdin, fs):
        for line in lines:
            if "c" in flags:
                picked = [i for a, b in _ranges(str(flags["c"])) for i in range(a, (b or len(line)) + 1)]
                out.append("".join(line[i - 1] for i in sorted(set(picked)) if i <= len(line)))
                continue
            delim = str(flags.get("d", "\t"))
            if len(delim) != 1:
                raise ShellError("cut: разделитель -d — ровно один символ (для пробела: -d ' ').")
            if delim not in line:
                if not flags.get("s"):
                    out.append(line)
                continue
            parts = line.split(delim)
            picked = sorted({i for a, b in _ranges(str(flags["f"])) for i in range(a, (b or len(parts)) + 1)})
            out.append(delim.join(parts[i - 1] for i in picked if i <= len(parts)))
    return out


# ---------- awk: условие и print полей ----------

AWK_RULE = re.compile(r"^\s*(?P<cond>[^{}]*?)\s*(?:\{\s*(?P<action>[^{}]*?)\s*;?\s*\})?\s*$", re.S)


def _awk_value(term: str, fields: list[str], line: str, nr: int):
    term = term.strip()
    if term == "$0":
        return line
    if re.fullmatch(r"\$\d+", term):
        n = int(term[1:])
        return fields[n - 1] if n <= len(fields) else ""
    if term == "NR":
        return nr
    if term == "NF":
        return len(fields)
    if len(term) >= 2 and term[0] == term[-1] == '"':
        return term[1:-1]
    if re.fullmatch(r"-?\d+(?:\.\d+)?", term):
        return float(term)
    raise ShellError(f"awk: не понимаю «{term}» — доступны $N, $0, NR, NF, числа и строки в кавычках.")


def _is_num(value) -> bool:
    return isinstance(value, (int, float)) or bool(re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", str(value)))


def _awk_compare(expr: str, fields, line, nr) -> bool:
    expr = expr.strip()
    if not expr:
        return True
    if "||" in expr:
        return any(_awk_compare(part, fields, line, nr) for part in expr.split("||"))
    if "&&" in expr:
        return all(_awk_compare(part, fields, line, nr) for part in expr.split("&&"))
    match = re.fullmatch(r"(?:(?P<left>\S+)\s*(?P<neg>!)?~\s*)?/(?P<re>.*)/", expr)
    if match:
        target = _awk_value(match.group("left"), fields, line, nr) if match.group("left") else line
        try:
            found = re.search(to_python_regex(match.group("re"), True), str(target)) is not None
        except re.error as e:
            raise ShellError(f"awk: ошибка в регулярном выражении: {e}")
        return found != bool(match.group("neg"))
    match = re.fullmatch(r"(.+?)\s*(==|!=|>=|<=|>|<)\s*(.+)", expr)
    if not match:
        raise ShellError(f"awk: не понимаю условие «{expr}» (пример: $9 >= 500 или NR > 1 или /ERROR/).")
    left = _awk_value(match.group(1), fields, line, nr)
    right = _awk_value(match.group(3), fields, line, nr)
    if _is_num(left) and _is_num(right):
        left, right = float(left), float(right)
    else:
        left, right = str(left), str(right)
    return {"==": left == right, "!=": left != right, ">=": left >= right, "<=": left <= right,
            ">": left > right, "<": left < right}[match.group(2)]


def _awk_format(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def cmd_awk(args, stdin, fs):
    flags, rest = split_options(args, {"F"})
    check_flags("awk", flags, "F")
    if not rest:
        raise ShellError("awk: нет программы — например, awk '{print $1}' access.log")
    program, files = rest[0], rest[1:]
    match = AWK_RULE.match(program)
    if not match or (not match.group("cond") and match.group("action") is None):
        raise ShellError("awk: поддерживается «условие {print поля}», например: awk '$9 >= 500 {print $7}'.")
    action = match.group("action")
    if action is not None and action and not re.match(r"print\b", action):
        raise ShellError("awk: в фигурных скобках поддерживается только print.")
    items = [] if not action else [t for t in re.split(r"\s*,\s*", action[5:].strip()) if t]
    sep = flags.get("F")
    out = []
    nr = 0
    for _, lines in read_inputs("awk", files, stdin, fs):
        for line in lines:
            nr += 1
            if sep is None:
                fields = line.split()
            elif len(str(sep)) == 1:
                fields = line.split(str(sep))
            else:
                fields = re.split(str(sep), line)
            if _awk_compare(match.group("cond") or "", fields, line, nr):
                out.append(" ".join(_awk_format(_awk_value(t, fields, line, nr)) for t in items) if items else line)
    return out


def cmd_ls(args, stdin, fs):
    flags, rest = split_options(args, set())
    check_flags("ls", flags, "la")
    return sorted(fs)


HANDLERS = {"cat": cmd_cat, "grep": cmd_grep, "head": cmd_head, "tail": cmd_tail, "wc": cmd_wc,
            "sort": cmd_sort, "uniq": cmd_uniq, "cut": cmd_cut, "awk": cmd_awk, "ls": cmd_ls}


def run(command: str, fs: dict | None = None) -> list[str]:
    """Выполнить конвейер на учебных файлах. Никаких процессов и настоящей файловой системы."""
    fs = FILES if fs is None else fs
    stdin = None
    for stage in parse_pipeline(command):
        name, args = stage[0], stage[1:]
        if name not in HANDLERS:
            raise ShellError(f"Команды {name} в этом практикуме нет. Доступны: {', '.join(COMMANDS)}.")
        stdin = HANDLERS[name](args, stdin, fs)
    return stdin or []


def normalize(lines: list[str]) -> list[str]:
    result = [" ".join(line.split()) for line in lines]
    while result and not result[-1]:
        result.pop()
    return result


def _show(lines: list[str]) -> str:
    text = "\n".join(lines)
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + "\n…"


def check_shell(task: CodeTask, answer: str) -> dict:
    if "\n" in answer.strip():
        return {"ok": False, "message": "Нужна одна строка — один конвейер."}
    ordered = task.data.get("ordered", True)
    same = (lambda a, b: a == b) if ordered else (lambda a, b: sorted(a) == sorted(b))
    try:
        got = run(answer)
    except ShellError as e:
        return {"ok": False, "error": str(e)}
    want = run(task.solution)
    if not same(normalize(got), normalize(want)):
        return {"ok": False, "message": "Вывод не совпадает с ожидаемым." if got else "Команда ничего не вывела.",
                "call": answer.strip(), "expected": _show(want), "actual": _show(got) or "(пусто)"}
    try:
        hidden_ok = same(normalize(run(answer, HIDDEN_FILES)), normalize(run(task.solution, HIDDEN_FILES)))
    except ShellError:
        hidden_ok = False
    if not hidden_ok:
        return {"ok": False, "message": "На этом файле вывод верный, но на другом логе того же формата (скрытая "
                                        "проверка) — нет. Команда подогнана под эти строки? Опиши условие из "
                                        "задания, а не конкретные значения."}
    return {"ok": True, "message": None, "output": _show(got)}


def task(id, title, text, solution, hint, files, ordered=True):
    material = "\n\n".join(f"$ cat {name}\n{FILES[name].rstrip()}" for name in files)
    return CodeTask(id, title, text, hint, solution, check_shell, input="line", material=material,
                    language="shell", data={"ordered": ordered})


TASKS = (
    task("grep-errors", "Все ошибки",
         "<p>Выведи из <code>app.log</code> все строки уровня <code>ERROR</code>.</p>",
         "grep ERROR app.log",
         "<code>grep ШАБЛОН файл</code> выводит строки, где есть шаблон.", ["app.log"]),
    task("count-errors", "Сколько ошибок",
         "<p>Выведи <b>одно число</b> — сколько в <code>app.log</code> строк уровня <code>ERROR</code>.</p>",
         "grep -c ERROR app.log",
         "У grep есть флаг подсчёта строк <code>-c</code>. Или передай строки в <code>wc -l</code> через <code>|</code>.",
         ["app.log"]),
    task("timeouts", "Таймауты в любом регистре",
         "<p>Найди в <code>app.log</code> все строки про таймауты: слово timeout может быть написано "
         "<code>Timeout</code>, <code>TIMEOUT</code> или <code>timeout</code>.</p>",
         "grep -i timeout app.log",
         "Флаг <code>-i</code> — поиск без учёта регистра.", ["app.log"]),
    task("tail-5", "Хвост лога",
         "<p>Покажи последние 5 строк <code>app.log</code> — так смотрят, что происходило прямо перед падением.</p>",
         "tail -n 5 app.log",
         "<code>tail -n N</code> — последние N строк. С <code>-f</code> tail следит за файлом в реальном времени.",
         ["app.log"]),
    task("warn-error", "Только проблемы",
         "<p>Выведи из <code>app.log</code> строки уровней <code>WARN</code> и <code>ERROR</code> — без INFO и DEBUG. "
         "Порядок строк — как в файле.</p>",
         'grep -E "WARN|ERROR" app.log',
         "Два шаблона через «или»: <code>grep -E \"A|B\"</code>. Можно и наоборот — исключить лишнее "
         "<code>grep -v</code>.", ["app.log"]),
    task("payment-lines", "Ошибки оплаты с номерами строк",
         "<p>Выведи ошибки (<code>ERROR</code>) модуля <code>[payment]</code> из <code>app.log</code> "
         "<b>с номерами строк</b> — по номеру в баг-репорте легко найти место в логе.</p>",
         r'grep -n "ERROR \[payment\]" app.log',
         "Номера строк — <code>grep -n</code>. Квадратные скобки в регулярке — спецсимволы: экранируй "
         "<code>\\[</code> или отфильтруй дважды через <code>|</code>: сначала ERROR, потом payment.", ["app.log"]),
    task("unique-users", "Сколько пользователей вошли",
         "<p>Сколько <b>разных</b> пользователей успешно вошли (<code>login ok</code>)? Выведи одно число. "
         "Один и тот же пользователь мог войти несколько раз.</p>",
         'grep "login ok" app.log | grep -o "user=[a-z]*" | sort -u | wc -l',
         "Цепочка: найти строки <code>login ok</code> → вырезать имя (<code>grep -o</code> или "
         "<code>awk '{print $5}'</code>) → оставить уникальные (<code>sort -u</code>) → посчитать (<code>wc -l</code>).",
         ["app.log"]),
    task("status-stats", "Статистика кодов ответа",
         "<p>По <code>access.log</code> посчитай, сколько раз встречается каждый код ответа (9-е поле), "
         "от самого частого к редкому. Формат — как у <code>uniq -c</code>: число и код.</p>",
         "awk '{print $9}' access.log | sort | uniq -c | sort -rn",
         "Классика: вырезать поле (<code>awk '{print $9}'</code>) → <code>sort</code> → <code>uniq -c</code> → "
         "<code>sort -rn</code>. uniq склеивает только соседние строки, поэтому сначала сортируют.",
         ["access.log"]),
    task("server-errors", "Какие запросы упали с 5xx",
         "<p>Выведи из <code>access.log</code> пути (7-е поле) запросов, которые закончились ошибкой сервера — "
         "кодом 500 и выше.</p>",
         "awk '$9 >= 500 {print $7}' access.log",
         "У awk перед <code>{print …}</code> можно поставить условие: <code>awk '$9 >= 500 {print $7}'</code>.",
         ["access.log"], ordered=False),
    task("slowest", "Три самых медленных запроса",
         "<p>Выведи из <code>access.log</code> три строки с самым большим временем ответа (последнее, 11-е поле), "
         "начиная с самой медленной.</p>",
         "sort -k11 -rn access.log | head -3",
         "<code>sort -k11 -rn</code> — по 11-му полю, как числа, по убыванию; дальше <code>head</code>.",
         ["access.log"]),
    task("cities", "Города пользователей",
         "<p>Выведи список городов из <code>users.csv</code> (3-я колонка) — каждый по одному разу, по алфавиту, "
         "без строки заголовка.</p>",
         "tail -n +2 users.csv | cut -d, -f3 | sort -u",
         "<code>tail -n +2</code> — всё со 2-й строки (без заголовка), <code>cut -d, -f3</code> — 3-я колонка CSV, "
         "<code>sort -u</code> — по алфавиту и без повторов.", ["users.csv"]),
)
