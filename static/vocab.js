// Vocabulary filter: the tree works without this; it only narrows what's shown.
(function () {
  'use strict';
  var q = document.getElementById('q');
  var cat = document.getElementById('cat');
  var count = document.getElementById('count');
  var terms = Array.prototype.slice.call(document.querySelectorAll('.term'));
  var cats = Array.prototype.slice.call(document.querySelectorAll('details.cat'));
  function apply() {
    var words = q.value.toLowerCase().trim();
    var c = cat.value;
    var shown = 0;
    terms.forEach(function (t) {
      var hit = (!c || t.dataset.cat === c) && (!words || t.dataset.find.indexOf(words) >= 0);
      t.hidden = !hit;
      if (hit) shown++;
    });
    // a service stays visible when one of its techniques matches
    terms.forEach(function (t) {
      if (!t.hidden) {
        var p = t.parentElement && t.parentElement.closest('.term');
        if (p) p.hidden = false;
      }
    });
    cats.forEach(function (d) {
      d.hidden = (!!c && d.dataset.cat !== c) || (!!words && !d.querySelector('.term:not([hidden])'));
      if (words) d.open = true;
    });
    count.textContent = (words || c) ? shown + ' matching' : '';
  }
  q.addEventListener('input', apply);
  cat.addEventListener('change', apply);
  var start = new URLSearchParams(location.search).get('q');
  if (start) { q.value = start; apply(); }
})();
