// Практикумы с вводом ответа (Python, CI, Git, Postman, Linux, ручное тестирование): задание, редактор, строка
// или форма ответа, проверка на сервере.
// Тексты заданий и подсказок — наш контент (HTML); ответ ученика, лог и всё, что вернул сервер, — через textContent.
(function () {
  const data = JSON.parse(document.getElementById('code-data').textContent);
  const { slug, tasks } = data;
  const solved = new Set(data.solved);
  const need = Math.ceil(data.pass_ratio * tasks.length);
  const $ = id => document.getElementById(id);
  const area = $('code-answer'), line = $('code-line'), material = $('code-material');
  const taskBox = $('code-task'), nav = $('code-tasks'), verdictBox = $('code-verdict');
  const checkBtn = $('code-check'), progress = $('code-progress');
  // Ссылка /qa/<практикум>#<id задания> (со страницы «Повторение») открывает это задание
  const linked = tasks.findIndex(t => t.id === decodeURIComponent(location.hash.slice(1)));
  let current = linked >= 0 ? linked : Math.max(0, tasks.findIndex(t => !solved.has(t.id)));
  let theory = null;

  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (k === 'html') node.innerHTML = v;
      else if (k === 'text') node.textContent = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else if (v != null) node.setAttribute(k, v);  // null — атрибут не ставится
    });
    children.flat().forEach(c => c && node.appendChild(c));
    return node;
  }
  const errorBox = text => h('pre', { class: 'sql-error', role: 'alert', text });
  const formBox = $('code-form');
  // Форма (баг-репорт) ведёт себя как поле ввода: value отдаёт и принимает JSON {поле: значение}
  const formInput = {
    get value() {
      const data = {};
      formBox.querySelectorAll('[name]').forEach(el => { data[el.name] = el.value; });
      return JSON.stringify(data);
    },
    set value(json) {
      let data = {};
      try { data = JSON.parse(json || '{}') || {}; } catch { data = {}; }
      formBox.querySelectorAll('[name]').forEach(el => { el.value = data[el.name] ?? ''; });
    },
    focus() { const first = formBox.querySelector('[name]'); if (first) first.focus(); },
  };
  const input = () => ({ line, form: formInput }[tasks[current].input] || area);
  const isEmpty = () => (tasks[current].input === 'form'
    ? [...formBox.querySelectorAll('[name]')].every(el => !el.value.trim()) : !input().value.trim());

  function buildForm(task) {
    formBox.replaceChildren(...task.form.map(f => {
      const id = `form-${f.name}`;
      const control = f.kind === 'textarea' ? h('textarea', { rows: f.name === 'steps' ? 6 : 2 })
        : f.kind === 'select' ? h('select', {}, f.options.map(o => h('option', { value: o, text: o || '— выбери —' })))
        : h('input', { type: 'text', autocomplete: 'off' });
      control.id = id;
      control.name = f.name;
      control.className = f.kind === 'select' ? '' : 'code-line';
      if (f.placeholder) control.placeholder = f.placeholder;
      return h('div', { class: 'field' }, h('label', { for: id, text: f.label }), control);
    }));
  }

  // Таймер исследовательской сессии: один на страницу, не мешает переключаться между заданиями
  let timerEnd = 0, timerId = null;
  function paintTimer() {
    const out = $('lab-timer'), btn = $('lab-timer-btn');
    const left = Math.max(0, Math.ceil((timerEnd - Date.now()) / 1000));
    if (timerId && left === 0) {
      clearInterval(timerId);
      timerId = null;
      if (out) out.textContent = '⏰ Время вышло — допиши находки и проверь';
      if (btn) btn.textContent = '▶ Запустить заново';
      return;
    }
    if (out && timerId) out.textContent = `⏱ ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
    if (btn) btn.textContent = timerId ? '■ Остановить' : `▶ Таймер на ${tasks[current].timer} минут`;
  }
  function timerRow(task) {
    return h('div', { class: 'row-gap lab-timer-row' },
      h('button', { type: 'button', class: 'btn-ghost', id: 'lab-timer-btn', onclick: () => {
        if (timerId) { clearInterval(timerId); timerId = null; $('lab-timer').textContent = ''; }
        else { timerEnd = Date.now() + task.timer * 60000; timerId = setInterval(paintTimer, 1000); }
        paintTimer();
      } }),
      h('span', { class: 'lab-timer', id: 'lab-timer', role: 'timer' }));
  }

  // Черновики — в этом браузере, у каждого задания свой
  const draftKey = task => `code-lab:${slug}:${task.id}`;
  function loadDraft(task) {
    try { return localStorage.getItem(draftKey(task)); } catch { return null; }
  }
  function saveDraft() {
    try { localStorage.setItem(draftKey(tasks[current]), input().value); } catch { /* без черновиков тоже работает */ }
  }

  function renderProgress() {
    const done = solved.size;
    progress.textContent = `Решено ${done} из ${tasks.length}` +
      (done >= need ? ' · практикум сдан 🎉' : ` · для сдачи нужно ${need}`);
    progress.className = done >= need ? 'done-mark' : 'muted';
  }

  function renderNav() {
    nav.replaceChildren(...tasks.map((t, i) => h('button', {
      type: 'button',
      class: solved.has(t.id) ? 'solved' : '',
      title: t.title,
      'aria-label': `Задание ${i + 1}: ${t.title}${solved.has(t.id) ? ' — решено' : ''}`,
      'aria-current': String(i === current),
      text: solved.has(t.id) ? `✓ ${i + 1}` : String(i + 1),
      onclick: () => select(i),
    })));
  }

  const LANGS = { python: 'Код на Python', yaml: 'Workflow (YAML)', shell: 'Команда', text: 'Ответ',
    javascript: 'Скрипт Tests (JavaScript)' };

  function renderTask() {
    const t = tasks[current];
    // replaceChildren превращает null в текст «null», поэтому пустые части отфильтровываем
    taskBox.replaceChildren(...[
      h('div', { class: 'sql-task-meta' },
        h('span', { class: 'muted', text: `Задание ${current + 1} из ${tasks.length}` }),
        solved.has(t.id) ? h('span', { class: 'done-mark', text: '✓ решено' }) : null,
        // Листать задания по порядку, не дожидаясь верного ответа
        h('span', { class: 'task-step' },
          h('button', { type: 'button', class: 'btn-ghost', text: '← Назад', 'aria-label': 'Предыдущее задание',
            disabled: current === 0 ? '' : null, onclick: () => select(current - 1) }),
          h('button', { type: 'button', class: 'btn-ghost', text: 'Дальше →', 'aria-label': 'К следующему заданию',
            disabled: current === tasks.length - 1 ? '' : null, onclick: () => select(current + 1) }))),
      h('h2', { text: t.title }),
      h('div', { class: 'prose', html: t.text }),
      t.timer ? timerRow(t) : null,
    ].filter(Boolean));
    if (t.timer) paintTimer();
    material.hidden = !t.material;
    material.textContent = t.material;
    $('code-label').textContent = LANGS[t.language] || 'Ответ';
    $('code-label').htmlFor = t.input === 'line' ? 'code-line' : 'code-answer';
    $('code-label').hidden = t.input === 'form';
    $('code-keys').textContent = { line: 'Enter — проверить', form: 'Ctrl+Enter — проверить' }[t.input]
      || (t.language === 'text' ? 'Ctrl+Enter — проверить' : 'Ctrl+Enter — проверить · Tab — отступ');
  }

  function select(i, focus = true) {
    current = i;
    const t = tasks[i];
    area.hidden = t.input !== 'code';
    line.hidden = t.input !== 'line';
    formBox.hidden = t.input !== 'form';
    if (t.input === 'form') buildForm(t);
    const draft = loadDraft(t);
    input().value = draft !== null ? draft : t.starter;
    renderNav();
    renderTask();
    verdictBox.replaceChildren();
    if (focus) input().focus();
  }

  function nextUnsolved() {
    for (let k = 1; k <= tasks.length; k++) {
      const i = (current + k) % tasks.length;
      if (!solved.has(tasks[i].id)) return i;
    }
    return null;
  }

  // Многострочный вывод (Linux-практикум) — блоком, как в терминале
  const caseValue = text => (String(text).includes('\n')
    ? h('pre', { class: 'code-material code-output', text }) : h('code', { text }));

  function showVerdict(task, res) {
    if (res.ok && !solved.has(task.id)) { solved.add(task.id); renderNav(); renderProgress(); }
    if (task !== tasks[current]) return;
    if (res.ok) renderTask();
    const next = res.ok ? nextUnsolved() : null;
    const details = res.call !== undefined ? h('dl', { class: 'code-case' },
      h('dt', { text: task.language === 'shell' ? 'Команда' : 'Вызов' }), h('dd', {}, h('code', { text: res.call })),
      h('dt', { text: 'Ожидалось' }), h('dd', {}, caseValue(res.expected)),
      h('dt', { text: 'Получено' }), h('dd', {}, caseValue(res.actual))) : null;
    verdictBox.replaceChildren(h('div', { class: `quiz-feedback ${res.ok ? 'ok' : 'fail'}`, role: 'status' },
      h('p', { class: 'quiz-verdict', text: res.ok ? '✅ Верно' : '❌ Пока не то' }),
      res.error ? h('pre', { class: 'sql-error', text: res.error }) : null,
      res.message ? h('p', { text: res.message }) : null,
      details,
      // Чек-лист ревьюера (ручное тестирование): что засчитано, что нет
      res.checklist ? h('ul', { class: 'lab-checklist' }, res.checklist.map(i =>
        h('li', { class: i.ok ? 'ok' : 'fail' }, h('span', { 'aria-hidden': 'true', text: i.ok ? '✓' : '✗' }),
          h('span', { class: 'visually-hidden', text: i.ok ? 'засчитано: ' : 'не засчитано: ' }),
          h('span', { text: i.text })))) : null,
      // Вывод команды Linux-практикума — как в терминале
      res.output !== undefined ? h('pre', { class: 'code-material code-output', 'aria-label': 'Вывод команды',
        text: res.output || '(пусто)' }) : null,
      res.ok && next !== null ? h('div', { class: 'row-gap' },
        h('button', { type: 'button', class: 'btn-primary', text: 'Следующее задание →', onclick: () => select(next) })) : null,
      res.ok && next === null ? h('p', { class: 'done-mark', text: 'Все задания практикума решены 🎉' }) : null));
  }

  async function check() {
    const task = tasks[current];
    if (isEmpty()) { verdictBox.replaceChildren(errorBox('Сначала напиши ответ')); return; }
    if (checkBtn.disabled) return;
    checkBtn.disabled = true;
    try {
      const r = await fetch(`/api/code/${slug}/${task.id}/check`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ answer: input().value }),
      });
      const res = await r.json().catch(() => null);
      if (!r.ok) { verdictBox.replaceChildren(errorBox((res && res.error) || `Ошибка сервера: ${r.status}`)); return; }
      showVerdict(task, res);
    } catch (e) {
      verdictBox.replaceChildren(errorBox('Не удалось связаться с сервером: ' + e));
    } finally {
      checkBtn.disabled = false;
    }
  }

  function toggle(cls, build) {
    const shown = taskBox.querySelector('.' + cls);
    if (shown) { shown.remove(); return; }
    build().then(node => { if (node) taskBox.appendChild(node); });
  }

  $('code-hint').addEventListener('click', () => toggle('sql-hint-text', async () =>
    h('div', { class: 'sql-hint-text' }, h('b', { text: '💡 Подсказка: ' }), h('span', { html: tasks[current].hint }))));

  $('code-solution').addEventListener('click', () => toggle('sql-solution-text', async () => {
    const task = tasks[current];
    try {
      const r = await fetch(`/api/code/${slug}/${task.id}/solution`);
      if (!r.ok || task !== tasks[current]) return null;
      const { solution } = await r.json();
      // У формы эталон — JSON; показываем его полями формы
      const shown = task.input === 'form'
        ? task.form.map(f => `${f.label}:\n${JSON.parse(solution)[f.name] || '—'}`).join('\n\n') : solution;
      return h('div', { class: 'sql-solution-text' },
        h('b', { text: '🔑 Решение' }),
        h('span', { class: 'muted', text: ' — засчитывается, только когда его проверишь. Бывают и другие верные варианты.' }),
        h('pre', { text: shown }),
        h('button', { type: 'button', class: 'btn-ghost', text: 'Вставить', onclick: () => {
          input().value = solution; saveDraft(); input().focus();
        } }));
    } catch (e) {
      return null;
    }
  }));

  $('code-reset').addEventListener('click', () => {
    input().value = tasks[current].starter;
    saveDraft();
    verdictBox.replaceChildren();
    input().focus();
  });

  async function openTheory() {
    if (!theory) {
      try {
        const r = await fetch(`/api/qa/${slug}/theory`);
        if (!r.ok) return;
        theory = await r.json();
      } catch (e) { return; }
    }
    let dialog = $('theory-dialog');
    if (!dialog) {
      const close = () => dialog.close();
      dialog = h('dialog', { id: 'theory-dialog', class: 'theory-dialog', 'aria-labelledby': 'theory-title' },
        h('header', { class: 'theory-head' },
          h('h2', { id: 'theory-title', text: `📖 Теория: ${theory.title}` }),
          h('button', { type: 'button', class: 'theory-x', 'aria-label': 'Закрыть', text: '✕', onclick: close })),
        h('div', { class: 'theory-body prose', html: theory.html }),
        h('footer', { class: 'theory-foot' },
          h('button', { type: 'button', class: 'btn-primary', text: 'Понятно', onclick: close })));
      dialog.addEventListener('click', e => { if (e.target === dialog) close(); });
      document.body.appendChild(dialog);
    }
    dialog.showModal();
  }
  $('code-theory').addEventListener('click', openTheory);

  area.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); check(); return; }
    if (e.key === 'Tab' && !e.shiftKey) {  // отступ вместо ухода фокуса; уйти из редактора — Shift+Tab
      e.preventDefault();
      const { selectionStart: a, selectionEnd: b, value } = area;
      area.value = value.slice(0, a) + '    ' + value.slice(b);
      area.selectionStart = area.selectionEnd = a + 4;
      saveDraft();
    }
  });
  line.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); check(); } });
  [area, line, formBox].forEach(el => el.addEventListener('input', () => { saveDraft(); verdictBox.replaceChildren(); }));
  formBox.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); check(); }
  });
  checkBtn.addEventListener('click', check);
  renderProgress();
  select(current, false);
})();
