import re

from playwright.sync_api import Page, expect


def test_bug_cart_total(page: Page):
    price = 300
    page.goto("/play/bug-cart-total")
    checker = page.get_by_test_id('total')
    count = page.get_by_role('spinbutton', name='Количество')
    count.fill('0')
    expect(checker).to_have_text('Итого: 0 ₽')
    count.fill('1')
    expect(checker).to_have_text('Итого: 300 ₽')
    count.fill('9')
    expect(checker).to_have_text('Итого: 2700 ₽')
    count.fill('10')
    expect(checker).to_have_text(f'Итого: {round(((price*10)/100)*85)} ₽')
    count.fill('11')
    expect(checker).to_have_text(f'Итого: {round(((price*11)/100)*85)} ₽')
    # TODO: проверь поведение страницы по спецификации из задания.
    # На текущей версии страницы этот тест должен УПАСТЬ — значит, баг найден.
    # Убедиться, что тест падает именно из-за бага: python verify.py bug-cart-total
