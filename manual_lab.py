"""Практикум ручного тестирования трека Manual QA: баг-репорты, тест-дизайн и исследовательская сессия.

Ответы — свободный текст, поэтому проверка — чек-лист, как у ревьюера: каждый пункт засчитан или нет,
с объяснением. Пункты проверяют то, что можно проверить объективно:
  bugreport — форма баг-репорта (заголовок, шаги, ожидаемый и фактический результат, severity, окружение)
              по багу на стенде: заголовок называет место и суть, в шагах есть данные для воспроизведения,
              ожидаемое следует из требований, фактическое отличается от ожидаемого, severity разумная;
  cases     — тест-дизайн: «значение — результат» по строке; проверяются нужные классы и границы и что
              каждое значение отнесено к верному результату;
  table     — таблица решений: «условие; условие; результат» по строке, все комбинации с верными итогами;
  session   — исследовательская сессия на стенде: найденные баги по строке; каждая строка сопоставляется
              с известными багами стенда по ключевым словам, ложные «баги» (то, что работает по требованиям)
              объясняются.
Ответ формы приходит строкой JSON {поле: значение}.
"""

import json
import re

from code_lab import CodeTask

SEVERITIES = ("Blocker", "Critical", "Major", "Minor", "Trivial")

BUG_FORM = (
    {"name": "title", "label": "Заголовок", "kind": "text",
     "placeholder": "Где — что не так — при каком условии"},
    {"name": "steps", "label": "Шаги воспроизведения", "kind": "textarea",
     "placeholder": "1. Открыть …\n2. Ввести …\n3. Нажать …"},
    {"name": "expected", "label": "Ожидаемый результат", "kind": "textarea", "placeholder": "Как должно быть по требованиям"},
    {"name": "actual", "label": "Фактический результат", "kind": "textarea", "placeholder": "Что происходит на самом деле"},
    {"name": "severity", "label": "Серьёзность (severity)", "kind": "select", "options": ("", *SEVERITIES)},
    {"name": "environment", "label": "Окружение", "kind": "text", "placeholder": "Браузер и версия, ОС, стенд"},
)

BROWSERS = r"chrome|хром|firefox|файрфокс|edge|safari|яндекс|yandex|opera|chromium|браузер"


def low(text: str) -> str:
    return str(text or "").lower().replace("ё", "е")


def lines_of(text: str) -> list[str]:
    """Непустые строки без нумерации «1.», «1)», «-»."""
    return [re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line).strip() for line in str(text or "").splitlines()
            if line.strip()]


def item(ok: bool, text: str) -> dict:
    return {"ok": bool(ok), "text": text}


def verdict(checklist: list[dict], summary: str | None = None) -> dict:
    ok = all(i["ok"] for i in checklist)
    failed = sum(not i["ok"] for i in checklist)
    return {"ok": ok, "checklist": checklist,
            "message": summary or (None if ok else f"Не засчитано пунктов: {failed} — поправь отмеченные ✗.")}


def matches(patterns, text: str) -> bool:
    text = low(text)
    return all(re.search(p, text) for p in patterns)


# ---------- баг-репорт ----------

def check_bugreport(task: CodeTask, answer: str) -> dict:
    try:
        form = json.loads(answer)
    except json.JSONDecodeError:
        return {"ok": False, "error": "Ответ должен прийти из формы баг-репорта."}
    if not isinstance(form, dict):
        return {"ok": False, "error": "Ответ должен прийти из формы баг-репорта."}
    rules = task.data
    title, steps = str(form.get("title") or "").strip(), lines_of(form.get("steps"))
    expected, actual = str(form.get("expected") or "").strip(), str(form.get("actual") or "").strip()
    severity, env = str(form.get("severity") or ""), str(form.get("environment") or "")

    checklist = [
        item(15 <= len(title) <= 120,
             "Заголовок — одна фраза от 15 до 120 символов: коротко, но по нему понятно, о чём баг."),
        item(matches(rules["title"], title) and not re.search(r"!|\bбаг\b|не работает$", low(title)),
             "Заголовок называет место и суть проблемы, без «баг», «не работает» и восклицаний: "
             + rules["title_hint"]),
        item(not re.match(r"\s*(исправ|почин|сделать|нужно|надо|добав)", low(title)),
             "Заголовок описывает проблему, а не решение («Исправить…», «Нужно…» — это задача, а не баг)."),
        item(len(steps) >= 3, "Шаги — минимум 3, по одному действию на строке."),
        item(matches(rules["steps"], "\n".join(steps)),
             "В шагах есть всё для воспроизведения, с конкретными данными: " + rules["steps_hint"]),
        item(expected and matches(rules["expected"], expected),
             "Ожидаемый результат следует из требований: " + rules["expected_hint"]),
        item(actual and matches(rules["actual"], actual), "Фактический результат описывает, что происходит: "
             + rules["actual_hint"]),
        item(low(expected).strip(" .") != low(actual).strip(" .") and expected and actual,
             "Ожидаемое и фактическое различаются — иначе это не баг."),
        item(severity in rules["severity"], "Severity: " + rules["severity_hint"]),
        item(re.search(BROWSERS, low(env)), "В окружении есть браузер (и лучше версия): баг может зависеть от него."),
    ]
    return verdict(checklist)


def bugreport(id, title, text, solution, hint, rules):
    return CodeTask(id, title, text, hint, json.dumps(solution, ensure_ascii=False), check_bugreport,
                    input="form", language="text", form=BUG_FORM, data=rules)


# ---------- тест-дизайн: значение — результат ----------

SEPARATORS = r"\s*(?:→|->|=>|—|–|\s-\s|:|=|\|)\s*"
INVALID = (r"ошиб|error|invalid|невалид|отказ|нельзя|запрещ|недопуст|отклон|красн|\bнет\b|"
           r"не\s*(?:прин|проход|пропуск|сохран|добав|валид|допуст|регистр)")
VALID = r"\bок\b|\bok\b|принят|принима|valid|валид|успеш|\bда\b|сохран|допуст|проход|пропуск|корректн|регистр"
EMPTY = {"пусто", "пустое", "пустое поле", "(пусто)", "\"\"", "''", "ничего", "пустая строка", "empty", "<пусто>"}


def outcome(text: str) -> str | None:
    text = low(text)
    if re.search(INVALID, text):
        return "invalid"
    if re.search(VALID, text):
        return "valid"
    return None


def value_kind(raw: str):
    value = raw.strip().strip("«»\"'`")
    if low(raw.strip()) in EMPTY or low(value) in EMPTY:
        return "empty", None
    if re.fullmatch(r"[-−]?\d+", value):
        return "int", int(value.replace("−", "-"))
    if re.fullmatch(r"[-−]?\d+[.,]\d+", value):
        return "fraction", value
    return "text", value


def parse_cases(answer: str) -> tuple[list[tuple], list[str]]:
    cases, bad = [], []
    for line in lines_of(answer):
        parts = re.split(SEPARATORS, line, maxsplit=1)
        if len(parts) != 2 or outcome(parts[1]) is None:
            bad.append(line)
            continue
        cases.append((*value_kind(parts[0]), outcome(parts[1]), line))
    return cases, bad


def check_cases(task: CodeTask, answer: str) -> dict:
    low_, high_ = task.data["range"]
    cases, bad = parse_cases(answer)
    if bad:
        return {"ok": False, "message": f"Не понял строку «{bad[0]}». Формат: значение — результат, например "
                                        f"«{low_} — принято» или «abc — ошибка»."}
    wrong = [line for kind, value, result, line in cases
             if (result == "valid") != (kind == "int" and low_ <= value <= high_)]
    ints = {value for kind, value, _, _ in cases if kind == "int"}
    inside = [v for v in ints if low_ < v < high_]
    checklist = [
        item(not wrong, "Каждое значение отнесено к верному результату" + (f" — неверно: «{wrong[0]}»" if wrong else ".")),
        item({low_, high_} <= ints, f"Границы допустимого диапазона: {low_} и {high_} (должны приниматься)."),
        item({low_ - 1, high_ + 1} <= ints, "Значения сразу за границами — на 1 меньше нижней и на 1 больше верхней "
                                            "(должны отклоняться)."),
        item(any(kind == "empty" for kind, *_ in cases), "Пустое значение (обязательное поле)."),
        item(any(kind in ("text", "fraction") for kind, *_ in cases),
             "Значение не того типа: буквы или дробное число."),
        item(len(inside) <= 2, "Без лишнего: внутри диапазона хватит одного-двух значений — остальные проверяют "
                               "то же самое (класс эквивалентности)."),
    ]
    return verdict(checklist)


def cases(id, title, text, solution, hint, value_range):
    return CodeTask(id, title, text, hint, solution, check_cases, starter="", language="text",
                    data={"range": value_range})


# ---------- таблица решений: доставка ----------

def parse_rule(line: str):
    parts = [p.strip() for p in re.split(r"\s*[;|]\s*", line)]
    if len(parts) != 3:
        return None
    total, vip, result = (low(p) for p in parts)
    number = re.search(r"\d[\d\s]*", total)
    if re.search(r"<|меньше|ниже|до 3|менее", total):
        big = False
    elif re.search(r"≥|>=|>|больше|от 3|выше|не меньше", total):
        big = True
    elif number:
        big = int(re.sub(r"\s", "", number.group(0))) >= 3000
    else:
        return None
    if re.search(r"не\s*vip|обычн|\bнет\b|\bне\b|false|-", vip):
        is_vip = False
    elif re.search(r"vip|вип|\bда\b|true|\+", vip):
        is_vip = True
    else:
        return None
    if re.search(r"бесплат|\b0\b|free", result):
        free = True
    elif re.search(r"платн|\b300\b|paid", result):
        free = False
    else:
        return None
    return big, is_vip, free


def check_table(task: CodeTask, answer: str) -> dict:
    rules, bad = [], []
    for line in lines_of(answer):
        parsed = parse_rule(line)
        (rules if parsed else bad).append(parsed or line)
    if bad:
        return {"ok": False, "message": f"Не понял строку «{bad[0]}». Формат: сумма; VIP; доставка — например "
                                        "«2999; нет; 300 ₽»."}
    wrong = [r for r in rules if r[2] != (r[0] or r[1])]
    combos = {(big, vip) for big, vip, _ in rules}
    checklist = [
        item(len(combos) == 4, f"Все 4 комбинации условий (сумма от 3000 / меньше × VIP / не VIP): есть {len(combos)}."),
        item(not wrong, "Результат каждого правила верен: бесплатно, если сумма от 3000 ИЛИ VIP."),
        item(any(not big for big, *_ in rules) and any(big for big, *_ in rules),
             "Обе стороны условия по сумме: от 3000 и меньше 3000."),
    ]
    return verdict(checklist)


def table(id, title, text, solution, hint):
    return CodeTask(id, title, text, hint, solution, check_table, language="text")


# ---------- исследовательская сессия ----------

SHOP_BUGS = (
    ("out-of-stock", "товар «Нет в наличии» добавляется в корзину",
     [r"наушник|нет в наличии|наличи", r"добав|корзин|кнопк|куп"]),
    ("rounding", "сумма строки без округления до копеек",
     [r"копе|округл|299|\.9{3,}|дроб|знак|точност|запят|длинн|хвост"]),
    ("minus", "«−» уменьшает количество ниже 1",
     [r"уменьш|минус|−|кнопк\w* -", r"\b0\b|ноль|нул|отриц|меньше 1|ниже 1|минимум|до 0|-1"]),
    ("delete", "«Удалить» убирает не тот товар",
     [r"удал", r"друг|не т(от|ой|у)|перв|не выбран|вместо|чуж|соседн|не ту|не тот"]),
    ("discount", "нет скидки при сумме ровно 5000 ₽",
     [r"скидк", r"5000|5 000|границ|ровно|включ"]),
    ("sort", "сортировка по цене не по возрастанию",
     [r"сорт", r"не по|неправ|неверн|строк|порядк|возраст|коврик|не так|ошиб|алфав|сломан|перепут|криво"]),
)
DECOYS = (
    ([r"доставк"], "Доставка: по требованиям 300 ₽, а от 3000 ₽ — бесплатно; на стенде так и есть."),
    ([r"10\b|десят|максим", r"колич|штук|\+|увелич"], "Ограничение 10 штук — по требованиям, это не баг."),
)


def check_session(task: CodeTask, answer: str) -> dict:
    found, unknown, decoys = {}, [], []
    for line in lines_of(answer):
        text = low(line)
        bug = next((b for b in SHOP_BUGS if b[0] not in found and all(re.search(p, text) for p in b[2])), None)
        if bug is None:
            bug = next((b for b in SHOP_BUGS if all(re.search(p, text) for p in b[2])), None)
            if bug is not None:
                continue  # тот же баг другими словами — не считаем дважды
            decoy = next((msg for patterns, msg in DECOYS if all(re.search(p, text) for p in patterns)), None)
            (decoys if decoy else unknown).append(decoy or line)
            continue
        found[bug[0]] = bug[1]
    need = task.data["need"]
    checklist = [item(True, f"Найден: {title}") for title in found.values()]
    checklist += [item(False, f"Не баг: {msg}") for msg in decoys]
    checklist += [item(False, f"Не понял, о каком баге «{line}» — опиши место и что не так, как в заголовке "
                              "баг-репорта.") for line in unknown]
    summary = f"Найдено {len(found)} из {len(SHOP_BUGS)} багов стенда" + (
        "." if len(found) >= need else f" — для зачёта нужно минимум {need}.")
    return {"ok": len(found) >= need and not decoys, "checklist": checklist, "message": summary}


def session(id, title, text, solution, hint, need, minutes):
    return CodeTask(id, title, text, hint, solution, check_session, language="text",
                    data={"need": need}, timer=minutes)


REG = '<a href="/qa/lab/registration" target="_blank">стенд регистрации ↗</a>'
SHOP = '<a href="/qa/lab/shop" target="_blank">стенд корзины ↗</a>'

TASKS = (
    bugreport("br-password", "Баг-репорт: короткий пароль",
              f"<p>Открой {REG} и прочитай требования к паролю. Зарегистрируйся с паролем из <b>7 символов</b> и "
              "оформи найденный баг. Проверка — чек-лист ревьюера: смотри, какие пункты не засчитаны.</p>",
              {"title": "Регистрация: принимается пароль из 7 символов (по требованиям — от 8)",
               "steps": "1. Открыть страницу регистрации\n2. Заполнить имя «Иван», фамилию «Петров», email "
                        "ivan@mail.ru\n3. Ввести пароль и подтверждение Abcdef1 (7 символов)\n"
                        "4. Отметить согласие с условиями\n5. Нажать «Зарегестрироваться»",
               "expected": "Регистрация не проходит, показывается ошибка «Пароль — от 8 до 20 символов»",
               "actual": "Регистрация проходит успешно, показывается «Добро пожаловать…»",
               "severity": "Major", "environment": "Chrome 131, Windows 11, учебный стенд"},
              "Хороший заголовок отвечает на «где? что? при каком условии?». В шагах — конкретные данные "
              "(какой именно пароль), в ожидаемом — то, что сказано в требованиях.",
              {"title": [r"парол", r"7|сем[ьи]|коротк|короче|меньше 8|менее 8|длин"],
               "title_hint": "пароль и то, что он слишком короткий (7 символов).",
               "steps": [r"парол", r"7 символ|сем[ьи] символ|\b(?=\S*\d)\S{7}\b", r"зарег"],
               "steps_hint": "ввод пароля из 7 символов (сам пароль или «7 символов») и нажатие кнопки регистрации.",
               "expected": [r"ошибк|сообщени|не\s*(прох|регистр|созда|прин)|отказ|подсвет|от 8|8 до 20|минимум 8|не меньше 8"],
               "expected_hint": "регистрация не проходит, показывается ошибка про длину пароля.",
               "actual": [r"регистр|добро пожаловать|успеш|прин(ят|има)|созда|прош"],
               "actual_hint": "регистрация проходит, хотя не должна.",
               "severity": {"Major", "Critical"},
               "severity_hint": "нарушено требование безопасности к паролю — обычно Major (можно Critical, "
                                "если в проекте так принято для безопасности), но не Minor."}),
    bugreport("br-greeting", "Баг-репорт: приветствие",
              f"<p>На {REG} зарегистрируйся с корректными данными и сравни приветствие с требованиями. "
              "Оформи баг.</p>",
              {"title": "Регистрация: в приветствии после регистрации показывается email вместо имени",
               "steps": "1. Открыть страницу регистрации\n2. Заполнить: имя «Иван», фамилия «Петров», email "
                        "ivan@mail.ru, пароль Abcdefg1 и его подтверждение\n3. Отметить согласие с условиями\n"
                        "4. Нажать «Зарегестрироваться»",
               "expected": "Показывается «Добро пожаловать, Иван!» — с именем из поля «Имя»",
               "actual": "Показывается «Добро пожаловать, ivan@mail.ru!» — с email",
               "severity": "Minor", "environment": "Firefox 133, Windows 11, учебный стенд"},
              "Требование: «Добро пожаловать, &lt;Имя&gt;!». В шагах укажи, какое имя и какой email вводились, — "
              "тогда разница в результате очевидна.",
              {"title": [r"приветств|добро пожаловать", r"email|e-mail|почт|имя|имени"],
               "title_hint": "приветствие и что в нём не то (email вместо имени).",
               "steps": [r"им(я|ени)|иван", r"email|e-mail|почт|@", r"зарег"],
               "steps_hint": "какие имя и email вводились и нажатие кнопки регистрации.",
               "expected": [r"им(я|ени)|иван"], "expected_hint": "в приветствии — имя из поля «Имя».",
               "actual": [r"email|e-mail|почт|@"], "actual_hint": "в приветствии — email.",
               "severity": {"Minor", "Trivial"},
               "severity_hint": "регистрация работает, неверен только текст — Minor (или Trivial), не выше."}),
    bugreport("br-delete", "Баг-репорт: удаление из корзины",
              f"<p>На {SHOP} положи в корзину два разных товара и удали <b>второй</b>. Оформи баг.</p>",
              {"title": "Корзина: «Удалить» у второго товара удаляет первый товар",
               "steps": "1. Открыть стенд корзины\n2. Добавить в корзину «Клавиатура»\n3. Добавить в корзину «Мышь»\n"
                        "4. Нажать «Удалить» в строке «Мышь»",
               "expected": "Из корзины удаляется «Мышь», «Клавиатура» остаётся",
               "actual": "Удаляется «Клавиатура», «Мышь» остаётся в корзине",
               "severity": "Major", "environment": "Chrome 131, macOS 15, учебный стенд"},
              "Для воспроизведения нужны минимум два товара — назови их и укажи, у какого нажимаешь «Удалить».",
              {"title": [r"удал", r"друг|не т(от|ой|у)|перв|не выбран|вместо|чуж|соседн"],
               "title_hint": "удаление и что удаляется не тот товар.",
               "steps": [r"корзин", r"удал", r"клавиатур|мыш|наушник|коврик"],
               "steps_hint": "какие товары добавлены и у какого нажимается «Удалить».",
               "expected": [r"удал|исчез|остал|убира"], "expected_hint": "удаляется выбранный товар.",
               "actual": [r"удал|исчез|остал|убира"], "actual_hint": "что удаляется на самом деле.",
               "severity": {"Major", "Critical"},
               "severity_hint": "пользователь теряет не тот товар и может оформить неверный заказ — Major или "
                                "Critical, но не Minor."}),
    cases("tc-age", "Граничные значения: возраст",
          "<p>Поле «Возраст» в анкете: обязательное, принимает <b>целые числа от 18 до 65</b> включительно. "
          "Составь минимальный набор проверок: по строке «значение — результат», где результат — "
          "«принято» или «ошибка».</p>",
          "17 — ошибка\n18 — принято\n40 — принято\n65 — принято\n66 — ошибка\nпусто — ошибка\nabc — ошибка\n"
          "18.5 — ошибка",
          "Граничные значения: сами границы и соседи за ними (17, 18, 65, 66). Классы эквивалентности: одно значение "
          "изнутри, пустое поле, не число. Пустое значение пиши словом «пусто».",
          (18, 65)),
    table("tc-delivery", "Таблица решений: доставка",
          "<p>Доставка бесплатная, если сумма заказа <b>от 3000 ₽</b> или клиент — <b>VIP</b>; иначе 300 ₽. "
          "Составь полную таблицу решений: по строке на правило в формате «сумма; VIP; доставка», "
          "например <code>2999; нет; 300 ₽</code>.</p>",
          "3000; да; бесплатно\n3000; нет; бесплатно\n2999; да; бесплатно\n2999; нет; 300 ₽",
          "Два условия «да/нет» дают 2 × 2 = 4 правила. Для суммы возьми значения с двух сторон границы: 3000 и 2999."),
    session("explore-shop", "Исследовательская сессия: корзина",
            f"<p>Исследуй {SHOP} за <b>20 минут</b> (кнопка таймера ниже) и сравни поведение с требованиями на стенде. "
            "Записывай каждый найденный баг одной строкой — как заголовок баг-репорта. Для зачёта — минимум 4 бага "
            "из 6. Осторожно: не всё странное — баг, сверяйся с требованиями.</p>",
            "Товар «Нет в наличии» (Наушники) добавляется в корзину\n"
            "Сумма строки не округляется до копеек: 3 × 99,99 = 299.96999999999997 ₽\n"
            "Кнопка «−» уменьшает количество до 0 и ниже\n"
            "«Удалить» удаляет первый товар в корзине, а не выбранный\n"
            "Нет скидки 10% при сумме товаров ровно 5000 ₽\n"
            "Сортировка по цене не по возрастанию: цены сравниваются как строки",
            "Иди по требованиям стенда по одному и проверяй каждое на границах: ровно 5000 ₽, количество 1 и 10, "
            "товар без наличия, несколько товаров в корзине, дробные цены.",
            need=4, minutes=20),
)
