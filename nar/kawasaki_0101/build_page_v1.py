"""川崎 1/1 展開・MC 公開ページ生成 (mc_keiba_public/kawasaki_0101.html)

入力: source_mc.md (ワーカー作成のMC結果md) / summary.json
出力: ../../mc_keiba_public/kawasaki_0101.html
方針: v3.3 の点数・買い条件・オッズ判定は一切出力しない(公開ページ)。
12/31 のオッズ・馬体重発表後は source_mc.md を作り直して再実行する。
"""
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "mc_keiba_public" / "kawasaki_0101.html"
SRC = (HERE / "source_mc.md").read_text(encoding="utf-8")
SUM = json.loads((HERE / "summary.json").read_text(encoding="utf-8"))
E = html.escape

lines = SRC.split("\n")

# ---- セクション切り出し
def section(head_prefix):
    s = None
    for i, l in enumerate(lines):
        if l.startswith(head_prefix):
            s = i
            break
    if s is None:
        raise SystemExit("section not found: " + head_prefix)
    e = len(lines)
    for j in range(s + 1, len(lines)):
        if lines[j].startswith("## "):
            e = j
            break
    return lines[s + 1:e]

def split_races(block):
    out, cur = {}, None
    for l in block:
        m = re.match(r"### (\d+)R (.*)", l)
        if m:
            cur = int(m.group(1))
            out[cur] = {"head": m.group(2), "lines": []}
        elif cur:
            out[cur]["lines"].append(l)
    return out

secA = section("## (A)")
secB = split_races(section("## (B)"))
secD = split_races(section("## (D)"))

# (A) 展開メモ表
memo = {}
for l in secA:
    c = [x.strip() for x in l.strip("|").split("|")]
    if len(c) >= 7 and c[0].isdigit():
        memo[int(c[0])] = {"name": c[1], "dist": c[2], "nige": c[3], "pace": c[4], "memo": c[5], "data": c[6]}

def clean_v33(t):
    t = t.replace("v3.3上位2", "AI総合スコア上位2")
    t = re.sub(r"、v3\.3 [\-\d\.]+点\(\d+位\)", "", t)
    t = t.replace("☆", "")
    return t

# (B) 注目馬
picks = {}
refs = {}
for r, d in secB.items():
    picks[r] = []
    refs[r] = ""
    for l in d["lines"]:
        m = re.match(
            r"- \*\*(\d+)番 (.+?)\*\*\((.+?)、(.+?)\) 満たした基準 (\d)/3: (.+?)。MC3着内 既定([\d\.]+)%\((\d+)位\)/強化([\d\.]+)%\((\d+)位\)、(?:v3\.3.*?、)?前走(.+?)。\*\*懸念\*\*: (.+)$",
            l)
        if m:
            g = m.groups()
            picks[r].append({
                "num": int(g[0]), "name": g[1], "jockey": g[2], "style": g[3], "n": int(g[4]),
                "why": clean_v33(g[5]), "mc": g[6], "mcr": g[7], "mc2": g[8], "mcr2": g[9],
                "prev": clean_v33(g[10]), "warn": g[11],
            })
        elif l.startswith("- 参考"):
            refs[r] = l[2:]
        elif l.startswith("- **") or (l.startswith("- ") and "推せる馬なし" not in l):
            print("WARN unparsed pick line:", r, l[:80], file=sys.stderr)

# (D) 詳細
det = {}
for r, d in secD.items():
    m = re.match(r"(.+?) (\d\d:\d\d) ダ(\d+)m (\d+)頭", d["head"])
    name, tm, dist, heads = m.groups()
    pace = next((x for x in d["lines"] if x.startswith("- ペース重み")), "")
    waku = next((x for x in d["lines"] if x.startswith("- 枠:")), "")
    rows = []
    for l in d["lines"]:
        if l.startswith("|") and not l.startswith("|枠|") and not l.startswith("|---"):
            c = [x.strip() for x in l.strip("|").split("|")]
            if len(c) >= 18 and c[1].isdigit():
                rows.append({
                    "waku": int(c[0]), "num": int(c[1]), "name": c[2], "jockey": c[3], "style": c[4],
                    "trust": c[5], "win": c[9], "ren": c[10], "top3": c[11], "rank": int(c[12]),
                })
    shift = next((x for x in d["lines"] if x.startswith("前有利を強めた")), "")
    det[r] = {"name": name, "time": tm, "dist": int(dist), "heads": int(heads),
              "pace": pace, "waku": waku, "rows": rows, "shift": shift}
    assert len(rows) == int(heads), (r, len(rows), heads)

# 注目馬の整合性チェック: 馬番・馬名が表と一致
for r, ps in picks.items():
    names = {x["num"]: x["name"] for x in det[r]["rows"]}
    for p in ps:
        assert names.get(p["num"]) == p["name"], (r, p["num"], p["name"], names.get(p["num"]))

# ---- 補助
WAKU_STYLE = {
    1: ("#fff", "#222", "#999"), 2: ("#222", "#fff", "#222"), 3: ("#e03a30", "#fff", "#e03a30"),
    4: ("#2b6fd6", "#fff", "#2b6fd6"), 5: ("#f2c200", "#222", "#f2c200"), 6: ("#2f9b4b", "#fff", "#2f9b4b"),
    7: ("#f08a1c", "#fff", "#f08a1c"), 8: ("#ec7fa8", "#fff", "#ec7fa8"),
}
def wk(w, n=None):
    bg, fg, bd = WAKU_STYLE[w]
    t = n if n is not None else w
    return f'<span class="wk" style="background:{bg};color:{fg};border-color:{bd}">{t}</span>'

def pace_label(r):
    m = re.search(r"(ハイ|ミドル|スロー)", memo[r]["pace"])
    return m.group(1) if m else ""

def pace_cls(lbl):
    return {"ハイ": "hi", "ミドル": "mid", "スロー": "slow"}.get(lbl, "mid")

def first_half(r):
    m = re.search(r"中央値([\d\.]+)秒", det[r]["pace"])
    return m.group(1) if m else ""

REC = SUM["rec"]       # おすすめ(順位順)
SKIP = SUM["skip"]
WEAK = {1: "3歳戦で過去走が少ない", 6: "データが薄い・逃げ不在", 9: "データが薄い・逃げ3頭でハイペース寄り"}

def style_badge(s):
    s0 = s.split("→")[0]
    return f'<span class="st st-{E(s0)}">{E(s)}</span>'

def pick_card(p, wk_num):
    return (f'<div class="pk"><div class="pk-h">{wk_num}<b>{E(p["name"])}</b>'
            f'<span class="pk-s">{E(p["jockey"])} ・ {style_badge(p["style"])}</span></div>'
            f'<div class="pk-b">3着内率 <b>{p["mc"]}%</b>（MC {p["mcr"]}位）<span class="mut"> / 前有利を強めた場合 {p["mc2"]}%（{p["mcr2"]}位）</span><br>'
            f'<span class="mut">満たした基準 {p["n"]}/3：{E(p["why"])}</span><br>'
            f'<span class="mut">前走 {E(p["prev"])}</span><br>'
            f'<span class="warn">懸念：{E(p["warn"])}</span></div></div>')

def wk_of(r, num):
    for x in det[r]["rows"]:
        if x["num"] == num:
            return wk(x["waku"], num)
    return str(num)

# ---- HTML 部品
nav = ['<a href="#top-rec" data-t="top-rec">おすすめ</a>', '<a href="#list" data-t="list">一覧</a>', '<a href="#trend" data-t="trend">傾向</a>']
for r in range(1, 13):
    nav.append(f'<a href="#r{r}" data-t="r{r}">{r}R</a>')

# おすすめカード
rec_html = []
for rank, r in enumerate(REC, 1):
    d = det[r]
    ps = picks[r]
    pk = "".join(pick_card(p, wk_of(r, p["num"])) for p in ps) or '<div class="mut">基準を満たす注目馬なし</div>'
    rec_html.append(
        f'<a class="card" href="#r{r}" data-go="r{r}"><div class="card-h"><span class="rk">{rank}</span>'
        f'<b>{r}R {E(d["name"])}</b><span class="mut">{d["time"]} ダ{d["dist"]}m {d["heads"]}頭</span></div>'
        f'<div class="memo"><span class="pc {pace_cls(pace_label(r))}">{pace_label(r)}</span> {E(memo[r]["memo"])}</div>'
        f'{pk}<div class="more">この レースの詳細へ ▶</div></a>')

skip_html = "".join(
    f'<li><a href="#r{r}" data-go="r{r}">{r}R {E(det[r]["name"])}</a><span class="mut">（{WEAK[r]}）</span></li>' for r in SKIP)

# 一覧表
list_rows = []
for r in range(1, 13):
    d = det[r]
    ps = picks[r]
    names = "、".join(f'{p["num"]} {E(p["name"])}' for p in ps) or "－"
    mark = '<span class="tag">おすすめ</span>' if r in REC else ('<span class="tag skip">見送り</span>' if r in SKIP else "")
    list_rows.append(
        f'<tr data-go="r{r}"><td class="c">{r}R</td><td>{d["time"]}</td><td><a href="#r{r}">{E(d["name"])}</a> {mark}</td>'
        f'<td class="c">{d["dist"]}m</td><td class="c">{d["heads"]}</td><td class="c"><span class="pc {pace_cls(pace_label(r))}">{pace_label(r)}</span></td><td>{names}</td></tr>')

# 傾向
fh = SUM["fh"]
fh_rows = []
for dist in ["900", "1400", "1500", "1600"]:
    a, hv = fh[dist]["all"], fh[dist]["heavy"]
    fh_rows.append(f'<tr><td class="c">{dist}m</td><td class="c">{a[1]:.1f}秒</td><td class="c">{hv[1]:.1f}秒</td><td class="c">{a[0]}</td></tr>')
fh_note = {"900": "前半300m", "1400": "前半800m", "1500": "前半900m", "1600": "前半1000m"}
tr_rows = []
for dist in ["900", "1400", "1500", "1600"]:
    t = SUM["trend"][dist]
    m = re.match(r"2025-26: 内([+\-][\d\.]+)pt\(n=\d+\) / 外([+\-][\d\.]+)pt\(n=\d+\) / 前\(逃げ\+先行\)([+\-][\d\.]+)pt\(n=\d+\) / 後方([+\-][\d\.]+)pt", t)
    i, o, f, b = m.groups()
    tr_rows.append(f'<tr><td class="c">{dist}m</td><td class="c">{i}</td><td class="c">{o}</td><td class="c">{f}</td><td class="c">{b}</td></tr>')

# レース詳細
def bar(v):
    x = float(v.strip("%"))
    return f'<div class="bar"><i style="width:{min(x,100):.0f}%"></i><span>{v}</span></div>'

detail_html = []
for r in range(1, 13):
    d = det[r]
    ps = picks[r]
    pk = "".join(pick_card(p, wk_of(r, p["num"])) for p in ps)
    pk_blk = (f'<h4>データ上の注目馬</h4>{pk}' if pk else '<h4>データ上の注目馬</h4><div class="mut">基準を満たす馬なし（データ不足または2個以上満たす馬がいない）</div>')
    if refs[r]:
        pk_blk += f'<div class="mut small">{E(refs[r].lstrip("- "))}</div>'
    picked = {p["num"] for p in ps}
    rows = []
    for x in sorted(d["rows"], key=lambda z: z["rank"]):
        cls = ' class="pick"' if x["num"] in picked else ""
        rows.append(
            f'<tr{cls}><td class="c">{wk(x["waku"])}</td><td class="c">{x["num"]}</td><td class="nm">{E(x["name"])}</td>'
            f'<td>{E(x["jockey"])}</td><td>{style_badge(x["trust"] and x["style"])}</td>'
            f'<td class="c">{E(x["trust"].replace("○","◎") if x["trust"]=="○" else x["trust"])}</td>'
            f'<td>{bar(x["top3"])}</td><td class="c">{x["win"]}</td><td class="c">{x["ren"]}</td><td class="c">{x["rank"]}</td></tr>')
    tag = '<span class="tag">おすすめ</span>' if r in REC else ('<span class="tag skip">見送り</span>' if r in SKIP else "")
    waku_txt = d["waku"].replace("- 枠: ", "")
    detail_html.append(f'''
<section id="r{r}" class="race">
  <div class="race-h"><span class="rn">{r}R</span><div><b>{E(d["name"])}</b> {tag}<div class="mut">{d["time"]}発走 ・ ダート{d["dist"]}m ・ {d["heads"]}頭</div></div></div>
  <div class="box">
    <h4>展開予想</h4>
    <div class="memo"><span class="pc {pace_cls(pace_label(r))}">想定{pace_label(r)}</span> {E(memo[r]["memo"])}</div>
    <div class="mut small">脚質の頭数：逃げ型/先行型＝{E(memo[r]["nige"])} ・ 位置データ：{E(memo[r]["data"])} ・ 川崎ダ{d["dist"]}m 前半の中央値 {first_half(r)}秒</div>
  </div>
  <div class="box">{pk_blk}</div>
  <details class="box tbl-wrap" id="t{r}">
    <summary>全頭のMC結果（3着内率の順）</summary>
    <div class="scroll"><table class="t horse"><thead><tr><th>枠</th><th>番</th><th>馬名</th><th>騎手</th><th>脚質</th><th>信頼</th><th>3着内率</th><th>勝率</th><th>連対率</th><th>順位</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div>
    <div class="mut small">枠・脚質の傾向：{E(waku_txt)}</div>
    <div class="mut small">{E(d["shift"])}</div>
  </details>
</section>''')

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f4f2ec;color:#444;font-family:"メイリオ",Meiryo,"Hiragino Sans","Hiragino Kaku Gothic ProN",'Noto Sans JP',sans-serif;font-size:14px;line-height:1.6}
a{color:#3178e1;text-decoration:none}
header{background:#dc2b05;color:#fff;padding:12px 14px}
header h1{margin:0;font-size:18px}
header .sub{font-size:12px;opacity:.95;margin-top:2px}
header .back{color:#fff;font-size:12px;text-decoration:underline;display:inline-block;margin-bottom:4px}
nav{position:sticky;top:0;z-index:20;background:#fff;border-bottom:2px solid #dc2b05;display:flex;overflow-x:auto;white-space:nowrap;-webkit-overflow-scrolling:touch}
nav a{flex:0 0 auto;padding:10px 13px;color:#444;font-weight:bold;border-bottom:3px solid transparent;margin-bottom:-2px}
nav a.on{color:#dc2b05;border-bottom-color:#dc2b05}
main{max-width:980px;margin:0 auto;padding:12px}
h2{font-size:16px;margin:22px 0 8px;padding-left:8px;border-left:5px solid #dc2b05}
h4{margin:2px 0 6px;font-size:13px;color:#dc2b05}
section,.sec{scroll-margin-top:52px}
.notice{background:#fff;border:1px solid #d9d8ce;border-left:4px solid #e36a5c;padding:8px 10px;font-size:12px}
.card{display:block;background:#fff;border:1px solid #d9d8ce;border-radius:6px;padding:10px;margin:8px 0;color:#444}
.card-h{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px}
.rk{background:#dc2b05;color:#fff;border-radius:50%;width:22px;height:22px;display:inline-flex;align-items:center;justify-content:center;font-weight:bold;font-size:12px}
.more{text-align:right;color:#3178e1;font-size:12px;margin-top:4px}
.mut{color:#777}.small{font-size:12px}
.memo{margin:4px 0}
.pc{display:inline-block;padding:0 7px;border-radius:10px;font-size:12px;font-weight:bold;color:#fff}
.pc.hi{background:#ef5350}.pc.mid{background:#8d8d80}.pc.slow{background:#3178e1}
.pk{background:#f7f8f9;border:1px solid #e5e4dc;border-radius:5px;padding:7px 9px;margin:6px 0}
.pk-h b{margin:0 6px 0 4px}.pk-s{font-size:12px;color:#777}
.pk-b{font-size:13px;margin-top:3px}
.warn{color:#b3361f}
.wk{display:inline-block;min-width:22px;text-align:center;border:1px solid;border-radius:3px;font-weight:bold;font-size:12px;line-height:20px}
.st{font-size:11px;padding:0 6px;border-radius:3px;background:#edebe5;color:#444;white-space:nowrap}
.st-逃げ{background:#ffe0dc;color:#b3361f}.st-先行{background:#fff1cc;color:#8a6200}.st-中団{background:#e6f0e6;color:#2f6b3a}.st-後方{background:#e3ebfa;color:#2a55a4}
.tag{font-size:11px;background:#dc2b05;color:#fff;border-radius:3px;padding:0 6px;vertical-align:1px}
.tag.skip{background:#8d8d80}
table.t{border-collapse:collapse;width:100%;background:#fff;font-size:13px}
table.t th{background:#edebe5;border:1px solid #d9d8ce;padding:5px 6px;font-size:12px;white-space:nowrap}
table.t td{border:1px solid #d9d8ce;padding:5px 6px}
table.t tbody tr:nth-child(even){background:#f7f6f1}
.c{text-align:center}.nm{font-weight:bold;white-space:nowrap}
table.horse tr.pick{background:#fff3d6!important}
#list tr[data-go]{cursor:pointer}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
.bar{position:relative;background:#edebe5;height:20px;min-width:90px;border-radius:3px;overflow:hidden}
.bar i{position:absolute;left:0;top:0;bottom:0;background:#e36a5c;opacity:.55}
.bar span{position:relative;font-size:12px;font-weight:bold;line-height:20px;padding-left:6px}
.race{background:#fff;border:1px solid #d9d8ce;border-radius:6px;margin:14px 0;padding:10px}
.race-h{display:flex;gap:10px;align-items:center;border-bottom:2px solid #dc2b05;padding-bottom:6px;margin-bottom:8px}
.rn{background:#dc2b05;color:#fff;border-radius:4px;padding:2px 9px;font-size:18px;font-weight:bold}
.box{margin:8px 0}
details.box summary{cursor:pointer;font-weight:bold;color:#3178e1;padding:4px 0}
.top{display:block;text-align:right;font-size:12px;margin-top:6px}
ul.sk{margin:4px 0;padding-left:18px}
footer{max-width:980px;margin:18px auto;padding:0 12px 40px;font-size:12px;color:#777}
.fab{position:fixed;right:12px;bottom:14px;background:#dc2b05;color:#fff;border-radius:20px;padding:6px 12px;font-size:12px;z-index:30;box-shadow:0 2px 6px rgba(0,0,0,.25)}
"""

JS = """
(function(){
  var links=[].slice.call(document.querySelectorAll('nav a'));
  var navEl=document.querySelector('nav');
  function openFor(id){var m=/^r(\\d+)$/.exec(id);if(m){var d=document.getElementById('t'+m[1]);if(d)d.open=true;}}
  document.addEventListener('click',function(e){
    var el=e.target.closest('[data-go]');
    if(el&&!e.target.closest('a')){location.hash=el.getAttribute('data-go');}
  });
  function onHash(){var id=location.hash.slice(1);if(id)openFor(id);}
  window.addEventListener('hashchange',onHash);onHash();
  var ids=links.map(function(a){return a.getAttribute('data-t');});
  var secs=ids.map(function(i){return document.getElementById(i);});
  function setOn(id){links.forEach(function(a){
    var on=a.getAttribute('data-t')===id;a.classList.toggle('on',on);
    if(on){var l=a.offsetLeft-navEl.clientWidth/2+a.clientWidth/2;navEl.scrollTo({left:l,behavior:'smooth'});}
  });}
  var cur='';
  function upd(){
    var y=window.scrollY+70,pick=ids[0];
    for(var i=0;i<secs.length;i++){if(secs[i]&&secs[i].offsetTop<=y)pick=ids[i];}
    if(pick!==cur){cur=pick;setOn(pick);}
  }
  window.addEventListener('scroll',upd,{passive:true});upd();
})();
"""

page = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>川崎 1/1 展開・MC分析 | AYO keiba</title>
<style>{CSS}</style></head>
<body id="top">
<header><a class="back" href="./">◀ AYO keiba トップへ</a>
<h1>川崎競馬 1/1（金）展開・MC分析</h1>
<div class="sub">11回川崎1日目 全12レース ／ 作成 2026-12-29 ／ オッズ・馬体重の発表前版</div></header>
<nav>{"".join(nav)}</nav>
<main>
<div class="notice">オッズ・馬体重が未発表のため、期待値（払戻の割に走るか）は見ていません。MCは過去成績からの実力の参考で、クラス差・調子・斤量・騎手の差は十分に反映していません。買い目の根拠ではなく、的中の保証もありません。12/31にオッズ・馬体重が出たら更新予定です。</div>

<div id="top-rec" class="sec"><h2>おすすめレース</h2>
<div class="mut small">データが十分で、AIスコアの差・MCの差・逃げ型の少なさ（展開の読みやすさ）の順位合計が良い4レースを機械的に選んでいます。順位は1が最上位です。</div>
{"".join(rec_html)}
<h4 style="margin-top:12px">見送り（参考のみ）</h4><ul class="sk">{skip_html}</ul>
<div class="mut small">選び方は機械的です。たとえば12Rは、ミトノテイオーがスコア・MC・脚質とも1位でも、逃げ型が3頭でペースが読みにくく、順位合計で外れました。</div></div>

<div id="list" class="sec"><h2>全12レース一覧</h2>
<div class="scroll"><table class="t"><thead><tr><th>R</th><th>発走</th><th>レース</th><th>距離</th><th>頭数</th><th>想定</th><th>データ上の注目馬</th></tr></thead><tbody>{"".join(list_rows)}</tbody></table></div>
<div class="mut small">想定ペースは、逃げ型・先行型の頭数と出走頭数から式で出した最大の重みで、実際の展開を予知するものではありません。</div></div>

<div id="trend" class="sec"><h2>川崎ダートの傾向（2025〜2026）</h2>
<h4>前半タイムの中央値</h4>
<div class="scroll"><table class="t"><thead><tr><th>距離</th><th>全体</th><th>重・不良</th><th>レース数</th></tr></thead><tbody>{"".join(fh_rows)}</tbody></table></div>
<div class="mut small">前半＝ゴール前3Fを除く部分（900m=300m、1400m=800m、1500m=900m、1600m=1000m）。</div>
<h4 style="margin-top:12px">複勝率の期待との差（pt）</h4>
<div class="scroll"><table class="t"><thead><tr><th>距離</th><th>内枠(1-3)</th><th>外枠(6-8)</th><th>前(逃げ+先行)</th><th>後方</th></tr></thead><tbody>{"".join(tr_rows)}</tbody></table></div>
<div class="mut small">前に行ける馬が有利で、外枠はやや不利、枠の差は小さい傾向です。ただし単勝回収率は、逃げ・先行でも100%未満で、人気に織り込み済みです。脚質は各馬の過去5走の通過順位から事前に決めた方法で分類しています（南関東にはJRAのような隊列シミュレーターがないため、頭数による代替の展開予想です）。</div></div>

<div id="races"><h2>レース別 詳細（1R〜12R）</h2>{"".join(detail_html)}</div>
</main>
<footer>データ：nankankeiba.com・NAR公式の過去成績から集計。MCは10,000回の試行（馬場は重で計算。川崎の2026年11〜12月は全60レースが重・不良でした）。3歳戦（1R・11R）は過去走が少なく確度が低めです。位置データが古い馬や取得できなかった馬は、注目馬の対象から外しています。<br>このページは参考情報であり、投票結果に責任を負えません。</footer>
<a class="fab" href="#top-rec" data-go="top-rec">▲ ページ上部</a>
<script>{JS}</script>
</body></html>"""

OUT.write_text(page, encoding="utf-8", newline="\n")
print("written", OUT, len(page), "bytes")
