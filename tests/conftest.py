import os
import re

import pytest

from missions import MISSIONS_BY_SLUG


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    # Эталонные решения не должны засчитывать миссии в прогресс
    return {**browser_context_args, "extra_http_headers": {"X-Lab-Reference": "1"}}


@pytest.fixture(autouse=True)
def isolated_review(tmp_path_factory, monkeypatch):
    """Ошибки, которые тесты делают нарочно через test_client, не попадают в review.json ученика."""
    import app
    monkeypatch.setattr(app, "REVIEW_FILE", tmp_path_factory.mktemp("review") / "review.json")


@pytest.fixture
def fresh_progress(page):
    """Страницы треков и практикумов — как у нового ученика.

    Прогресс на этом сайте у каждого свой: если в нём уже всё решено, на странице нет «Следующего задания»,
    и тест зависел бы от того, кто и что решал. Список решённого в ответе сервера подменяется пустым —
    сам прогресс тесты не меняют (заголовок X-Lab-Reference выше).
    """
    def handle(route):
        response = route.fetch()
        body = re.sub(r'"solved": \[[^\]]*\]', '"solved": []', response.text())
        route.fulfill(response=response, body=body)

    page.route(re.compile(r"/qa/[\w-]+$"), handle)
    return page


def pytest_collection_modifyitems(config, items):
    """Эталонные тесты миссий «найди баг» падают на странице с багом — так и задумано.

    В обычном прогоне они помечаются как xfail. Не strict: у параметризованных тестов
    на баг падают не все случаи (граница снизу работает правильно). Что тест
    действительно ловит баг, проверяет verify.py (LAB_VERIFY=1 снимает пометку).
    """
    if os.environ.get("LAB_VERIFY"):
        return
    for item in items:
        slug = getattr(item, "originalname", item.name).removeprefix("test_").replace("_", "-")
        mission = MISSIONS_BY_SLUG.get(slug)
        if mission and mission.kind == "bug":
            item.add_marker(pytest.mark.xfail(reason="тест находит баг в песочнице"))
