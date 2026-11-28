// Shared page helpers (change panel-foundation, design D2).
// t(key, params): the text of a "js.*" catalog key in the page's language, read from the
// <script type="application/json" id="i18n"> block the server renders into every page.
// Plural texts pick their form with the browser's CLDR rules (Intl.PluralRules), the same
// rules the server uses through Babel.
(function () {
  const block = document.getElementById('i18n');
  let texts = {};
  try { texts = block ? JSON.parse(block.textContent) : {}; } catch (e) { texts = {}; }
  const plural = new Intl.PluralRules(document.documentElement.lang || 'en');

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
    return new Intl.NumberFormat(document.documentElement.lang || 'en',
      {minimumFractionDigits: digits || 0, maximumFractionDigits: digits || 0}).format(value);
  };
  window.fmtPercent = function (fraction, digits) {
    return new Intl.NumberFormat(document.documentElement.lang || 'en',
      {style: 'percent', minimumFractionDigits: digits || 0, maximumFractionDigits: digits || 0}).format(fraction);
  };
})();
