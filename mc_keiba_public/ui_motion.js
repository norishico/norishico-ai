/* AYO keiba ui_motion.js (2026-12-30)
 * 動きは「タブを開いた直後」だけ。オッズ更新などの再描画では動かさない。
 * 数字のカウントアップは最終値が元の文字列と必ず一致する。
 * 動きを減らす設定の端末では何もしない。 */
(function () {
  'use strict';
  if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  var WINDOW_MS = 1500;                 // タブ表示後、この時間内に出た要素だけ動かす
  var CARD_SEL = '.pace-card, .featured-card, .ct-card';
  var NUM_RE = /^\s*(\d{1,3}(?:\.\d+)?)\s*%\s*$/;
  var shownAt = {};                     // tab id -> 表示された時刻
  var io = null;
  var timers = [];

  function inWindow(el) {
    var t = el.closest && el.closest('[id^="tab-"]');
    if (!t) return false;
    var s = shownAt[t.id];
    return s && (Date.now() - s) < WINDOW_MS;
  }
  function vh() { return window.innerHeight || document.documentElement.clientHeight; }
  function inView(el) {
    var r = el.getBoundingClientRect();
    return r.bottom > 0 && r.top < vh();
  }

  function ensureIO() {
    if (io || !('IntersectionObserver' in window)) return;
    io = new IntersectionObserver(function (ents) {
      ents.forEach(function (e) {
        if (!e.isIntersecting) return;
        reveal(e.target);
        io.unobserve(e.target);
      });
    }, { rootMargin: '0px 0px -8% 0px' });
  }
  function reveal(el) {
    el.classList.add('um-show');
    el.classList.remove('um-pre');
    setTimeout(function () { el.classList.remove('um-show'); }, 500);
  }

  // ── 数字カウントアップ(表示中の%だけ) ──
  function countUp(el) {
    if (el.__umDone || el.children.length) return;
    var txt = el.textContent, m = NUM_RE.exec(txt);
    if (!m) return;
    el.__umDone = true;
    var to = parseFloat(m[1]), dec = (m[1].split('.')[1] || '').length;
    var t0 = null, dur = 600, last = null;
    function step(ts) {
      if (t0 === null) t0 = ts;
      var p = Math.min(1, (ts - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      if (last !== null && el.textContent !== last) return;      // アプリ側が書き換えたら中止
      var s = p >= 1 ? txt : (to * e).toFixed(dec) + '%';
      el.textContent = s; last = s;
      if (p < 1) requestAnimationFrame(step);
    }
    last = txt;
    requestAnimationFrame(step);
  }
  function countAll(root) {
    var n = 0;
    var els = root.querySelectorAll('span, td, div, b, strong');
    for (var i = 0; i < els.length && n < 150; i++) {
      var el = els[i];
      if (el.children.length || !NUM_RE.test(el.textContent)) continue;
      if (!inView(el)) continue;
      countUp(el); n++;
    }
  }

  function prepareCards(root) {
    ensureIO();
    var cards = root.querySelectorAll(CARD_SEL);
    for (var i = 0; i < cards.length; i++) {
      var c = cards[i];
      if (c.__umSeen) continue;
      c.__umSeen = true;
      if (!io || inView(c)) continue;      // 画面内のものは動かさない(見えているものを隠さない)
      c.classList.add('um-pre');
      io.observe(c);
    }
    // 取りこぼし防止: 4秒後に必ず全部表示
    var t = setTimeout(function () {
      var pre = document.querySelectorAll('.um-pre');
      for (var k = 0; k < pre.length; k++) reveal(pre[k]);
    }, 4000);
    timers.push(t);
  }

  var pending = {};
  function onTabShown(panel) {
    shownAt[panel.id] = Date.now();
    panel.classList.remove('um-tab-in'); void panel.offsetWidth; panel.classList.add('um-tab-in');
    setTimeout(function () { panel.classList.remove('um-tab-in'); }, 400);
    // 描画(fetch後)を待ちながら、窓の間に出てきた要素を処理
    var until = Date.now() + WINDOW_MS;
    (function tick() {
      prepareCards(panel); countAll(panel);
      if (Date.now() < until) pending[panel.id] = setTimeout(tick, 250);
    })();
  }

  function init() {
    var panels = document.querySelectorAll('[id^="tab-"]');
    // 最初に見えているタブは基準時刻だけ付ける(初回ロードでも出現アニメ)
    Array.prototype.forEach.call(panels, function (p) {
      var vis = p.style.display !== 'none';
      p.__umVis = vis;
      if (vis) onTabShown(p);
      new MutationObserver(function () {
        var now = p.style.display !== 'none';
        if (now && !p.__umVis) onTabShown(p);
        p.__umVis = now;
      }).observe(p, { attributes: true, attributeFilter: ['style'] });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
