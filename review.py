"""Режим собеседования и повторение ошибок.

Собеседование — случайные вопросы из тестов обоих треков (Manual QA и «Теория AQA») без разборов
по ходу: ответы проверяются все разом в конце, итог — по темам, со ссылками на тест и на миссии,
где эту тему можно отработать руками. Практикумы со стендом (sandbox) в собеседование не берутся:
на их вопросы не ответить без открытого стенда.

Повторение — интервальное: вопрос теста или задание практикума, где ученик ошибся, возвращается
через INTERVALS[0] дней; верный ответ в срок переносит его на следующий интервал, после последнего
он считается выученным и уходит из списка, ошибка возвращает к первому интервалу.
Записи хранятся в review.json: ключ «q:<id вопроса>» или «t:<тест>:<id задания>».
"""

import random
from datetime import date, timedelta

from missions import MISSIONS_BY_SLUG
from qa_course import AQA_QUIZZES, QUIZZES, QUIZZES_BY_SLUG, TOPICS_BY_ID, answer_text, check_answer

INTERVALS = (1, 3, 7, 16)  # дни до следующего повторения: после ошибки, затем после каждого верного ответа

INTERVIEW_SIZES = (15, 20)
INTERVIEW_SECONDS_PER_QUESTION = 60
INTERVIEW_TRACKS = {"all": QUIZZES + AQA_QUIZZES, "qa": QUIZZES, "aqa": AQA_QUIZZES}

# Где отработать тему теста руками: миссии и практикумы (slug миссии или теста)
PRACTICE = {
    "bug-reports": ("bug-hunt-registration", "bug-hunt-shop", "bug-cart-total"),
    "test-design-basics": ("bug-boundary", "parametrize"),
    "test-design-advanced": ("parametrize", "bug-boundary"),
    "test-design-cases": ("bug-hunt-registration", "capstone-validation"),
    "web-basics": ("cookies", "local-storage"),
    "web-advanced": ("cookies", "local-storage", "storage-state"),
    "http": ("api-get-item", "api-crud", "mock-500"),
    "api-tools": ("api-get-item", "api-auth-token"),
    "api-testing": ("api-validation", "api-schema", "api-idempotency"),
    "devtools": ("devtools-practice", "wait-response", "count-requests"),
    "databases": ("sql", "db-registration"),
    "sql-theory": ("sql", "sql-advanced", "db-seed"),
    "regex": ("regex-lab",),
    "git": ("aqa-ci-lab",),
    "logs-linux": ("aqa-ci-lab",),
    "containers": ("aqa-ci-lab",),
    "mobile": ("mobile-viewport", "geolocation"),
    "l10n-a11y": ("a11y-assertions", "aria-snapshot"),
    "networks": ("slow-network", "offline-sw"),
    "security-perf": ("auth-header", "slow-network"),
    "architecture": ("api-crud", "websocket-mock"),
    "automation-basics": ("first-click", "fixtures", "page-object"),
    "interview-cases": ("bug-hunt-shop", "capstone-boundaries"),
    "aqa-strategy": ("page-object", "isolation", "capstone-pages"),
    "aqa-pytest-basics": ("fixtures", "markers", "parametrize"),
    "aqa-pytest-advanced": ("fixtures", "parametrize", "isolation"),
    "aqa-locators": ("by-label", "filter-has", "css-xpath"),
    "aqa-waits": ("wait-appear", "actionability", "fix-sleeps", "flaky-fix"),
    "aqa-architecture": ("page-object", "fixtures", "capstone-fixtures"),
    "aqa-api": ("api-crud", "api-schema", "api-test-data"),
    "aqa-ci": ("aqa-ci-lab", "trace-debug", "allure-steps"),
    "aqa-interview": ("actionability", "stale-elements", "isolation"),
}

# Вопрос → его тест: id вопроса уникален на весь сайт («<тест>-<номер>»)
QUESTION_QUIZ = {q.id: quiz for quiz in QUIZZES + AQA_QUIZZES for q in quiz.questions}
QUESTIONS_BY_ID = {q.id: q for quiz in QUIZZES + AQA_QUIZZES for q in quiz.questions}


def today() -> date:
    return date.today()


def public_question(question) -> dict:
    """Вопрос для страницы — без правильного ответа и объяснения."""
    quiz = QUESTION_QUIZ[question.id]
    return {"id": question.id, "kind": question.kind, "text": question.text, "options": list(question.options),
            "placeholder": question.placeholder, "quiz": quiz.title, "topic": TOPICS_BY_ID[quiz.topic].title}


def verdict(question, answer) -> dict:
    """Разбор ответа: верно ли, правильный ответ и объяснение."""
    return {
        "correct": check_answer(question, answer),
        "correct_ids": sorted(question.answer) if question.kind == "multi"
        else [question.answer] if question.kind == "single" else [],
        "answer": answer_text(question),
        "explanation": question.explanation,
    }


# ---------- собеседование ----------

def interview_pool(track: str) -> list:
    """Тесты, из которых берутся вопросы: с вопросами и без стенда."""
    return [q for q in INTERVIEW_TRACKS[track] if q.questions and not q.sandbox]


def pick_questions(track: str, count: int, rng: random.Random | None = None) -> list:
    """Случайные вопросы по кругу из случайно упорядоченных тестов: так в выборке как можно больше разных тем."""
    rng = rng or random.Random()
    pools = [rng.sample(q.questions, len(q.questions)) for q in interview_pool(track)]
    rng.shuffle(pools)
    picked = []
    while len(picked) < count and any(pools):
        for pool in pools:
            if pool and len(picked) < count:
                picked.append(pool.pop())
    rng.shuffle(picked)
    return picked


def practice_links(slug: str) -> list[dict]:
    links = []
    for target in PRACTICE.get(slug, ()):
        if target in MISSIONS_BY_SLUG:
            links.append({"kind": "mission", "slug": target, "title": MISSIONS_BY_SLUG[target].title})
        else:
            links.append({"kind": "quiz", "slug": target, "title": QUIZZES_BY_SLUG[target].title})
    return links


def grade_interview(answers: list[dict]) -> dict:
    """Итог собеседования. answers — [{"qid": ..., "answer": ...}], answer = None — без ответа."""
    items, by_quiz = [], {}
    for entry in answers:
        question = QUESTIONS_BY_ID[entry["qid"]]
        quiz = QUESTION_QUIZ[question.id]
        answered = entry.get("answer") is not None
        result = {**public_question(question), **verdict(question, entry.get("answer")),
                  "answered": answered, "your": entry.get("answer")}
        items.append(result)
        stats = by_quiz.setdefault(quiz.slug, {"slug": quiz.slug, "title": quiz.title,
                                               "topic": TOPICS_BY_ID[quiz.topic].title,
                                               "right": 0, "total": 0, "practice": practice_links(quiz.slug)})
        stats["total"] += 1
        stats["right"] += result["correct"]
    score = sum(i["correct"] for i in items)
    ratio = score / len(items) if items else 0
    weak = sorted((s for s in by_quiz.values() if s["right"] < s["total"]),
                  key=lambda s: (s["right"] / s["total"], -s["total"], s["title"]))
    if ratio >= 0.85:
        level = ("ready", "Готов к собеседованию: уверенный результат")
    elif ratio >= 0.65:
        level = ("almost", "Почти готов: подтяни темы ниже")
    else:
        level = ("weak", "Пока рано: начни с тем ниже")
    return {"score": score, "total": len(items), "level": level[0], "verdict": level[1],
            "items": items, "weak": weak, "strong": sorted(s["title"] for s in by_quiz.values()
                                                           if s["right"] == s["total"])}


# ---------- повторение ошибок ----------

def question_key(qid: str) -> str:
    return f"q:{qid}"


def task_key(slug: str, task_id: str) -> str:
    return f"t:{slug}:{task_id}"


def _due(stage: int, now: date) -> str:
    return (now + timedelta(days=INTERVALS[stage])).isoformat()


def add_mistake(data: dict, key: str, now: date | None = None) -> None:
    """Ошибка: запись появляется (или возвращается к первому интервалу) со сроком через INTERVALS[0] дней."""
    now = now or today()
    previous = data.get(key, {})
    data[key] = {"stage": 0, "due": _due(0, now), "added": previous.get("added", now.isoformat()),
                 "mistakes": previous.get("mistakes", 0) + 1}


def is_due(record: dict, now: date | None = None) -> bool:
    return record["due"] <= (now or today()).isoformat()


def record_answer(data: dict, key: str, correct: bool, now: date | None = None) -> dict | None:
    """Ответ на повторении. Верный — следующий интервал или «выучено» (запись удаляется), неверный — сначала.

    Возвращает запись после ответа, None — если выучено.
    """
    now = now or today()
    if not correct:
        add_mistake(data, key, now)
        return data[key]
    record = data[key]
    stage = record["stage"] + 1
    if stage >= len(INTERVALS):
        del data[key]
        return None
    record.update(stage=stage, due=_due(stage, now))
    return record


def describe(key: str) -> dict | None:
    """Что за запись (type): вопрос без ответа или задание практикума. None — такого больше нет на сайте."""
    kind, _, rest = key.partition(":")
    if kind == "q" and rest in QUESTIONS_BY_ID:
        return {"type": "question", "key": key, **public_question(QUESTIONS_BY_ID[rest])}
    if kind == "t":
        slug, _, task_id = rest.partition(":")
        quiz = QUIZZES_BY_SLUG.get(slug)
        task = next((t for t in quiz.tasks if t.id == task_id), None) if quiz else None
        if task:
            number = quiz.tasks.index(task) + 1
            return {"type": "task", "key": key, "slug": slug, "task_id": task_id, "number": number,
                    "title": task.title, "quiz": quiz.title, "topic": TOPICS_BY_ID[quiz.topic].title}
    return None


def overview(data: dict, now: date | None = None) -> dict:
    """Список повторения: что пора повторить сейчас и что ждёт своего срока."""
    now = now or today()
    due, later = [], []
    for key, record in sorted(data.items(), key=lambda kv: (kv[1]["due"], kv[0])):
        item = describe(key)
        if item is None:
            continue
        item.update(stage=record["stage"], due=record["due"], mistakes=record["mistakes"])
        (due if is_due(record, now) else later).append(item)
    return {"due": due, "later": later, "intervals": INTERVALS}
