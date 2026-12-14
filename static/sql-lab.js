// SQL-практикум трека Manual QA: задания, редактор запроса, выполнение на учебной базе и проверка.
// Тексты заданий и подсказок — наш контент, поэтому выводятся как HTML; всё, что пришло из базы
// или написал ученик, — только через textContent.
(function () {
  const data = JSON.parse(document.getElementById('sql-data').textContent);
  const { slug, tasks } = data;
  const solved = new Set(data.solved);
  const need = Math.ceil(data.pass_ratio * tasks.length);
  const textarea = document.getElementById('sql-code');
  const output = document.getElementById('sql-output');
  const taskBox = document.getElementById('sql-task');
  const nav = document.getElementById('sql-tasks');
  const progress = document.getElementById('sql-progress');
  const runBtn = document.getElementById('sql-run');
  const checkBtn = document.getElementById('sql-check');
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

  const show = (...nodes) => output.replaceChildren(...nodes.filter(Boolean));
  const errorBox = text => h('pre', { class: 'sql-error', role: 'alert', text });

  function plural(n, one, few, many) {
    const d = n % 10, dd = n % 100;
    return `${n} ${d === 1 && dd !== 11 ? one : d >= 2 && d <= 4 && (dd < 10 || dd >= 20) ? few : many}`;
  }

  // Черновики запросов — в этом браузере, у каждого задания свой
  const draftKey = task => `sql-lab:${slug}:${task.id}`;
  function loadDraft(task) {
    try { return localStorage.getItem(draftKey(task)) || ''; } catch { return ''; }
  }
  function saveDraft(task, sql) {
    try { localStorage.setItem(draftKey(task), sql); } catch { /* без черновиков тоже работает */ }
  }

  // ---------- редактор ----------

  // Ключевые слова, таблицы и столбцы. Слово уже набрано целиком — молчим, чтобы Enter переводил строку.
  function sqlHint(cm, options) {
    const token = cm.getTokenAt(cm.getCursor());
    if (/comment|string/.test(token.type || '')) return null;
    // Текущий запрос — между точками с запятой: из него берутся таблицы для подсказок столбцов
    const text = cm.getValue(), pos = cm.indexFromPos(cm.getCursor());
    const start = text.lastIndexOf(';', pos - 1) + 1, end = text.indexOf(';', pos);
    const statement = text.slice(start, end < 0 ? text.length : end);
    // Псевдоним (FROM users u, … AS total) придумывают на ходу — подсказка тут только заменит «u» на «users»
    if (/\b(from|join|update|into)\s+\w+\s+(as\s+)?\w*$|\bas\s+\w*$/i.test(text.slice(start, pos))) return null;
    const used = Object.keys(data.tables).filter(t => new RegExp(`\\b${t}\\b`, 'i').test(statement));
    // Столбцы без префикса — из таблиц этого запроса, а пока ни одной не названо — из всех.
    // sql-hint берёт их из «таблицы по умолчанию», поэтому подкладываем служебную таблицу «-»
    const columns = [...new Set((used.length ? used : Object.keys(data.tables)).flatMap(t => data.tables[t]))];
    const result = CodeMirror.hint.sql(cm, { ...options, tables: { ...data.tables, '-': columns }, defaultTable: '-' });
    const label = item => (typeof item === 'string' ? item : item.text);
    const list = result ? result.list.filter(item => label(item) !== '-') : [];
    if (!list.length) return null;
    const word = cm.getRange(result.from, result.to).toLowerCase();
    return word && list.some(item => label(item).toLowerCase() === word) ? null : { ...result, list };
  }

  const run = () => execute(false);
  const check = () => execute(true);
  let editor = null;
  if (window.CodeMirror) {
    editor = CodeMirror.fromTextArea(textarea, {
      mode: 'text/x-sqlite',
      theme: 'material-darker',
      lineNumbers: true,
      indentUnit: 4,
      matchBrackets: true,
      extraKeys: {
        'Ctrl-Enter': run,
        'Cmd-Enter': run,
        'Shift-Ctrl-Enter': check,
        'Shift-Cmd-Enter': check,
        'Ctrl-Space': cm => cm.showHint({ hint: sqlHint, completeSingle: false }),
        'Ctrl-/': 'toggleComment',
        'Cmd-/': 'toggleComment',
      },
    });
    editor.on('inputRead', (cm, change) => {
      if (change.origin !== '+input') return;
      const active = cm.state.completionActive;
      // Подсказывать нечего — закрываем сразу, иначе show-hint до следующего кадра перехватывает Enter
      if (active) { if (!sqlHint(cm, active.options)) active.close(); return; }
      if (/[\w.]$/.test(change.text[change.text.length - 1])) cm.showHint({ hint: sqlHint, completeSingle: false });
    });
    editor.on('change', () => saveDraft(tasks[current], editor.getValue()));
  } else {
    textarea.classList.add('plain-editor');
    textarea.addEventListener('input', () => saveDraft(tasks[current], textarea.value));
    textarea.addEventListener('keydown', e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        if (e.shiftKey) check(); else run();
      }
    });
  }
  const getSql = () => (editor ? editor.getValue() : textarea.value);
  function setSql(sql) {
    if (!editor) { textarea.value = sql; return; }
    editor.setValue(sql);
    editor.setCursor(editor.lineCount(), 0);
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

  function renderTask() {
    const t = tasks[current];
    taskBox.replaceChildren(...[
      h('div', { class: 'sql-task-meta' },
        h('span', { class: 'muted', text: `Задание ${current + 1} из ${tasks.length}` }),
        t.dml ? h('span', { class: 'kind-badge', text: 'изменение данных' }) : null,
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
    renderNav();
    renderTask();
    setSql(loadDraft(tasks[i]));
    show();
    if (editor && focus) editor.focus();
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

  // ---------- выполнение и проверка ----------

  function cell(v) {
    if (v === null) return h('td', { class: 'sql-null', text: 'NULL' });
    if (v === '') return h('td', { class: 'sql-empty', title: 'пустая строка', text: "''" });
    return h('td', typeof v === 'number' ? { class: 'num', text: String(v) } : { text: String(v) });
  }

  function grid(result, caption) {
    const count = plural(result.rows.length, 'строка', 'строки', 'строк') + (result.truncated ? ' — показаны первые' : '');
    return h('div', { class: 'sql-result' },
      h('div', { class: 'sql-caption' }, h('b', { text: caption }), h('span', { class: 'muted', text: ` · ${count}` })),
      h('div', { class: 'sql-scroll' },
        h('table', { class: 'sql-grid' },
          h('thead', {}, h('tr', {}, result.columns.map(c => h('th', { text: c })))),
          h('tbody', {}, result.rows.map(row => h('tr', {}, row.map(cell)))))));
  }

  function showRun(res) {
    if (!res.ok) { show(errorBox(res.error)); return; }
    const changed = res.changed ? `✔ Изменено строк: ${res.changed}.` : '';
    if (res.result) {
      show(changed ? h('p', { class: 'sql-changed', text: changed }) : null, grid(res.result, 'Результат'));
    } else {
      show(h('p', { class: 'sql-changed',
        text: changed ? `${changed} Чтобы увидеть, что получилось, допиши после запроса SELECT.` : '✔ Выполнено' }));
    }
  }

  function showVerdict(task, res) {
    if (res.ok) markSolved(task);
    if (task !== tasks[current]) return;  // пока шла проверка, ученик открыл другое задание
    const next = res.ok ? nextUnsolved() : null;
    const banner = h('div', { class: `quiz-feedback ${res.ok ? 'ok' : 'fail'}`, role: 'status' },
      h('p', { class: 'quiz-verdict', text: res.ok ? '✅ Верно' : '❌ Пока не то' }),
      res.error ? h('pre', { class: 'sql-error', text: res.error }) : null,
      res.message ? h('p', { text: res.message }) : null,
      res.ok && next !== null ? h('div', { class: 'row-gap' },
        h('button', { type: 'button', class: 'btn-primary', text: 'Следующее задание →', onclick: () => select(next) })) : null,
      res.ok && next === null ? h('p', { class: 'done-mark', text: 'Все задания практикума решены 🎉' }) : null);
    const where = res.table ? `Таблица ${res.table}` : '';
    if (res.ok) {
      show(banner, res.actual ? grid(res.actual, where ? `${where} после запроса` : 'Результат') : null);
    } else if (res.actual && res.expected) {
      show(banner, h('div', { class: 'sql-compare' },
        grid(res.actual, where ? `${where} у тебя` : 'Твой результат'),
        grid(res.expected, where ? `${where} — как должно быть` : 'Ожидаемый результат')));
    } else {
      show(banner, res.expected ? grid(res.expected, 'Ожидаемый результат') : null);
    }
  }

  async function execute(isCheck) {
    const task = tasks[current];
    const sql = getSql();
    if (!sql.trim()) { show(errorBox('Сначала напиши запрос')); return; }
    if (runBtn.disabled) return;
    runBtn.disabled = checkBtn.disabled = true;
    try {
      const r = await fetch(isCheck ? `/api/sql/${slug}/${task.id}/check` : '/api/sql/run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sql }),
      });
      if (!r.ok) { show(errorBox(r.status === 413 ? 'Запрос слишком длинный' : `Ошибка сервера: ${r.status}`)); return; }
      const res = await r.json();
      if (isCheck) showVerdict(task, res); else showRun(res);
    } catch (e) {
      show(errorBox('Не удалось связаться с сервером: ' + e));
    } finally {
      runBtn.disabled = checkBtn.disabled = false;
    }
  }

  // ---------- подсказка, решение, теория ----------

  function toggle(cls, build) {
    const shown = taskBox.querySelector('.' + cls);
    if (shown) { shown.remove(); return; }
    build().then(node => { if (node) taskBox.appendChild(node); });
  }

  document.getElementById('sql-hint').addEventListener('click', () => toggle('sql-hint-text', async () =>
    h('div', { class: 'sql-hint-text' }, h('b', { text: '💡 Подсказка: ' }), h('span', { html: tasks[current].hint }))));

  document.getElementById('sql-solution').addEventListener('click', () => toggle('sql-solution-text', async () => {
    const task = tasks[current];
    try {
      const r = await fetch(`/api/sql/${slug}/${task.id}/solution`);
      if (!r.ok || task !== tasks[current]) return null;
      const { solution } = await r.json();
      return h('div', { class: 'sql-solution-text' },
        h('b', { text: '🔑 Решение' }),
        h('span', { class: 'muted', text: ' — засчитывается, только когда его проверишь. Бывают и другие верные варианты.' }),
        h('pre', { text: solution }),
        h('button', { type: 'button', class: 'btn-ghost', text: 'Вставить в редактор', onclick: () => {
          setSql(solution);
          if (editor) editor.focus();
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
  document.getElementById('sql-theory').addEventListener('click', openTheory);

  runBtn.addEventListener('click', run);
  checkBtn.addEventListener('click', check);
  renderProgress();
  select(current, false);
})();
