// Практикумы с кодом трека «Теория AQA» (Python и CI): задание, редактор или строка ответа, проверка на сервере.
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
      else node.setAttribute(k, v);
    });
    children.flat().forEach(c => c && node.appendChild(c));
    return node;
  }
  const errorBox = text => h('pre', { class: 'sql-error', role: 'alert', text });
  const input = () => (tasks[current].input === 'line' ? line : area);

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

  const LANGS = { python: 'Код на Python', yaml: 'Workflow (YAML)', shell: 'Команда', text: 'Ответ' };

  function renderTask() {
    const t = tasks[current];
    taskBox.replaceChildren(
      h('div', { class: 'sql-task-meta' },
        h('span', { class: 'muted', text: `Задание ${current + 1} из ${tasks.length}` }),
        solved.has(t.id) ? h('span', { class: 'done-mark', text: '✓ решено' }) : null),
      h('h2', { text: t.title }),
      h('div', { class: 'prose', html: t.text }));
    material.hidden = !t.material;
    material.textContent = t.material;
    $('code-label').textContent = LANGS[t.language] || 'Ответ';
    $('code-label').htmlFor = t.input === 'line' ? 'code-line' : 'code-answer';
    $('code-keys').textContent = t.input === 'line' ? 'Enter — проверить' : 'Ctrl+Enter — проверить · Tab — отступ';
  }

  function select(i, focus = true) {
    current = i;
    const t = tasks[i];
    area.hidden = t.input === 'line';
    line.hidden = t.input !== 'line';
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

  function showVerdict(task, res) {
    if (res.ok && !solved.has(task.id)) { solved.add(task.id); renderNav(); renderProgress(); }
    if (task !== tasks[current]) return;
    if (res.ok) renderTask();
    const next = res.ok ? nextUnsolved() : null;
    const details = res.call !== undefined ? h('dl', { class: 'code-case' },
      h('dt', { text: 'Вызов' }), h('dd', {}, h('code', { text: res.call })),
      h('dt', { text: 'Ожидалось' }), h('dd', {}, h('code', { text: res.expected })),
      h('dt', { text: 'Получено' }), h('dd', {}, h('code', { text: res.actual }))) : null;
    verdictBox.replaceChildren(h('div', { class: `quiz-feedback ${res.ok ? 'ok' : 'fail'}`, role: 'status' },
      h('p', { class: 'quiz-verdict', text: res.ok ? '✅ Верно' : '❌ Пока не то' }),
      res.error ? h('pre', { class: 'sql-error', text: res.error }) : null,
      res.message ? h('p', { text: res.message }) : null,
      details,
      res.ok && next !== null ? h('div', { class: 'row-gap' },
        h('button', { type: 'button', class: 'btn-primary', text: 'Следующее задание →', onclick: () => select(next) })) : null,
      res.ok && next === null ? h('p', { class: 'done-mark', text: 'Все задания практикума решены 🎉' }) : null));
  }

  async function check() {
    const task = tasks[current];
    if (!input().value.trim()) { verdictBox.replaceChildren(errorBox('Сначала напиши ответ')); return; }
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
      return h('div', { class: 'sql-solution-text' },
        h('b', { text: '🔑 Решение' }),
        h('span', { class: 'muted', text: ' — засчитывается, только когда его проверишь. Бывают и другие верные варианты.' }),
        h('pre', { text: solution }),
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
  [area, line].forEach(el => el.addEventListener('input', () => { saveDraft(); verdictBox.replaceChildren(); }));
  checkBtn.addEventListener('click', check);
  renderProgress();
  select(current, false);
})();
