# 東スポ杯2歳S(東京11R) 予想ビルダー試作用データ生成(read-only、既存JSONから抽出)
import json, sys
RID = ('東京', 11)
pace = json.load(open('mc_keiba_public/pace_data.json', encoding='utf-8'))
mc = json.load(open('mc_keiba_public/mc123_data.json', encoding='utf-8'))
tw = json.load(open('this_week_races.json', encoding='utf-8'))
pr = next(r for r in pace['races'] if (r['venue'], r['rno']) == RID)
mr = next(r for r in mc['races'] if (r['venue'], r['rno']) == RID)
tr = next(r for r in tw if (r['venue'], r['race_num']) == RID)
odds = {h['umaban']: h for h in tr['horses']}
mcn = {h['num']: h for h in mr['horses']}
notes = json.load(open('mc_keiba_public/horse_notes.json', encoding='utf-8'))
assert notes['date'] == pace['date'], 'horse_notes date mismatch'
nr = next(r for r in notes['races'] if (r['venue'], r['rno']) == RID)
picks = {p['num']: p for p in nr['picks']}
nh = {h['num']: h for h in nr['horses']}
horses = []
for h in pr['horses']:
    n = h['num']; o = odds.get(n, {}); m = mcn.get(n, {})
    horses.append(dict(num=n, waku=h['waku'], name=h['name'], jockey=h['jockey'], style=h['style'],
        odds=float(o['odds']) if o.get('odds') not in (None, '', '---') else None,
        pop=int(o['popularity']) if str(o.get('popularity', '')).isdigit() else None,
        trainer=o.get('trainer'), age=o.get('age'), weight=o.get('weight'),
        mc=m.get('patterns'), mc_rank=m.get('rank'),
        pick=[r['text'] for r in picks[n]['reasons']] if n in picks else None,
        flags=nh.get(n, {}).get('flags', []), trn=nh.get(n, {}).get('trn', {}).get('status')))
out = dict(race=pr, horses=horses, race_name=pr['rname'], start=pr['start_time'],
           pace_generated=pace.get('generated_at'), odds_file_mtime=None)
json.dump(out, open('preview_builder/data.json', 'w', encoding='utf-8'), ensure_ascii=False)
print(len(horses), 'horses; odds missing:', [h['num'] for h in horses if h['odds'] is None])
