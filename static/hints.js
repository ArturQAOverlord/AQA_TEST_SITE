// Автодополнение в редакторе миссий. Словарь классов Playwright (методы, аргументы, допустимые
// значения) отдаёт /api/completions, а тип выражения перед точкой выводится из кода выше курсора:
// page.get_by_role("x").  → методы Locator, expect(page).  → проверки страницы и т. д.
window.LabHints = (function () {
  let API = { types: {}, globals: [], popular: [] };
  let popular = new Map();
  const unions = new Map();
  fetch('/api/completions')
    .then(r => (r.ok ? r.json() : null))
    .then(data => {
      if (!data) return;
      API = data;
      popular = new Map(data.popular.map((name, i) => [name, i]));
      unions.clear();
    })
    .catch(() => {});

  const KEYWORDS = ('False None True and as assert async await break class continue def del elif else except ' +
    'finally for from global if import in is lambda nonlocal not or pass raise return try while with yield').split(' ');
  const BUILTINS = ('self print len range str int float bool list dict set tuple sorted enumerate zip isinstance ' +
    'any all sum min max open').split(' ');
  const STR_METHODS = 'format join split strip lower upper replace startswith endswith splitlines find count isdigit'.split(' ');
  // Тип не вывелся — показываем члены самых ходовых классов, по популярности
  const FALLBACK = ['Locator', 'Page', 'LocatorAssertions', 'PageAssertions', 'APIResponseAssertions', 'BrowserContext', 'APIResponse'];
  const ASSERTS = ['LocatorAssertions', 'PageAssertions', 'APIResponseAssertions'];
  const ASSERT_FOR = { Locator: 'LocatorAssertions', Page: 'PageAssertions', APIResponse: 'APIResponseAssertions' };
  // Переменные без аннотаций (параметры lambda, фикстуры) — тип угадывается по имени
  const BY_NAME = {
    page: 'Page', popup: 'Page', new_page: 'Page', context: 'BrowserContext', browser: 'Browser',
    playwright: 'Playwright', route: 'Route', dialog: 'Dialog', download: 'Download', response: 'Response',
    file_chooser: 'FileChooser', re: 're', pytest: 'pytest',
  };
  const OPEN = '([{', CLOSE = ')]}';

  // Типы в разборе: имя класса или модуля, 'str', 'X[]' — список, 'Event:X' — with expect_*() as info,
  // 'self', 'Assert?' — какой-то expect(); '?' — не понять (подсказываем ходовое), '' — подсказывать нечего.

  // Код без содержимого строк и комментариев той же длины: скобки и точки внутри них не мешают разбору.
  // state — где кончается текст: в коде, в комментарии или в строке (start — начало её содержимого).
  function mask(text) {
    let out = '', state = { kind: 'code' };
    for (let i = 0; i < text.length;) {
      const c = text[i];
      if (c === '#') {
        let end = text.indexOf('\n', i);
        if (end < 0) { end = text.length; state = { kind: 'comment' }; }
        out += ' '.repeat(end - i);
        i = end;
      } else if (c === '"' || c === "'") {
        const q = text.startsWith(c.repeat(3), i) ? c.repeat(3) : c;
        let j = i + q.length;
        while (j < text.length && !text.startsWith(q, j) && (q.length === 3 || text[j] !== '\n')) j += text[j] === '\\' ? 2 : 1;
        if (j >= text.length) {
          state = { kind: 'string', quote: q, start: i + q.length };
          out += q + ' '.repeat(Math.max(0, text.length - i - q.length));
          break;
        }
        const closed = text.startsWith(q, j);
        out += q + ' '.repeat(j - i - q.length) + (closed ? q : '');
        i = closed ? j + q.length : j;
      } else {
        out += c;
        i++;
      }
    }
    return { m: out, state };
  }

  function closing(m, open) {
    for (let i = open, depth = 0; i < m.length; i++) {
      if (OPEN.includes(m[i])) depth++;
      else if (CLOSE.includes(m[i]) && --depth === 0) return i;
    }
    return -1;
  }

  function opening(m, close) {
    for (let i = close, depth = 0; i >= 0; i--) {
      if (CLOSE.includes(m[i])) depth++;
      else if (OPEN.includes(m[i]) && --depth === 0) return i;
    }
    return -1;
  }

  // Ближайшая незакрытая скобка перед pos
  function enclosing(m, pos) {
    for (let i = pos - 1, depth = 0; i >= 0; i--) {
      if (CLOSE.includes(m[i])) depth++;
      else if (OPEN.includes(m[i]) && depth-- === 0) return i;
    }
    return -1;
  }

  // Аргументы между from и to, разделённые запятыми верхнего уровня: [[начало, конец], …]
  function args(m, from, to) {
    const out = [];
    let start = from;
    for (let i = from, depth = 0; i < to; i++) {
      if (OPEN.includes(m[i])) depth++;
      else if (CLOSE.includes(m[i])) depth--;
      else if (m[i] === ',' && !depth) { out.push([start, i]); start = i + 1; }
    }
    out.push([start, to]);
    return out;
  }

  // Конец выражения с позиции s: до конца строки (с учётом скобок), двоеточия или закрывающей скобки
  function exprEnd(m, s, colon) {
    for (let i = s, depth = 0; i < m.length; i++) {
      if (OPEN.includes(m[i])) depth++;
      else if (CLOSE.includes(m[i])) { if (!depth--) return i; }
      else if (!depth && (m[i] === '\n' || (colon && m[i] === ':'))) return i;
    }
    return m.length;
  }

  // Начало цепочки, которая кончается в end: page.get_by_role("x").first
  function exprStart(m, end) {
    let i = end;
    for (;;) {
      const c = m[i - 1] || '';
      if (c === ')' || c === ']') {
        i = opening(m, i - 1);
        if (i < 0) return -1;
        const callee = /\w+$/.exec(m.slice(Math.max(0, i - 40), i));
        if (callee ? KEYWORDS.includes(callee[0]) : !/[)\]]/.test(m[i - 1] || '')) return i;
      } else if (c === '"' || c === "'") {
        return m.lastIndexOf(c, i - 2);
      } else if (/\w/.test(c)) {
        while (i > 0 && /\w/.test(m[i - 1])) i--;
        if (m[i - 1] !== '.') return i;
        i--;
      } else return i;
    }
  }

  function annotationType(text) {
    const names = text.match(/\w+/g) || [];
    return names.find(n => /^[A-Z]/.test(n) && API.types[n]) || (names.includes('str') ? 'str' : '');
  }

  // Где в коде выше курсора заводятся переменные: присваивания, параметры с аннотациями, with … as, for … in
  function analyze(before, after) {
    const { m, state } = mask(before);
    const bindings = [];
    const depth = new Uint16Array(m.length + 1);
    for (let i = 0, d = 0; i < m.length; i++) {
      depth[i] = d;
      if (OPEN.includes(m[i])) d++;
      else if (CLOSE.includes(m[i]) && d) d--;
    }
    for (const r of m.matchAll(/^[ \t]*((?:self\.)?[A-Za-z_]\w*)[ \t]*(?::([^=\n]+))?=(?!=)/gm)) {
      if (depth[r.index]) continue;  // name=… внутри многострочного вызова — это аргумент
      const s = r.index + r[0].length;
      bindings.push(r[2] ? { name: r[1], pos: r.index, type: annotationType(r[2]) }
        : { name: r[1], pos: r.index, expr: [s, exprEnd(m, s)] });
    }
    for (const r of m.matchAll(/\bdef\s+\w+\s*\(/g)) {
      const open = r.index + r[0].length - 1;
      const close = closing(m, open);
      for (const [a, b] of args(m, open + 1, close < 0 ? m.length : close)) {
        const p = /^\s*\**([A-Za-z_]\w*)\s*:([^=]+)/.exec(m.slice(a, b));
        if (p) bindings.push({ name: p[1], pos: a, type: annotationType(p[2]) });
      }
    }
    for (const r of m.matchAll(/\bwith\s/g)) {
      const s = r.index + r[0].length;
      for (const [a, b] of args(m, s, exprEnd(m, s, true))) {
        const w = /^([^]*?)\bas\s+([A-Za-z_]\w*)\s*$/.exec(m.slice(a, b));
        if (w) bindings.push({ name: w[2], pos: r.index, expr: [a, a + w[1].length] });
      }
    }
    for (const r of m.matchAll(/\bfor\s+([A-Za-z_]\w*)\s+in\s/g)) {
      const s = r.index + r[0].length;
      bindings.push({ name: r[1], pos: r.index, expr: [s, exprEnd(m, s, true)], each: true });
    }
    // Атрибуты и методы self — по всему файлу, не только выше курсора
    const rest = mask(after).m;
    const self = new Map();
    for (const r of (m + rest).matchAll(/\bself\.([A-Za-z_]\w*)\s*=(?!=)/g)) self.set(r[1], { n: r[1] });
    for (const r of (m + rest).matchAll(/\bdef\s+([A-Za-z_]\w*)\s*\(\s*self\b/g)) {
      if (!r[1].startsWith('__')) self.set(r[1], { n: r[1], p: [] });
    }
    return { text: before, m, rest, state, bindings, self };
  }

  function union(types) {
    const key = types.join();
    if (!unions.has(key)) {
      const seen = new Map();
      types.forEach(t => (API.types[t] || []).forEach(x => { if (!seen.has(x.n)) seen.set(x.n, x); }));
      const rank = x => (x.old ? 1e6 : 0) + (popular.has(x.n) ? popular.get(x.n) : 1e5);
      unions.set(key, [...seen.values()].sort((a, b) => rank(a) - rank(b) || a.n.localeCompare(b.n)));
    }
    return unions.get(key);
  }

  function members(ctx, t) {
    if (t === '?') return union(FALLBACK);
    if (t === 'Assert?') return union(ASSERTS);
    if (t === 'self') return [...ctx.self.values()];
    if (t === 'str') return STR_METHODS.map(n => ({ n, p: [] }));
    if (t.startsWith('Event:')) return [{ n: 'value', r: t.slice(6) }, { n: 'is_done', p: [] }];
    return API.types[t] || [];
  }

  // Переменная name, заведённая раньше позиции before; нет такой — угадываем по имени
  function resolve(ctx, name, before, depth) {
    let found = null;
    for (const b of ctx.bindings) if (b.name === name && b.pos < before && (!found || b.pos > found.pos)) found = b;
    if (!found) {
      if (name.includes('.')) return '?';
      return Object.hasOwn(BY_NAME, name) ? BY_NAME[name] : name.endsWith('_page') ? 'Page' : '?';
    }
    if (found.type !== undefined) return found.type;
    const t = typeOf(ctx, found.expr[0], found.expr[1], depth + 1, found.pos);
    if (!found.each) return t;
    return t.endsWith('[]') ? t.slice(0, -2) : t === '?' ? '?' : '';
  }

  // Тип выражения m[s:e]; переменные ищутся среди заведённых до before
  function typeOf(ctx, s, e, depth = 0, before = s) {
    const m = ctx.m;
    if (depth > 8) return '?';
    let i = s;
    while (i < e && /\s/.test(m[i])) i++;
    const word = () => { const st = i; while (i < e && /\w/.test(m[i])) i++; return m.slice(st, i); };
    const skip = () => { const j = closing(m, i); i = j + 1; return j >= 0 && j < e; };
    let t;
    if (m[i] === '(') {
      const open = i;
      if (!skip()) return '?';
      t = typeOf(ctx, open + 1, i - 1, depth + 1, before);
    } else if (m[i] === '"' || m[i] === "'") {
      i = m.indexOf(m[i], i + 1) + 1;
      if (!i) return '';
      t = 'str';
    } else if (/[A-Za-z_]/.test(m[i] || '')) {
      const name = word();
      if (m[i] === '(') {
        const open = i;
        if (!skip()) return '?';
        t = name === 'expect' ? ASSERT_FOR[typeOf(ctx, open + 1, argEnd(m, open), depth + 1, before)] || 'Assert?'
          : name === 'sync_playwright' ? 'Playwright' : name === 'str' ? 'str' : '?';
      } else if (name === 'self' && m[i] === '.' && i < e) {
        i++;
        t = resolve(ctx, 'self.' + word(), before, depth);
      } else {
        t = name === 'self' ? 'self' : resolve(ctx, name, before, depth);
      }
    } else {
      return /\d/.test(m[i] || '') ? '' : '?';
    }
    while (i < e) {
      if (m[i] === '.') {
        i++;
        const name = word();
        const member = members(ctx, t).find(x => x.n === name);
        t = member ? member.r || '' : t === '?' ? '?' : '';
        if (m[i] === '(' && !skip()) return '?';
      } else if (m[i] === '[') {
        if (!skip()) return '?';
        t = t.endsWith('[]') ? t.slice(0, -2) : t === '?' ? '?' : '';
      } else if (m[i] === '(') {
        if (!skip()) return '?';
        t = '?';
      } else break;
    }
    return t;
  }

  // Конец первого аргумента вызова, открытого скобкой open
  function argEnd(m, open) {
    for (let i = open + 1, depth = 0; i < m.length; i++) {
      if (OPEN.includes(m[i])) depth++;
      else if (CLOSE.includes(m[i]) && depth-- === 0) return i;
      else if (m[i] === ',' && !depth) return i;
    }
    return m.length;
  }

  // Вызов метода, в скобках которого стоит pos: параметры метода и где начался текущий аргумент
  function callAt(ctx, pos) {
    const m = ctx.m;
    const open = enclosing(m, pos);
    if (open < 0 || m[open] !== '(') return null;
    const name = (/\w+$/.exec(m.slice(Math.max(0, open - 60), open)) || [''])[0];
    const dot = open - name.length - 1;
    if (!name || m[dot] !== '.') return null;
    const s = exprStart(m, dot);
    const member = s < 0 ? null : members(ctx, typeOf(ctx, s, dot)).find(x => x.n === name);
    if (!member || !member.p) return null;
    const parts = args(m, open + 1, pos);
    const kwarg = ([a, b]) => /^\s*\w+\s*=(?!=)/.test(m.slice(a, b));
    const done = parts.slice(0, -1);
    return {
      params: member.p,
      arg: parts[parts.length - 1][0],
      positional: done.filter(p => !kwarg(p)).length,
      used: new Set(done.filter(kwarg).map(([a, b]) => /\w+/.exec(m.slice(a, b))[0])),
    };
  }

  // Сначала совпадения с начала имени (точные по регистру — раньше), потом, если набрано
  // хотя бы 2 символа, — по подстроке
  function rank(list, word, name = x => x, substring = false) {
    const w = word.toLowerCase();
    const exact = [], head = [], rest = [];
    for (const x of list) {
      const n = name(x);
      if (n.startsWith(word)) exact.push(x);
      else if (n.toLowerCase().startsWith(w)) head.push(x);
      else if (substring && w.length > 1 && n.toLowerCase().includes(w)) rest.push(x);
    }
    return exact.concat(head, rest);
  }

  function signature(params) {
    const s = params.map(p => (p.kw ? p.n + '=' : p.n)).join(', ');
    return '(' + (s.length > 40 ? s.slice(0, 39) + '…' : s) + ')';
  }

  const preview = v => (v ? v.slice(0, 3).map(x => `"${x}"`).join(' | ') + (v.length > 3 ? ' | …' : '') : '');

  function memberItems(ctx, t, word) {
    return rank(members(ctx, t), word, x => x.n, true).map(x => ({
      name: x.n, text: x.n, detail: x.p ? signature(x.p) : '', cls: x.old ? 'hint-old' : '',
    }));
  }

  function nameItems(ctx, start, word) {
    const out = [];
    const call = callAt(ctx, start);
    if (call && !ctx.m.slice(call.arg, start).trim()) {
      const kwargs = call.params.filter(p => (p.kw || p.d) && !call.used.has(p.n));
      out.push(...rank(kwargs, word, p => p.n).map(p => ({ name: p.n, text: p.n + '=', detail: preview(p.v), cls: 'hint-arg' })));
    }
    // Слова из файла, кроме недописанного под курсором
    const code = ctx.m.slice(0, start) + ' ' + ctx.rest.replace(/^\w+/, '');
    const names = new Set([...(code.match(/(?<![\w.])[A-Za-z_]\w*/g) || []), ...API.globals, ...BUILTINS, ...KEYWORDS]);
    out.push(...rank([...names], word).map(n => ({ name: n, text: n })));
    return out;
  }

  // from playwright.sync_api import … — классы и expect; другие импорты не подсказываем
  function importItems(line, word) {
    if (!/^\s*from\s+playwright\.sync_api\s+import\b/.test(line)) return [];
    return rank(API.globals.filter(n => n !== 're' && n !== 'pytest'), word).map(n => ({ name: n, text: n }));
  }

  // Строка — аргумент с известным набором значений: роль get_by_role, клавиша press, событие on…
  function stringHint(cm, ctx, cur) {
    const { quote, start } = ctx.state;
    if (quote.length === 3) return null;
    const open = enclosing(ctx.m, start - 1);
    const at = open >= 0 && ctx.m[open] === '[' ? open : start - 1;  // элемент списка: modifiers=["Shift"]
    const call = callAt(ctx, at);
    if (!call) return null;
    const head = ctx.m.slice(call.arg, at);
    const kw = /^\s*(\w+)\s*=\s*$/.exec(head);
    const param = kw ? call.params.find(p => p.n === kw[1])
      : head.trim() ? null : call.params.filter(p => !p.kw)[call.positional];
    if (!param || !param.v) return null;
    const typed = ctx.text.slice(start);
    const list = rank(param.v, typed);
    if (!list.length || param.v.includes(typed)) return null;
    return { list: list.map(v => toHint({ name: v, text: v, cls: 'hint-str' })), from: cm.posFromIndex(start), to: cur };
  }

  function toHint({ name, text, detail, cls }) {
    return {
      text,
      name,
      className: cls || null,
      render(el) {
        el.append(text);
        if (detail) {
          const d = document.createElement('span');
          d.className = 'hint-detail';
          d.textContent = detail;
          el.append(d);
        }
        if (cls === 'hint-old') el.title = 'Не рекомендуется: есть способ надёжнее';
      },
    };
  }

  // Подсказки для show-hint. Без options.explicit (Ctrl+Space) имена предлагаются, только когда что-то набрано.
  function hint(cm, options) {
    const cur = cm.getCursor();
    const ctx = analyze(cm.getRange(CodeMirror.Pos(0, 0), cur), cm.getRange(cur, CodeMirror.Pos(cm.lastLine())));
    if (ctx.state.kind === 'comment') return null;
    if (ctx.state.kind === 'string') return stringHint(cm, ctx, cur);
    const m = ctx.m;
    let start = m.length;
    while (start && /\w/.test(m[start - 1])) start--;
    const word = m.slice(start);
    if (/^\d/.test(word)) return null;
    const line = m.slice(m.lastIndexOf('\n', start - 1) + 1, start);
    let list;
    if (/^\s*(from|import)\s/.test(line)) {
      list = importItems(line, word);
    } else if (m[start - 1] === '.') {
      const s = exprStart(m, start - 1);
      if (s < 0 || s === start - 1) return null;
      list = memberItems(ctx, typeOf(ctx, s, start - 1), word);
    } else if (word || options.explicit) {
      list = nameItems(ctx, start, word);
    } else {
      return null;
    }
    // Слово уже набрано целиком — не мешаем: Enter должен перевести строку, а не заменить его
    if (!list.length || list.some(x => x.name === word)) return null;
    return { list: list.map(toHint), from: CodeMirror.Pos(cur.line, cur.ch - word.length), to: cur };
  }

  return { hint };
})();
