"""川崎 1/2 展開・MC 公開ページ生成 (mc_keiba_public/kawasaki_0102.html)

入力: source_mc_良.md / source_mc_重.md (gen_mc_by_cond.py が馬場別に出力) と summary_良/重.json
出力: ../../mc_keiba_public/kawasaki_0102.html  (良・稍重 / 重 の切り替え式)
方針: v3.3 の点数・買い条件・オッズ判定は一切出力しない(公開ページ)。
注意: MC の仕様上、稍重は良と同じ扱い(重・不良のみ道悪補正)。
オッズ更新後に md を作り直して再実行する(馬体重はMC計算に使わない)。
"""
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "mc_keiba_public" / "kawasaki_0102.html"
E = html.escape
CONDS = [("g", "良", "良・稍重"), ("h", "重", "重")]

def section(lines, head_prefix):
    s = next((i for i, l in enumerate(lines) if l.startswith(head_prefix)), None)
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

def clean_v33(t):
    t = t.replace("v3.3上位2", "AI総合スコア上位2")
    t = re.sub(r"、v3\.3 [\-\d\.]+点\(\d+位\)", "", t)
    return t.replace("☆", "")

def parse(cond_label):
    lines = (HERE / f"source_mc_{cond_label}.md").read_text(encoding="utf-8").split("\n")
    summ = json.loads((HERE / f"summary_{cond_label}.json").read_text(encoding="utf-8"))
    secA, secB, secD = section(lines, "## (A)"), split_races(section(lines, "## (B)")), split_races(section(lines, "## (D)"))
    memo = {}
    for l in secA:
        c = [x.strip() for x in l.strip("|").split("|")]
        if len(c) >= 7 and c[0].isdigit():
            memo[int(c[0])] = {"name": c[1], "dist": c[2], "nige": c[3], "pace": c[4], "memo": c[5], "data": c[6]}
    picks, refs = {}, {}
    for r, d in secB.items():
        picks[r], refs[r] = [], ""
        for l in d["lines"]:
            m = re.match(
                r"- \*\*(\d+)番 (.+?)\*\*\((.+?)、(.+?)\) 満たした基準 (\d)/3: (.+?)。MC3着内 既定([\d\.]+)%\((\d+)位\)/強化([\d\.]+)%\((\d+)位\)、(?:v3\.3.*?、)?前走(.+?)。\*\*懸念\*\*: (.+)$", l)
            if m:
                g = m.groups()
                picks[r].append({"num": int(g[0]), "name": g[1], "jockey": g[2], "style": g[3], "n": int(g[4]),
                                 "why": clean_v33(g[5]), "mc": g[6], "mcr": g[7], "mc2": g[8], "mcr2": g[9],
                                 "prev": clean_v33(g[10]), "warn": g[11]})
            elif l.startswith("- 参考"):
                refs[r] = l[2:]
            elif l.startswith("- **"):
                print("WARN unparsed pick line:", r, l[:80], file=sys.stderr)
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
                    rows.append({"waku": int(c[0]), "num": int(c[1]), "name": c[2], "jockey": c[3], "style": c[4],
                                 "trust": c[5], "win": c[9], "ren": c[10], "top3": c[11], "rank": int(c[12])})
        shift = next((x for x in d["lines"] if x.startswith("前有利を強めた")), "")
        det[r] = {"name": name, "time": tm, "dist": int(dist), "heads": int(heads), "pace": pace,
                  "waku": waku, "rows": rows, "shift": shift}
        assert len(rows) == int(heads), (cond_label, r, len(rows), heads)
    for r, ps in picks.items():
        names = {x["num"]: x["name"] for x in det[r]["rows"]}
        for p in ps:
            assert names.get(p["num"]) == p["name"], (cond_label, r, p["num"], p["name"])
    return {"memo": memo, "picks": picks, "refs": refs, "det": det, "rec": summ["rec"], "skip": summ["skip"], "sum": summ}

D = {k: parse(lab) for k, lab, _ in CONDS}
# 条件に依らない共通情報(ペース・脚質・位置データ)は 重 側から。両条件の整合を確認
for r in range(1, 13):
    a, b = D["g"]["det"][r], D["h"]["det"][r]
    assert [(x["num"], x["name"], x["waku"]) for x in a["rows"]] == [(x["num"], x["name"], x["waku"]) for x in b["rows"]] or \
        sorted((x["num"], x["name"], x["waku"]) for x in a["rows"]) == sorted((x["num"], x["name"], x["waku"]) for x in b["rows"]), r
    assert D["g"]["memo"][r]["memo"] == D["h"]["memo"][r]["memo"], r
memo = D["h"]["memo"]
base = D["h"]["det"]
SUMH = D["h"]["sum"]

WAKU_STYLE = {
    1: ("#fff", "#222", "#999"), 2: ("#222", "#fff", "#222"), 3: ("#e03a30", "#fff", "#e03a30"),
    4: ("#2b6fd6", "#fff", "#2b6fd6"), 5: ("#f2c200", "#222", "#f2c200"), 6: ("#2f9b4b", "#fff", "#2f9b4b"),
    7: ("#f08a1c", "#fff", "#f08a1c"), 8: ("#ec7fa8", "#fff", "#ec7fa8"),
}
def wk(w, n=None):
    bg, fg, bd = WAKU_STYLE[w]
    return f'<span class="wk" style="background:{bg};color:{fg};border-color:{bd}">{n if n is not None else w}</span>'

def pace_label(r):
    m = re.search(r"(ハイ|ミドル|スロー)", memo[r]["pace"])
    return m.group(1) if m else ""
def pace_cls(l):
    return {"ハイ": "hi", "ミドル": "mid", "スロー": "slow"}.get(l, "mid")
def first_half(r):
    m = re.search(r"中央値([\d\.]+)秒", base[r]["pace"])
    return m.group(1) if m else ""
def style_badge(s):
    return f'<span class="st st-{E(s.split("→")[0])}">{E(s)}</span>'
def wk_of(r, num):
    for x in base[r]["rows"]:
        if x["num"] == num:
            return wk(x["waku"], num)
    return str(num)

# 両馬場で注目馬に残る馬
BOTH = {r: {p["num"] for p in D["g"]["picks"][r]} & {p["num"] for p in D["h"]["picks"][r]} for r in range(1, 13)}

def pick_card(r, p):
    robust = '<span class="rb">どの馬場でも注目</span>' if p["num"] in BOTH[r] else '<span class="rb only">この馬場のみ</span>'
    return (f'<div class="pk"><div class="pk-h">{wk_of(r, p["num"])}<b>{E(p["name"])}</b>'
            f'<span class="pk-s">{E(p["jockey"])} ・ {style_badge(p["style"])}</span> {robust}</div>'
            f'<div class="pk-b">3着内率 <b>{p["mc"]}%</b>（MC {p["mcr"]}位）<span class="mut"> / 前有利を強めた場合 {p["mc2"]}%（{p["mcr2"]}位）</span><br>'
            f'<span class="mut">満たした基準 {p["n"]}/3：{E(p["why"])}</span><br>'
            f'<span class="mut">前走 {E(p["prev"])}</span><br>'
            f'<span class="warn">懸念：{E(p["warn"])}</span></div></div>')

def bar(v):
    x = float(v.strip("%"))
    return f'<div class="bar"><i style="width:{min(x,100):.0f}%"></i><span>{v}</span></div>'

WEAK = {}

def per_cond(key, label_disp):
    d = D[key]
    cls = "cg" if key == "g" else "ch"
    REC, SKIP = d["rec"], d["skip"]
    # おすすめカード
    rec_html = []
    for rank, r in enumerate(REC, 1):
        ps = d["picks"][r]
        pk = "".join(pick_card(r, p) for p in ps) or '<div class="mut">基準を満たす注目馬なし</div>'
        dd = base[r]
        rec_html.append(
            f'<a class="card" href="#r{r}" data-go="r{r}"><div class="card-h"><span class="rk">{rank}</span>'
            f'<b>{r}R {E(dd["name"])}</b><span class="mut">{dd["time"]} ダ{dd["dist"]}m {dd["heads"]}頭</span></div>'
            f'<div class="memo"><span class="pc {pace_cls(pace_label(r))}">{pace_label(r)}</span> {E(memo[r]["memo"])}</div>'
            f'{pk}<div class="more">このレースの詳細へ ▶</div></a>')
    skip_html = "".join(f'<li><a href="#r{r}" data-go="r{r}">{r}R {E(base[r]["name"])}</a><span class="mut">（{WEAK.get(r,"データが薄い、または順位合計が下位")}）</span></li>' for r in SKIP)
    rec_block = (f'<div class="{cls}"><div class="mut small">【{label_disp}で計算】データが十分で、AIスコアの差・MCの差・逃げ型の少なさ（展開の読みやすさ）の順位合計が良い4レースを機械的に選んでいます。順位は1が最上位です。</div>'
                 f'{"".join(rec_html)}<h4 style="margin-top:12px">見送り（参考のみ）</h4><ul class="sk">{skip_html}</ul></div>')
    # 一覧セル
    list_cells = {}
    for r in range(1, 13):
        names = "、".join(f'{p["num"]} {E(p["name"])}' for p in d["picks"][r]) or "－"
        mark = '<span class="tag">おすすめ</span>' if r in REC else ('<span class="tag skip">見送り</span>' if r in SKIP else "")
        list_cells[r] = (f'<span class="{cls}">{mark}</span>', f'<span class="{cls}">{names}</span>')
    # 詳細(注目馬+表)
    det_cells = {}
    for r in range(1, 13):
        ps = d["picks"][r]
        pk = "".join(pick_card(r, p) for p in ps)
        blk = (f'<h4>データ上の注目馬（{label_disp}）</h4>{pk}' if pk else
               f'<h4>データ上の注目馬（{label_disp}）</h4><div class="mut">基準を満たす馬なし（データ不足または2個以上満たす馬がいない）</div>')
        if d["refs"][r]:
            blk += f'<div class="mut small">{E(d["refs"][r].lstrip("- "))}</div>'
        picked = {p["num"] for p in ps}
        rows = []
        for x in sorted(d["det"][r]["rows"], key=lambda z: z["rank"]):
            c = ' class="pick"' if x["num"] in picked else ""
            pv = lambda v: float(v.strip("%"))
            rows.append(
                f'<tr{c} data-num="{x["num"]}" data-win="{pv(x["win"])}" data-ren="{pv(x["ren"])}" data-top3="{pv(x["top3"])}">'
                f'<td class="c stk1">{wk(x["waku"], x["num"])}</td><td class="nm stk2">{E(x["name"])}</td>'
                f'<td>{E(x["jockey"])}</td><td>{style_badge(x["style"])}</td>'
                f'<td class="c">{E("◎" if x["trust"]=="○" else x["trust"])}</td>'
                f'<td>{bar(x["win"])}</td><td>{bar(x["ren"])}</td><td>{bar(x["top3"])}</td><td class="c">{x["rank"]}</td></tr>')
        tbl = (f'<div class="scroll"><table class="t horse"><thead><tr><th class="sort stk1" data-k="num">番<s></s></th><th class="stk2">馬名</th><th>騎手</th><th>脚質</th><th>信頼</th><th class="sort" data-k="win">勝率<s></s></th><th class="sort" data-k="ren">連対率<s></s></th><th class="sort" data-k="top3">複勝率<br><small>(3着内)</small><s></s></th><th>複勝<br>順位</th></tr></thead>'
               f'<tbody>{"".join(rows)}</tbody></table></div>'
               f'<div class="mut small">{E(d["det"][r]["shift"])}</div>')
        det_cells[r] = (f'<div class="box {cls}">{blk}</div>', f'<div class="{cls}"><div class="mut small">【{label_disp}】見出し（番・勝率・連対率・複勝率）を押すと並び替え。<button class="rs" type="button">複勝率の高い順に戻す</button> 黄色は注目馬。「複勝順位」は並び替えても変わりません。</div>{tbl}</div>')
    return rec_block, list_cells, det_cells

PC = {k: per_cond(k, disp) for k, _, disp in CONDS}

# ---- 一覧
list_rows = []
for r in range(1, 13):
    dd = base[r]
    mark = PC["g"][1][r][0] + PC["h"][1][r][0]   # おすすめの顔ぶれは同じ、見送りは馬場で変わる
    assert set(D["g"]["rec"]) == set(D["h"]["rec"])
    list_rows.append(
        f'<tr data-go="r{r}"><td class="c">{r}R</td><td>{dd["time"]}</td><td><a href="#r{r}">{E(dd["name"])}</a> {mark}</td>'
        f'<td class="c">{dd["dist"]}m</td><td class="c">{dd["heads"]}</td><td class="c"><span class="pc {pace_cls(pace_label(r))}">{pace_label(r)}</span></td>'
        f'<td>{PC["g"][1][r][1]}{PC["h"][1][r][1]}</td></tr>')

# ---- 傾向
fh = SUMH["fh"]
fh_rows = "".join(
    f'<tr><td class="c">{dist}m</td><td class="c">{fh[dist]["good"][1]:.1f}秒</td><td class="c">{fh[dist]["heavy"][1]:.1f}秒</td><td class="c">{fh[dist]["all"][0]}</td></tr>'
    for dist in ["900", "1400", "1500", "1600", "2000"])
tr_rows = ""
for dist in ["900", "1400", "1500", "1600", "2000"]:
    if dist not in SUMH["trend"]:
        tr_rows += f'<tr><td class="c">{dist}m</td><td class="c" colspan="4">集計なし（データ不足）</td></tr>'
        continue
    m = re.match(r"2025-26: 内([+\-][\d\.]+)pt\(n=\d+\) / 外([+\-][\d\.]+)pt\(n=\d+\) / 前\(逃げ\+先行\)([+\-][\d\.]+)pt\(n=\d+\) / 後方([+\-][\d\.]+)pt", SUMH["trend"][dist])
    i, o, f, b = m.groups()
    tr_rows += f'<tr><td class="c">{dist}m</td><td class="c">{i}</td><td class="c">{o}</td><td class="c">{f}</td><td class="c">{b}</td></tr>'

# ---- レース詳細
detail_html = []
for r in range(1, 13):
    dd = base[r]
    mark = PC["g"][1][r][0]
    detail_html.append(f'''
<section id="r{r}" class="race">
  <div class="race-h"><span class="rn">{r}R</span><div><b>{E(dd["name"])}</b> {mark}<div class="mut">{dd["time"]}発走 ・ ダート{dd["dist"]}m ・ {dd["heads"]}頭</div></div></div>
  <div class="box">
    <h4>展開予想</h4>
    <div class="memo"><span class="pc {pace_cls(pace_label(r))}">想定{pace_label(r)}</span> {E(memo[r]["memo"])}</div>
    <div class="mut small">逃げ型/先行型の頭数＝{E(memo[r]["nige"])} ・ 位置データ：{E(memo[r]["data"])} ・ 川崎ダ{dd["dist"]}m 前半の中央値 {first_half(r)}秒</div>
  </div>
  {PC["g"][2][r][0]}{PC["h"][2][r][0]}
  <details class="box tbl-wrap" id="t{r}">
    <summary>全頭のMC結果</summary>
    {PC["g"][2][r][1]}{PC["h"][2][r][1]}
    <div class="mut small">枠・脚質の傾向：{E(dd["waku"].replace("- 枠: ", ""))}</div>
  </details>
</section>''')

nav = ['<a href="#top-rec" data-t="top-rec">おすすめ</a>', '<a href="#list" data-t="list">一覧</a>', '<a href="#trend" data-t="trend">傾向</a>']
nav += [f'<a href="#r{r}" data-t="r{r}">{r}R</a>' for r in range(1, 13)]

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f4f2ec;color:#444;font-family:"メイリオ",Meiryo,"Hiragino Sans","Hiragino Kaku Gothic ProN",'Noto Sans JP',sans-serif;font-size:14px;line-height:1.6}
a{color:#3178e1;text-decoration:none}
header{background:#dc2b05;color:#fff;padding:12px 14px}
header h1{margin:0;font-size:18px}
header .sub{font-size:12px;opacity:.95;margin-top:2px}
header .back{color:#fff;font-size:12px;text-decoration:underline;display:inline-block;margin-bottom:4px}
.navw{position:sticky;top:0;z-index:20;background:#fff;border-bottom:2px solid #dc2b05;display:flex;align-items:stretch}
.cb{flex:0 0 auto;display:flex;align-items:center;gap:4px;padding:4px 8px;border-right:1px solid #d9d8ce;background:#f7f6f1}
.cb button{font:inherit;font-size:12px;font-weight:bold;border:1px solid #dc2b05;background:#fff;color:#dc2b05;border-radius:14px;padding:3px 9px;cursor:pointer;white-space:nowrap}
.cb button.on{background:#dc2b05;color:#fff}
nav{display:flex;overflow-x:auto;white-space:nowrap;-webkit-overflow-scrolling:touch;flex:1 1 auto}
nav a{flex:0 0 auto;padding:10px 12px;color:#444;font-weight:bold;border-bottom:3px solid transparent;margin-bottom:-2px}
nav a.on{color:#dc2b05;border-bottom-color:#dc2b05}
main{max-width:980px;margin:0 auto;padding:12px}
h2{font-size:16px;margin:22px 0 8px;padding-left:8px;border-left:5px solid #dc2b05}
h4{margin:2px 0 6px;font-size:13px;color:#dc2b05}
section,.sec{scroll-margin-top:56px}
.notice{background:#fff;border:1px solid #d9d8ce;border-left:4px solid #e36a5c;padding:8px 10px;font-size:12px;margin-bottom:6px}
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
.rb{font-size:11px;border-radius:3px;padding:0 5px;background:#2f9b4b;color:#fff;white-space:nowrap}
.rb.only{background:#bdbdb0}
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
ul.sk{margin:4px 0;padding-left:18px}
footer{max-width:980px;margin:18px auto;padding:0 12px 40px;font-size:12px;color:#777}
.fab{position:fixed;right:12px;bottom:14px;background:#dc2b05;color:#fff;border-radius:20px;padding:6px 12px;font-size:12px;z-index:30;box-shadow:0 2px 6px rgba(0,0,0,.25)}
th.sort{cursor:pointer;user-select:none;color:#3178e1}
th.sort s{text-decoration:none;display:inline-block;width:1em;font-size:10px}
th.sort.on{background:#fbe3dd;color:#dc2b05}
th.sort small{font-weight:normal;font-size:10px}
.rs{font:inherit;font-size:11px;border:1px solid #d9d8ce;background:#fff;border-radius:10px;padding:0 8px;cursor:pointer;color:#444}
table.horse tbody tr{background:#fff}
table.horse tbody tr:nth-child(even){background:#f7f6f1}
table.horse tbody tr.pick{background:#fff3d6}
table.horse th.stk1,table.horse td.stk1{position:sticky;left:0;z-index:2;min-width:40px}
table.horse th.stk2,table.horse td.stk2{position:sticky;left:40px;z-index:2;box-shadow:2px 0 2px -1px rgba(0,0,0,.18)}
table.horse td.stk1,table.horse td.stk2{background:inherit}
table.horse th.stk1,table.horse th.stk2{background:#edebe5}
.bar{min-width:74px}
@media (prefers-reduced-motion:no-preference){
html{scroll-behavior:smooth}
.card,.cb button,nav a,.rs,th.sort,.fab{transition:transform .14s cubic-bezier(.2,.8,.2,1),background-color .14s ease,color .14s ease}
.card:active,.cb button:active,.rs:active,.fab:active{transform:scale(.97)}
@media (hover:hover){.card:hover{transform:translateY(-1px)}}
.bar i{transition:width .5s cubic-bezier(.2,.8,.2,1)}
.race{animation:rin .4s cubic-bezier(.2,.8,.2,1) both;animation-timeline:view();animation-range:entry 0% entry 30%}
@keyframes rin{from{opacity:.0;transform:translateY(10px)}to{opacity:1;transform:none}}
}
body[data-c="g"] .ch{display:none}
body[data-c="h"] .cg{display:none}
"""

JS = """
(function(){
  var body=document.body;
  function tween(el,from,to,dur){
    var t0=null,dec=(String(to).split('.')[1]||'').length;
    function st(ts){if(t0===null)t0=ts;var p=Math.min(1,(ts-t0)/dur),e=1-Math.pow(1-p,3);
      el.textContent=(p>=1?to:from+(to-from)*e).toFixed(dec)+'%';if(p<1)requestAnimationFrame(st);}
    requestAnimationFrame(st);}
  function morph(c){
    if(RM)return;var o=c==='g'?'h':'g';
    [].forEach.call(document.querySelectorAll('.c'+c+' table.horse tbody tr'),function(tr){
      if(!vis(tr))return;
      var tb=tr.closest('details'),id=tb&&tb.id,twin=id&&document.querySelector('#'+id+' .c'+o+' tr[data-num="'+tr.dataset.num+'"]');
      if(!twin)return;
      var a=tr.querySelectorAll('.bar'),b=twin.querySelectorAll('.bar');
      for(var i=0;i<a.length&&i<b.length;i++){
        var to=parseFloat(a[i].querySelector('span').textContent),from=parseFloat(b[i].querySelector('span').textContent);
        if(to===from)continue;
        var bi=a[i].querySelector('i'),w=bi.style.width;bi.style.transition='none';bi.style.width=b[i].querySelector('i').style.width;
        void bi.offsetWidth;bi.style.transition='';bi.style.width=w;
        tween(a[i].querySelector('span'),from,to,500);}
    });}
  function setC(c,anim){var prev=body.getAttribute('data-c');body.setAttribute('data-c',c);[].forEach.call(document.querySelectorAll('.cb button'),function(b){b.classList.toggle('on',b.getAttribute('data-c')===c);});
    try{localStorage.setItem('kw0102c',c);}catch(e){}
    if(anim&&prev!==c)morph(c);}
  var init='g';try{var s=localStorage.getItem('kw0102c');if(s==='g'||s==='h')init=s;}catch(e){}
  setC(init);
  [].forEach.call(document.querySelectorAll('.cb button'),function(b){b.addEventListener('click',function(){setC(b.getAttribute('data-c'),true);});});
  var SK={k:'top3',dir:-1};
  function cmp(a,b){
    var k=SK.k,av=+a.getAttribute('data-'+k),bv=+b.getAttribute('data-'+k);
    if(av!==bv)return (av-bv)*SK.dir;
    var t=+b.getAttribute('data-top3')-+a.getAttribute('data-top3');if(t)return t;
    return +a.getAttribute('data-num')-+b.getAttribute('data-num');
  }
  var RM=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
  function vis(el){var r=el.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight;}
  function applySort(anim){
    [].forEach.call(document.querySelectorAll('table.horse'),function(tb){
      var body=tb.tBodies[0],rows=[].slice.call(body.rows),old=null;
      var seen=anim&&!RM&&tb.offsetParent!==null&&vis(tb);
      if(seen){old=new Map();rows.forEach(function(r){old.set(r,r.getBoundingClientRect().top);});}
      rows.sort(cmp).forEach(function(r){body.appendChild(r);});
      if(seen){rows.forEach(function(r){
        var d=old.get(r)-r.getBoundingClientRect().top;
        if(d){r.style.transition='none';r.style.transform='translateY('+d+'px)';}
      });
      void body.offsetWidth;
      rows.forEach(function(r){if(r.style.transform){r.style.transition='transform .42s cubic-bezier(.2,.8,.2,1)';r.style.transform='';
        setTimeout(function(){r.style.transition='';},480);}});}
      [].forEach.call(tb.querySelectorAll('th.sort'),function(th){
        var on=th.getAttribute('data-k')===SK.k;th.classList.toggle('on',on);
        th.querySelector('s').textContent=on?(SK.dir<0?'▼':'▲'):'';
      });
    });
  }
  document.addEventListener('click',function(e){
    var th=e.target.closest('th.sort');
    if(th){var k=th.getAttribute('data-k');
      if(SK.k===k){SK.dir=-SK.dir;}else{SK.k=k;SK.dir=(k==='num')?1:-1;}
      applySort(true);return;}
    if(e.target.closest('.rs')){SK={k:'top3',dir:-1};applySort(true);}
  });
  applySort(false);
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
    var y=window.scrollY+80,pick=ids[0];
    for(var i=0;i<secs.length;i++){if(secs[i]&&secs[i].offsetTop<=y)pick=ids[i];}
    if(pick!==cur){cur=pick;setOn(pick);}
  }
  window.addEventListener('scroll',upd,{passive:true});upd();
})();
"""

page = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>川崎 1/2 展開・MC分析 | AYO keiba</title>
<style>{CSS}</style></head>
<body id="top" data-c="g">
<header><a class="back" href="./">◀ AYO keiba トップへ</a>
<h1>川崎競馬 1/2（土）展開・MC分析</h1>
<div class="sub">11回川崎2日目 全12レース ／ 作成 2027-01-01 ／ 馬体重の発表前版（オッズは前日発売中）</div></header>
<div class="navw"><div class="cb"><button data-c="g" class="on">良・稍重</button><button data-c="h">重</button></div><nav>{"".join(nav)}</nav></div>
<main>
<div class="notice"><b>馬場の想定で結果が変わります。</b>左上のボタンで「良・稍重」「重」を切り替えてください（初期表示は良・稍重）。過去5年の川崎1/2は、良が4回・稍重が1回で、重・不良はありませんでした。ただし2026年11〜12月の川崎は全60レースが重・不良でした。当日の馬場は未定です。MCの仕様上、稍重は良と同じ扱いです。</div>
<div class="notice">オッズは前日発売中で変動し、馬体重は当日の発走前に発表されるため、期待値（払戻の割に走るか）は見ていません。MCは過去成績からの実力の参考で、クラス差・調子・斤量・騎手の差は十分に反映していません。買い目の根拠ではなく、的中の保証もありません。なお、MCは馬体重を使っていません。</div>

<div id="top-rec" class="sec"><h2>おすすめレース</h2>
{PC["g"][0]}{PC["h"][0]}
<div class="mut small">おすすめの4レース（5R・7R・8R・12R）は、良でも重でも同じ顔ぶれです（順位だけが入れ替わる場合があります）。見送りは馬場で変わります。選び方は機械的です。</div>
<div class="mut small">注目馬の「どの馬場でも注目」は、良・稍重と重のどちらでも基準を満たした馬です。馬場が決まらない間は、こちらのほうが安全です。</div></div>

<div id="list" class="sec"><h2>全12レース一覧</h2>
<div class="scroll"><table class="t"><thead><tr><th>R</th><th>発走</th><th>レース</th><th>距離</th><th>頭数</th><th>想定</th><th>データ上の注目馬</th></tr></thead><tbody>{"".join(list_rows)}</tbody></table></div>
<div class="mut small">想定ペースは、逃げ型・先行型の頭数と出走頭数から式で出した最大の重みで、実際の展開を予知するものではありません。</div></div>

<div id="trend" class="sec"><h2>川崎ダートの傾向（2025〜2026）</h2>
<h4>前半タイムの中央値</h4>
<div class="scroll"><table class="t"><thead><tr><th>距離</th><th>良・稍重</th><th>重・不良</th><th>全レース数</th></tr></thead><tbody>{fh_rows}</tbody></table></div>
<div class="mut small">前半＝ゴール前3Fを除く部分（900m=300m、1400m=800m、1500m=900m、1600m=1000m、2000m=1400m）。</div>
<h4 style="margin-top:12px">複勝率の期待との差（pt）</h4>
<div class="scroll"><table class="t"><thead><tr><th>距離</th><th>内枠(1-3)</th><th>外枠(6-8)</th><th>前(逃げ+先行)</th><th>後方</th></tr></thead><tbody>{tr_rows}</tbody></table></div>
<div class="mut small">前に行ける馬が有利で、外枠はやや不利、枠の差は小さい傾向です（全馬場の集計）。ただし単勝回収率は、逃げ・先行でも100%未満で、人気に織り込み済みです。脚質は各馬の過去5走の通過順位から事前に決めた方法で分類しています（南関東にはJRAのような隊列シミュレーターがないため、頭数による代替の展開予想です）。</div></div>

<div id="races"><h2>レース別 詳細（1R〜12R）</h2>{"".join(detail_html)}</div>
</main>
<footer>データ：nankankeiba.com・NAR公式の過去成績から集計。MCは10,000回の試行（馬場ごとに計算、稍重は良と同じ扱い）。3歳戦（1R・2R・5R）は過去走が少なく確度が低めです。位置データが古い馬や取得できなかった馬は、注目馬の対象から外しています。<br>このページは参考情報であり、投票結果に責任を負えません。</footer>
<a class="fab" href="#top-rec" data-go="top-rec">▲ ページ上部</a>
<script>{JS}</script>
</body></html>"""

OUT.write_text(page, encoding="utf-8", newline="\n")
print("written", OUT, len(page), "bytes")
