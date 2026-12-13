import re, pytest

from playwright.sync_api import Page, expect

@pytest.mark.smoke
def test_markers(page: Page):
    page.goto("/play/markers")
    
    # TODO: твой код здесь
    page.get_by_role('button', name='Проверить').click()
    expect(page.get_by_role('table').filter(has_text='API').get_by_role('cell', name='OK')).to_be_visible(timeout=5000)
    expect(page.get_by_role('table').filter(has_text='База данных').get_by_role('cell', name='OK')).to_be_visible(timeout=5000)
    expect(page.get_by_role('table').filter(has_text='Очередь задач').get_by_role('cell', name='OK')).to_be_visible(timeout=5000)
    expect(page.get_by_test_id("mission-status")).to_have_attribute("data-status", "success")
