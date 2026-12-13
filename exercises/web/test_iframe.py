import re

from playwright.sync_api import Page, expect


def test_iframe(page: Page):
    page.goto("/play/iframe")

    # TODO: твой код здесь
    page.frame_locator('iframe[title="Подписка на рассылку"]').get_by_role('textbox', name='Ваш email',exact=True).fill('student@aqa.lab')
    page.frame_locator('iframe[title="Подписка на рассылку"]').get_by_role('button', name='Подписаться', exact=True).and_(page.locator('.primary')).click()
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
