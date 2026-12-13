"""Трек «Теория AQA»: банк вопросов по автоматизации на движке Manual QA —
целостность, проверка каждого ответа на сервере, страница трека и навигация внутри трека."""

from playwright.sync_api import Page, expect

from app import create_app
from qa_course import AQA_QUIZZES, QUIZZES, QUIZZES_BY_SLUG, TOPICS_BY_ID
from qa_theory import THEORY
from tests.test_qa import LEVELS, answer_quiz, plain


def test_aqa_bank_is_consistent():
    all_ids = [q.id for quiz in QUIZZES + AQA_QUIZZES for q in quiz.questions]
    assert len(all_ids) == len(set(all_ids)), "id вопросов уникальны во всех треках"
    assert not {q.slug for q in QUIZZES} & {q.slug for q in AQA_QUIZZES}
    levels = [LEVELS.index(quiz.level) for quiz in AQA_QUIZZES]
    assert levels == sorted(levels), "трек должен идти от простых тестов к сложным"
    for quiz in AQA_QUIZZES:
        assert quiz.topic in TOPICS_BY_ID and quiz.topic.startswith("aqa-"), quiz.slug
        if quiz.tasks:  # практикумы с кодом — задания вместо вопросов (tests/test_aqa_labs.py)
            assert quiz.lab in ("python", "ci") and not quiz.questions, quiz.slug
            continue
        assert quiz.size >= 8, quiz.slug
        assert QUIZZES_BY_SLUG[quiz.slug] is quiz
        for q in quiz.questions:
            assert q.explanation.strip(), q.id
            if q.kind == "single":
                assert 0 <= q.answer < len(q.options) and len(q.options) >= 3, q.id
            elif q.kind == "multi":
                assert q.answer and all(0 <= i < len(q.options) for i in q.answer), q.id
                assert len(q.answer) < len(q.options), f"{q.id}: в multi должны быть и неверные варианты"
            else:
                assert q.kind == "text" and q.answer and not q.options, q.id
            assert len({plain(o) for o in q.options}) == len(q.options), f"{q.id}: повторяются варианты"


def test_aqa_check_grades_every_question_and_has_theory():
    client = create_app().test_client()
    for quiz in AQA_QUIZZES:
        assert "<h3>" in THEORY[quiz.slug], quiz.slug
        assert client.get(f"/api/qa/{quiz.slug}/theory").get_json()["html"] == THEORY[quiz.slug]
        for q in quiz.questions:
            if q.kind == "single":
                right, wrong = q.answer, (q.answer + 1) % len(q.options)
            elif q.kind == "multi":
                right = sorted(q.answer)
                wrong = sorted(set(range(len(q.options))) - set(q.answer))[:1] + right
            else:
                right, wrong = f"  {q.answer[0].upper()} ", "совсем не то"
            ok = client.post(f"/api/qa/{quiz.slug}/check", json={"qid": q.id, "answer": right}).get_json()
            bad = client.post(f"/api/qa/{quiz.slug}/check", json={"qid": q.id, "answer": wrong}).get_json()
            assert ok["correct"] and not bad["correct"], q.id


def test_aqa_pages_render_within_track():
    client = create_app().test_client()
    body = client.get("/aqa").get_data(as_text=True)
    assert "<h1>Теория AQA</h1>" in body
    assert all(f'/qa/{q.slug}"' in body for q in AQA_QUIZZES)
    assert not any(f'/qa/{q.slug}"' in body for q in QUIZZES), "тесты Manual QA не попадают в трек AQA"

    for i, quiz in enumerate(AQA_QUIZZES):
        page = client.get(f"/qa/{quiz.slug}").get_data(as_text=True)
        assert "explanation" not in page and '"answer"' not in page, quiz.slug
        assert f'<a href="/aqa">Теория AQA</a>' in page
        assert f"тест {i + 1} из {len(AQA_QUIZZES)}" in page
        nxt = AQA_QUIZZES[i + 1] if i + 1 < len(AQA_QUIZZES) else None
        assert (f'/qa/{nxt.slug}"' in page) if nxt else ("→</a>" not in page), quiz.slug

    # Manual QA не изменился: свои крошки, своя нумерация, последний тест не ведёт в AQA
    last = client.get(f"/qa/{QUIZZES[-1].slug}").get_data(as_text=True)
    assert '<a href="/qa">Manual QA</a>' in last and f"из {len(QUIZZES)}" in last
    assert "/qa/aqa-" not in last
    assert "/qa/aqa-" not in client.get("/qa").get_data(as_text=True)


def test_aqa_home_card():
    body = create_app().test_client().get("/").get_data(as_text=True)
    assert 'href="/aqa"' in body
    assert f"{len(AQA_QUIZZES)} тестов" in body and f"{len(QUIZZES)} тестов" in body


def test_aqa_quiz_in_browser(page: Page):
    quiz = AQA_QUIZZES[0]
    page.goto("/aqa")
    page.get_by_role("link", name=quiz.title).first.click()
    expect(page).to_have_url(f"/qa/{quiz.slug}")
    answer_quiz(page, quiz.slug)
    n = len(quiz.questions)
    expect(page.locator(".quiz-score")).to_have_text(f"Результат: {n} из {n}")
    theory = page.get_by_role("dialog", name=f"📖 Теория: {quiz.title}")
    expect(theory).to_be_visible()
    theory.get_by_role("button", name="Понятно").click()
    page.get_by_role("link", name="← Все тесты трека").click()
    expect(page).to_have_url("/aqa")
