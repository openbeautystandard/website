// OBS playground: runs the reference reader (vocabulary.py) in the browser with Pyodide.
// Nothing typed here leaves the page.
(function () {
  'use strict';
  var cfg = window.OBS_PG;
  var run = document.getElementById('run');
  var jsonBtn = document.getElementById('json');
  var copyBtn = document.getElementById('copy');
  var state = document.getElementById('state');
  var out = document.getElementById('out');
  var jsonOut = document.getElementById('jsonout');
  var py = null;
  var last = [];

  var PY = [
    'import json, sys',
    "sys.path.insert(0, '/obs')",
    'import vocabulary as v',
    "TAX = v.load('/obs/taxonomy')",
    'def read_all(raw):',
    '    rows = json.loads(raw)',
    '    out = []',
    '    for r in rows:',
    "        c = v.classify_line(r['text'], r.get('heading'), price_type=r.get('price_type'), price_unit=r.get('price_unit'), tax=TAX)",
    '        key = c.price_key(TAX)',
    '        facets = {}',
    "        for f in ('line', 'visit', 'audience', 'client', 'extent', 'length', 'area', 'level', 'basis'):",
    '            val = getattr(c, f)',
    '            if val != TAX.facets[f].default:',
    '                facets[f] = val',
    "        out.append({'text': r['text'], 'heading': r.get('heading'), 'price': r.get('price'),",
    "                    'concepts': [{'key': k, 'code': TAX.terms[k].code, 'label': TAX.terms[k].label} for k in c.services],",
    "                    'facets': facets, 'via': c.via, 'out_of_scope': c.out_of_scope,",
    "                    'price_group': '|'.join(key) if key else None, 'evidence': c.evidence})",
    '    return json.dumps(out)'
  ].join('\n');

  function parse(text) {
    var heading = null, rows = [];
    text.split('\n').forEach(function (raw) {
      var line = raw.trim();
      if (!line) return;
      if (/:\s*$/.test(line)) { heading = line.replace(/:\s*$/, '').trim(); return; }
      var m = line.match(/\s*(?:[—–-]\s*)?(from\s+)?\$\s?(\d+(?:\.\d+)?)(\s*(?:\/|per)\s*(unit|units|hour|hr))?\s*$/i);
      var row = {text: line, heading: heading, price: null, price_type: 'fixed', price_unit: null};
      if (m) {
        row.text = line.slice(0, m.index).replace(/[\s·—–-]+$/, '').trim();
        row.price = '$' + m[2];
        if (m[1]) { row.price_type = 'from'; row.price = 'from ' + row.price; }
        if (m[4]) {
          var unit = m[4].toLowerCase();
          if (unit.indexOf('h') === 0) { row.price_type = 'hourly'; row.price += '/hour'; }
          else { row.price_type = 'per_unit'; row.price += ' per unit'; }
        }
      }
      if (row.text) rows.push(row);
    });
    return rows;
  }

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }

  function status(r) {
    if (r.out_of_scope) return 'out of scope';
    if (!r.concepts.length) return 'abstained: no concept';
    if (r.price_group) return 'compared within its price group';
    if (r.concepts.length > 1) return 'a combination: not compared';
    var f = r.facets;
    if (f.line && f.line !== 'service') return 'a ' + f.line.replace('_', '-') + ': not compared';
    if (f.audience && f.audience !== 'women') return 'for ' + f.audience + ': not compared with adults’ prices';
    if (f.basis && ['from', 'range'].indexOf(f.basis) < 0) return 'priced ' + f.basis.replace('_', ' ') + ': not compared';
    if (f.level && f.level !== 'stylist' && f.level !== 'senior') return 'a ' + f.level + ' price: not compared';
    if (f.client === 'new') return 'a new-client price: not compared';
    return 'placed in a category only: not compared';
  }

  function render(rows) {
    out.textContent = '';
    var table = el('table', 'readings');
    var head = el('thead'); var tr = el('tr');
    ['Line', 'Under', 'Price', 'Code and concept', 'Facets', 'Comparison', 'Why'].forEach(function (h) { var th = el('th', null, h); th.scope = 'col'; tr.appendChild(th); });
    head.appendChild(tr); table.appendChild(head);
    var body = el('tbody');
    rows.forEach(function (r) {
      var row = el('tr');
      if (!r.concepts.length || r.out_of_scope) row.className = 'muted';
      row.appendChild(el('td', null, r.text));
      row.appendChild(el('td', null, r.heading || '—'));
      row.appendChild(el('td', null, r.price || '—'));
      var c = el('td');
      if (r.concepts.length) {
        r.concepts.forEach(function (k, i) {
          if (i) c.appendChild(document.createTextNode(' + '));
          c.appendChild(el('code', null, k.code)); c.appendChild(document.createTextNode(' '));
          var a = el('a', null, k.label); a.href = '/concepts/' + encodeURIComponent(k.code) + '/';
          c.appendChild(a);
        });
      } else c.textContent = 'nothing';
      row.appendChild(c);
      var f = el('td');
      Object.keys(r.facets).forEach(function (k) { f.appendChild(el('span', 'chip', k + ': ' + r.facets[k])); });
      if (!f.childNodes.length) f.textContent = '—';
      row.appendChild(f);
      var g = el('td');
      g.appendChild(el('span', null, status(r)));
      if (r.price_group) { g.appendChild(el('br')); g.appendChild(el('code', null, r.price_group)); }
      row.appendChild(g);
      row.appendChild(el('td', 'quiet', (r.via ? 'from the ' + (r.via === 'name' ? 'line' : r.via === 'section' ? 'heading' : 'business') + ': ' : '') + r.evidence.join(', ')));
      body.appendChild(row);
    });
    table.appendChild(body);
    var wrap = el('div', 'scroll'); wrap.appendChild(table); out.appendChild(wrap);
  }

  function readMenu() {
    var rows = parse(document.getElementById('menu').value);
    if (rows.length > cfg.maxLines) { state.textContent = 'Up to ' + cfg.maxLines + ' lines; read the first ' + cfg.maxLines + '.'; rows = rows.slice(0, cfg.maxLines); }
    else state.textContent = rows.length + ' lines read.';
    var input = rows.map(function (r) { return {text: r.text, heading: r.heading, price_type: r.price_type, price: r.price}; });
    last = JSON.parse(py.globals.get('read_all')(JSON.stringify(input)));
    render(last);
    jsonOut.textContent = JSON.stringify(last, null, 1);
    jsonBtn.disabled = false; copyBtn.disabled = false;
  }

  async function boot() {
    try {
      py = await loadPyodide();
      await py.loadPackage('pyyaml');
      py.FS.mkdirTree('/obs/taxonomy');
      for (var i = 0; i < cfg.files.length; i++) {
        var f = cfg.files[i];
        var res = await fetch(f.url);
        if (!res.ok) throw new Error(f.url + ': ' + res.status);
        py.FS.writeFile(f.path, await res.text());
      }
      py.runPython(PY);
      run.disabled = false; run.textContent = 'Read the menu';
      readMenu();
    } catch (e) {
      run.textContent = 'The reader couldn’t load';
      state.textContent = 'The reader couldn’t load in this browser: ' + e.message;
    }
  }

  run.addEventListener('click', readMenu);
  Array.prototype.forEach.call(document.querySelectorAll('button.preset'), function (b) {
    b.addEventListener('click', function () {
      var p = (cfg.presets || []).filter(function (x) { return x.id === b.dataset.preset; })[0];
      if (!p) return;
      document.getElementById('menu').value = p.menu;
      Array.prototype.forEach.call(document.querySelectorAll('button.preset'), function (o) { o.classList.toggle('on', o === b); });
      if (py) readMenu();
    });
  });
  jsonBtn.addEventListener('click', function () { jsonOut.hidden = !jsonOut.hidden; jsonBtn.textContent = jsonOut.hidden ? 'Show JSON' : 'Hide JSON'; });
  copyBtn.addEventListener('click', function () {
    if (navigator.clipboard) navigator.clipboard.writeText(jsonOut.textContent).then(function () { state.textContent = 'JSON copied.'; });
  });
  boot();
})();
