"""results.margin を秒差定義に戻す一括修正(2026-03-21以降)。既定は確認のみ、--apply で書き込み。
v6.6の着差補正の入力が変わるため、開催日の発走前には実行しないこと。"""
import datetime as dt, sqlite3, sys

apply = "--apply" in sys.argv
conn = sqlite3.connect("keiba.db", timeout=60)
if apply:
    bak = sqlite3.connect(f"keiba.db.bak_margin_{dt.date.today():%Y%m%d}")
    conn.backup(bak); bak.close()
rows = conn.execute("""SELECT race_id, horse_name, time_sec, margin FROM results
    WHERE date >= '2026-03-21' AND time_sec > 0 AND finish IS NOT NULL AND surface <> '障'""").fetchall()
races = {}
for r in rows:
    races.setdefault(r[0], []).append(r)
changes = []
for rs in races.values():
    times = sorted(r[2] for r in rs)
    if len(times) < 2:
        continue
    for rid, name, t, old in rs:
        new = round(t - (times[0] if t > times[0] else times[1]), 1)
        if old != new:
            changes.append((new, rid, name))
print(f"対象 {len(rows)}行 / 変更 {len(changes)}行 / apply={apply}")
if apply:
    conn.executemany("UPDATE results SET margin=? WHERE race_id=? AND horse_name=?", changes)
    conn.commit()
    print("書き込み完了")
