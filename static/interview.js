// Режим собеседования: случайные вопросы, общий таймер, ответы проверяются все разом в конце.
// Тексты вопросов, вариантов и объяснений — наш контент (выводятся как HTML);
// всё, что ввёл пользователь, — только через textContent.
(function () {
  const root = document.getElementById('interview');
  const setup = document.getElementById('interview-setup');
  if (!root || !setup) return;
  let questions = [], answers = [], idx = 0, deadline = 0, timer = null, finished = false;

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

  const clock = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  const secondsLeft = () => Math.max(0, Math.ceil((deadline - Date.now()) / 1000));

  setup.addEventListener('submit', async e => {
    e.preventDefault();
    const form = new FormData(setup);
    const params = new URLSearchParams({ track: form.get('track'), count: form.get('count') });
    const r = await fetch(`/api/interview/questions?${params}`);
    if (!r.ok) { document.getElementById('interview-error').textContent = 'Не удалось получить вопросы'; return; }
    const data = await r.json();
    questions = data.questions;
    answers = questions.map(q => ({ qid: q.id, answer: null }));
    idx = 0; finished = false;
    deadline = Date.now() + data.seconds * 1000;
    timer = setInterval(tick, 1000);
    renderQuestion();
  });

  function tick() {
    const el = document.getElementById('interview-timer');
    const left = secondsLeft();
    if (el) {
      el.textContent = `⏱ ${clock(left)}`;
      el.classList.toggle('warn-mark', left <= 60);
    }
    if (left === 0) finish(true);
  }

  function renderQuestion() {
    const q = questions[idx];
    const form = h('form', { class: 'quiz-form' });
    const hint = h('p', { class: 'muted quiz-hint' });
    if (q.kind === 'text') {
      form.appendChild(h('input', { type: 'text', name: 'answer', 'aria-label': 'Ответ',
        placeholder: q.placeholder || 'Твой ответ', autocomplete: 'off', class: 'quiz-input' }));
    } else {
      const type = q.kind === 'single' ? 'radio' : 'checkbox';
      hint.textContent = q.kind === 'multi' ? 'Выбери все подходящие варианты' : 'Выбери один вариант';
      const list = h('div', { class: 'quiz-options' });
      shuffled(q.options.map((text, id) => ({ text, id }))).forEach(o => {
        list.appendChild(h('label', { class: 'quiz-option' },
          h('input', { type, name: 'answer', value: o.id }), h('span', { html: o.text })));
      });
      form.appendChild(list);
    }
    const error = h('p', { class: 'warn-mark', role: 'alert' });
    const last = idx === questions.length - 1;
    form.append(h('div', { class: 'row-gap' },
      h('button', { type: 'submit', class: 'btn-primary', text: last ? 'Ответить и завершить' : 'Ответить' }),
      h('button', { type: 'button', class: 'btn-ghost', text: 'Пропустить', onclick: () => next() })), error);
    form.addEventListener('submit', e => {
      e.preventDefault();
      const answer = readAnswer(q, form);
      if (answer === null) { error.textContent = 'Дай ответ или пропусти вопрос'; return; }
      answers[idx].answer = answer;
      next();
    });

    root.replaceChildren(
      h('div', { class: 'quiz-progress interview-head' },
        h('span', { class: 'muted', text: `Вопрос ${idx + 1} из ${questions.length}` }),
        h('span', { id: 'interview-timer', class: 'interview-timer', 'aria-label': 'Осталось времени',
          text: `⏱ ${clock(secondsLeft())}` }),
        h('div', { class: 'progress-bar small' },
          h('div', { class: 'progress-fill', style: `width: ${idx / questions.length * 100}%` }))),
      h('p', { class: 'muted interview-topic', text: `Тема: ${q.topic}` }),
      h('div', { class: 'quiz-text', html: q.text }), hint, form);
    const first = form.querySelector('input');
    if (first && q.kind === 'text') first.focus();
  }

  function next() {
    if (idx === questions.length - 1) finish(false);
    else { idx++; renderQuestion(); }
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

  function yourAnswerNode(item) {
    if (!item.answered) return h('span', { class: 'muted', text: 'нет ответа' });
    if (item.kind === 'text') return h('span', { text: item.your });
    const ids = Array.isArray(item.your) ? item.your : [item.your];
    return h('span', { html: ids.map(id => item.options[id]).join('; ') });
  }

  function practiceLink(p) {
    const href = p.kind === 'mission' ? `/missions/${p.slug}` : `/qa/${p.slug}`;
    return h('a', { href, text: (p.kind === 'mission' ? '🎯 ' : '🧪 ') + p.title });
  }

  async function finish(timeout) {
    if (finished) return;
    finished = true;
    clearInterval(timer);
    root.replaceChildren(h('p', { class: 'muted', text: 'Проверяю ответы…' }));
    const r = await fetch('/api/interview/finish', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answers }),
    });
    if (!r.ok) { root.replaceChildren(h('p', { class: 'warn-mark', text: 'Не удалось проверить ответы' })); return; }
    const res = await r.json();

    const weak = h('ul', { class: 'interview-weak' }, res.weak.map(w => h('li', {},
      h('div', {}, h('a', { href: `/qa/${w.slug}`, text: w.title }),
        h('span', { class: 'muted', text: ` · ${w.topic} · верно ${w.right} из ${w.total}` })),
      w.practice.length ? h('div', { class: 'interview-practice' },
        h('span', { class: 'muted', text: 'Отработать: ' }),
        w.practice.flatMap((p, i) => i ? [document.createTextNode(' · '), practiceLink(p)] : [practiceLink(p)])) : null)));

    const items = h('ol', { class: 'quiz-mistakes' }, res.items.map(item => h('li', {
      class: item.correct ? 'interview-ok' : 'interview-fail' },
      h('p', { class: 'quiz-verdict', text: `${item.correct ? '✅ Верно' : '❌ Неверно'} · ${item.quiz}` }),
      h('div', { class: 'quiz-text', html: item.text }),
      h('p', {}, h('b', { text: 'Твой ответ: ' }), yourAnswerNode(item)),
      item.correct ? null : h('p', {}, h('b', { text: 'Правильный: ' }), h('span', { html: item.answer })),
      h('div', { class: 'prose muted', html: item.explanation }))));

    const mistakes = res.total - res.score;
    root.replaceChildren(...[
      timeout ? h('p', { class: 'warn-mark', text: '⏱ Время вышло' }) : null,
      h('h2', { class: 'quiz-score', id: 'interview-score', text: `Результат: ${res.score} из ${res.total}` }),
      h('p', { class: res.level === 'ready' ? 'done-mark' : 'warn-mark', id: 'interview-verdict', text: res.verdict }),
      res.weak.length ? h('h3', { text: 'Слабые темы' }) : h('p', { text: 'Слабых тем нет — ни одной ошибки!' }),
      res.weak.length ? weak : null,
      res.strong.length ? h('p', { class: 'muted', text: `Без ошибок: ${res.strong.join(', ')}` }) : null,
      mistakes ? h('p', {}, h('span', { text: `Ошибки (${mistakes}) добавлены в ` }),
        h('a', { href: '/review', text: 'повторение' }), h('span', { text: ': они вернутся завтра.' })) : null,
      h('div', { class: 'row-gap' },
        h('button', { type: 'button', class: 'btn-primary', text: 'Новое собеседование',
          onclick: () => { root.replaceChildren(setup); } })),
      h('h3', { text: 'Разбор всех ответов' }),
      items,
    ].filter(Boolean));
    root.scrollIntoView({ block: 'start' });
  }
})();
