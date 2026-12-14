// Регекс-практикум трека Manual QA: задания, паттерн с подсветкой совпадений на лету и проверка на сервере.
// Тексты заданий и подсказок — наш контент, поэтому выводятся как HTML; строки задания, паттерн
// и всё, что вернул сервер, — только через textContent.
(function () {
  const data = JSON.parse(document.getElementById('rx-data').textContent);
  const { slug, tasks } = data;
  const solved = new Set(data.solved);
  const need = Math.ceil(data.pass_ratio * tasks.length);
  const patternInput = document.getElementById('rx-pattern');
  const replInput = document.getElementById('rx-repl');
  const replField = document.getElementById('rx-repl-field');
  const preview = document.getElementById('rx-preview');
  const verdictBox = document.getElementById('rx-verdict');
  const taskBox = document.getElementById('rx-task');
  const nav = document.getElementById('rx-tasks');
  const progress = document.getElementById('rx-progress');
  const checkBtn = document.getElementById('rx-check');
  // Ссылка /qa/<практикум>#<id задания> (со страницы «Повторение») открывает это задание
  const linked = tasks.findIndex(t => t.id === decodeURIComponent(location.hash.slice(1)));
  let current = linked >= 0 ? linked : Math.max(0, tasks.findIndex(t => !solved.has(t.id)));
  let theory = null;
  let runSeq = 0;
  let runTimer = null;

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

  function plural(n, one, few, many) {
    const d = n % 10, dd = n % 100;
    return `${n} ${d === 1 && dd !== 11 ? one : d >= 2 && d <= 4 && (dd < 10 || dd >= 20) ? few : many}`;
  }

  // Черновики — в этом браузере, у каждого задания свой
  const draftKey = task => `regex-lab:${slug}:${task.id}`;
  function loadDraft(task) {
    try { return JSON.parse(localStorage.getItem(draftKey(task))) || {}; } catch { return {}; }
  }
  function saveDraft() {
    try {
      localStorage.setItem(draftKey(tasks[current]), JSON.stringify({ pattern: patternInput.value, replacement: replInput.value }));
    } catch { /* без черновиков тоже работает */ }
  }

  const body = () => {
    const task = tasks[current];
    return JSON.stringify(task.kind === 'replace'
      ? { pattern: patternInput.value, replacement: replInput.value } : { pattern: patternInput.value });
  };

  // ---------- подсветка ----------

  // Текст с выделенными совпадениями; пустое совпадение — тонкая метка между символами
  function highlighted(text, spans, cls = 'rx-text') {
    const node = h('span', { class: cls });
    let pos = 0;
    spans.forEach(([a, b]) => {
      if (a > pos) node.appendChild(document.createTextNode(text.slice(pos, a)));
      node.appendChild(a === b ? h('span', { class: 'rx-zero', title: 'пустое совпадение' })
        : h('mark', { class: 'rx-mark', text: text.slice(a, b) }));
      pos = Math.max(pos, b);
    });
    if (pos < text.length) node.appendChild(document.createTextNode(text.slice(pos)));
    if (!text) node.appendChild(h('span', { class: 'muted', text: '(пустая строка)' }));
    return node;
  }

  function stringList(title, strings, results, should) {
    return h('section', { class: `rx-list ${should ? 'rx-good' : 'rx-bad'}` },
      h('h3', { text: title }),
      h('ul', {}, strings.map((s, i) => {
        const r = results && results[i];
        const matched = r ? r.spans.length > 0 : null;
        const right = matched === null ? null : matched === should;
        return h('li', { class: right === null ? '' : right ? 'rx-right' : 'rx-wrong' },
          h('span', { class: 'rx-state', 'aria-label': right === null ? '' : right ? 'верно' : 'неверно',
            text: right === null ? '·' : right ? '✓' : '✗' }),
          highlighted(s, r ? r.spans.slice(0, 1) : []));
      })));
  }

  function renderPreview(results, error) {
    const task = tasks[current];
    const parts = [];
    if (error) parts.push(errorBox(error));
    if (task.kind === 'match') {
      const good = results && results.slice(0, task.good.length);
      const bad = results && results.slice(task.good.length);
      parts.push(h('div', { class: 'rx-lists' },
        stringList('Должны подойти', task.good, good, true),
        stringList('Не должны подойти', task.bad, bad, false)));
    } else {
      const r = results && results[0];
      const spans = r ? r.spans : [];
      const count = r ? plural(spans.length, 'совпадение', 'совпадения', 'совпадений') : 'напиши паттерн';
      parts.push(h('div', { class: 'sql-caption' }, h('b', { text: 'Текст' }), h('span', { class: 'muted', text: ` · ${count}` })),
        h('pre', { class: 'rx-sample' }, highlighted(task.sample, spans)));
      if (task.kind === 'find' && spans.length) {
        parts.push(h('div', { class: 'rx-found' },
          spans.slice(0, 100).map(([a, b]) => h('code', { text: task.sample.slice(a, b) || '∅' }))));
      }
      if (task.kind === 'replace' && r && r.replaced !== undefined) {
        parts.push(h('div', { class: 'sql-caption' }, h('b', { text: 'После замены' })),
          h('pre', { class: 'rx-sample', text: r.replaced }));
      }
    }
    preview.replaceChildren(...parts);
  }

  async function runPreview() {
    const task = tasks[current];
    const seq = ++runSeq;
    if (!patternInput.value) { renderPreview(null); return; }
    try {
      const r = await fetch(`/api/regex/${slug}/${task.id}/run`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body(),
      });
      if (seq !== runSeq) return;  // пока шёл запрос, паттерн уже поменяли
      if (!r.ok) { renderPreview(null, `Ошибка сервера: ${r.status}`); return; }
      const res = await r.json();
      if (seq !== runSeq) return;
      if (res.ok) renderPreview(res.results); else renderPreview(null, res.error);
    } catch (e) {
      if (seq === runSeq) renderPreview(null, 'Не удалось связаться с сервером: ' + e);
    }
  }

  function scheduleRun() {
    saveDraft();
    verdictBox.replaceChildren();
    clearTimeout(runTimer);
    runTimer = setTimeout(runPreview, 250);
  }

  // ---------- задания ----------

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

  const KINDS = { match: 'валидация', find: 'поиск', replace: 'замена' };

  function renderTask() {
    const t = tasks[current];
    taskBox.replaceChildren(...[
      h('div', { class: 'sql-task-meta' },
        h('span', { class: 'muted', text: `Задание ${current + 1} из ${tasks.length}` }),
        h('span', { class: 'kind-badge', text: KINDS[t.kind] }),
        solved.has(t.id) ? h('span', { class: 'done-mark', text: '✓ решено' }) : null,
        // Листать задания по порядку, не дожидаясь верного ответа
        h('span', { class: 'task-step' },
          h('button', { type: 'button', class: 'btn-ghost', text: '← Назад', 'aria-label': 'Предыдущее задание',
            disabled: current === 0 ? '' : null, onclick: () => select(current - 1) }),
          h('button', { type: 'button', class: 'btn-ghost', text: 'Дальше →', 'aria-label': 'К следующему заданию',
            disabled: current === tasks.length - 1 ? '' : null, onclick: () => select(current + 1) }))),
      h('h2', { text: t.title }),
      h('div', { class: 'prose', html: t.text }),
    ].filter(Boolean));
  }

  function select(i, focus = true) {
    current = i;
    clearTimeout(runTimer);
    const draft = loadDraft(tasks[i]);
    patternInput.value = draft.pattern || '';
    replInput.value = draft.replacement || '';
    replField.hidden = tasks[i].kind !== 'replace';
    renderNav();
    renderTask();
    verdictBox.replaceChildren();
    runSeq++;
    if (patternInput.value) runPreview(); else renderPreview(null);
    if (focus) patternInput.focus();
  }

  function nextUnsolved() {
    for (let k = 1; k <= tasks.length; k++) {
      const i = (current + k) % tasks.length;
      if (!solved.has(tasks[i].id)) return i;
    }
    return null;
  }

  function markSolved(task) {
    if (solved.has(task.id)) return;
    solved.add(task.id);
    renderNav();
    renderProgress();
    if (tasks[current] === task) renderTask();
  }

  // ---------- проверка ----------

  function compare(task, res) {
    if (res.actual === undefined) return null;
    const side = (title, value) => h('div', { class: 'sql-result' },
      h('div', { class: 'sql-caption' }, h('b', { text: title })),
      Array.isArray(value)
        ? h('div', { class: 'rx-found' }, value.length ? value.map(v => h('code', { text: v || '∅' }))
          : [h('span', { class: 'muted', text: 'ничего не найдено' })])
        : h('pre', { class: 'rx-sample', text: value }));
    return h('div', {},
      res.text !== undefined ? h('div', {},
        h('div', { class: 'sql-caption' }, h('b', { text: 'Текст скрытой проверки' })),
        h('pre', { class: 'rx-sample', text: res.text })) : null,
      h('div', { class: 'sql-compare' },
        side(task.kind === 'find' ? 'Нашёл твой паттерн' : 'У тебя получилось', res.actual),
        side(task.kind === 'find' ? 'Нужно найти' : 'Должно получиться', res.expected)));
  }

  function showVerdict(task, res) {
    if (res.ok) markSolved(task);
    if (task !== tasks[current]) return;  // пока шла проверка, ученик открыл другое задание
    const next = res.ok ? nextUnsolved() : null;
    verdictBox.replaceChildren(h('div', { class: `quiz-feedback ${res.ok ? 'ok' : 'fail'}`, role: 'status' },
      h('p', { class: 'quiz-verdict', text: res.ok ? '✅ Верно' : '❌ Пока не то' }),
      res.ok ? h('p', { text: 'Прошёл и примеры задания, и скрытую проверку.' }) : null,
      res.error ? h('pre', { class: 'sql-error', text: res.error }) : null,
      res.message ? h('p', { text: res.message }) : null,
      compare(task, res),
      res.ok && next !== null ? h('div', { class: 'row-gap' },
        h('button', { type: 'button', class: 'btn-primary', text: 'Следующее задание →', onclick: () => select(next) })) : null,
      res.ok && next === null ? h('p', { class: 'done-mark', text: 'Все задания практикума решены 🎉' }) : null));
  }

  async function check() {
    const task = tasks[current];
    if (!patternInput.value) { verdictBox.replaceChildren(errorBox('Сначала напиши паттерн')); return; }
    if (checkBtn.disabled) return;
    checkBtn.disabled = true;
    try {
      const r = await fetch(`/api/regex/${slug}/${task.id}/check`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body(),
      });
      if (!r.ok) { verdictBox.replaceChildren(errorBox(`Ошибка сервера: ${r.status}`)); return; }
      showVerdict(task, await r.json());
    } catch (e) {
      verdictBox.replaceChildren(errorBox('Не удалось связаться с сервером: ' + e));
    } finally {
      checkBtn.disabled = false;
    }
  }

  // ---------- подсказка, решение, теория ----------

  function toggle(cls, build) {
    const shown = taskBox.querySelector('.' + cls);
    if (shown) { shown.remove(); return; }
    build().then(node => { if (node) taskBox.appendChild(node); });
  }

  document.getElementById('rx-hint').addEventListener('click', () => toggle('sql-hint-text', async () =>
    h('div', { class: 'sql-hint-text' }, h('b', { text: '💡 Подсказка: ' }), h('span', { html: tasks[current].hint }))));

  document.getElementById('rx-solution').addEventListener('click', () => toggle('sql-solution-text', async () => {
    const task = tasks[current];
    try {
      const r = await fetch(`/api/regex/${slug}/${task.id}/solution`);
      if (!r.ok || task !== tasks[current]) return null;
      const { pattern, replacement } = await r.json();
      return h('div', { class: 'sql-solution-text' },
        h('b', { text: '🔑 Решение' }),
        h('span', { class: 'muted', text: ' — засчитывается, только когда его проверишь. Бывают и другие верные варианты.' }),
        h('pre', { text: replacement === null ? pattern : `${pattern}\nзамена: ${replacement}` }),
        h('button', { type: 'button', class: 'btn-ghost', text: 'Вставить', onclick: () => {
          patternInput.value = pattern;
          if (replacement !== null) replInput.value = replacement;
          scheduleRun();
          patternInput.focus();
        } }));
    } catch (e) {
      return null;
    }
  }));

  async function openTheory() {
    if (!theory) {
      try {
        const r = await fetch(`/api/qa/${slug}/theory`);
        if (!r.ok) return;
        theory = await r.json();
      } catch (e) { return; }
    }
    let dialog = document.getElementById('theory-dialog');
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
  document.getElementById('rx-theory').addEventListener('click', openTheory);

  [patternInput, replInput].forEach(input => {
    input.addEventListener('input', scheduleRun);
    input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); check(); } });
  });
  checkBtn.addEventListener('click', check);
  renderProgress();
  select(current, false);
})();
