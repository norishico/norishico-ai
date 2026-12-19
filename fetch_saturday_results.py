"""fetch_saturday_results.py
土曜(または指定日)のレース結果を sp.netkeiba.com からスクレイプしてkeiba.dbを更新。
- requests + BeautifulSoup (EUC-JP) で完結。Selenium不要
- race.netkeiba.com がIPブロックされていても動作可能
- results.finish / umaban / track_cond を horse_name照合で更新
- JVLink正式データ(23:30 fetch_and_build)が来るまでの暫定補完

Usage:
  python fetch_saturday_results.py               # 昨日を終端に過去LOOKBACK_DAYS日分を再チェック
  python fetch_saturday_results.py --date 20260425
  python fetch_saturday_results.py --lookback-days 3
  python fetch_saturday_results.py --dry-run
"""
import argparse
import datetime as dt
import json
import re
import sqlite3
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent
DB_PATH = ROOT / "keiba.db"
THIS_WEEK_JSON = ROOT / "this_week_races.json"

SP_BASE = "https://race.sp.netkeiba.com/"
MOBILE_UA = {
    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15',
    'Accept-Language': 'ja,en',
    'Accept': 'text/html,application/xhtml+xml',
}

# 性別コード (馬名末尾から除去)
SEX_CHARS = '牡牝セ'


# JRA公式race_id(12桁: YYYY+venue_cd2桁+kai2桁+nichime2桁+race_num2桁)の
# venue_cdから会場名を導出するマッピング(fetch_shutsuba_sp.pyと同一定義)
_VENUE_MAP = {'01': '札幌', '02': '函館', '03': '福島', '04': '新潟', '05': '東京',
              '06': '中山', '07': '中京', '08': '京都', '09': '阪神', '10': '小倉'}


def get_race_ids_for_date(date_str):
    """指定日のrace情報リストを返す(this_week_races.json優先、無ければSeleniumで
    netkeibaから遡及取得)。
    date_str: 'YYYY-MM-DD'
    Returns: [{'race_id': str, 'venue': str, 'race_num': int}, ...]

    【2026-09-01追加】this_week_races.jsonは直近週のみ保持しており、過去分の
    umaban遡及復旧(build_db.pyのINSERT OR REPLACEバグにより長期間umaban未更新
    だった問題への対応)にはthis_week_races.json経由では対応できない。
    Seleniumフォールバックを追加し、race_id(JRA公式12桁)から機械的にvenue/race_num
    を導出することで、this_week_races.jsonに依存せず任意の過去日を処理可能にする。
    """
    json_races = []
    if THIS_WEEK_JSON.exists():
        try:
            with open(THIS_WEEK_JSON, encoding='utf-8') as f:
                races = json.load(f)
            day_races = [r for r in races if r.get('date', '') == date_str]
            if day_races:
                json_races = [{'race_id': r['race_id'], 'venue': r.get('venue', ''),
                               'race_num': r.get('race_num', 0)} for r in day_races]
                print(f"this_week_races.json から {date_str} の {len(json_races)}R を取得")
        except Exception as e:
            print(f"this_week_races.json 読み込みエラー: {e}")

    # 【2026-09-20 潜在項目修正】従来は「this_week_races.jsonに1件でもあれば採用し、
    # 不足分をSelenium遡及しない」という二択ロジックだった(F1で見つかった取消馬問題と
    # 同型: 部分的なデータで満足してしまう)。this_week_races.jsonが対象日の一部レース
    # しかカバーしていない場合(取得タイミングのズレ等)、不足レースがfetch_saturday_
    # results.pyの更新対象から漏れたまま気づけない。DBの当日(venue, race_num)集合と
    # 突合し、JSONに無い組み合わせがあればSeleniumでの遡及取得を行う。
    db_missing_races = 0
    try:
        db_conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        db_conn.execute("PRAGMA busy_timeout=30000")
        db_pairs = {(v, n) for v, n in db_conn.execute(
            "SELECT DISTINCT venue, race_num FROM results WHERE date=?", (date_str,)
        ).fetchall()}
        db_conn.close()
        json_pairs = {(r['venue'], r['race_num']) for r in json_races}
        db_missing_races = len(db_pairs - json_pairs)
        if db_missing_races:
            print(f"  DB上のレース({len(db_pairs)}R)のうちthis_week_races.jsonに"
                  f"無い組み合わせが{db_missing_races}R — Seleniumで補います")
    except Exception as e:
        print(f"  DB突合チェックエラー(無視して続行): {e}")

    if json_races and not db_missing_races:
        return json_races

    print(f"this_week_races.jsonに{date_str}のデータなし、または不足あり。"
          f"Seleniumでnetkeibaから遡及取得を試みます")
    try:
        from fetch_shutsuba import create_driver, fetch_race_list
        yyyymmdd = date_str.replace('-', '')
        driver = create_driver()
        try:
            raw_races = fetch_race_list(driver, yyyymmdd)
        finally:
            driver.quit()
        out = []
        for r in raw_races:
            rid = r.get('race_id', '')
            if len(rid) != 12 or not rid.isdigit():
                continue
            venue_cd = rid[4:6]
            venue = _VENUE_MAP.get(venue_cd)
            if not venue:
                continue
            race_num = int(rid[10:12])
            out.append({'race_id': rid, 'venue': venue, 'race_num': race_num})
        if out:
            print(f"Seleniumで {date_str} の {len(out)}R を取得")
            return out
    except Exception as e:
        print(f"Selenium遡及取得エラー: {e}")
    if json_races:
        print("  Selenium遡及取得に失敗したため、this_week_races.json分のみで続行します"
              "(不足分は次回の自己修復ループで再チェックされる)")
        return json_races
    return None


def strip_sex(name_text):
    """馬名末尾の性別+年齢+馬体重を除去して純粋な馬名を返す
    例: 'コーカサスゴールド牡5576k' → 'コーカサスゴールド'
    性別文字が馬名中に含まれる場合の誤切断を防ぐため、
    性別文字の直後が数字の場合のみ除去する。
    """
    return re.sub(r'[' + SEX_CHARS + r']\d.*$', '', name_text).strip()


def _parse_time(time_str):
    """'1:32.1' → 92.1秒 に変換。失敗時はNone"""
    if not time_str:
        return None
    try:
        m = re.match(r'^(\d+):(\d+\.\d+)$', time_str.strip())
        if m:
            return round(int(m.group(1)) * 60 + float(m.group(2)), 1)
        f = float(time_str.strip())
        return round(f, 1) if f > 0 else None
    except Exception:
        return None


_TC_MAP = {'稍重': '稍', '稍': '稍', '不良': '不', '不': '不', '重': '重', '良': '良'}


def _parse_track_cond(text, exact=False):
    """馬場状態テキスト→1文字表記(良/稍/重/不)。exact=Trueは全文一致のみ(Item04用)。"""
    t = (text or '').strip()
    if t in _TC_MAP:
        return _TC_MAP[t]
    if exact:
        return ''
    # RaceData01等: '/'区切りのトークンが馬場状態そのものの場合のみ採用(部分一致の誤爆防止)
    for tok in re.split(r'[/\s]+', t):
        if tok in _TC_MAP:
            return _TC_MAP[tok]
    return ''


def fetch_result_sp(race_id):
    """netkeiba PC版結果ページをスクレイプ（枠番・タイム・着差・上がり3Fも取得）
    Returns: {
        'track_cond': str,
        'horses': [{'finish': int, 'waku': int, 'umaban': int, 'name': str,
                    'time_sec': float, 'margin': str, 'last3f': float}]
    } or None
    セル配置: [着順, 枠, 馬番, 馬名, 性齢, 斤量, 騎手, タイム, 着差, 人気, 単勝, 上がり3F, ...]
    """
    # まず PC版 race.netkeiba.com を試す（SP版より安定・詳細データあり）
    PC_URL = f"https://race.netkeiba.com/race/result.html?race_id={race_id}"
    SP_URL = f"{SP_BASE}?pid=race_result&race_id={race_id}"

    PC_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    soup = None
    for url, ua, enc in [(PC_URL, PC_UA, 'euc-jp'), (SP_URL, MOBILE_UA, 'euc-jp')]:
        try:
            r = requests.get(url, headers=ua, timeout=15)
            if r.status_code == 200 and len(r.content) > 1000:
                soup = BeautifulSoup(r.content, 'html.parser', from_encoding=enc)
                break
        except Exception:
            continue

    if soup is None:
        print(f"    取得失敗: {race_id}")
        return None

    info = {'track_cond': '', 'horses': []}

    # 馬場状態(DB主流の1文字表記 良/稍/重/不 で返す)
    # 【2026-12-13修正】ページは1文字表記(例: Item04='稍')なのに、旧コードは2文字('稍重'/'不良')
    # のみ検索していたため、稍・不の日は馬場状態が空のまま(11/7以降ダート67レースが欠損)。
    try:
        for cls in ['Item04', 'RaceData01', 'RaceData02']:
            el = soup.find(class_=cls)
            if el:
                tc = _parse_track_cond(el.get_text(' ', strip=True), exact=(cls == 'Item04'))
                if tc:
                    info['track_cond'] = tc
                    break
    except Exception:
        pass

    # 着順テーブルを探す（PC版・SP版両対応）
    try:
        result_table = None
        for cls_pat in [r'RaceCommon', r'race_table', r'ResultTable']:
            result_table = soup.find('table', class_=re.compile(cls_pat))
            if result_table:
                break
        if not result_table:
            # すべてのtableから着順行を持つものを探す
            for t in soup.find_all('table'):
                rows = t.find_all('tr')
                for row in rows:
                    cells = row.find_all('td')
                    if cells and re.match(r'^\d+着?$', cells[0].get_text(strip=True)):
                        result_table = t
                        break
                if result_table:
                    break

        if not result_table:
            return None

        for row in result_table.find_all('tr'):
            cells = row.find_all('td')
            if len(cells) < 3:
                continue
            finish_text = cells[0].get_text(strip=True)
            # '1' または '1着' 両方対応
            m = re.match(r'^(\d+)着?$', finish_text)
            if not m:
                continue
            finish = int(m.group(1))

            # 枠番 cells[1]
            waku = None
            if len(cells) > 1:
                wt = cells[1].get_text(strip=True)
                waku = int(wt) if wt.isdigit() else None

            # 馬番 cells[2]
            umaban = None
            if len(cells) > 2:
                ut = cells[2].get_text(strip=True)
                umaban = int(ut) if ut.isdigit() else None

            # 馬名 cells[3]
            raw_name = cells[3].get_text(strip=True) if len(cells) > 3 else ''
            horse_name = strip_sex(raw_name)
            if not horse_name:
                continue

            # タイム cells[7]
            time_sec = None
            if len(cells) > 7:
                time_sec = _parse_time(cells[7].get_text(strip=True))

            # 着差 cells[8]
            margin = None
            if len(cells) > 8:
                mg = cells[8].get_text(strip=True)
                margin = mg if mg else None

            # 上がり3F cells[11]
            last3f = None
            if len(cells) > 11:
                lt = cells[11].get_text(strip=True)
                try:
                    last3f = float(lt) if lt else None
                except Exception:
                    pass

            # 人気 cells[9] / 単勝オッズ cells[10] / 馬体重 cells[14] ("498(+2)")
            popularity = odds = horse_weight = None
            try:
                if len(cells) > 9 and cells[9].get_text(strip=True).isdigit():
                    popularity = int(cells[9].get_text(strip=True))
                if len(cells) > 10:
                    odds = float(cells[10].get_text(strip=True))
            except Exception:
                pass
            if len(cells) > 14:
                mw = re.match(r'^(\d{3,4})', cells[14].get_text(strip=True))
                if mw:
                    horse_weight = float(mw.group(1))

            # 通過順位 cells[12]: "3-3-2-2" or "2-2" 形式
            pos1 = pos2 = pos3 = pos4 = None
            if len(cells) > 12:
                passage_raw = cells[12].get_text(strip=True)
                parts = passage_raw.split('-')
                try:
                    if len(parts) == 4:
                        pos1, pos2, pos3, pos4 = [int(p) for p in parts]
                    elif len(parts) == 3:  # 3コーナーのコース
                        pos2, pos3, pos4 = [int(p) for p in parts]
                    elif len(parts) == 2:
                        pos3, pos4 = int(parts[0]), int(parts[1])
                    elif len(parts) == 1 and parts[0].isdigit():
                        pos4 = int(parts[0])
                except Exception:
                    pass

            info['horses'].append({
                'finish': finish, 'waku': waku, 'umaban': umaban, 'name': horse_name,
                'time_sec': time_sec, 'margin': margin, 'last3f': last3f,
                'pos1': pos1, 'pos2': pos2, 'pos3': pos3, 'pos4': pos4,
                'popularity': popularity, 'odds': odds, 'horse_weight': horse_weight,
            })

    except Exception as e:
        print(f"    Parse error {race_id}: {e}")
        return None

    if not info['horses']:
        return None
    apply_time_margin(info['horses'])
    winner = info['horses'][0]
    print(f"    track={info['track_cond']} 1着:{winner['name']} ({len(info['horses'])}頭) "
          f"time={winner.get('time_sec')} L3={winner.get('last3f')}")
    return info


def apply_time_margin(horses):
    """margin を netkeiba の着差表記(クビ等)ではなく、DBの定義(秒差)に置き換える。
    勝ち馬は2着との差(0以下)、他は勝ちタイムとの差。タイムが無い馬は None。"""
    times = sorted(h['time_sec'] for h in horses if h.get('time_sec'))
    for h in horses:
        t = h.get('time_sec')
        if not t or len(times) < 2:
            h['margin'] = None
        else:
            h['margin'] = round(t - (times[0] if t > times[0] else times[1]), 1)


def _exec_with_retry(conn, sql, params, max_retries=6, wait_sec=5):
    """書き込み競合(database is locked)に対しbusy_timeoutに加えアプリ層でも再試行する。
    レース当日は常時稼働のNorishikoAI_RaceDayAutoRefresh(auto_refresh.py、±20%ロック
    必須機構)がkeiba.dbに周期的に書き込むため、本スクリプトと稀に競合する
    (2026-09-20確認)。auto_refresh.py側は一切変更・停止しないこと。"""
    for attempt in range(max_retries):
        try:
            return conn.execute(sql, params)
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() and attempt < max_retries - 1:
                print(f"    database is locked、{wait_sec}秒待って再試行({attempt + 1}/{max_retries})")
                time.sleep(wait_sec)
                continue
            raise


def update_db(conn, date_str, venue, race_num, race_info, dry_run=False):
    """results の各フィールドを horse_name照合で更新
    更新対象: finish, umaban, pos_col(枠番), time_sec(全馬), margin(着差), last3f(上がり3F), track_cond
    JVLinkデータが後から来た場合は上書きしない（JVLink後勝ちルール: 各カラムがNULLの間のみ更新）。

    【2026-08-31修正】以前は「finish IS NULLの間だけ」を更新条件・対象行の絞り込み両方に
    使っていたが、これは「finishが確定していればumabanも確定している」という誤った前提に
    基づいていた。実際にはumaban(実馬番)はJV-Link側のresultsカラムマッピングに存在せず、
    このスクリプトの更新でしか埋まらない仕様(build_db.py参照)。そのためJV-Link経由で
    finishだけ先に確定すると、本関数の対象行から漏れてumabanが永久に埋まらなくなっていた
    (2026-07頃〜2026-08-30、8/1を除きほぼ全期間でumaban未更新という実害が発生)。
    finish/umabanそれぞれ個別にNULLの間だけ更新し、行の絞り込みも「いずれかがNULL」に
    緩和することで、finish確定後でもumabanだけを後から埋められるようにする。
    """
    db_race_id = f"{date_str}_{venue}_{race_num}"
    track_cond = race_info['track_cond']

    if track_cond and not dry_run:
        _exec_with_retry(
            conn,
            "UPDATE results SET track_cond=? WHERE race_id=? AND track_cond IS NULL",
            (track_cond, db_race_id)
        )

    finish_updated = 0
    for h in race_info['horses']:
        if not h['name']:
            continue
        if not dry_run:
            # 各カラムがNULLの間だけ個別に暫定データを書き込む（JVLink後勝ちルール）
            cur = _exec_with_retry(
                conn,
                """UPDATE results
                   SET finish=CASE WHEN finish IS NULL THEN ? ELSE finish END,
                       umaban=CASE WHEN umaban IS NULL THEN ? ELSE umaban END,
                       pos_col=CASE WHEN pos_col IS NULL THEN ? ELSE pos_col END,
                       time_sec=CASE WHEN time_sec IS NULL THEN ? ELSE time_sec END,
                       margin=CASE WHEN margin IS NULL THEN ? ELSE margin END,
                       last3f=CASE WHEN last3f IS NULL THEN ? ELSE last3f END,
                       pos1=CASE WHEN pos1 IS NULL THEN ? ELSE pos1 END,
                       pos2=CASE WHEN pos2 IS NULL THEN ? ELSE pos2 END,
                       pos3=CASE WHEN pos3 IS NULL THEN ? ELSE pos3 END,
                       pos4=CASE WHEN pos4 IS NULL THEN ? ELSE pos4 END
                   WHERE race_id=?
                     AND TRIM(horse_name)=TRIM(?)
                     AND (finish IS NULL OR umaban IS NULL)""",
                (h['finish'], h.get('umaban'), h.get('waku'),
                 h.get('time_sec'), h.get('margin'), h.get('last3f'),
                 h.get('pos1'), h.get('pos2'), h.get('pos3'), h.get('pos4'),
                 db_race_id, h['name'])
            )
            if cur.rowcount > 0:
                finish_updated += 1
            # 【2026-12-13追加】odds/popularity/horse_weightもNULLの間だけ補完(JV-Link後勝ち)
            if h.get('odds') is not None or h.get('popularity') is not None or h.get('horse_weight') is not None:
                _exec_with_retry(
                    conn,
                    """UPDATE results
                       SET odds=CASE WHEN odds IS NULL THEN ? ELSE odds END,
                           popularity=CASE WHEN popularity IS NULL THEN ? ELSE popularity END,
                           horse_weight=CASE WHEN horse_weight IS NULL THEN ? ELSE horse_weight END
                       WHERE race_id=? AND TRIM(horse_name)=TRIM(?)
                         AND (odds IS NULL OR popularity IS NULL OR horse_weight IS NULL)""",
                    (h.get('odds'), h.get('popularity'), h.get('horse_weight'), db_race_id, h['name'])
                )
        else:
            finish_updated += 1

    if not dry_run:
        # 【2026-12-13追加】num_horses補完。2026-11-07以降の週末行はJV-Link由来の頭数が0のまま
        # 残り(5週間未補完)、MC123のrfa_rank_z/低情報判定等(num_horses>1の過去走のみ使用)が
        # 該当走を丸ごと落としていた(12/13予想の31%の馬に影響、最大20pt変化)。
        # 着順確定行数で近似(正常日との照合で96%一致、残りは±1頭)。0/NULLの行のみ更新する。
        _exec_with_retry(
            conn,
            """UPDATE results
               SET num_horses=(SELECT COUNT(*) FROM results r2
                               WHERE r2.race_id=results.race_id AND r2.finish IS NOT NULL)
               WHERE race_id=? AND COALESCE(num_horses,0)=0
                 AND EXISTS (SELECT 1 FROM results r3 WHERE r3.race_id=? AND r3.finish IS NOT NULL)""",
            (db_race_id, db_race_id)
        )
        conn.commit()
    return finish_updated, finish_updated  # 後方互換のため2値返却


def backup_db(max_retries=6, wait_sec=5):
    """WALモードDBはshutil.copyで生ファイルをコピーすると未チェックポイントの
    変更が欠落しうるため、sqlite3のbackup API(conn.backup)を使う(CLAUDE.mdルール4、
    2026-09-20修正。旧shutil.copy2版は温存中のkeiba.db.bak_sat_results_20260920に
    まだ残っているが実害は軽微=単に少し古いスナップショットになるだけ)。

    【2026-09-20 F4修正】_exec_with_retry()はUPDATE文のロック競合には対応済みだが、
    このbackup_db()自体はレース日終日稼働のauto_refresh.py(±20%ロック必須機構、
    停止・変更禁止)との書き込み競合の対象外だった(busy_timeoutもtry/exceptも無く、
    バックアップだけが例外で落ちてmain()全体が異常終了する恐れがあった)。src/dst両方に
    busy_timeoutを設定し、_exec_with_retryと同じ方針でリトライを行う。それでも失敗した
    場合は「バックアップなしで書き込み処理を続行しない」という既存方針を守るため、
    例外をそのまま送出してmain()をエラー終了させる(呼び出し元で握りつぶさない)。"""
    bak = DB_PATH.with_suffix(f".db.bak_sat_results_{dt.date.today().strftime('%Y%m%d')}")
    if bak.exists():
        return
    for attempt in range(max_retries):
        src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        src.execute("PRAGMA busy_timeout=30000")
        dst = sqlite3.connect(str(bak))
        dst.execute("PRAGMA busy_timeout=30000")
        try:
            src.backup(dst)
            dst.close()
            src.close()
            print(f"Backup: {bak.name}")
            return
        except sqlite3.OperationalError as e:
            dst.close()
            src.close()
            if "locked" in str(e).lower() and attempt < max_retries - 1:
                print(f"    backup失敗(database is locked)、{wait_sec}秒待って再試行"
                      f"({attempt + 1}/{max_retries})")
                # 途中まで書かれた不完全なバックアップファイルを消してから再試行する
                try:
                    bak.unlink()
                except FileNotFoundError:
                    pass
                time.sleep(wait_sec)
                continue
            raise


# 【2026-09-20追加】本タスク(NorishikoAI_SaturdayResultsScrape)は土曜17:30に週1回だけ
# 実行され、しかも常に「当日」を対象にする。しかしJV-Linkの夜間取込(23:30)より前なので
# その日のresults行自体がまだ0件(total_count=0)のことがほとんどで、null_count==0の
# 早期成功判定に引っかかり「処理不要」で毎回スキップされていた(日曜分に至っては
# 対応するタスク自体が存在しない)。2026-09-05〜09-19の3週連続でこの状態を確認。
# 実害はゼロ(results.umabanは死んだコード経由以外で本番から参照されない、v6.6・
# AYOkeiba/MC123ともにthis_week_races.json由来の出走表を使う)だが、DBのデータ
# 完全性の問題として、--dateを含め直近LOOKBACK_DAYS日分をまとめて毎回再チェックする
# 自己修復方式に変更。次に本タスクが走った時点でJV-Link取込済みの日は自動的に埋まる。
LOOKBACK_DAYS = 16


def check_date(conn, date_str):
    """指定日の(総件数, finish/umaban未確定件数)を返す。"""
    null_count = conn.execute(
        """SELECT COUNT(*) FROM results WHERE date=? AND (finish IS NULL OR umaban IS NULL
               OR (finish IS NOT NULL AND (odds IS NULL OR track_cond IS NULL OR COALESCE(num_horses,0)=0)))""",
        (date_str,)
    ).fetchone()[0]
    total_count = conn.execute(
        "SELECT COUNT(*) FROM results WHERE date=?", (date_str,)
    ).fetchone()[0]
    return total_count, null_count


def process_date(conn, date_str, dry_run=False):
    """1日分のスクレイプ・更新。戻り値: (処理レース数, finish更新数, umaban更新数)。
    race_listが取得できなければNone。"""
    race_list = get_race_ids_for_date(date_str)
    if not race_list:
        print(f"  this_week_races.json/Seleniumともに{date_str}のデータなし。スキップ")
        return None

    total_finish = total_umaban = total_races = 0
    for race in race_list:
        rid = race['race_id']
        venue = race['venue']
        race_num = race['race_num']
        print(f"  {venue}{race_num}R ({rid})")

        result = fetch_result_sp(rid)
        time.sleep(1)  # サーバーに優しく

        if not result or not result['horses']:
            print(f"    skip: no data")
            continue

        n_finish, n_umaban = update_db(conn, date_str, venue, race_num, result, dry_run=dry_run)
        total_finish += n_finish
        total_umaban += n_umaban
        total_races += 1
        print(f"    → finish更新 {n_finish}件 / umaban更新 {n_umaban}件")

    return total_races, total_finish, total_umaban


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None, help='YYYYMMDD (default: yesterday)。過去チェックの終端日')
    ap.add_argument('--lookback-days', type=int, default=LOOKBACK_DAYS,
                     help=f'--dateを含め過去何日分をまとめて再チェックするか(default: {LOOKBACK_DAYS})')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    if args.date:
        target_date = dt.datetime.strptime(args.date, '%Y%m%d').date()
    else:
        target_date = dt.date.today() - dt.timedelta(days=1)

    date_list = [target_date - dt.timedelta(days=i) for i in range(args.lookback_days, -1, -1)]

    print(f"=== fetch_saturday_results.py: {date_list[0]}〜{date_list[-1]} "
          f"{'[DRY-RUN]' if args.dry_run else ''} ===")

    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA busy_timeout=30000")  # 他プロセスの書き込みロック競合時に最大30秒待機

    pending = []
    for d in date_list:
        date_str = d.strftime('%Y-%m-%d')
        total_count, null_count = check_date(conn, date_str)
        if total_count == 0:
            print(f"{date_str}: results未着(JV-Link未取込) — 今回はスキップ、次回に再チェック")
        elif null_count == 0:
            print(f"{date_str}: finish・umaban済み({total_count}件)")
        else:
            print(f"{date_str}: results={total_count}件 / finish or umaban 未確定={null_count}件 — 処理対象")
            pending.append(date_str)

    if not pending:
        print("処理対象日なし。終了。")
        conn.close()
        return 0

    if not args.dry_run:
        backup_db()

    grand_races = grand_finish = grand_umaban = 0
    for date_str in pending:
        print(f"\n--- {date_str} 処理開始 ---")
        result = process_date(conn, date_str, dry_run=args.dry_run)
        if result is None:
            continue
        n_races, n_finish, n_umaban = result
        grand_races += n_races
        grand_finish += n_finish
        grand_umaban += n_umaban
        print(f"  → {date_str}: 処理レース{n_races}R / finish更新{n_finish}件 / umaban更新{n_umaban}件")

    conn.close()

    print(f"\n=== 全体完了 ===")
    print(f"対象日数: {len(pending)} / 処理レース: {grand_races}R / "
          f"finish更新: {grand_finish}件 / umaban更新: {grand_umaban}件")

    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main())
