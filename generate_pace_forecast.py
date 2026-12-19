# -*- coding: utf-8 -*-
"""
generate_pace_forecast.py — AYOkeibaサイト「展開予想」タブ用のデータ生成(2026-08-07新設)。

指定日の全レース(新馬戦除く)について、mc_dyn(predict_race_formation.predict_formation)で
予想ペース(馬場3パターン: 良・稍重/重/不良)+予想隊列(スタート後/3角/4角/ゴール)を計算し、
mc_keiba_public/pace_data.json に書き出す。

設計方針(のりお承認 2026-08-07):
- 既存のwidget_data.json/RACES埋め込みとは完全に独立したファイル。本スクリプトが失敗しても
  本体サイト(index.htmlのRACES・払戻機能)には一切影響しない。
- 対象はAYO軸馬の有無によらない当日全レース。ただし新馬戦は除外
  (predict_formation側の既存ガードと同一基準: 隊列予測の実測精度ρ=0.289と低いため)。
- 枠番はJRA正式規則で馬番+頭数から算出(9-16頭は後ろの枠から2頭化、17-18頭はさらに
  7・8枠が3頭)。umaban欠損時は出走順の連番で代替し numbers_estimated=true を立てる
  (generate_mc_record.pyと同じフォールバック方針。UIで注記表示するため)。
- デプロイは別途手動(npx vercel deploy --prod)。本スクリプトはJSON生成まで。

使い方: py -3 generate_pace_forecast.py [YYYY-MM-DD]   (省略時=今日)
"""
import sys
import json
import sqlite3
from datetime import date as _date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from predict_race_formation import predict_formation, rank_to_tier, describe_pace, TIER_LABELS
from mc_dyn_engine import pace_cls_group, is_jump_race

DB = "keiba.db"
OUT_PATHS = [Path("mc_keiba_public/pace_data.json")]
TARGET_DATE = sys.argv[1] if len(sys.argv) > 1 else _date.today().isoformat()
N_SIM = 5000

# 会場×表面×距離別の隊列予測精度(compute_formation_accuracy.py生成、2026-08-08新規/2026-08-13
# 統計手法改訂)。見つからないセルのみNoneを返す。n<15セルも縮小値を返すが、data_limited=True
# を付与しフロント側で「データ限定的」の注記を出す(旧版はn<15またはheterogeneous=falseなら
# 一律非表示だったが、12人委員会でシュリンク自体は常時適用・小標本は注記付きで見せる方針に変更)
_ACCURACY_PATH = Path(__file__).resolve().parent / "formation_accuracy.json"
_ACCURACY_CACHE = None


def load_accuracy_lookup():
    global _ACCURACY_CACHE
    if _ACCURACY_CACHE is not None:
        return _ACCURACY_CACHE
    if not _ACCURACY_PATH.exists():
        _ACCURACY_CACHE = {}
        return _ACCURACY_CACHE
    data = json.loads(_ACCURACY_PATH.read_text(encoding="utf-8"))
    lut = {}
    for c in data["cells"]:
        lut[(c["venue"], c["surface"], c["distance"])] = c
    lut["__meta__"] = {
        "computed_scope": data["computed_scope"], "n_races_used": data["n_races_used"],
        "grand_mean_rho_pos4": data["grand_mean_rho_pos4"], "grand_mean_rho_goal": data["grand_mean_rho_goal"],
        "heterogeneous": data["heterogeneous"],
    }
    _ACCURACY_CACHE = lut
    return lut


def get_accuracy_entry(venue, surface, distance):
    lut = load_accuracy_lookup()
    c = lut.get((venue, surface, distance))
    meta = lut.get("__meta__", {})
    if not c:
        return None
    return {
        "tier": c["tier"], "rho_pos4": c["rho_pos4_shrunk"], "rho_goal": c.get("rho_goal_raw"),
        "n": c["n"], "scope": meta.get("computed_scope"),
        "data_limited": bool(c.get("data_limited")),
    }

# サイトの既存馬場pill(良・稍重/重/不良)とtrack_condの対応
TRACK_PATTERNS = [("良・稍重", "良"), ("重", "重"), ("不良", "不")]


def track_cond_to_label(raw):
    """実際のtrack_cond(良/稍重/重/不良)をサイトの馬場pillラベルに変換する。
    脚質・隊列など「その日の実際の馬場」を反映すべき値の選択に使う
    (2026-09-05: 従来TRACK_PATTERNS[0]=良・稍重固定だったための不整合を修正)。"""
    if raw == "重":
        return "重"
    if raw in ("不良", "不"):
        return "不良"
    return "良・稍重"

# 隊列表示ステージ(predict_race_formation.cmd_raceのnetkeiba風3段+ゴール)
STAGE_MAP = [("start", "序盤(1角入口)"), ("corner3", "終盤(最終C入口≒3角)"),
             ("corner4", "直線入口(最終C出口≒4角)"), ("goal", "ゴール")]


def umaban_to_waku(u, n):
    """JRA正式規則の枠番算出。n<=8は枠=馬番、9-16頭は8枠側から順に2頭化、
    17-18頭はさらに8枠側から3頭化(例: 18頭は7枠13-15/8枠16-18)。"""
    if n <= 8:
        return u
    counts = [1] * 8
    i, rem = 7, n - 8
    while rem > 0:
        counts[i] += 1
        i -= 1
        if i < 0:
            i = 7
        rem -= 1
    c = 0
    for w, cnt in enumerate(counts, start=1):
        c += cnt
        if u <= c:
            return w
    return 8


def fetch_day_races(conn):
    """当日分のresultsを取得。
    【2026-08-23修正→2026-08-30訂正】当時、resultsの'YYYY-MM-DD_venue_N'形式race_id・
    umaban全欠損の行を「本スクリプトとは無関係な汚染データ」と誤認し、標準の12桁数値
    race_idのみに絞るフィルタを追加していたが、これは誤りだった。実際にはresultsテーブル
    全体がこの'YYYY-MM-DD_venue_N'形式で構築される設計(build_db.py、JV-Link取り込みの
    正規のrace_id)であり、12桁数値のrace_idはこのDBには存在しない。このフィルタにより
    resultsが常に0件扱いとなり、fetch_day_races_live()への意図しないフォールバックが
    常時発生していた。
    根本原因は別にあった: fetch_and_build.pyの_db_max_date()が確定前レコードの未来日付
    まで拾ってしまい、staging→prod反映(clone/swap)が3週間止まっていたため、当時のresultsは
    「出走予定のみでumaban未確定」の中途半端な状態で凍結されていた(2026-08-30修正済み、
    fetch_and_build.py参照)。12桁フィルタは削除したが、代わりにHAVING句で「そのレース内に
    umaban NULLの馬が1頭でもいれば除外」する条件を追加した。umaban自体がNULLになるのは
    JV-Link経由データの既知の仕様(CLAUDE.md記載)で異常ではないが、その場合の
    fetch_horses()側フォールバック(出走順連番、numbers_estimated=True)は実際の馬番と
    一致する保証がなく、weekend_predictions.jsonの正しい馬番と食い違う実害を2026-08-30に
    再確認した(中京1R等)。そのためumaban不完全なレースは丸ごと除外し、
    fetch_day_races_live()(weekend_predictions.json、馬番確実)に委ねる設計とする。

    【2026-09-20 F1修正】上記HAVING句は「umaban NULLの馬が1頭でもいれば除外」だったため、
    取消馬(finish・umaban共にNULL、JV-Link既知仕様)が1頭混ざっただけでレース全体が
    ライブ経路(this_week_races.json)に丸ごと落ちてしまい、fetch_horses()側の取消馬除外
    ロジック(finish確定済みレースはfinish NULL行を取消として除外)が一切効かなくなって
    いた。「umaban NULLかつfinish NOT NULLの行が無いこと」に緩和し、取消馬(finish NULL)は
    許容しつつ、finish確定済みなのにumaban欠損という本来のバグケースだけを除外対象に絞る。
    """
    # 【2026-09-21緊急修正】F1修正のHAVING句「umaban NULLかつfinish NOT NULLの行が
    # 無いこと」は、1頭も結果が確定していない完全な未来レース(finish全行NULL)だと
    # 条件が自明にTrue(0件)になってしまい、「results側で完結済み」と誤判定していた。
    # 実際には全馬umaban NULLのままDB経路に流れ込み、fetch_horses()が出走順連番へ
    # フォールバックして馬番が全滅(numbers_estimated=True)していた(9/21異例開催の
    # 生成で発覚)。「確定済み(finish NOT NULL)の行が1件以上あること」を追加条件にし、
    # 完全な未来レースはライブ経路(this_week_races.json、実馬番)に確実に委ねる。
    rows = conn.execute("""
        SELECT race_id, venue, race_num, MAX(race_name), surface, distance,
               COUNT(*), MAX(track_cond)
        FROM results WHERE date = ?
        GROUP BY race_id
        HAVING SUM(CASE WHEN umaban IS NULL AND finish IS NOT NULL THEN 1 ELSE 0 END) = 0
           AND SUM(CASE WHEN finish IS NOT NULL THEN 1 ELSE 0 END) > 0
        ORDER BY venue, race_num
    """, (TARGET_DATE,)).fetchall()
    return rows


def fetch_horses(conn, race_id):
    """出走馬(未確定レースはfinish NULLのまま取得。取消・中止(finish>=90)のみ除外)。

    【2026-09-20 F1修正】従来はfinish NULLを常に「未確定(これから出走)」として含めていた
    ため、レースが既に確定済み(=finish NOT NULLの行が1件以上存在)なのにfinish NULLのまま
    残っている行(=取消馬、umabanもNULLのことが多い)まで出走馬として予想に混ぜてしまって
    いた(2026-09-20 中山3R オオルリで実際に発生を確認)。そのレースに確定済み行が
    1つでもあれば、finish NULLの行は取消馬とみなして除外する(レースが丸ごと未確定なら
    従来通り全馬含める)。"""
    has_confirmed = conn.execute(
        "SELECT 1 FROM results WHERE race_id = ? AND finish IS NOT NULL LIMIT 1", (race_id,)
    ).fetchone() is not None
    if has_confirmed:
        finish_filter = "finish IS NOT NULL AND finish < 90"
        n_scratched = conn.execute(
            "SELECT COUNT(*) FROM results WHERE race_id = ? AND finish IS NULL", (race_id,)
        ).fetchone()[0]
    else:
        finish_filter = "finish IS NULL OR finish < 90"
        n_scratched = 0
    rows = conn.execute(f"""
        SELECT TRIM(horse_name), jockey, TRIM(sire), umaban, weight_kg,
               horse_weight, pos3, pos4, finish, pos1, pos2
        FROM results WHERE race_id = ? AND ({finish_filter})
        ORDER BY (umaban IS NULL), umaban, horse_name
    """, (race_id,)).fetchall()
    # 2026-11-28: レース未確定でも、出馬表(this_week_races.json)から消えた馬は取消馬。
    # DBのresultsには取消馬の行が残るため、馬番が出馬表に無い行を除外する(京都11R取消対応)。
    if not has_confirmed:
        _lv = _load_live_races().get(race_id)
        _lu = {int(h["umaban"]) for h in (_lv or {}).get("horses", []) if h.get("umaban") and not h.get("scratched")}
        if _lv and _lu and all(h.get("umaban") for h in _lv.get("horses", [])) and all(r[3] for r in rows) and len(_lu) < len(rows):
            _keep = [r for r in rows if int(r[3]) in _lu]
            n_scratched += len(rows) - len(_keep)
            rows = _keep
    horses = []
    numbers_estimated = False
    for hi, r in enumerate(rows):
        uma = r[3]
        if not uma:
            uma = hi + 1
            numbers_estimated = True
        horses.append({"horse_name": r[0], "jockey": r[1] or "", "sire": r[2],
                       "umaban": uma, "weight_kg": r[4], "horse_weight": r[5],
                       "pos3": r[6], "pos4": r[7], "finish": r[8],
                       "pos1": r[9], "pos2": r[10]})
    return horses, numbers_estimated, n_scratched


# 【2026-08-08追加】当日ライブフォールバック: 開催当日はJV-Link経由のresults反映が
# レース終了後になるため、発走前は`results`にTARGET_DATE分の行が1件も無い。
# その間は当日の出走表(馬番含む)が必要になる。
# 【2026-08-23修正】従来はauto_refresh.pyが管理するthis_week_races.jsonを直接
# 読んでいたが、同ファイルは開催当日ずっと非アトミックに書き換えられ続けており
# (with open(...,'w')で即時truncateしてから書く)、更新の狭間で読むとumabanが
# 一時的に欠損した不完全なスナップショットを掴むことがあった(その状態が数分単位で
# 継続することもあり、短いリトライでは救えなかった)。結果として馬番と馬名が
# 食い違ったデータをAYOkeibaに公開してしまうインシデントが発生(中京1R等)。
# weekend_predictions.json(auto_refresh.py内でthis_week_races.json書き込み後に
# predict_weekend.pyが再生成する、より後工程で検証済みのファイル)は今回の調査で
# 終始一貫して正しい馬番を保持していたことを確認済みのため、そちらを優先ソースにする。
# this_week_races.jsonは(weekend_predictions.jsonに無い当日限定レース等の)
# フォールバックとしてのみ残す。
_LIVE_RACES_CACHE = None


def _load_live_races():
    global _LIVE_RACES_CACHE
    if _LIVE_RACES_CACHE is not None:
        return _LIVE_RACES_CACHE
    cache = {}
    wp_path = Path("weekend_predictions.json")
    if wp_path.exists():
        wp_all = json.loads(wp_path.read_text(encoding="utf-8"))
        for entry in wp_all:
            r = entry.get("race", {})
            if r.get("date") != TARGET_DATE:
                continue
            key = f"{TARGET_DATE}_{r.get('venue','')}_{r.get('race_num',0)}"
            cache[key] = {
                "venue": r.get("venue", ""), "race_num": r.get("race_num", 0),
                "race_name": r.get("race_name") or "", "surface": r.get("surface") or "",
                "distance": r.get("distance") or 0, "track_cond": r.get("track_cond") or "良",
                "horses": r.get("horses", []),
            }
    # this_week_races.jsonはフォールバック専用: weekend_predictions.jsonに無いレースのみ補う
    twr_path = Path("this_week_races.json")
    if twr_path.exists():
        all_races = json.loads(twr_path.read_text(encoding="utf-8"))
        for r in all_races:
            if r.get("date") != TARGET_DATE:
                continue
            key = f"{TARGET_DATE}_{r.get('venue','')}_{r.get('race_num',0)}"
            if key not in cache:
                cache[key] = r
    _LIVE_RACES_CACHE = cache
    return _LIVE_RACES_CACHE


def reset_live_races_cache():
    """_load_live_races()のキャッシュを破棄する(他モジュールからのリトライ用に公開)。"""
    global _LIVE_RACES_CACHE
    _LIVE_RACES_CACHE = None


def fetch_day_races_live():
    live = _load_live_races()
    out = []
    for race_id, r in live.items():
        out.append((race_id, r.get("venue", ""), r.get("race_num", 0), r.get("race_name") or "",
                    r.get("surface") or "", r.get("distance") or 0,
                    len(r.get("horses", [])), r.get("track_cond") or "良"))
    return sorted(out, key=lambda x: (x[1], x[2]))


# 【2026-08-09追加】タブ内で発走済みレースを下に移動する表示用にstart_timeが要る。
# this_week_races.jsonはresults確定後も発走時刻を保持しているため、live/確定後どちらの
# 経路でも同じソースから引ける(generate_mc_record.pyのload_start_time_mapと同一方針)。
_START_TIME_CACHE = None


def load_start_time_map():
    global _START_TIME_CACHE
    if _START_TIME_CACHE is not None:
        return _START_TIME_CACHE
    p = Path("this_week_races.json")
    if not p.exists():
        _START_TIME_CACHE = {}
        return _START_TIME_CACHE
    all_races = json.loads(p.read_text(encoding="utf-8"))
    _START_TIME_CACHE = {(r.get("venue", ""), r.get("race_num", 0)): r.get("start_time", "") or ""
                         for r in all_races if r.get("date") == TARGET_DATE}
    return _START_TIME_CACHE


def fetch_horses_live(race_id):
    """this_week_races.jsonの出走表から未確定レース用のhorsesを組み立てる。
    sire/horse_weightは省略(classify_style_c2側がDB直近値・欠損フラグで自動補完する)。

    【2026-09-20 F1修正】fetch_shutsuba.py/fetch_shutsuba_sp.pyが付与するscratchedフラグ
    (取消・除外馬)を持つ馬は除外する。"""
    live = _load_live_races()
    r = live.get(race_id)
    if r is None:
        return [], False, 0
    horses, numbers_estimated, n_scratched = [], False, 0
    for hi, h in enumerate(r.get("horses", [])):
        if h.get("scratched"):
            n_scratched += 1
            continue
        uma = h.get("umaban")
        if not uma:
            uma = hi + 1
            numbers_estimated = True
        try:
            wkg = float(h.get("weight", "") or "")
        except ValueError:
            wkg = None
        horses.append({"horse_name": (h.get("name") or "").strip(), "jockey": (h.get("jockey") or "").strip(),
                       "sire": None, "umaban": uma, "weight_kg": wkg, "horse_weight": None,
                       "pos3": None, "pos4": None, "finish": None, "pos1": None, "pos2": None})
    return horses, numbers_estimated, n_scratched


def _process_one_race(args):
    """1レース分の展開予想を計算しJSON辞書を返す(並列ワーカー、レース単位で独立)。
    2026-08-23修正: 出走馬データ(horses)はメインプロセスが事前に1回だけ取得してargsに
    含める(以前は各ワーカーがthis_week_races.jsonを個別に読み直していたが、開催当日は
    auto_refresh.pyが同ファイルを非アトミックに書き換え続けるため、多数ワーカーが同時に
    読みに行くと稀に不整合な内容を読んでしまい、馬番と馬名の対応がズレるバグがあった
    <2026-08-23、中京1R等で発覚>)。"""
    race_id, venue, rno, rname, surface, distance, n_ent, track_cond, live_mode, start_time, horses, numbers_estimated, n_scratched = args
    # Windows spawnワーカーでのstdout競合対策(compute_formation_accuracy.pyと同一の対処)
    import os as _os
    global _keep_alive_ref
    _keep_alive_ref = sys.stdout = open(_os.devnull, "w", encoding="utf-8")
    import sqlite3 as _sq
    conn = _sq.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        if len(horses) < 2:
            return ("skip_err", race_id, None)
        race = {"date": TARGET_DATE, "venue": venue, "surface": surface,
                "distance": distance, "num_horses": len(horses),
                "track_cond": track_cond, "race_name": rname}
        outs, pace_patterns, first_out = {}, {}, None
        for label, cond in TRACK_PATTERNS:
            r2 = dict(race)
            r2["track_cond"] = cond
            try:
                out = predict_formation(conn, r2, horses, n_sim=N_SIM, seed=1)
            except Exception as e:
                return ("err", f"{race_id} {rname} ({label}): {e}", None)
            if out is None or out.get("excluded"):
                return ("skip_err", race_id, None)
            if first_out is None:
                first_out = out
            outs[label] = out
            p = out["pace"]
            pace_patterns[label] = {
                "h": round(p["h_rate"], 3) if p["h_rate"] is not None else None,
                "m": round(p["m_rate"], 3) if p["m_rate"] is not None else None,
                "s": round(p["s_rate"], 3) if p["s_rate"] is not None else None,
                "nige_count": out["nige_count"],
                # 馬場パターン別の解説文(UIのpill切替と連動させる。無いと良・稍重の
                # 数値が他パターンでも表示されてしまう不整合が起きる)
                "comment": describe_pace(p, out["nige_count"], len(horses), surface=surface),
            }
        if first_out is None:
            return ("skip_err", race_id, None)

        # 2026-09-05修正: 脚質・隊列・入替度は「実際のその日の馬場」の結果を使う
        # (従来は常にTRACK_PATTERNS[0]=良・稍重固定だったため、道悪の日に馬場ピルで
        # 切り替えても脚質タグ・隊列チャートが良馬場のまま変わらない不整合があった)
        real_label = track_cond_to_label(track_cond)
        real_out = outs.get(real_label, first_out)

        n = len(horses)
        c2 = real_out["c2"]
        horses_out = [{
            "num": h["umaban"],
            "waku": umaban_to_waku(h["umaban"], n),
            "name": h["horse_name"],
            "jockey": h["jockey"],
            "style": c2[i]["style"],
        } for i, h in enumerate(horses)]

        def _build_formation(out):
            formation_out, gaps_out = {}, {}
            for key, phase_label in STAGE_MAP:
                order = out["formation"].get(phase_label)
                if order is None:
                    continue
                internal_key = out["phase_map"][phase_label]
                sd_list = out["rank_sd"].get(internal_key)
                tier_probs = out["tier_probs"].get(internal_key)
                gfl_list = out["gap_from_leader"].get(internal_key)
                surge_list = out["surge_p"] if key == "goal" else None
                formation_out[key] = [{"num": horses[i]["umaban"],
                                        "tier": rank_to_tier(rank, n),
                                        "sd": round(sd_list[i], 2) if sd_list else None,
                                        "tp": [round(x, 3) for x in tier_probs[i]] if tier_probs else None,
                                        "gfl": round(gfl_list[i], 2) if gfl_list else None,
                                        "surge": round(surge_list[i], 3) if surge_list else None}
                                       for rank, i in enumerate(order)]
                gb = out["gap_between"].get(internal_key)
                gaps_out[key] = [round(x, 2) for x in gb] if gb else None
            return formation_out, gaps_out

        # 馬場pillと連動させるため、隊列・ギャップ・入替度も3パターン分すべて保持する
        # (predict_formationは既に3回実行済みのため追加計算コストはゼロ)
        formation_by_track, gaps_by_track = {}, {}
        churn_avg_by_track, churn_label_by_track = {}, {}
        for label, out in outs.items():
            formation_by_track[label], gaps_by_track[label] = _build_formation(out)
            churn_avg_by_track[label] = round(out["churn_avg"], 3) if out["churn_avg"] is not None else None
            churn_label_by_track[label] = out["churn_label"]

        race_json = {
            "race_id": race_id, "venue": venue, "rno": rno, "rname": rname,
            "surface": surface, "distance": distance, "n_horses": n,
            "start_time": start_time,
            "numbers_estimated": numbers_estimated, "n_scratched": n_scratched,
            "nige_count": real_out["nige_count"],
            "pace": pace_patterns,
            "comment": describe_pace(real_out["pace"], real_out["nige_count"], n, surface=surface),
            "horses": horses_out,
            "formation": formation_by_track[real_label],
            "formation_by_track": formation_by_track,
            "gaps_between": gaps_by_track[real_label],
            "gaps_between_by_track": gaps_by_track,
            "churn_avg": churn_avg_by_track[real_label],
            "churn_label": churn_label_by_track[real_label],
            "churn_avg_by_track": churn_avg_by_track,
            "churn_label_by_track": churn_label_by_track,
            "accuracy": get_accuracy_entry(venue, surface, distance),
        }
        return ("ok", f"{venue}{rno}R {rname} {surface}{distance}m {n}頭"
                      f"{' (馬番は推定)' if numbers_estimated else ''}", race_json)
    finally:
        conn.close()


def main():
    from multiprocessing import Pool
    workers = 14

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    conn.execute("PRAGMA cache_size=-65536")
    # 2026-09-20修正: 従来は「resultsに1件でも(umaban完備の)レースがあれば当日全部を
    # resultsのみで処理」という二択だったため、同日の一部レースだけ終了しumaban確定済み・
    # 残りは未確定(=これから行われる側)という状態だと未確定側が丸ごと欠落していた
    # (mc123側と同じ不具合、generate_mc123_forecast.py参照)。race_id単位でマージし、
    # レースごとにresults/ライブどちらの経路かを個別に記憶する。
    results_races = fetch_day_races(conn)
    results_ids = {r[0] for r in results_races}
    live_races_list = fetch_day_races_live()
    extra_live = [r for r in live_races_list if r[0] not in results_ids]
    day_races = sorted(list(results_races) + extra_live, key=lambda x: (x[1], x[2]))
    live_mode_by_id = {r[0]: False for r in results_races}
    live_mode_by_id.update({r[0]: True for r in extra_live})
    conn.close()
    if extra_live:
        print(f"{TARGET_DATE}: 未終了{len(extra_live)}レースはthis_week_races.jsonのライブ経路を併用")
    print(f"{TARGET_DATE}: {len(day_races)}レース"
          + (f"(うちライブ{len(extra_live)})" if extra_live else ""))

    # 【2026-08-23追加】出走馬データはここ(メインプロセス)で1回だけ取得する。
    # 以前は各ワーカーがthis_week_races.jsonを個別に読み直しており、開催当日に
    # auto_refresh.pyが同ファイルを非アトミックに書き換え続ける影響で、多数ワーカーが
    # 同時アクセスした際に稀に不整合な内容を読んで馬番と馬名の対応がズレる不具合があった。
    horses_conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True) if results_races else None

    # 【2026-08-23追加】this_week_races.jsonはauto_refresh.pyが開催当日ずっと
    # 非アトミックに書き換え続けている(with open(...,'w')で即時truncateしてから書く
    # ため、更新の狭間で読むとumabanが一時的に空/欠損した不完全なスナップショットを
    # 掴むことがある)。umaban欠損時のフォールバック(出走順連番)自体は仕様通りだが、
    # 「本来は全馬umabanが確定しているはずのライブレースで大量にフォールバックが
    # 発火する」のは異常事態のサインであり、そのまま出すと馬番と馬名が食い違った
    # 誤ったデータを公開してしまう(2026-08-23、中京1R等で実際に発生・発覚)。
    # そのためlive_modeでフォールバックが起きたレースは、キャッシュを破棄して
    # 数秒待ってから読み直すリトライを行い、それでも駄目なら安全側に倒してスキップする。
    import time as _time

    def _fetch_with_retry(race_id, max_retry=3, wait_sec=5):
        for attempt in range(max_retry + 1):
            horses, est, n_scratched = fetch_horses_live(race_id)
            if not est or not horses:
                return horses, est, n_scratched
            if attempt < max_retry:
                print(f"  ⚠ {race_id}: 馬番が推定値(欠損スナップショットの疑い)、"
                      f"{wait_sec}秒待って読み直します(試行{attempt+1}/{max_retry})")
                _time.sleep(wait_sec)
                global _LIVE_RACES_CACHE
                _LIVE_RACES_CACHE = None  # 強制リロード
        return horses, est, n_scratched

    targets = []
    n_skip_shinba = n_skip_jump = n_skip_horses = n_skip_umaban = 0
    for race_id, venue, rno, rname, surface, distance, n_ent, track_cond in day_races:
        if pace_cls_group(rname) == "新馬":
            n_skip_shinba += 1
            continue
        # 【2026-08-08追加】障害(飛越)レースはmc_dynが平地競走専用のため対象外。
        # this_week_races.json側は距離欄が「障3000m」等となり surface/distance が
        # 空/0のまま流れ込み、原因不明の失敗として黙って弾かれていた
        # (2026-08-08、中京9R 3歳以上障害OPで発覚)ため、明示的に除外する
        # 2026-09-20 F2修正: '障害' in rname単独だとJV-Link由来の切り詰めで漏れる(35レース
        # 実例確認済み)ため、is_jump_race()(mc_dyn_engine.py、surface/distance併用)に統一
        if is_jump_race(rname, surface, distance) or surface not in ("芝", "ダ"):
            n_skip_jump += 1
            print(f"  SKIP {venue}{rno}R {rname}(障害または非対応surface)")
            continue
        race_live = live_mode_by_id[race_id]
        horses, numbers_estimated, n_scratched = (_fetch_with_retry(race_id) if race_live
                                      else fetch_horses(horses_conn, race_id))
        if len(horses) < 2:
            n_skip_horses += 1
            continue
        if race_live and numbers_estimated:
            n_skip_umaban += 1
            print(f"  SKIP {venue}{rno}R {rname}(リトライ後も馬番欠損、誤表示防止のため今回は見送り)")
            continue
        st = load_start_time_map().get((venue, rno), "")
        targets.append((race_id, venue, rno, rname, surface, distance, n_ent, track_cond, race_live, st,
                        horses, numbers_estimated, n_scratched))
    if horses_conn is not None:
        horses_conn.close()

    races_out, n_skip_err = [], 0
    with Pool(workers) as pool:
        for status, msg, race_json in pool.imap_unordered(_process_one_race, targets, chunksize=1):
            if status == "ok":
                races_out.append(race_json)
                print(f"  OK {msg}")
            elif status == "err":
                print(f"  ERR {msg}")
                n_skip_err += 1
            else:
                n_skip_err += 1
    races_out.sort(key=lambda r: (r["venue"], r["rno"]))

    # 2026-12-19: 出力が欠けたまま/空のまま公開しない(mc123側の80%ガードと同じ考え方)
    weekend = _date.fromisoformat(TARGET_DATE).weekday() >= 5
    if (targets and len(races_out) < 0.8 * len(targets)) or (weekend and not races_out):
        print(f"ERROR: 出力{len(races_out)}R / 対象{len(targets)}R。既存ファイルを上書きせず終了します")
        sys.exit(1)

    payload = {
        "date": TARGET_DATE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "n_sim": N_SIM,
        "note": "隊列予測は相関ρ≈0.45-0.5程度の参考情報です(mc_dyn展開シミュレーター)。"
                "買い目ロジック(MC)とは独立した予測です。",
        "races": races_out,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    for p in OUT_PATHS:
        if p.parent.exists():
            p.write_text(text, encoding="utf-8")
            print(f"書き出し: {p}")
    print(f"完了: {len(races_out)}R 出力 / 新馬スキップ{n_skip_shinba} / 障害等スキップ{n_skip_jump} / "
          f"出走馬2頭未満スキップ{n_skip_horses} / 馬番欠損スキップ{n_skip_umaban} / 対象外・失敗{n_skip_err}")


if __name__ == "__main__":
    main()
