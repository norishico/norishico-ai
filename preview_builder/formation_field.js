// 縦向きコース図(隊列+内外の横位置)プレビュー用 純関数群。
// 【重要】横位置(内外)は表示専用の決め打ち推定。確率・順位・JSONは一切変えない。乱数なし(再読込で配置不変)。
// 下記の係数は実データにフィットしたものではなく、見た目用の暫定値。
(function (root) {
  'use strict';

  // ── 見た目用定数(実データにフィットしたものではなく、見た目用の暫定値) ──
  // 行分け: 隣との差(gaps_between,馬身)がROW_GAP以上なら必ず別の行。
  // 行の先頭馬との累積差がROW_SPAN以上でも別の行(馬身差が小さい馬同士だけを同じ行に)。
  // 時点が進むほど馬群は詰まる(後方ほど固まるのはgapsが詰まる場合のみ自然に出る)。
  const ROW_GAP  = { start: 1.1, corner3: 1.4, corner4: 1.7 };
  const ROW_SPAN = { start: 1.4, corner3: 2.4, corner4: 3.2 };
  const GAP_BREAK_M = 1.5;                // これ以上は行間を少し空ける
  const LANES = 4;
  // 行の最大頭数(頭数に応じた上限): 小頭数2 / 中頭数3 / 多頭数4。序盤は1つ減らす(最低2)
  function maxPerRow(n, stageKey) {
    const base = n <= 8 ? 2 : n <= 12 ? 3 : 4;
    return stageKey === 'start' ? Math.max(2, base - 1) : base;
  }
  const SINGLE_WIDTH = { start: 3, corner3: 2.5, corner4: 3 };   // 単独行 lane=round(s*幅)
  const STYLE_TERM = { '逃げ': -0.25, '先行': -0.10, '差し': 0.05, '追い込み': 0.10 };
  const G_COEF = { corner3: 0.6, corner4: 0.8 };
  const SURGE_RANKS = 2;                  // 3角→4角で2つ以上順位を上げた差し・追込
  const SURGE_BONUS = 0.25;
  // 脚質ラベル(形+色+文字で区別。色覚多様性配慮: Okabe-Ito系)
  const STYLE_TAG = {
    '逃げ':     { ch: '逃', shape: 'sq', fill: '#D55E00', text: '#fff' },
    '先行':     { ch: '先', shape: 'rs', fill: '#E69F00', text: '#000' },
    '差し':     { ch: '差', shape: 'ci', fill: '#0072B2', text: '#fff' },
    '追い込み': { ch: '追', shape: 'di', fill: '#56B4E9', text: '#000' }
  };
  function styleTag(style, x, y) {
    const t = STYLE_TAG[style]; if (!t) return '';
    const w = 12, cx = x + w / 2, cy = y + w / 2;
    let sh;
    if (t.shape === 'sq') sh = `<rect x="${x}" y="${y}" width="${w}" height="${w}" rx="1" fill="${t.fill}"/>`;
    else if (t.shape === 'rs') sh = `<rect x="${x}" y="${y}" width="${w}" height="${w}" rx="4" fill="${t.fill}"/>`;
    else if (t.shape === 'ci') sh = `<circle cx="${cx}" cy="${cy}" r="${w / 2}" fill="${t.fill}"/>`;
    else sh = `<polygon points="${cx},${y - 1} ${x + w + 1},${cy} ${cx},${y + w + 1} ${x - 1},${cy}" fill="${t.fill}"/>`;
    return `<g class="styletag" data-style="${style}">${sh}<text x="${cx}" y="${cy + 3.2}" text-anchor="middle" font-size="9" font-weight="700" fill="${t.text}">${t.ch}</text></g>`;
  }
  const STAGE_KEYS = ['start', 'corner3', 'corner4'];
  const STAGE_LABEL = { start: '1角入口', corner3: '3コーナー入口', corner4: '4コーナー出口' };
  const STAGE_LABEL_FALLBACK = { start: '序盤', corner3: '終盤', corner4: '直線入口' };
  const MERGE_M = 200;                    // 隣接時点との距離差がこれ未満ならタブ統合
  const TRACKS = ['良・稍重', '重', '不良'];

  // タブ構成ルール(1関数に集約)。race.stage_pos = {start,corner3,corner4,goal}(コース上の地点m)。
  // start=1角入口(d_c1) / corner3=最終コーナー入口 / corner4=最終コーナー出口(=直線入口)。
  // 隣接する時点が200m未満なら統合し、より先の地点のデータを使う。統合ラベルは「コーナー入口」。
  // 戻り値: [{key,label,m}] 最終要素が初期表示
  // 静的地点テーブル {"会場|馬場|距離": {start,corner3,corner4,goal}} (make_course_positions.py の出力)
  let COURSE_TABLE = null;
  function setCourseTable(t) { COURSE_TABLE = t || null; }
  function stagePos(race) {
    if (race.stage_pos) return race.stage_pos;
    return (COURSE_TABLE && COURSE_TABLE[race.venue + '|' + race.surface + '|' + race.distance]) || null;
  }
  function stageTabs(race) {
    const p = stagePos(race);
    if (!p || p.corner4 == null) {
      return STAGE_KEYS.map(k => ({ key: k, label: STAGE_LABEL_FALLBACK[k], m: null }));
    }
    let tabs = STAGE_KEYS.filter(k => p[k] != null).map(k => ({ key: k, label: STAGE_LABEL[k], m: p[k] }));
    for (let i = 1; i < tabs.length; ) {
      if (Math.abs(tabs[i].m - tabs[i - 1].m) < MERGE_M) {
        const later = tabs[i].m >= tabs[i - 1].m ? tabs[i] : tabs[i - 1];
        const merged = { key: later.key, m: later.m, label: tabs[i - 1].key === 'start' ? 'コーナー入口' : later.label };
        tabs.splice(i - 1, 2, merged);
      } else i++;
    }
    return tabs;
  }

  // 描画寸法
  const CELL_W = 76, ROW_H = 34, BREAK_EXTRA = 14, PAD_L = 16, PAD_R = 32, TOP = 44, BOT = 22, BADGE = 24;
  const SVG_W = PAD_L + CELL_W * LANES + PAD_R;   // 336
  const WAKU_FILL = {1:'#f4f4f5',2:'#18181b',3:'#dc2626',4:'#2563eb',5:'#eab308',6:'#16a34a',7:'#ea580c',8:'#db2777'};
  const WAKU_TEXT = {1:'#18181b',2:'#ffffff',3:'#ffffff',4:'#ffffff',5:'#1c1917',6:'#ffffff',7:'#ffffff',8:'#ffffff'};
  const WAKU_LINE = {1:'#d4d4d8',2:'#8b8b94',3:'#ef4444',4:'#3b82f6',5:'#eab308',6:'#22c55e',7:'#f97316',8:'#ec4899'};

  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

  function trackData(race, track) {
    const f = (race.formation_by_track && race.formation_by_track[track]) || race.formation;
    const g = (race.gaps_between_by_track && race.gaps_between_by_track[track]) || race.gaps_between;
    return { formation: f, gaps: g };
  }

  // 予測順配列(formationStage)と隣との差(gaps, 長さn-1)から行分け。
  // 戻り値: [{members:[順位index...], gapBefore:boolean}] 予測順に単調。
  function buildRows(formationStage, gaps, stageKey) {
    const n = formationStage.length;
    const maxPer = maxPerRow(n, stageKey);
    const gapLim = ROW_GAP[stageKey] || 1.2, spanLim = ROW_SPAN[stageKey] || 1.8;
    const rows = [];
    let cur = null, span = 0;
    for (let i = 0; i < n; i++) {
      const gap = i === 0 ? 0 : ((gaps && gaps[i - 1] != null) ? gaps[i - 1] : 99);
      if (cur && gap < gapLim && span + gap < spanLim && cur.members.length < maxPer) {
        cur.members.push(i); span += gap;
      } else {
        cur = { members: [i], gapBefore: i > 0 && gap >= GAP_BREAK_M };
        rows.push(cur); span = 0;
      }
    }
    return rows;
  }

  // 外度 s (0内〜1外)
  // estimated=true(馬番未確定): 枠項を一律0.5にして脚質のみで並べる
  function outerness(h, stageKey, pos, rank3, nHorses, rowIdx, estimated) {
    const g = estimated ? 0.5 : (nHorses > 1 ? clamp((h.num - 1) / (nHorses - 1), 0, 1) : 0);
    const style = h.style;
    if (stageKey === 'start') return g;
    if (stageKey === 'corner3') {
      if (rowIdx === 0 && pos === 0) return 0;      // 先頭行の1頭目は最内固定
      return clamp(G_COEF.corner3 * g + (STYLE_TERM[style] || 0), 0, 1);
    }
    if (style === '逃げ') return 0;                // 4角: 逃げは最内
    let s = G_COEF.corner4 * g + (STYLE_TERM[style] || 0);
    if (rank3 != null && (style === '差し' || style === '追い込み') && (rank3 - pos) >= SURGE_RANKS) s += SURGE_BONUS;
    return clamp(s, 0, 1);
  }

  // [{num,row,lane}] 予測順
  function estimateLanes(race, track, stageKey) {
    const { formation, gaps } = trackData(race, track);
    const order = formation[stageKey];
    const stageGaps = gaps ? gaps[stageKey] : null;
    const rows = buildRows(order, stageGaps, stageKey);
    const byNum = {}; race.horses.forEach(h => { byNum[h.num] = h; });
    const rank3 = {}; formation.corner3.forEach((x, i) => { rank3[x.num] = i; });
    const n = race.n_horses || order.length;
    const out = new Array(order.length);
    rows.forEach((row, ri) => {
      const items = row.members.map(pos => {
        const num = order[pos].num;
        const h = byNum[num] || { num, style: '' };
        return { pos, num, s: outerness(h, stageKey, pos, rank3[num], n, ri, !!race.numbers_estimated) };
      });
      if (items.length === 1) {
        const it = items[0];
        const w = SINGLE_WIDTH[stageKey] || 2;
        out[it.pos] = { num: it.num, row: ri, lane: clamp(Math.round(it.s * w), 0, LANES - 1) };
      } else {
        // 内からs順に詰める。後ろに残る頭数分の余裕を確保
        const sorted = items.slice().sort((a, b) => a.s - b.s || a.num - b.num);
        let prev = -1;
        sorted.forEach((it, k) => {
          const want = Math.round(it.s * (LANES - 1));
          const lane = clamp(Math.max(prev + 1, want), 0, LANES - sorted.length + k);
          prev = lane;
          out[it.pos] = { num: it.num, row: ri, lane };
        });
      }
    });
    return out;
  }

  const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const name4 = s => Array.from(s || '').slice(0, 4).join('');

  function fieldSvg(race, track, stageKey) {
    const { formation, gaps } = trackData(race, track);
    const order = formation[stageKey];
    const stageGaps = gaps ? gaps[stageKey] : null;
    const rows = buildRows(order, stageGaps, stageKey);
    const lanes = estimateLanes(race, track, stageKey);
    const byNum = {}; race.horses.forEach(h => { byNum[h.num] = h; });
    const rowY = []; let y = TOP;
    rows.forEach(r => { if (r.gapBefore) y += BREAK_EXTRA; rowY.push(y + ROW_H / 2); y += ROW_H; });
    const H = y + BOT;
    const x0 = PAD_L, x1 = PAD_L + CELL_W * LANES;
    let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${SVG_W} ${H}" width="100%" role="img" ` +
      `aria-label="隊列の目安(推定)" style="display:block;max-width:${SVG_W}px">`;
    s += `<rect x="0" y="0" width="${SVG_W}" height="${H}" fill="#16a34a" fill-opacity=".07"/>`;
    s += `<text x="${SVG_W / 2}" y="12" text-anchor="middle" font-size="10" fill="#a1a1aa">内←→外</text>`;
    for (let l = 0; l < LANES; l++) {
      const cx = x0 + CELL_W * l + CELL_W / 2;
      s += `<text x="${cx}" y="26" text-anchor="middle" font-size="9" fill="#71717a">${l + 1}</text>`;
      if (l > 0) s += `<line x1="${x0 + CELL_W * l}" y1="${TOP - 8}" x2="${x0 + CELL_W * l}" y2="${H - BOT + 8}" stroke="#71717a" stroke-opacity=".18" stroke-dasharray="1,5"/>`;
    }
    s += `<line x1="${x0}" y1="${TOP - 10}" x2="${x0}" y2="${H - BOT + 10}" stroke="#d4d4d8" stroke-width="2.5"/>`;
    s += `<line x1="${x1}" y1="${TOP - 10}" x2="${x1}" y2="${H - BOT + 10}" stroke="#a1a1aa" stroke-width="1.5" stroke-dasharray="6,4"/>`;
    s += `<text x="${x0 + 4}" y="${TOP - 12}" font-size="9" fill="#a1a1aa">先頭</text>`;
    s += `<text x="${x0 + 4}" y="${H - 6}" font-size="9" fill="#a1a1aa">後方</text>`;
    s += `<text x="${SVG_W - 3}" y="12" text-anchor="end" font-size="9" fill="#a1a1aa">馬身</text>`;
    rows.forEach((r, i) => {
      const first = r.members[0];
      if (first > 0 && stageGaps) {
        let cum = 0; for (let k = 0; k < first; k++) cum += stageGaps[k] || 0;
        s += `<text class="cum" x="${SVG_W - 3}" y="${rowY[i] + 3}" text-anchor="end" font-size="9" fill="#a1a1aa">+${cum.toFixed(1)}</text>`;
      }
      if (r.gapBefore) {
        const yy = rowY[i] - ROW_H / 2 - BREAK_EXTRA / 2;
        const gv = stageGaps && stageGaps[first - 1] != null ? stageGaps[first - 1] : null;
        s += `<line x1="${x0 + 4}" y1="${yy}" x2="${x1 - (gv != null ? 30 : 4)}" y2="${yy}" stroke="#a1a1aa" stroke-opacity=".5" stroke-dasharray="2,3"/>`;
        if (gv != null) s += `<text class="gapv" x="${x1 - 4}" y="${yy + 3}" text-anchor="end" font-size="8" fill="#a1a1aa">${gv.toFixed(1)}</text>`;
      }
    });
    lanes.forEach(L => {
      const h = byNum[L.num] || { waku: 1, name: '' };
      const cx = x0 + CELL_W * L.lane + 2 + BADGE / 2, cy = rowY[L.row];
      const w = h.waku || 1;
      s += `<g data-num="${L.num}" data-row="${L.row}" data-lane="${L.lane}" style="cursor:pointer">`;
      s += `<circle cx="${cx}" cy="${cy}" r="${BADGE / 2}" fill="${WAKU_FILL[w]}" fill-opacity=".72" stroke="${WAKU_LINE[w]}" stroke-width="1.2" stroke-dasharray="3,2"/>`;
      s += `<text x="${cx}" y="${cy + 4}" text-anchor="middle" font-size="12" font-weight="700" fill="${WAKU_TEXT[w]}">${L.num}</text>`;
      const nx = cx + BADGE / 2 + 3;
      const tag = styleTag(h.style, nx, cy + 3);
      s += `<text x="${nx}" y="${cy + (tag ? -2 : 4)}" font-size="11" fill="currentColor">${esc(name4(h.name))}</text>`;
      s += tag;
      s += `</g>`;
    });
    s += `</svg>`;
    return s;
  }

  // 案B: 馬バッジのタップで詳細(フルネーム・騎手・脚質・位置取り4区分確率・順位ばらつき・馬群内位置)。
  // figEl 内の <svg> を対象に、viewBox→実寸の倍率で位置を計算する。ポップオーバーは figEl(position:relative)の子。
  const TIER_NAMES = ['先頭', '先団', '中団', '後方'];
  function horseDetailText(race, track, stageKey, num) {
    const h = race.horses.find(x => x.num === num); if (!h) return null;
    const e = (trackData(race, track).formation[stageKey] || []).find(x => x.num === num) || {};
    const tp = e.tp ? TIER_NAMES.map((n, i) => `${n}${Math.round(e.tp[i] * 100)}%`).join(' ') : '';
    return { head: `${num} ${h.name}`, lines: [
      `${h.jockey || ''} / ${h.style || ''}`,
      tp ? `位置取り ${tp}` : '',
      (e.sd != null ? `順位ばらつき ±${e.sd}` : '') + (e.gfl != null ? `${e.sd != null ? ' / ' : ''}先頭から約${e.gfl}馬身` : '')
    ].filter(Boolean) };
  }
  function bindTap(figEl, getCtx) {
    let pop = null;
    const hide = () => { if (pop) { pop.remove(); pop = null; } };
    figEl.style.position = 'relative';
    figEl.addEventListener('click', ev => {
      const g = ev.target.closest('g[data-num]'); if (!g || !figEl.contains(g)) return;
      ev.stopPropagation(); hide();
      const ctx = getCtx(); const d = horseDetailText(ctx.race, ctx.track, ctx.stage, +g.dataset.num); if (!d) return;
      pop = document.createElement('div'); pop.className = 'ff-pop';
      pop.style.cssText = 'position:absolute;z-index:20;background:#18181b;color:#fff;font-size:11px;line-height:1.5;padding:6px 10px;border-radius:6px;' +
        'box-shadow:0 4px 12px rgba(0,0,0,.4);pointer-events:none;max-width:240px;';
      pop.innerHTML = `<b>${esc(d.head)}</b>` + d.lines.map(l => `<div>${esc(l)}</div>`).join('');
      figEl.appendChild(pop);
      const svg = figEl.querySelector('svg'), sr = svg.getBoundingClientRect(), fr = figEl.getBoundingClientRect();
      const k = sr.width / SVG_W, gr = g.getBoundingClientRect();
      const cx = gr.left - fr.left + gr.width / 2, top = gr.top - fr.top;
      const pw = pop.offsetWidth, ph = pop.offsetHeight;
      let left = clamp(cx - pw / 2, 2, Math.max(2, fr.width - pw - 2));
      let y = top - ph - 4; if (y < 0) y = gr.bottom - fr.top + 4;
      pop.style.left = left + 'px'; pop.style.top = y + 'px';
      document.addEventListener('click', hide, { once: true });
    });
  }

  const api = { setCourseTable, stagePos, bindTap, horseDetailText, stageTabs, maxPerRow, buildRows, estimateLanes, fieldSvg, styleTag, TRACKS, STAGE_KEYS, STAGE_LABEL, STYLE_TAG, LANES, ROW_GAP, ROW_SPAN, GAP_BREAK_M, MERGE_M };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.FormationField = api;
})(typeof window !== 'undefined' ? window : globalThis);
