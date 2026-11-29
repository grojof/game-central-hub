// Shared page helpers (change panel-foundation, design D2 and D6).
//
// t(key, params): the text of a "js.*" catalog key in the page's language, read from the
// <script type="application/json" id="i18n"> block the server renders into every page. Plural
// texts pick their form with the browser's CLDR rules (Intl.PluralRules), the same rules the
// server uses through Babel.
//
// act(url, options): every request a page script makes. It sends HX-Request like htmx does, so
// the panel answers refusals the same way (an alert for the #alerts region), follows HX-Redirect
// (expired session, a deleted server), shows an alert when the panel cannot be reached, clears
// earlier alerts when the operator starts a new action, and re-enables what it disabled.
// It resolves to the Response when the action succeeded, or null otherwise.
(function () {
  const block = document.getElementById('i18n');
  let texts = {};
  try { texts = block ? JSON.parse(block.textContent) : {}; } catch (e) { texts = {}; }
  const lang = document.documentElement.lang || 'en';
  const plural = new Intl.PluralRules(lang);

  window.t = function (key, params) {
    const values = params || {};
    let entry = texts[key];
    if (entry === undefined) { return key; }
    if (typeof entry === 'object') {
      entry = entry[plural.select(Number(values.count))] || entry.other;
    }
    return entry.replace(/\{(\w+)\}/g, (match, name) => (name in values ? String(values[name]) : match));
  };

  // Numbers in the page's language (decimal comma in Spanish), like Babel does on the server.
  window.fmtNumber = function (value, digits) {
    return new Intl.NumberFormat(lang, {minimumFractionDigits: digits || 0, maximumFractionDigits: digits || 0})
      .format(value);
  };
  window.fmtPercent = function (fraction, digits) {
    return new Intl.NumberFormat(lang, {style: 'percent', minimumFractionDigits: digits || 0,
                                        maximumFractionDigits: digits || 0}).format(fraction);
  };

  // Sizes in binary units with one decimal, as i18n.fmt_size on the server.
  window.fmtSize = function (bytes) {
    let size = Number(bytes) || 0;
    if (size < 1024) { return fmtNumber(size, 0) + ' B'; }
    const units = ['KB', 'MB', 'GB', 'TB'];
    let unit = 0;
    size /= 1024;
    while (size >= 1024 && unit < units.length - 1) { size /= 1024; unit += 1; }
    return fmtNumber(size, 1) + ' ' + units[unit];
  };

  // Text for innerHTML: never let names or messages become markup.
  window.esc = function (value) {
    const span = document.createElement('span');
    span.textContent = value === undefined || value === null ? '' : String(value);
    return span.innerHTML;
  };

  // copyText(text, button): copy exactly `text` (an address:port, an invite code). On plain HTTP
  // over the LAN navigator.clipboard does not exist (it needs HTTPS or localhost), so a hidden
  // selected textarea and execCommand('copy') do it; if both fail the value is selected for Ctrl+C
  // (design D8). The button says what happened, announced to screen readers.
  window.copyText = async function (text, button) {
    let copied = false;
    if (window.isSecureContext && navigator.clipboard && navigator.clipboard.writeText) {
      try { await navigator.clipboard.writeText(text); copied = true; } catch (e) { copied = false; }
    }
    if (!copied) {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      try { copied = document.execCommand('copy'); } catch (e) { copied = false; }
      area.remove();
    }
    const row = button ? button.closest('[data-copy-row]') : null;
    if (!copied && row) {                         // let the operator copy it by hand
      const code = row.querySelector('code');
      if (code) { const range = document.createRange(); range.selectNodeContents(code);
                  const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range); }
    }
    const label = button ? button.querySelector('[data-copy-label]') : null;
    if (label) {
      const original = label.dataset.original || label.textContent;
      label.dataset.original = original;
      label.textContent = copied ? t('js.ui.copied') : t('js.ui.copy_failed');
      button.setAttribute('aria-live', 'polite');
      clearTimeout(button._copyTimer);
      button._copyTimer = setTimeout(() => { label.textContent = original; }, 2000);
    }
    return copied;
  };

  function alertsRegion() { return document.getElementById('alerts'); }

  window.clearAlerts = function () {
    const region = alertsRegion();
    if (region) region.replaceChildren();
  };

  // An alert built in the page (network failure): same look as the server's alert fragment.
  window.showAlert = function (text) {
    const region = alertsRegion();
    if (!region) { return; }
    const box = document.createElement('div');
    box.setAttribute('role', 'alert');
    box.dataset.alert = 'error';
    box.className = 'flex items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-lg ' +
                    'bg-red-950 border-red-700 text-red-200';
    const message = document.createElement('p');
    message.className = 'flex-1 min-w-0 whitespace-pre-line break-words';
    message.textContent = text;
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'shrink-0 opacity-70 hover:opacity-100';
    close.setAttribute('aria-label', t('js.ui.dismiss'));
    close.textContent = '✕';
    close.addEventListener('click', () => box.remove());
    box.append(message, close);
    region.prepend(box);
  };

  window.act = async function (url, options) {
    const opts = options || {};
    const lock = (opts.lock || []).filter(Boolean);
    const quiet = !!opts.quiet;                  // background reads: no alert when they fail
    if (!quiet) { clearAlerts(); }
    lock.forEach(el => { el.disabled = true; });
    const headers = {'HX-Request': 'true', 'HX-Current-URL': location.href};
    let body = opts.body;
    if (opts.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(opts.json);
    }
    let res = null;
    try {
      res = await fetch(url, {method: opts.method || 'GET', headers: headers, body: body});
    } catch (e) {
      if (!quiet) { showAlert(t('js.error.network')); }
    }
    try {
      if (!res) { return null; }
      const redirect = res.headers.get('HX-Redirect');
      if (redirect) { location.href = redirect; return null; }
      if (res.headers.get('HX-Refresh') === 'true') { location.reload(); return null; }
      if (res.ok) { return res; }
      if (!quiet) {
        const html = await res.text();
        const region = alertsRegion();
        if (res.headers.get('HX-Retarget') === '#alerts' && region) {
          region.insertAdjacentHTML('afterbegin', html);
        } else {
          showAlert(t('js.error.unexpected'));
        }
      }
      return null;
    } finally {
      lock.forEach(el => { el.disabled = false; });
      document.dispatchEvent(new CustomEvent('panel:action-done', {detail: {url: url, ok: !!(res && res.ok)}}));
    }
  };

  // liveUpdates(opts): the page's live fragments over one EventSource (design D3).
  //   url       the stream;
  //   events    the event names to listen to; target(name) gives the id of the element whose
  //             content the event's HTML replaces;
  //   fallback  [{url, target, every, when}] asked with act() while the stream is not available
  //             (every 0: once; when(): only if it returns true);
  //   note      id of the element shown while updates are delayed.
  // The stream closes while the tab is hidden and reopens with a fresh snapshot. When it fails, a
  // normal route is asked once (a 401 takes the page to the login page), the page polls at the old
  // intervals and tries the stream again after 5, 10, 20, 40, 60 s and then every 60 s.
  window.liveUpdates = function (opts) {
    let source = null;
    let retry = null;
    let delay = 5000;
    let timers = [];
    const note = opts.note ? document.getElementById(opts.note) : null;

    function swap(id, html) {
      const el = document.getElementById(id);
      if (!el) { return; }
      el.innerHTML = html;
      if (window.htmx) { htmx.process(el); }
      document.dispatchEvent(new CustomEvent('panel:live', {detail: {target: id}}));
    }
    function stopPolling() { timers.forEach(clearInterval); timers = []; }
    function delayed(on) {
      if (note) { note.hidden = !on; }
      document.documentElement.dataset.live = on ? 'delayed' : 'on';
    }
    function poll() {
      stopPolling();
      (opts.fallback || []).forEach(f => {
        const run = async () => {
          if (f.when && !f.when()) { return; }
          const res = await act(f.url, {quiet: true});
          if (res) { swap(f.target, await res.text()); }
        };
        run();
        if (f.every) { timers.push(setInterval(run, f.every)); }
      });
    }
    function close() {
      if (source) { source.close(); source = null; }
    }
    async function fail() {
      close();
      const probe = (opts.fallback || [])[0];
      if (probe) { await act(probe.url, {quiet: true}); }   // 401: act() follows HX-Redirect to the login page
      if (document.hidden) { return; }
      delayed(true);
      poll();
      clearTimeout(retry);
      retry = setTimeout(open, delay);
      delay = Math.min(delay * 2, 60000);
    }
    function open() {
      clearTimeout(retry);
      close();
      if (document.hidden) { return; }
      source = new EventSource(opts.url);
      source.onopen = () => { delay = 5000; stopPolling(); delayed(false); };
      source.onerror = () => { fail(); };
      source.addEventListener('session', () => { fail(); });
      (opts.events || []).forEach(name => {
        source.addEventListener(name, (evt) => { swap(opts.target(name), evt.data); });
      });
    }
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { close(); stopPolling(); clearTimeout(retry); } else { open(); }
    });
    window.addEventListener('pagehide', () => { close(); stopPolling(); clearTimeout(retry); });
    open();
    return {close: close};
  };

  // liveConsole(opts): the console follows a server's output only while the operator keeps it live
  // (spec server-console, design D7).
  //   url      the console stream (the source is added as ?source=);
  //   output   the element that holds the lines; button the Live toggle; state the paused message;
  //   source   the source <select>; onLines(nodes) is called after lines are added;
  //   maxLines the most lines kept on the page (the oldest go first).
  // It pauses when the tab is hidden, when the page is left, after idleMs without activity and
  // when the panel ends the stream (time cap or connection lost), and says why.
  window.liveConsole = function (opts) {
    const output = document.getElementById(opts.output);
    const button = document.getElementById(opts.button);
    const state = document.getElementById(opts.state);
    const source = opts.source ? document.getElementById(opts.source) : null;
    const maxLines = opts.maxLines || 2000;
    const idleMs = window.GH_CONSOLE_IDLE_MS || opts.idleMs || 10 * 60 * 1000;
    let stream = null;
    let lastActivity = Date.now();
    let idleTimer = null;

    function say(text) { if (state) { state.textContent = text || ''; } }
    function line(level, text) {
      const div = document.createElement('div');
      div.className = 'log-line log-' + level;
      div.dataset.level = level;
      div.textContent = text;                       // text only: never HTML from a game
      return div;
    }
    function add(nodes) {
      if (!nodes.length) { return; }
      const atBottom = output.scrollHeight - output.scrollTop - output.clientHeight < 40;
      let box = output.querySelector('.log-lines');
      if (!box) {
        output.textContent = '';
        box = document.createElement('div');
        box.className = 'log-lines font-mono text-xs';
        box.setAttribute('translate', 'no');
        output.appendChild(box);
      }
      nodes.forEach(n => box.appendChild(n));
      while (box.childElementCount > maxLines) { box.firstElementChild.remove(); }
      if (opts.onLines) { opts.onLines(nodes); }
      if (atBottom) { output.scrollTop = output.scrollHeight; }
    }
    function pause(reason) {
      if (!stream) { return; }
      stream.close();
      stream = null;
      clearInterval(idleTimer);
      button.setAttribute('aria-pressed', 'false');
      say(t('js.console.paused.' + reason));
      document.dispatchEvent(new CustomEvent('panel:console', {detail: {live: false, reason: reason}}));
    }
    function start() {
      if (stream || document.hidden) { return; }
      output.textContent = '';
      say('');
      const where = source ? '?source=' + encodeURIComponent(source.value) : '';
      stream = new EventSource(opts.url + where);
      button.setAttribute('aria-pressed', 'true');
      lastActivity = Date.now();
      stream.addEventListener('lines', (evt) => {
        const chunk = JSON.parse(evt.data);
        const nodes = [];
        if (chunk.partial) { nodes.push(line('info', t('js.console.earlier'))); }
        if (chunk.skipped) { nodes.push(line('warn', t('js.console.skipped', {size: fmtSize(chunk.skipped)}))); }
        chunk.lines.forEach(([level, text]) => nodes.push(line(level, text)));
        add(nodes);
      });
      stream.addEventListener('missing', (evt) => { say(evt.data); });
      stream.addEventListener('paused', (evt) => { pause(evt.data === 'limit' ? 'limit' : 'lost'); });
      stream.addEventListener('session', () => { pause('lost'); act(location.pathname, {quiet: true}); });
      stream.onerror = () => { pause('lost'); };
      idleTimer = setInterval(() => { if (Date.now() - lastActivity >= idleMs) { pause('idle'); } },
                              Math.min(idleMs, 30000));
      document.dispatchEvent(new CustomEvent('panel:console', {detail: {live: true}}));
    }
    button.addEventListener('click', () => { if (stream) { pause('manual'); } else { start(); } });
    ['pointerdown', 'keydown', 'wheel', 'touchstart'].forEach(name =>
      document.addEventListener(name, () => { lastActivity = Date.now(); }, {passive: true}));
    document.addEventListener('visibilitychange', () => { if (document.hidden) { pause('hidden'); } });
    window.addEventListener('pagehide', () => { pause('left'); });
    if (source) { source.addEventListener('change', () => { if (stream) { pause('manual'); start(); } }); }
    return {start: start, pause: pause, isLive: () => !!stream};
  };

  // Waiting for the panel to come back after Update (change panel-updates D7). The page polls the
  // update status; while the panel restarts the request fails or answers 502/503, which means
  // "still updating". Once the update has an outcome it reloads the System page, which shows it.
  window.waitForUpdate = function (el) {
    if (!el || el.dataset.waiting) { return; }
    el.dataset.waiting = '1';
    const every = window.GH_UPDATE_POLL_MS || 3000;
    const giveUp = Date.now() + (window.GH_UPDATE_GIVE_UP_MS || 10 * 60 * 1000);
    const note = el.querySelector('[data-update-note]');
    const say = (text) => { if (note) { note.textContent = text; } };
    async function poll() {
      try {
        const res = await fetch('/system/update/status', {headers: {Accept: 'application/json'}, cache: 'no-store',
                                                          redirect: 'manual'});
        if (res.ok) {
          const state = await res.json();
          if (state.status && state.status !== 'running') {
            // A reload, not only a new anchor: the System page shows the outcome.
            if (location.pathname === '/system') { location.hash = 'updates'; location.reload(); } else { location.href = '/system#updates'; }
            return;
          }
          say('');
        } else {
          say(t('js.update.restarting'));
        }
      } catch (e) {
        say(t('js.update.restarting'));
      }
      if (Date.now() > giveUp) { say(t('js.update.slow')); return; }
      setTimeout(poll, every);
    }
    setTimeout(poll, every);
  };
  function watchUpdate() { window.waitForUpdate(document.querySelector('[data-update-progress]')); }
  document.addEventListener('htmx:after:swap', watchUpdate);
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', watchUpdate); } else { watchUpdate(); }

  // A new action started through htmx (not a periodic GET refresh) clears the earlier alerts.
  document.addEventListener('htmx:before:request', (evt) => {
    const ctx = evt.detail && evt.detail.ctx;
    const method = ctx && ctx.request ? String(ctx.request.method || 'GET').toUpperCase() : 'GET';
    if (method !== 'GET') { clearAlerts(); }
  });
})();
