"""
JRA公式 クッション値・含水率 取得 → keiba.db cushion_value 補完

取得元 (いずれもJRA公式・認証不要):
  1) 年間アーカイブPDF  https://www.jra.go.jp/keiba/baba/archive/{year}.html から
     {year}pdf/{venue}{NN}.pdf を辿る (開催(回)ごとに1枚。開催終了後に公開される)
  2) 当週ページ  /keiba/baba/_data_cushion.html, _data_moist.html
     (直近約4週間分・全場。まだPDF化されていない現在開催分の補完用)

cushion_value カラム: date, venue, cushion, turf_moisture_goal, turf_moisture_4c,
                     dirt_moisture_goal, dirt_moisture_4c   (PK: date+venue)
金曜(開催前日)測定行・月火の振替開催行も含めてそのまま取り込む(既存データ準拠)。

使い方:
    python scripts/fetch_cushion_jra.py                 # dry-run (DB書込なし)
    python scripts/fetch_cushion_jra.py --apply         # INSERT OR IGNORE (既存行は上書きしない)
    python scripts/fetch_cushion_jra.py --since 2026-04-01 --year 2026
    python scripts/fetch_cushion_jra.py --db keiba.db

方針:
  - 取得/パース失敗した行は保存しない(None保存しない)。次回実行で再試行される。
  - 値の推定・補完は一切しない。5値が全て揃った行のみ採用。
  - 連続エラー10回で停止。リクエスト間に sleep。
  - 既にDBにある行はINSERT OR IGNOREで触らない(dry-runでは差異を参考表示)。
"""
import argparse
import datetime
import io
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request

BASE = "https://www.jra.go.jp"
UA = {"User-Agent": "Mozilla/5.0 (norishiko-ai cushion fetcher; low-rate)"}
SLEEP = 1.5
MAX_CONSEC_ERR = 10

VENUE_EN = {
    "sapporo": "札幌", "hakodate": "函館", "fukushima": "福島", "niigata": "新潟",
    "tokyo": "東京", "nakayama": "中山", "chukyo": "中京", "kyoto": "京都",
    "hanshin": "阪神", "kokura": "小倉",
}
WEEKDAY = "月火水木金土日"

state = {"consec_err": 0, "requests": 0}


class Stop(Exception):
    pass


def http_get(url):
    """bytes を返す。404 は None(未公開)。その他の失敗は例外→連続エラーカウント。"""
    if state["requests"]:
        time.sleep(SLEEP)
    state["requests"] += 1
    req = urllib.request.Request(url, headers=UA)
    try:
        data = urllib.request.urlopen(req, timeout=30).read()
        state["consec_err"] = 0
        return data
    except urllib.error.HTTPError as e:
        if e.code == 404:
            state["consec_err"] = 0
            return None
        err = "HTTP %s" % e.code
    except Exception as e:  # noqa: BLE001
        err = repr(e)
    state["consec_err"] += 1
    print("  [ERR %d/%d] %s %s" % (state["consec_err"], MAX_CONSEC_ERR, url, err), file=sys.stderr)
    if state["consec_err"] >= MAX_CONSEC_ERR:
        raise Stop("連続エラー%d回で停止" % MAX_CONSEC_ERR)
    return b""  # 空=失敗(呼び出し側でスキップ)


def decode(b):
    for enc in ("utf-8", "cp932"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


# ---------------------------------------------------------------- PDF
PDF_ROW = re.compile(
    r"(\d{1,2})月\s*(\d{1,2})日\s+([月火水木金土日])曜日\s+(?:[A-Z]\s+)?"
    r"(\d{1,2}:\d{2})\s+(\d+\.\d)\s+(\d{1,2}:\d{2})\s+(\d+\.\d)\s+(\d+\.\d)\s+(\d+\.\d)\s+(\d+\.\d)"
)
PDF_DATE_HEAD = re.compile(r"(\d{1,2})月\s*(\d{1,2})日\s+[月火水木金土日]曜日")


def parse_pdf(data, year, venue):
    import pypdf
    r = pypdf.PdfReader(io.BytesIO(data))
    rows, bad = {}, []
    for page in r.pages:
        for line in (page.extract_text() or "").splitlines():
            if not PDF_DATE_HEAD.search(line):
                continue
            m = PDF_ROW.search(line)
            if not m:
                bad.append(line.strip())
                continue
            mo, dd, wd = int(m.group(1)), int(m.group(2)), m.group(3)
            d = datetime.date(year, mo, dd)
            if WEEKDAY[d.weekday()] != wd:
                bad.append("曜日不一致: " + line.strip())
                continue
            rows[(d.isoformat(), venue)] = tuple(float(m.group(i)) for i in (5, 7, 8, 9, 10))
    return rows, bad


def fetch_pdfs(year, since):
    out, bad_all = {}, []
    html = http_get("%s/keiba/baba/archive/%d.html" % (BASE, year))
    if not html:
        print("  アーカイブ一覧を取得できず(%d年)" % year, file=sys.stderr)
        return out, bad_all
    links = sorted(set(re.findall(r'href="([^"]*%dpdf/([a-z]+)(\d\d)\.pdf)"' % year, decode(html))))
    print("PDF %d件 検出 (%d年アーカイブ)" % (len(links), year))
    for href, ven_en, kai in links:
        venue = VENUE_EN.get(ven_en)
        if not venue:
            print("  未知の場コード: %s (スキップ)" % ven_en, file=sys.stderr)
            continue
        url = href if href.startswith("http") else BASE + href
        data = http_get(url)
        if not data:
            continue
        try:
            rows, bad = parse_pdf(data, year, venue)
        except Exception as e:  # noqa: BLE001
            state["consec_err"] += 1
            print("  [PARSE ERR] %s %r" % (url, e), file=sys.stderr)
            if state["consec_err"] >= MAX_CONSEC_ERR:
                raise Stop("連続エラー%d回で停止" % MAX_CONSEC_ERR)
            continue
        state["consec_err"] = 0
        n_new = sum(1 for k in rows if k[0] >= since)
        print("  %s%s回 PDF: %d行 (since以降 %d)" % (venue, kai, len(rows), n_new))
        for b in bad:
            bad_all.append("%s%s回: %s" % (venue, kai, b))
        for k, v in rows.items():
            out.setdefault(k, ("pdf", v))
    return out, bad_all


# ---------------------------------------------------------------- 当週ページ
def _infer_date(mo, dd, today):
    y = today.year if mo <= today.month else today.year - 1
    return datetime.date(y, mo, dd)


UNIT = re.compile(r'<div class="unit">(.*?)</div>\s*(?=<div class="unit">|</div>\s*</div>|\Z)', re.S)
TIME_RE = re.compile(r'class="time">\s*(\d{1,2})月(\d{1,2})日（([月火水木金土日])曜）')


def _split_venues(html):
    parts = re.split(r'<div id="rc[A-Z]" title="([^"]+)">', html)
    return [(parts[i], parts[i + 1]) for i in range(1, len(parts) - 1, 2)]


def parse_live(cushion_html, moist_html, today):
    cush, moist = {}, {}
    for venue, body in _split_venues(cushion_html):
        for blk in re.split(r'<div class="unit">', body)[1:]:
            t = TIME_RE.search(blk)
            c = re.search(r'class="cushion">\s*(\d+\.\d)\s*<', blk)
            if t and c:
                d = _infer_date(int(t.group(1)), int(t.group(2)), today)
                if WEEKDAY[d.weekday()] == t.group(3):
                    cush[(d.isoformat(), venue)] = float(c.group(1))
    for venue, body in _split_venues(moist_html):
        for blk in re.split(r'<div class="unit">', body)[1:]:
            t = TIME_RE.search(blk)
            if not t:
                continue
            tm = re.search(r'class="turf">.*?class="mg"[^>]*>\s*(\d+\.\d)\s*<.*?class="m4c"[^>]*>\s*(\d+\.\d)\s*<', blk, re.S)
            dm = re.search(r'class="dirt">.*?class="mg"[^>]*>\s*(\d+\.\d)\s*<.*?class="m4c"[^>]*>\s*(\d+\.\d)\s*<', blk, re.S)
            if tm and dm:
                d = _infer_date(int(t.group(1)), int(t.group(2)), today)
                if WEEKDAY[d.weekday()] == t.group(3):
                    moist[(d.isoformat(), venue)] = tuple(float(x) for x in (tm.group(1), tm.group(2), dm.group(1), dm.group(2)))
    rows = {}
    for k, c in cush.items():
        if k in moist:  # 5値揃った行のみ
            rows[k] = ("live", (c,) + moist[k])
    return rows


def fetch_live(today):
    c = http_get(BASE + "/keiba/baba/_data_cushion.html")
    m = http_get(BASE + "/keiba/baba/_data_moist.html")
    if not c or not m:
        print("  当週ページ取得失敗", file=sys.stderr)
        return {}
    rows = parse_live(decode(c), decode(m), today)
    print("当週ページ: %d行" % len(rows))
    return rows


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="DBへINSERT OR IGNORE (既定はdry-run)")
    ap.add_argument("--db", default="keiba.db")
    ap.add_argument("--year", type=int, default=None, help="アーカイブ年 (既定: 今年。1月は前年も)")
    ap.add_argument("--since", default=None, help="YYYY-MM-DD 以降のみ対象 (既定: DB最大日の翌日)")
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--no-live", action="store_true")
    a = ap.parse_args()

    today = datetime.date.today()
    conn = sqlite3.connect(a.db)
    conn.execute("PRAGMA cache_size=-65536")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA mmap_size=268435456")
    max_date = conn.execute("SELECT MAX(date) FROM cushion_value").fetchone()[0]
    since = a.since or (datetime.date.fromisoformat(max_date) + datetime.timedelta(days=1)).isoformat()
    print("mode=%s db=%s 既存最大日=%s since=%s" % ("APPLY" if a.apply else "dry-run", a.db, max_date, since))

    found, bad = {}, []
    try:
        if not a.no_pdf:
            years = [a.year] if a.year else ([today.year - 1, today.year] if today.month == 1 else [today.year])
            for y in years:
                r, b = fetch_pdfs(y, since)
                for k, v in r.items():
                    found.setdefault(k, v)
                bad += b
        if not a.no_live:
            for k, v in fetch_live(today).items():
                found.setdefault(k, v)  # PDF優先
    except Stop as e:
        print("STOP: %s (ここまでの取得分のみ集計)" % e, file=sys.stderr)

    existing = {(r[0], r[1]): r[2:] for r in conn.execute(
        "SELECT date,venue,cushion,turf_moisture_goal,turf_moisture_4c,dirt_moisture_goal,dirt_moisture_4c FROM cushion_value")}
    # 既存行との照合(重なり部分の一致確認)
    mism = [(k, existing[k], v[1]) for k, v in found.items() if k in existing and tuple(existing[k]) != v[1]]
    overlap = sum(1 for k in found if k in existing)
    new = sorted((k, v) for k, v in found.items() if k[0] >= since and k not in existing)

    print("\n=== 結果 ===")
    print("取得行(全期間): %d / うち既存と重複: %d (不一致 %d)" % (len(found), overlap, len(mism)))
    for k, e, n in mism[:10]:
        print("  不一致 %s DB=%s 取得=%s" % (k, e, n))
    print("新規挿入対象: %d行" % len(new))
    if new:
        print("  範囲: %s 〜 %s" % (new[0][0][0], new[-1][0][0]))
        print("  場別: " + ", ".join("%s=%d" % (v, sum(1 for (k, _) in new if k[1] == v)) for v in sorted({k[1] for k, _ in new})))
        print("  先頭/末尾サンプル:")
        for k, v in new[:3] + new[-3:]:
            print("   ", k[0], k[1], v[1], "[%s]" % v[0])
    if bad:
        print("パース不能行 %d件(保存しない):" % len(bad))
        for b in bad[:10]:
            print("   ", b)

    if a.apply and new:
        cur = conn.executemany(
            "INSERT OR IGNORE INTO cushion_value(date,venue,cushion,turf_moisture_goal,turf_moisture_4c,"
            "dirt_moisture_goal,dirt_moisture_4c) VALUES(?,?,?,?,?,?,?)",
            [(k[0], k[1]) + v[1] for k, v in new])
        conn.commit()
        print("INSERT OR IGNORE 実行: %d行 挿入" % cur.rowcount)
    elif not a.apply:
        print("(dry-run: DB書込なし。反映は --apply)")
    conn.close()


if __name__ == "__main__":
    main()
