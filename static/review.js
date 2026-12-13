// Повторение ошибок: вопросы, у которых наступил срок, отвечаются прямо на странице.
// Проверка — на сервере (/api/review/answer), он же переносит вопрос на следующий интервал.
// Тексты вопросов и объяснений — наш контент (HTML); ввод пользователя — только через textContent.
(function () {
  const dataNode = document.getElementById('review-data');
  if (!dataNode) return;
  const byKey = Object.fromEntries(JSON.parse(dataNode.textContent).map(q => [q.key, q]));

  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === 'html') node.innerHTML = v;
      else if (k === 'text') node.textContent = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    });
    children.flat().forEach(c => c && node.appendChild(c));
    return node;
  }

  function shuffled(items) {
    const a = items.slice();
    for (let i = a.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  function readAnswer(q, form) {
    if (q.kind === 'text') {
      const value = form.querySelector('input').value.trim();
      return value ? value : null;
    }
    const checked = [...form.querySelectorAll('input:checked')].map(i => Number(i.value));
    if (!checked.length) return null;
    return q.kind === 'single' ? checked[0] : checked;
  }

  const dateText = iso => new Date(`${iso}T00:00:00`).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' });

  document.querySelectorAll('.review-item').forEach(item => {
    const q = byKey[item.dataset.key];
    const box = item.querySelector('.review-question');
    if (!q || !box) return;
    const form = h('form', { class: 'quiz-form' });
    if (q.kind === 'text') {
      form.appendChild(h('input', { type: 'text', name: 'answer', 'aria-label': 'Ответ',
        placeholder: q.placeholder || 'Твой ответ', autocomplete: 'off', class: 'quiz-input' }));
    } else {
      const type = q.kind === 'single' ? 'radio' : 'checkbox';
      const list = h('div', { class: 'quiz-options' });
      shuffled(q.options.map((text, id) => ({ text, id }))).forEach(o => {
        list.appendChild(h('label', { class: 'quiz-option', 'data-id': o.id },
          h('input', { type, name: `answer-${q.key}`, value: o.id }), h('span', { html: o.text })));
      });
      form.appendChild(list);
    }
    const submit = h('button', { type: 'submit', class: 'btn-primary', text: 'Ответить' });
    const error = h('p', { class: 'warn-mark', role: 'alert' });
    form.append(h('div', { class: 'row-gap' }, submit), error);
    form.addEventListener('submit', async e => {
      e.preventDefault();
      const answer = readAnswer(q, form);
      if (answer === null) { error.textContent = 'Сначала дай ответ'; return; }
      error.textContent = '';
      submit.disabled = true;
      const r = await fetch('/api/review/answer', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: q.key, answer }),
      });
      if (!r.ok) { error.textContent = 'Не удалось проверить ответ, обнови страницу'; submit.disabled = false; return; }
      const res = await r.json();
      form.querySelectorAll('input, button').forEach(i => { i.disabled = true; });
      form.querySelectorAll('.quiz-option').forEach(label => {
        const id = Number(label.dataset.id);
        if (res.correct_ids.includes(id)) label.classList.add('opt-correct');
        else if (label.querySelector('input').checked) label.classList.add('opt-wrong');
      });
      const next = res.learned ? 'Выучено 🎉 — вопрос уходит из повторения.'
        : res.due ? `Следующее повторение — ${dateText(res.due)}.` : '';
      item.appendChild(h('div', { class: `quiz-feedback ${res.correct ? 'ok' : 'fail'}` },
        h('p', { class: 'quiz-verdict', text: res.correct ? '✅ Верно' : '❌ Неверно' }),
        res.correct ? null : h('p', {}, h('b', { text: 'Правильный ответ: ' }), h('span', { html: res.answer })),
        h('div', { class: 'prose', html: res.explanation }),
        h('p', { class: 'muted review-next', text: next })));
    });
    box.append(h('div', { class: 'quiz-text', html: q.text }), form);
  });
})();
