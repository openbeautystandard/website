// Code lookup: the table works without this; it only narrows the rows. ?q=01.04 opens filtered.
(function () {
  'use strict';
  var q = document.getElementById('q');
  var cat = document.getElementById('cat');
  var count = document.getElementById('count');
  var rows = Array.prototype.slice.call(document.querySelectorAll('tr.term'));
  function apply() {
    var w = q.value.toLowerCase().trim();
    var c = cat.value;
    var n = 0;
    var isCode = /^\d{1,2}(\.\d{0,2}){0,2}$/.test(w);   // a code is looked up from its start: 01.04 is Hair color and under it
    rows.forEach(function (r) {
      var hit = (!c || r.dataset.cat === c) && (!w || (isCode ? r.id.indexOf(w) === 0 : r.dataset.find.indexOf(w) >= 0));
      r.hidden = !hit;
      if (hit) n++;
    });
    count.textContent = (w || c) ? n + ' matching' : '';
  }
  q.addEventListener('input', apply);
  cat.addEventListener('change', apply);
  var start = new URLSearchParams(location.search).get('q');
  if (start) { q.value = start; apply(); }
})();
