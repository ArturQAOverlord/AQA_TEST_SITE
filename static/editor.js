// Редактор теста на странице миссии: CodeMirror (если загрузился с CDN) или обычный textarea.
(function () {
  const box = document.getElementById('editor-box');
  if (!box) return;
  const slug = box.dataset.slug;
  const kind = box.dataset.kind;
  // API-миссии идут без браузера: вместо экрана и видео показываем журнал запросов теста
  const browser = box.dataset.browser !== 'false';
  const slowBox = document.getElementById('slow');
  const textarea = document.getElementById('code');
  const runBtn = document.getElementById('run');
  const saveState = document.getElementById('save-state');
  const result = document.getElementById('run-result');
  const summary = document.getElementById('run-summary');
  const output = document.getElementById('run-output');
  const starter = JSON.parse(document.getElementById('starter').textContent);

  let editor = null;
  if (window.CodeMirror) {
    editor = CodeMirror.fromTextArea(textarea, {
      mode: 'python',
      theme: 'material-darker',
      lineNumbers: true,
      indentUnit: 4,
      tabSize: 4,
      indentWithTabs: false,
      matchBrackets: true,
      extraKeys: {
        Tab: cm => (cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection('    ')),
        'Shift-Tab': cm => cm.indentSelection('subtract'),
        'Ctrl-Space': cm => cm.showHint({ hint: LabHints.hint, completeSingle: false, explicit: true }),
        'Ctrl-Enter': () => run(),
        'Cmd-Enter': () => run(),
        'Ctrl-S': () => save(),
        'Cmd-S': () => save(),
        'Ctrl-/': 'toggleComment',
        'Cmd-/': 'toggleComment',
      },
    });
    // Подсказки всплывают сами: после точки, на первой букве имени и в кавычках аргументов вроде get_by_role("…")
    editor.on('inputRead', (cm, change) => {
      if (change.origin !== '+input') return;
      const active = cm.state.completionActive;
      // Подсказывать больше нечего (слово набрано целиком) — закрываем сразу: иначе show-hint
      // до следующего кадра перехватывает Enter, и перевод строки теряется
      if (active) { if (!LabHints.hint(cm, active.options)) active.close(); return; }
      if (/[\w."']$/.test(change.text[change.text.length - 1])) cm.showHint({ hint: LabHints.hint, completeSingle: false });
    });
    editor.on('change', () => { saveState.textContent = 'есть несохранённые изменения'; });
  } else {
    textarea.classList.add('plain-editor');
    textarea.addEventListener('input', () => { saveState.textContent = 'есть несохранённые изменения'; });
    textarea.addEventListener('keydown', e => {
      if (e.key === 'Tab') {
        e.preventDefault();
        textarea.setRangeText('    ', textarea.selectionStart, textarea.selectionEnd, 'end');
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); run(); }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(); }
    });
  }
  const getCode = () => (editor ? editor.getValue() : textarea.value);
  const setCode = code => (editor ? editor.setValue(code) : (textarea.value = code));

  async function errorText(response) {
    try { return (await response.json()).error || `Ошибка ${response.status}`; }
    catch { return `Ошибка ${response.status}`; }
  }

  async function save() {
    const r = await fetch(`/api/solution/${slug}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code: getCode() }),
    });
    saveState.textContent = r.ok ? 'сохранён' : await errorText(r);
  }

  const VERDICTS = {
    0: ['ok', '✅ Тест прошёл'],
    1: kind === 'bug'
      ? ['warn', '❌ Тест упал. Для миссии «найди баг» это и нужно — убедись кнопкой «Запустить проверку», что он падает именно из-за бага']
      : ['fail', '❌ Тест упал — смотри причину в выводе ниже'],
    2: ['fail', '⚠ Прогон прерван: ошибка при сборе тестов (синтаксис, отступы или импорт)'],
    4: ['fail', '⚠ Ошибка запуска pytest'],
    5: ['fail', '⚠ pytest не нашёл тестов — функция должна называться test_…'],
    '-1': ['fail', '⏱ Тест не уложился в отведённое время и был остановлен'],
  };

  async function run() {
    if (runBtn.disabled) return;
    runBtn.disabled = true;
    const started = Date.now();
    const timer = setInterval(() => { runBtn.textContent = `⏳ Выполняется… ${Math.round((Date.now() - started) / 1000)} с`; }, 500);
    runBtn.textContent = '⏳ Выполняется…';
    result.classList.remove('hidden');
    summary.className = 'run-summary';
    summary.textContent = 'Запускаю pytest…';
    output.textContent = '';
    if (browser) startLive();
    try {
      const headed = document.getElementById('headed');
      const r = await fetch(`/api/run/${slug}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: getCode(), headed: headed ? headed.checked : false,
          slow: slowBox ? slowBox.checked : false }),
      });
      if (!r.ok) {
        summary.className = 'run-summary fail';
        summary.textContent = await errorText(r);
        return;
      }
      const data = await r.json();
      const [cls, text] = VERDICTS[data.exit_code] || ['fail', `⚠ pytest завершился с кодом ${data.exit_code}`];
      summary.className = 'run-summary ' + cls;
      summary.textContent = `${text} · ${data.duration} с`;
      output.textContent = data.output;
      saveState.textContent = 'сохранён';
      if (data.solved) document.getElementById('solved-badge').classList.remove('hidden');
      if (browser) showVideos(data.videos || [], slowBox ? slowBox.checked : false);
      if (data.api_log) showApiLog(data.api_log, !browser);
    } catch (e) {
      summary.className = 'run-summary fail';
      summary.textContent = 'Не удалось связаться с сервером: ' + e;
    } finally {
      stopLive();
      clearInterval(timer);
      runBtn.disabled = false;
      runBtn.textContent = '▶ Запустить';
    }
  }

  // Правая панель: песочница (своя копия страницы) и запись того, что делал тест в своём браузере
  const tabSandbox = document.getElementById('tab-sandbox');
  const tabVideo = document.getElementById('tab-video');
  const sandboxPane = document.getElementById('sandbox-pane');
  const videoPane = document.getElementById('video-pane');

  function selectTab(video) {
    tabSandbox.setAttribute('aria-selected', String(!video));
    tabVideo.setAttribute('aria-selected', String(video));
    sandboxPane.hidden = video;
    videoPane.hidden = !video;
    if (!video) videoPane.querySelectorAll('video').forEach(v => v.pause());
  }

  // Пока тест идёт, справа — живой экран его браузера: кадры приходят с сервера по WebSocket
  let liveSocket = null;

  function startLive() {
    stopLive();
    const status = document.createElement('p');
    status.className = 'preview-hint';
    status.textContent = 'Запускаю браузер теста…';
    const img = document.createElement('img');
    img.className = 'live-frame';
    img.alt = 'Экран браузера, в котором выполняется тест';
    img.hidden = true;
    videoPane.replaceChildren(status, img);
    tabVideo.disabled = false;
    selectTab(true);

    const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live/${slug}`);
    ws.binaryType = 'blob';
    let shown = null;
    ws.addEventListener('message', e => {
      if (typeof e.data === 'string') return;
      const next = URL.createObjectURL(e.data);
      img.onload = () => { if (shown) URL.revokeObjectURL(shown); shown = next; };
      img.src = next;
      img.hidden = false;
      status.className = 'preview-hint live-status';
      status.textContent = '● Идёт прогон — это экран браузера, в котором работает твой тест';
    });
    liveSocket = ws;
  }

  function stopLive() {
    if (liveSocket) liveSocket.close();
    liveSocket = null;
  }

  // Журнал запросов теста к учебному API: метод, путь, статус, а внутри — заголовки и тела
  function showApiLog(entries, replace) {
    const make = (tag, cls, text) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined) node.textContent = text;  // всё из журнала — только как текст
      return node;
    };
    const pretty = text => {
      try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; }
    };
    const headers = obj => Object.entries(obj || {}).map(([k, v]) => `${k}: ${v}`).join('\n');
    if (replace) videoPane.replaceChildren();
    tabVideo.disabled = false;
    videoPane.appendChild(make('h4', 'api-log-title', `Запросы теста к /api/shop/ · ${entries.length}`));
    if (!entries.length) {
      videoPane.appendChild(make('p', 'preview-hint', 'Тест не отправил ни одного запроса к /api/shop/.'));
    }
    entries.forEach(e => {
      const item = make('details', `api-call ${e.status < 400 ? 'ok' : 'fail'}`);
      const summary = make('summary');
      summary.append(make('b', 'api-call-method', e.method), ` ${e.path} → `,
        make('b', 'api-call-status', String(e.status)), make('span', 'muted', ` · ${e.ms} мс`));
      item.appendChild(summary);
      const request = [headers(e.request_headers), pretty(e.request_body || '')].filter(Boolean).join('\n\n');
      const response = [headers(e.response_headers), pretty(e.response_body || '')].filter(Boolean).join('\n\n');
      item.append(make('div', 'api-call-label', 'Запрос'), make('pre', '', request || '(без заголовков и тела)'),
        make('div', 'api-call-label', 'Ответ'), make('pre', '', response || '(пустое тело)'));
      videoPane.appendChild(item);
    });
    if (replace) selectTab(true);
  }

  function showVideos(urls, slow) {
    videoPane.replaceChildren();
    tabVideo.disabled = false;
    if (!urls.length) {
      const note = document.createElement('p');
      note.className = 'preview-hint';
      note.textContent = 'Записи нет: тест не открыл страницу через фикстуру page (или упал раньше).';
      videoPane.appendChild(note);
      selectTab(true);
      return;
    }
    const hint = document.createElement('p');
    hint.className = 'preview-hint';
    hint.textContent = 'Прогон завершён. Это запись того, что делал тест, — её можно пересмотреть, ' +
      'перемотать и замедлить в меню плеера.';
    videoPane.appendChild(hint);
    urls.forEach((url, i) => {
      if (urls.length > 1) {
        const label = document.createElement('p');
        label.className = 'video-label';
        label.textContent = `Страница ${i + 1} из ${urls.length}`;
        videoPane.appendChild(label);
      }
      const video = document.createElement('video');
      // Без замедления тест кликает быстрее, чем успеваешь заметить, — замедляем просмотр
      video.defaultPlaybackRate = slow ? 1 : 0.5;
      video.controls = true;
      video.muted = true;
      video.playsInline = true;
      video.autoplay = i === 0;
      video.src = url;
      videoPane.appendChild(video);
    });
    selectTab(true);
  }

  tabSandbox.addEventListener('click', () => selectTab(false));
  tabVideo.addEventListener('click', () => selectTab(true));

  runBtn.addEventListener('click', run);
  document.getElementById('save').addEventListener('click', save);
  document.getElementById('reset').addEventListener('click', () => {
    if (confirm('Заменить код в редакторе стартовым шаблоном? Сохранённый файл изменится, только когда ты нажмёшь «Сохранить» или «Запустить».')) setCode(starter);
  });
})();
