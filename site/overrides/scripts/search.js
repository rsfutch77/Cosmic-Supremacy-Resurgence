// Searches the site's text index in the browser (Opquast 168 to 170). The
// words searched are in the address, so a result list can be bookmarked, and
// the box keeps them for another try.
(function () {
  var SHOWN = 50;      // results listed
  var AROUND = 90;     // characters of text either side of the first match

  var q = (new URLSearchParams(location.search).get('q') || '').trim();
  var box = document.getElementById('q');
  var status = document.getElementById('status');
  var list = document.getElementById('results');
  box.value = q;
  if (!q) { box.focus(); return; }
  document.title = 'Search: ' + q + ' - Cosmic Supremacy';
  status.textContent = 'Searching…';

  var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
  // Each word matches at the start of a word: "ship" finds "ships", not "membership".
  var starts = terms.map(function (t) {
    return new RegExp('(^|[^a-z0-9])' + t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
  });

  function count(text, i) {
    var re = starts[i], n = 0;
    re.lastIndex = 0;
    while (n < 10 && re.exec(text)) n++;
    return n;
  }

  // Where the word first starts in text, or -1.
  function find(text, i, from) {
    var re = starts[i];
    re.lastIndex = from || 0;
    var m = re.exec(text);
    return m ? m.index + m[1].length : -1;
  }

  // Text with each search word wrapped in <mark>, built as nodes.
  function marked(parent, text) {
    var at = 0;
    while (at < text.length) {
      var next = -1, len = 0;
      terms.forEach(function (t, k) {
        var i = find(text, k, at);
        if (i >= 0 && (next < 0 || i < next)) { next = i; len = t.length; }
      });
      if (next < 0) break;
      parent.appendChild(document.createTextNode(text.slice(at, next)));
      var m = document.createElement('mark');
      m.textContent = text.slice(next, next + len);
      parent.appendChild(m);
      at = next + len;
    }
    parent.appendChild(document.createTextNode(text.slice(at)));
  }

  function snippet(text) {
    var first = -1;
    terms.forEach(function (t, k) {
      var i = find(text, k);
      if (i >= 0 && (first < 0 || i < first)) first = i;
    });
    if (first < 0) return text.slice(0, AROUND * 2) + (text.length > AROUND * 2 ? '…' : '');
    var start = Math.max(0, first - AROUND), end = Math.min(text.length, first + AROUND);
    return (start ? '…' : '') + text.slice(start, end) + (end < text.length ? '…' : '');
  }

  fetch('/search_index.json').then(function (r) {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(function (pages) {
    var hits = [];
    pages.forEach(function (p) {
      var score = 0;
      for (var i = 0; i < terms.length; i++) {
        var inTitle = find(p[1], i) >= 0, n = count(p[3], i);
        if (!inTitle && !n) return;
        score += (inTitle ? 20 : 0) + n;
      }
      hits.push([score, p]);
    });
    hits.sort(function (a, b) { return b[0] - a[0] || a[1][1].localeCompare(b[1][1]); });

    if (!hits.length) {
      status.textContent = 'No page has every word of “' + q + '”. Try fewer or shorter words.';
      return;
    }
    status.textContent = (hits.length === 1 ? 'One page has' : hits.length + ' pages have') +
      ' every word of “' + q + '”' +
      (hits.length > SHOWN ? '; the best ' + SHOWN + ' are listed.' : '.');
    hits.slice(0, SHOWN).forEach(function (h) {
      var p = h[1], li = document.createElement('li'), a = document.createElement('a');
      a.href = p[0];
      marked(a, p[1]);
      li.appendChild(a);
      var where = document.createElement('span');
      where.className = 'section';
      where.textContent = p[2];
      li.appendChild(where);
      var s = document.createElement('p');
      s.className = 'snippet';
      marked(s, snippet(p[3]));
      li.appendChild(s);
      list.appendChild(li);
    });
  }).catch(function () {
    status.textContent = 'The search did not load. The site map lists every page.';
  });
})();
