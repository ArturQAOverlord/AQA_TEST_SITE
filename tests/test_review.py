"""Режим собеседования и повторение ошибок (review.py).

Выборка вопросов разнообразна и без ответов; итог проверяется на сервере и делится на темы со ссылками на
существующие тесты и миссии; интервалы повторения 1 → 3 → 7 → 16 дней, ошибка — сначала; ошибки из
тестов, практикумов и собеседования попадают в повторение, а запросы эталонных тестов — нет.
Свой review.json у каждого теста (фикстура isolated_review в conftest.py)."""

import random
import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect

import app as lab
import review
from missions import MISSIONS_BY_SLUG
from qa_course import AQA_QUIZZES, QUIZZES, QUIZZES_BY_SLUG

REFERENCE = {"X-Lab-Reference": "1"}
TODAY = date(2026, 12, 13)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(lab, "QA_PROGRESS_FILE", tmp_path / "qa_progress.json")
    monkeypatch.setattr(review, "today", lambda: TODAY)
    return lab.create_app().test_client()


def stored():
    return lab.read_json(lab.REVIEW_FILE)


def wrong_answer(question):
    if question.kind == "single":
        return (question.answer + 1) % len(question.options)
    if question.kind == "multi":
        return [i for i in range(len(question.options)) if i not in question.answer]
    return "заведомо неверный ответ"


def right_answer(question):
    if question.kind == "multi":
        return sorted(question.answer)
    return question.answer if question.kind == "single" else question.answer[0]


# ---------- собеседование ----------

def test_practice_links_point_to_existing_pages():
    for slug, targets in review.PRACTICE.items():
        assert slug in QUIZZES_BY_SLUG, slug
        for target in targets:
            assert target in MISSIONS_BY_SLUG or target in QUIZZES_BY_SLUG, (slug, target)


def test_pool_skips_labs_and_sandboxes():
    pool = review.interview_pool("all")
    assert pool and all(q.questions and not q.sandbox for q in pool)
    assert {q.slug for q in review.interview_pool("aqa")} <= {q.slug for q in AQA_QUIZZES}
    assert {q.slug for q in review.interview_pool("qa")} <= {q.slug for q in QUIZZES}


@pytest.mark.parametrize("count", review.INTERVIEW_SIZES)
def test_pick_is_varied(count):
    picked = review.pick_questions("all", count, random.Random(1))
    assert len(picked) == count == len({q.id for q in picked})
    # По кругу из тестов: тем столько же, сколько вопросов (тестов в пуле больше 20)
    assert len({review.QUESTION_QUIZ[q.id].slug for q in picked}) == count


def test_questions_endpoint_hides_answers(client):
    data = client.get("/api/interview/questions?track=aqa&count=15").get_json()
    assert len(data["questions"]) == 15 and data["seconds"] == 15 * review.INTERVIEW_SECONDS_PER_QUESTION
    for q in data["questions"]:
        assert set(q) == {"id", "kind", "text", "options", "placeholder", "quiz", "topic"}
        assert review.QUESTION_QUIZ[q["id"]] in AQA_QUIZZES
    assert client.get("/api/interview/questions?track=all&count=7").status_code == 400
    assert client.get("/api/interview/questions?track=nope&count=15").status_code == 400


def test_finish_grades_and_groups_weak_topics(client):
    picked = review.pick_questions("all", 15, random.Random(7))
    wrong = picked[:4]
    answers = [{"qid": q.id, "answer": wrong_answer(q) if q in wrong[:3] else None if q is wrong[3] else right_answer(q)}
               for q in picked]
    res = client.post("/api/interview/finish", json={"answers": answers}).get_json()
    assert (res["score"], res["total"], res["level"]) == (11, 15, "almost")
    assert [i["id"] for i in res["items"]] == [q.id for q in picked]
    skipped = next(i for i in res["items"] if i["id"] == wrong[3].id)
    assert not skipped["answered"] and not skipped["correct"] and skipped["explanation"]
    assert {w["slug"] for w in res["weak"]} == {review.QUESTION_QUIZ[q.id].slug for q in wrong}
    assert all(w["right"] < w["total"] for w in res["weak"])
    # Все ошибки, и пропущенный вопрос тоже, — в повторение на завтра
    assert {k: v["due"] for k, v in stored().items()} == {
        review.question_key(q.id): (TODAY + timedelta(days=1)).isoformat() for q in wrong}


def test_finish_levels(client):
    picked = review.pick_questions("all", 20, random.Random(3))
    perfect = [{"qid": q.id, "answer": right_answer(q)} for q in picked]
    res = client.post("/api/interview/finish", json={"answers": perfect}, headers=REFERENCE).get_json()
    assert (res["score"], res["level"], res["weak"]) == (20, "ready", [])
    blank = [{"qid": q.id, "answer": None} for q in picked]
    assert client.post("/api/interview/finish", json={"answers": blank}, headers=REFERENCE).get_json()["level"] == "weak"
    assert stored() == {}  # эталонные запросы не трогают повторение


@pytest.mark.parametrize("body", [
    {}, {"answers": []}, {"answers": "x"}, {"answers": [{"qid": "nope", "answer": 1}]},
    {"answers": [{"qid": "qa-basics-1", "answer": 1}, {"qid": "qa-basics-1", "answer": 1}]},
    {"answers": [{"qid": "qa-basics-1", "answer": {"x": 1}}]},
    {"answers": [{"qid": "qa-basics-1", "answer": "x" * 600}]},
])
def test_finish_rejects_bad_input(client, body):
    assert client.post("/api/interview/finish", json=body).status_code == 400


# ---------- интервалы ----------

def test_intervals_schedule():
    data, key = {}, "q:qa-basics-1"
    review.add_mistake(data, key, TODAY)
    assert data[key] == {"stage": 0, "due": "2026-12-14", "added": "2026-12-13", "mistakes": 1}
    day = TODAY
    for interval in review.INTERVALS[1:]:
        day += timedelta(days=1)
        record = review.record_answer(data, key, True, day)
        assert record["due"] == (day + timedelta(days=interval)).isoformat()
    assert review.record_answer(data, key, True, day) is None and key not in data  # выучено

    review.add_mistake(data, key, TODAY)
    review.record_answer(data, key, True, TODAY)
    record = review.record_answer(data, key, False, TODAY)
    assert (record["stage"], record["due"], record["mistakes"]) == (0, "2026-12-14", 2)


def test_overview_splits_due_and_later():
    data = {}
    review.add_mistake(data, "q:qa-basics-1", TODAY - timedelta(days=2))
    review.add_mistake(data, "t:sql:where-city", TODAY)
    review.add_mistake(data, "q:removed-question", TODAY - timedelta(days=5))  # такого вопроса больше нет
    view = review.overview(data, TODAY)
    assert [i["key"] for i in view["due"]] == ["q:qa-basics-1"]
    assert view["due"][0]["type"] == "question" and "answer" not in view["due"][0]
    task = view["later"][0]
    assert (task["type"], task["slug"], task["task_id"], task["number"]) == ("task", "sql", "where-city", 3)


# ---------- ошибки из тестов и практикумов ----------

def test_quiz_mistake_goes_to_review(client):
    question = QUIZZES_BY_SLUG["qa-basics"].questions[0]
    url = "/api/qa/qa-basics/check"
    client.post(url, json={"qid": question.id, "answer": right_answer(question)})
    assert stored() == {}
    client.post(url, json={"qid": question.id, "answer": wrong_answer(question)}, headers=REFERENCE)
    assert stored() == {}
    client.post(url, json={"qid": question.id, "answer": wrong_answer(question)})
    assert stored()[review.question_key(question.id)]["due"] == "2026-12-14"


def test_lab_task_mistake_and_due_solution(client, monkeypatch):
    key = review.task_key("sql", "where-city")
    task = next(t for t in QUIZZES_BY_SLUG["sql"].tasks if t.id == "where-city")
    client.post("/api/sql/sql/where-city/check", json={"sql": "SELECT 1"})
    assert stored()[key]["stage"] == 0
    client.post("/api/sql/sql/where-city/check", json={"sql": task.solution})
    assert stored()[key]["stage"] == 0  # решено, но срок повторения ещё не наступил
    monkeypatch.setattr(review, "today", lambda: TODAY + timedelta(days=1))
    client.post("/api/sql/sql/where-city/check", json={"sql": task.solution})
    assert stored()[key] | {"added": None} == {"stage": 1, "due": "2026-12-17", "added": None, "mistakes": 1}


def test_regex_mistake_goes_to_review(client):
    task = QUIZZES_BY_SLUG["regex-lab"].tasks[0]
    client.post(f"/api/regex/regex-lab/{task.id}/check", json={"pattern": "zzz"})
    assert review.task_key("regex-lab", task.id) in stored()


# ---------- страница повторения и ответы ----------

def test_review_answer_flow(client, monkeypatch):
    question = QUIZZES_BY_SLUG["http"].questions[0]
    key = review.question_key(question.id)
    client.post("/api/qa/http/check", json={"qid": question.id, "answer": wrong_answer(question)})
    page = client.get("/review").get_data(as_text=True)
    assert "Ждут своего срока" in page and "Пора повторить" not in page
    assert client.post("/api/review/answer", json={"key": key, "answer": 0}).status_code == 409

    monkeypatch.setattr(review, "today", lambda: TODAY + timedelta(days=1))
    page = client.get("/review").get_data(as_text=True)
    assert "Пора повторить" in page and 'class="nav-badge"' in page
    assert question.explanation not in page  # объяснение только после ответа
    res = client.post("/api/review/answer", json={"key": key, "answer": right_answer(question)}).get_json()
    assert res["correct"] and not res["learned"] and res["due"] == "2026-12-17" and res["explanation"]
    assert client.post("/api/review/answer", json={"key": key, "answer": 0}).status_code == 409
    assert client.post("/api/review/answer", json={"key": "t:sql:where-city"}).status_code == 404
    assert client.post("/api/review/answer", json={"key": "q:nope"}).status_code == 404


def test_progress_reset_clears_review(client, monkeypatch, tmp_path):
    monkeypatch.setattr(lab, "PROGRESS_FILE", tmp_path / "progress.json")
    monkeypatch.setattr(lab, "VERIFIED_FILE", tmp_path / "verified.json")
    question = QUIZZES_BY_SLUG["http"].questions[0]
    client.post("/api/qa/http/check", json={"qid": question.id, "answer": wrong_answer(question)})
    assert stored()
    client.delete("/api/progress")
    assert stored() == {}


def test_pages_render(client):
    assert "Повторять пока нечего" in client.get("/review").get_data(as_text=True)
    page = client.get("/interview").get_data(as_text=True)
    assert "Начать собеседование" in page and "20 вопросов · 20 минут" in page
    home = client.get("/").get_data(as_text=True)
    assert 'id="interview-card"' in home and 'id="review-card"' in home


# ---------- в браузере ----------

def test_interview_in_browser(page: Page):
    page.clock.install()
    page.goto("/interview")
    page.get_by_label("Теория AQA").check()
    page.get_by_role("button", name="Начать собеседование").click()
    expect(page.get_by_text("Вопрос 1 из 15")).to_be_visible()
    expect(page.locator("#interview-timer")).to_have_text("⏱ 15:00")
    page.get_by_role("button", name="Ответить").click()
    expect(page.get_by_role("alert")).to_have_text("Дай ответ или пропусти вопрос")
    page.get_by_role("button", name="Пропустить").click()
    expect(page.get_by_text("Вопрос 2 из 15")).to_be_visible()
    # Разборов по ходу нет
    expect(page.locator(".quiz-feedback")).to_have_count(0)
    page.clock.run_for("15:01")  # время вышло — итог сам
    expect(page.get_by_text("⏱ Время вышло")).to_be_visible()
    expect(page.locator("#interview-score")).to_have_text("Результат: 0 из 15")
    expect(page.locator("#interview-verdict")).to_have_text("Пока рано: начни с тем ниже")
    expect(page.locator(".interview-weak > li").first.get_by_role("link").first).to_have_attribute("href", re.compile(r"^/qa/aqa-"))
    expect(page.locator(".quiz-mistakes > li")).to_have_count(15)


def test_review_page_in_browser(page: Page):
    page.route("**/review", lambda route: route.fulfill(response=route.fetch(), body=fake_review_page()))
    page.goto("/review")
    item = page.locator(".review-item").first
    expect(item.locator(".quiz-option")).to_have_count(len(QUIZZES_BY_SLUG["http"].questions[0].options))
    expect(item.get_by_role("link")).to_have_count(0)
    expect(page.locator(".review-item").nth(1).get_by_role("link", name="Решить снова →")).to_have_attribute(
        "href", "/qa/sql#where-city")


def fake_review_page():
    """Страница повторения с вопросом и заданием к сроку — не трогая review.json на сайте."""
    data = {}
    review.add_mistake(data, review.question_key(QUIZZES_BY_SLUG["http"].questions[0].id), TODAY)
    review.add_mistake(data, review.task_key("sql", "where-city"), TODAY)
    app = lab.create_app()
    with app.test_request_context("/review"):
        from flask import render_template
        return render_template("qa/review.html", **review.overview(data, TODAY + timedelta(days=1)))


def test_lab_deep_link(page: Page):
    page.goto("/qa/sql#where-city")
    expect(page.locator("#sql-task h2")).to_have_text(
        next(t for t in QUIZZES_BY_SLUG["sql"].tasks if t.id == "where-city").title)
