// Тренажёр локаторов: уровни из locator_levels.json, поиск и проверка — прямо в браузере.
// HTML уровня рендерится в iframe с sandbox без allow-scripts: скрипты внутри не выполняются.
// Выражение пользователя никогда не выполняется как код: оно уходит только в querySelectorAll
// и document.evaluate, а на страницу выводится через textContent. Тексты заданий и подсказок —
// наш контент, поэтому выводятся как HTML.
(function () {
  'use strict';

  const data = JSON.parse(document.getElementById('ll-data').textContent);
  const { topics, levels } = data;
  const byId = new Map(levels.map(l => [l.id, l]));
  const topicTitle = new Map(topics.map(t => [t.id, t.title]));

  const FRAME_CSS = `
    html { color-scheme: light; }
    body { margin: 0; padding: 14px 16px; font: 14px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
           color: #1f2328; background: #fff; }
    h1, h2, h3, h4 { margin: .3em 0; } p { margin: .4em 0; }
    a { color: #0969da; } nav a { margin-right: 10px; }
    button { font: inherit; padding: 2px 10px; margin: 2px; border: 1px solid #afb8c1; border-radius: 6px;
             background: #f6f8fa; color: #1f2328; }
    button.primary { background: #1f883d; border-color: #1a7f37; color: #fff; }
    input, select, textarea { font: inherit; padding: 2px 6px; margin: 2px; border: 1px solid #afb8c1;
                              border-radius: 6px; max-width: 100%; }
    table { border-collapse: collapse; margin: 4px 0; }
    th, td { border: 1px solid #d0d7de; padding: 3px 10px; text-align: left; } th { background: #f6f8fa; }
    .card, .card-wide, .product, .order, .cart, [role=dialog] { border: 1px solid #d0d7de; border-radius: 8px;
                                                               padding: 6px 12px; margin: 6px 0; }
    [role=dialog] { box-shadow: 0 4px 16px rgba(0, 0, 0, .15); }
    .active { background: #fff8c5; } .badge { background: #ddf4ff; border-radius: 10px; padding: 0 8px; }
    .sale { color: #cf222e; font-weight: 600; } .total { font-weight: 700; }
    .row { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; margin: 4px 0; } .row label { min-width: min(160px, 100%); }
    dl { display: grid; grid-template-columns: max-content 1fr; gap: 2px 12px; } dt { color: #59636e; } dd { margin: 0; }
    ol.crumbs { display: flex; gap: 6px; list-style: none; padding: 0; } ol.crumbs li + li::before { content: "/ "; color: #8c959f; }
    .tip, .ad { background: #fff8c5; padding: 2px 8px; border-radius: 6px; }`;

  // ---------- хранилище: localStorage может быть недоступен (приватный режим, запрет cookie) ----------

  const KEY_SOLVED = 'locator-lab:solved';
  const KEY_DRAFTS = 'locator-lab:drafts';
  const KEY_CURRENT = 'locator-lab:current';
  const store = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem(key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* без сохранения тоже работает */ }
    },
    remove(...keys) {
      try { keys.forEach(k => localStorage.removeItem(k)); } catch { /* нечего чистить */ }
    },
  };

  // ---------- ядро: поиск и проверка, работают на любом Document ----------

  class LocatorError extends Error {
    constructor(kind, message) { super(message); this.kind = kind; }
  }

  function plural(n, one, few, many) {
    const d = n % 10, dd = n % 100;
    return `${n} ${d === 1 && dd !== 11 ? one : d >= 2 && d <= 4 && (dd < 10 || dd >= 20) ? few : many}`;
  }

  // Полный документ уровня: одинаковый для iframe и для DOMParser (так считаются тесты)
  function frameHtml(level) {
    return `<!doctype html><html><head><meta charset="utf-8"><title>${level.id}</title>` +
      `<style>${FRAME_CSS}</style></head><body>${level.html}</body></html>`;
  }
  const parseLevel = level => new DOMParser().parseFromString(frameHtml(level), 'text/html');

  const looksLikeXpath = expr => /^\(*\.{0,2}\//.test(expr) || /@|::/.test(expr);
  const looksLikeCss = expr => /^[#.:][a-z_-]/i.test(expr) || /\s[>+~]\s/.test(expr) ||
    /:(nth-|not\(|has\(|first-|last-)/.test(expr) || /\[[\w-]+[\^$*~|]?=/.test(expr);

  // Элементы, которые находит выражение. Контекст уровня (level.context) — элемент, от которого ищем:
  // для CSS это context.querySelectorAll, для XPath — узел, который обозначает точка.
  function select(doc, mode, expr, contextSelector) {
    const context = contextSelector ? doc.querySelector(contextSelector) : null;
    if (mode === 'css') {
      try {
        return Array.from((context || doc).querySelectorAll(expr));
      } catch {
        throw new LocatorError('syntax', 'Ошибка синтаксиса: браузер не смог разобрать CSS-селектор.' +
          (looksLikeXpath(expr) ? ' Похоже на XPath — переключитесь на XPath.' : ''));
      }
    }
    const node = context || doc.body;
    let probe;
    try {
      probe = doc.evaluate(expr, node, null, XPathResult.ANY_TYPE, null);
    } catch {
      throw new LocatorError('syntax', 'Ошибка синтаксиса: браузер не смог разобрать XPath.' +
        (looksLikeCss(expr) ? ' Похоже на CSS-селектор — переключитесь на CSS.' : ''));
    }
    const scalar = {
      [XPathResult.NUMBER_TYPE]: 'число', [XPathResult.STRING_TYPE]: 'строку', [XPathResult.BOOLEAN_TYPE]: 'true/false',
    }[probe.resultType];
    if (scalar) {
      throw new LocatorError('type', `Выражение возвращает ${scalar}, а нужен набор элементов. ` +
        'Функции вроде contains() или count() пишутся внутри условия в квадратных скобках.' +
        (looksLikeCss(expr) ? ' Похоже на CSS-селектор — переключитесь на CSS.' : ''));
    }
    const snapshot = doc.evaluate(expr, node, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    const nodes = [];
    for (let i = 0; i < snapshot.snapshotLength; i++) nodes.push(snapshot.snapshotItem(i));
    const other = nodes.find(n => n.nodeType !== Node.ELEMENT_NODE);
    if (other) {
      const what = other.nodeType === Node.ATTRIBUTE_NODE ? 'атрибуты' : other.nodeType === Node.TEXT_NODE ? 'текст' : 'не элементы';
      throw new LocatorError('nodes', `Выражение выбирает ${what}, а нужны элементы. Условие на текст или атрибут ` +
        "пишется в квадратных скобках: //a[text()='…'], //a[@href].");
    }
    return nodes;
  }

  // Ожидаемое множество — то, что находит выражение-эталон уровня
  function expectedNodes(doc, level) {
    const mode = level.expected.css ? 'css' : 'xpath';
    return select(doc, mode, level.expected[mode], level.context);
  }

  // Ответ верен, если найдены в точности те же узлы, что и у эталона: сравниваем узлы, а не строки
  function verdict(doc, level, mode, rawExpr) {
    const expr = (rawExpr || '').trim();
    const expected = expectedNodes(doc, level);
    const base = { ok: false, found: [], expected, extra: [], missing: [] };
    if (!expr) return { ...base, status: 'empty', message: 'Введите выражение.' };
    let found;
    try {
      found = select(doc, mode, expr, level.context);
    } catch (e) {
      if (!(e instanceof LocatorError)) throw e;
      return { ...base, status: 'error', kind: e.kind, message: e.message };
    }
    const want = new Set(expected), got = new Set(found);
    const extra = found.filter(n => !want.has(n));
    const missing = expected.filter(n => !got.has(n));
    let status, message;
    if (!extra.length && !missing.length) {
      status = 'ok';
      message = `Найдено ${plural(found.length, 'элемент', 'элемента', 'элементов')} — ровно то, что нужно.`;
    } else if (!found.length) {
      status = 'missing';
      message = `Ничего не найдено, а нужно ${plural(expected.length, 'элемент', 'элемента', 'элементов')}.`;
    } else if (extra.length && missing.length) {
      status = 'mismatch';
      message = `Найдено лишнее и не всё: лишних — ${extra.length}, не хватает — ${missing.length}.`;
    } else if (extra.length) {
      status = 'extra';
      message = `Найдено лишнее: ${plural(extra.length, 'лишний элемент', 'лишних элемента', 'лишних элементов')} ` +
        '(подсвечены красным). Уточните выражение.';
    } else {
      status = 'missing';
      message = `Найдено не всё: не хватает ${plural(missing.length, 'элемента', 'элементов', 'элементов')} ` +
        '(обведены пунктиром).';
    }
    return { status, ok: status === 'ok', message, found, expected, extra, missing };
  }

  // Для тестов и консоли: проверка ответа на свежем документе уровня, без интерфейса
  window.LocatorLab = {
    levels,
    checkLevel(id, mode, expr) {
      const level = byId.get(id);
      if (!level) throw new Error(`нет уровня ${id}`);
      const v = verdict(parseLevel(level), level, mode, expr);
      return { status: v.status, ok: v.ok, kind: v.kind || null, message: v.message, found: v.found.length,
               expected: v.expected.length, extra: v.extra.length, missing: v.missing.length };
    },
  };

  // ---------- интерфейс ----------

  const $ = id => document.getElementById(id);
  const els = {
    task: $('ll-task'), expr: $('ll-expr'), exprLabel: $('ll-expr-label'), count: $('ll-count'),
    check: $('ll-check'), hint: $('ll-hint'), hintText: $('ll-hint-text'), verdict: $('ll-verdict'),
    solution: $('ll-solution'), frame: $('ll-frame'), overlay: $('ll-overlay'), stage: $('ll-stage'),
    code: $('ll-code'), nav: $('ll-nav'), progress: $('ll-progress'), reset: $('ll-reset'),
    modes: Array.from(document.querySelectorAll('input[name="ll-mode"]')),
  };
  const MODE_LABEL = { css: 'CSS-селектор', xpath: 'XPath-выражение' };
  const MODE_PLACEHOLDER = { css: 'например, ul > li.active', xpath: "например, //li[text()='Ок']" };

  const solved = new Set(store.get(KEY_SOLVED, []).filter(id => byId.has(id)));
  let drafts = store.get(KEY_DRAFTS, {});
  if (typeof drafts !== 'object' || drafts === null) drafts = {};
  let current = 0;
  let mode = 'css';
  let doc = null;               // документ уровня в iframe, когда он загружен
  let marks = {};               // { hit|good|extra|miss: [элементы] } — что подсвечено
  let hoverEl = null;
  let codeBlocks = new Map();   // элемент уровня → его блок в коде
  const blockElements = new WeakMap();

  function h(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    Object.entries(props).forEach(([k, v]) => {
      if (v === undefined || v === null || v === false) return;
      if (k === 'html') node.innerHTML = v;
      else if (k === 'text') node.textContent = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    });
    children.flat().forEach(c => c && node.append(c));
    return node;
  }

  const level = () => levels[current];

  // ---------- список уровней ----------

  function renderNav() {
    els.nav.replaceChildren(...topics.map(topic => {
      const items = levels.map((l, i) => [l, i]).filter(([l]) => l.topic === topic.id);
      if (!items.length) return null;
      const done = items.filter(([l]) => solved.has(l.id)).length;
      return h('section', { class: 'll-topic' },
        h('h4', {}, h('span', { text: topic.title }), h('span', { class: 'muted', text: `${done}/${items.length}` })),
        h('ol', {}, items.map(([l, i]) => {
          const isSolved = solved.has(l.id);
          return h('li', {}, h('button', {
            type: 'button', class: isSolved ? 'solved' : '', 'aria-current': i === current ? 'true' : 'false',
            'aria-label': `Уровень ${i + 1}: ${l.title}${isSolved ? ' — пройден' : ''}`,
            onclick: () => openLevel(i, true),
          }, h('span', { class: 'll-num', text: isSolved ? '✓' : String(i + 1) }), h('span', { text: l.title })));
        })));
    }));
    els.progress.textContent = `Пройдено ${solved.size} из ${levels.length}`;
  }

  // ---------- задание ----------

  function renderTask() {
    const l = level();
    const meta = h('div', { class: 'sql-task-meta muted' },
      h('span', { text: `Уровень ${current + 1} из ${levels.length} · ${topicTitle.get(l.topic) || ''}` }),
      solved.has(l.id) ? h('span', { class: 'll-done', text: '✓ пройден' }) : null,
      l.expected.css ? null : h('span', { class: 'll-xpath-only', text: 'только XPath' }));
    const parts = [meta, h('h2', { text: l.title }), h('p', { html: l.task })];
    if (l.context) {
      parts.push(h('p', { class: 'muted ll-context-note' }, 'Контекст поиска: ', h('code', { text: l.context }),
        ' — CSS ищет внутри него, точка в XPath указывает на него.'));
    }
    els.task.replaceChildren(...parts);
    els.hintText.innerHTML = l.hint;
    els.hintText.hidden = true;
    els.hint.setAttribute('aria-expanded', 'false');
  }

  function codeRow(label, value) {
    return h('div', { class: 'll-answer' }, h('span', { class: 'll-answer-label', text: label }), value);
  }

  function renderSolution() {
    const l = level();
    if (!solved.has(l.id)) { els.solution.replaceChildren(); return; }
    const rows = [h('h3', { text: 'Эталонные ответы' })];
    rows.push(codeRow('CSS', l.expected.css ? h('code', { text: l.expected.css })
      : h('span', { class: 'muted', text: 'на CSS не решить: CSS не ищет по тексту и не умеет ссылаться на значения других элементов' })));
    rows.push(codeRow('XPath', l.expected.xpath ? h('code', { text: l.expected.xpath }) : h('span', { class: 'muted', text: '—' })));
    const alternatives = [...(l.answers.css || []), ...(l.answers.xpath || [])];
    if (alternatives.length) {
      rows.push(codeRow('Тоже верно', h('span', { class: 'll-alts' }, alternatives.map(a => h('code', { text: a })))));
    }
    rows.push(h('div', { class: 'll-answer-label ll-pw-title', text: 'Playwright (Python)' }),
      h('pre', { class: 'll-pw' }, h('code', { text: l.playwright.join('\n') })));
    if (current + 1 < levels.length) {
      rows.push(h('button', { class: 'btn-primary', type: 'button', id: 'll-next', onclick: () => openLevel(current + 1, true) },
        `Следующий уровень: ${levels[current + 1].title} →`));
    } else {
      rows.push(h('p', { class: 'muted', text: 'Это последний уровень.' }));
    }
    els.solution.replaceChildren(h('section', { class: 'll-solution', 'aria-label': 'Эталонные ответы' }, rows));
  }

  // ---------- черновики и режим ----------

  function draft(id) {
    const d = drafts[id];
    return d && typeof d === 'object' ? d : {};
  }

  function saveDraft() {
    const l = level();
    drafts[l.id] = { ...draft(l.id), mode, [mode]: els.expr.value };
    store.set(KEY_DRAFTS, drafts);
  }

  function setMode(next) {
    mode = next === 'xpath' ? 'xpath' : 'css';
    els.modes.forEach(r => { r.checked = r.value === mode; });
    els.exprLabel.textContent = MODE_LABEL[mode];
    els.expr.placeholder = MODE_PLACEHOLDER[mode];
    const value = draft(level().id)[mode];
    els.expr.value = typeof value === 'string' ? value : '';
  }

  // ---------- песочница ----------

  function openLevel(index, focus) {
    current = Math.max(0, Math.min(levels.length - 1, index));
    const l = level();
    store.set(KEY_CURRENT, l.id);
    if (location.hash !== `#${l.id}`) history.replaceState(null, '', `#${l.id}`);
    doc = null;
    marks = {};
    hoverEl = null;
    setMode(draft(l.id).mode || l.mode);
    renderNav();
    renderTask();
    renderSolution();
    els.verdict.replaceChildren();
    els.count.textContent = '';
    els.overlay.replaceChildren();
    els.code.replaceChildren();
    els.frame.srcdoc = frameHtml(l);
    if (focus) els.expr.focus();
  }

  function onFrameLoad() {
    const frameDoc = els.frame.contentDocument;
    // Событие от предыдущего уровня (быстро переключили) — пропускаем
    if (!frameDoc || !frameDoc.body || frameDoc.title !== level().id) return;
    doc = frameDoc;
    doc.addEventListener('scroll', drawOverlay, true);
    fitFrame();
    renderCode();
    live();
  }

  function fitFrame() {
    if (!doc) return;
    els.frame.style.height = '0px';
    els.frame.style.height = `${doc.documentElement.scrollHeight}px`;
    drawOverlay();
  }

  function drawOverlay() {
    if (!doc) return;
    const boxes = [];
    const add = (el, cls) => {
      const r = el.getBoundingClientRect();
      if (!r.width && !r.height) return;  // скрытый элемент: подсвечен только в коде
      boxes.push(h('div', { class: `ll-box ll-${cls}`,
        style: `left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px` }));
    };
    Object.entries(marks).forEach(([cls, nodes]) => nodes.forEach(el => add(el, cls)));
    if (hoverEl) add(hoverEl, 'hover');
    els.overlay.replaceChildren(...boxes);
  }

  function paint(next) {
    marks = next;
    codeBlocks.forEach(block => block.classList.remove('ll-hit', 'll-good', 'll-extra', 'll-miss'));
    Object.entries(marks).forEach(([cls, nodes]) => nodes.forEach(el => {
      const block = codeBlocks.get(el);
      if (block) block.classList.add(`ll-${cls}`);
    }));
    drawOverlay();
  }

  // ---------- код уровня: дерево DOM, у каждого элемента свой блок для подсветки ----------

  const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr']);

  function openTag(el) {
    const parts = ['<', h('span', { class: 'll-tag', text: el.localName })];
    Array.from(el.attributes).forEach(a => {
      parts.push(' ', h('span', { class: 'll-attr', text: a.name }));
      if (a.value !== '') parts.push('=', h('span', { class: 'll-val', text: `"${a.value}"` }));
    });
    parts.push('>');
    return parts;
  }
  const closeTag = el => ['</', h('span', { class: 'll-tag', text: el.localName }), '>'];
  const codeLine = (depth, parts) => h('span', { class: 'll-line', style: `padding-left:${depth * 2}ch` }, parts);

  function codeNode(node, depth, parent, context) {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.data.replace(/\s*\n\s*/g, ' ').trim();
      if (text) parent.append(codeLine(depth, [h('span', { class: 'll-text', text })]));
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const block = h('span', { class: 'll-el' });
    codeBlocks.set(node, block);
    blockElements.set(block, node);
    const kids = Array.from(node.childNodes).filter(c => c.nodeType === Node.ELEMENT_NODE ||
      (c.nodeType === Node.TEXT_NODE && c.data.trim()));
    const badge = node === context ? h('span', { class: 'll-context-badge', text: ' ← контекст' }) : null;
    if (node === context) block.classList.add('ll-context');
    if (VOID.has(node.localName)) {
      block.append(codeLine(depth, [...openTag(node), badge]));
    } else if (!kids.length || (kids.length === 1 && kids[0].nodeType === Node.TEXT_NODE && !kids[0].data.includes('\n'))) {
      // Короткий элемент — в одну строку, текст как есть: пробелы по краям видны (уровень про normalize-space)
      const text = kids.length ? [h('span', { class: 'll-text', text: kids[0].data })] : [];
      block.append(codeLine(depth, [...openTag(node), ...text, ...closeTag(node), badge]));
    } else {
      block.append(codeLine(depth, [...openTag(node), badge]));
      kids.forEach(k => codeNode(k, depth + 1, block, context));
      block.append(codeLine(depth, closeTag(node)));
    }
    parent.append(block);
  }

  function renderCode() {
    codeBlocks = new Map();
    const context = level().context ? doc.querySelector(level().context) : null;
    const frag = document.createDocumentFragment();
    doc.body.childNodes.forEach(n => codeNode(n, 0, frag, context));
    els.code.replaceChildren(frag);
  }

  // ---------- поиск на лету и проверка ----------

  function live() {
    if (!doc) return;
    const expr = els.expr.value.trim();
    els.count.classList.remove('ll-count-error');
    if (!expr) {
      els.count.textContent = '';
      paint({});
      return;
    }
    try {
      const found = select(doc, mode, expr, level().context);
      els.count.textContent = `Найдено: ${found.length}`;
      paint({ hit: found });
    } catch (e) {
      if (!(e instanceof LocatorError)) throw e;
      els.count.textContent = e.message;
      els.count.classList.add('ll-count-error');
      paint({});
    }
  }

  function check() {
    if (!doc) return;
    const l = level();
    let v;
    try {
      v = verdict(doc, l, mode, els.expr.value);
    } catch (e) {
      // Ошибка в эталоне уровня — это ошибка в JSON, а не в ответе
      els.verdict.replaceChildren(h('pre', { class: 'sql-error', role: 'alert', text: `Уровень описан с ошибкой: ${e.message}` }));
      return;
    }
    if (v.status === 'empty') {
      els.verdict.replaceChildren(h('p', { class: 'muted', text: v.message }));
      els.expr.focus();
      return;
    }
    const title = v.ok ? '✅ Верно' : v.status === 'error' ? '⚠️ Ошибка в выражении' : '❌ Пока не то';
    els.verdict.replaceChildren(h('div', { class: `quiz-feedback ${v.ok ? 'ok' : 'fail'}` },
      h('p', { class: 'quiz-verdict', text: title }), h('p', { class: 'll-message', text: v.message })));
    if (v.status === 'error') { paint({}); return; }
    const want = new Set(v.expected);
    paint({ good: v.found.filter(n => want.has(n)), extra: v.extra, miss: v.missing });
    if (v.ok && !solved.has(l.id)) {
      solved.add(l.id);
      store.set(KEY_SOLVED, [...solved]);
      renderNav();
      renderTask();
    }
    if (v.ok) renderSolution();
  }

  // ---------- события ----------

  els.frame.addEventListener('load', onFrameLoad);
  els.expr.addEventListener('input', () => {
    els.verdict.replaceChildren();
    saveDraft();
    live();
  });
  els.expr.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); check(); }
  });
  els.check.addEventListener('click', check);
  els.modes.forEach(r => r.addEventListener('change', () => {
    if (!r.checked) return;
    setMode(r.value);
    saveDraft();
    els.verdict.replaceChildren();
    live();
  }));
  els.hint.addEventListener('click', () => {
    els.hintText.hidden = !els.hintText.hidden;
    els.hint.setAttribute('aria-expanded', String(!els.hintText.hidden));
  });
  els.reset.addEventListener('click', () => {
    if (!window.confirm('Сбросить прогресс? Отметки о пройденных уровнях и черновики ответов будут удалены.')) return;
    store.remove(KEY_SOLVED, KEY_DRAFTS, KEY_CURRENT);
    solved.clear();
    drafts = {};
    openLevel(0, true);
  });
  els.code.addEventListener('mouseover', e => {
    const block = e.target.closest && e.target.closest('.ll-el');
    const el = block ? blockElements.get(block) : null;
    if (el !== hoverEl) { hoverEl = el; drawOverlay(); }
  });
  els.code.addEventListener('mouseleave', () => { hoverEl = null; drawOverlay(); });
  window.addEventListener('hashchange', () => {
    const index = levels.findIndex(l => `#${l.id}` === location.hash);
    if (index >= 0 && index !== current) openLevel(index, false);
  });
  // Высоту iframe подгоняем при смене ширины: от неё зависит перенос строк во фрагменте
  let stageWidth = 0;
  if (window.ResizeObserver) {
    new ResizeObserver(([entry]) => {
      if (Math.round(entry.contentRect.width) === stageWidth) return;
      stageWidth = Math.round(entry.contentRect.width);
      fitFrame();
    }).observe(els.stage);
  }
  else window.addEventListener('resize', fitFrame);

  // Стартовый уровень: из адреса, иначе последний открытый, иначе первый непройденный
  const fromHash = levels.findIndex(l => `#${l.id}` === location.hash);
  const saved = levels.findIndex(l => l.id === store.get(KEY_CURRENT, null));
  const firstOpen = levels.findIndex(l => !solved.has(l.id));
  openLevel(fromHash >= 0 ? fromHash : saved >= 0 ? saved : Math.max(0, firstOpen), false);
})();
