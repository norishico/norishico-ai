import sqlite3,re,json,collections
P=""
c=sqlite3.connect("file:C:/Users/westr/norishiko_ai/nar_keiba.db?mode=ro",uri=True)
first={}
for rid,cn,po in c.execute("select race_id,corner_num,passing_order from nar_corner_pos order by race_id,corner_num"):
    if rid not in first: first[rid]=[int(x) for x in re.findall(r'\d+',po or '')]
info={r[0]:r[1:] for r in c.execute("select race_id,date,heads_count,venue_name,distance,track_type from nar_races")}
hist=collections.defaultdict(list); allruns=collections.defaultdict(list)
for rid,um,hn,fin,pop in c.execute("select race_id,umaban,horse_name,finish,popularity from nar_results"):
    if rid not in info or not hn: continue
    d,H,vn,dist,tt=info[rid]
    allruns[hn.strip()].append((d,vn,int(dist),fin,pop,tt,H))
    if rid in first and um and H and H>=5 and um in first[rid]:
        p=first[rid].index(um)+1; hist[hn.strip()].append((d,p/H,p,vn,int(dist),tt))
for k in hist: hist[k].sort()
for k in allruns: allruns[k].sort()
T=json.load(open(P+"kw_0102.json",encoding="utf-8"))
rows=json.load(open("C:/Users/westr/AppData/Local/Temp/claude/s/745648762884/scratchpad/kw_rows2.json",encoding="utf-8"))
web=json.load(open(P+"kw_recent_pos.json",encoding="utf-8"))
JRA={'東京','中山','京都','阪神','中京','新潟','福島','小倉','札幌','函館'}
def grp(rno):
    return {1:['他'],2:['他'],3:['C3'],4:['C3'],5:['他'],6:['C2'],7:['C2'],8:['C2'],9:['C1'],10:['B'],11:['他'],12:['C1']}[rno]
def label(avgp,avgf):
    if avgp<=2.0: return '逃げ'
    return '先行' if avgf<=0.35 else ('中団' if avgf<=0.65 else '後方')
def goprob(f):
    return 80 if f<0.15 else 57 if f<0.30 else 33 if f<0.5 else 15 if f<0.7 else 5
def dnum(s):
    m=re.match(r'(\d+)',s); return int(m[1]) if m else None
def merged(nm):
    """returns list of (date,f,p,venue,dist,src) dirt-only, H>=5, dedup by (date,dist); DB preferred"""
    out={}
    for d,f,p,vn,ds,tt in hist.get(nm,[]):
        if tt and tt.startswith('ダ'): out[(d,ds)]=(d,f,p,vn,ds,'DB')
    w=web.get(nm)
    if w and w.get('ok'):
        for r in w['recs']:
            if r['pos'] is None or not r['heads'] or r['heads']<5 or r['venue'] in JRA or not r['dist_raw'][0].isdigit(): continue
            ds=dnum(r['dist_raw'])
            k=(r['date'],ds)
            if k in out: continue
            if any(kk[0]==r['date'] for kk in out): continue  # same day already from DB
            p=r['pos'][0]; out[k]=(r['date'],p/r['heads'],p,r['venue'],ds,'WEB')
    return sorted(out.values())
def lastrun(nm):
    A=allruns.get(nm,[]); cand=[]
    if A:
        d,vn,ds,fin,pop,tt,H=A[-1]; cand.append((d,f"{d[5:]} {vn}{tt[0]}{ds}m {int(fin) if fin else '-'}着/{H}頭"))
    w=web.get(nm)
    if w and w.get('ok') and w['recs']:
        r=w['recs'][0]; cand.append((r['date'],f"{r['date'][5:]} {r['venue']}{r['dist_raw']} {r['fin'] if r['fin'] else r['finish_raw']}着/{r['heads']}頭"))
    cand.sort(key=lambda x:x[0]); return cand[-1] if cand else (None,'')
# old labels (same logic as kw_pred.py: DB only, no dirt filter, last5)
def oldlab(nm):
    L=[(x[0],x[1],x[2]) for x in hist.get(nm,[])][-5:]
    if len(L)<2: return '判定不能'
    f=sum(x[1] for x in L)/len(L); p=sum(x[2] for x in L)/len(L); return label(p,f)
out=[]; P_=out.append; chg=[]; summary=[]; stats=collections.Counter(); nodata=[]
for rid,R in T.items():
    dist=int(re.search(r'ダ(\d+)m',R['data1']).group(1)); rno=R['rno']
    P_(f"\n## {rno}R {R['title']} 11:00 ダ{dist}m {len(R['horses'])}頭".replace("11:00",R['data1'].split('発走')[0].strip()))
    for g in grp(rno):
        gg={'他':'他(3歳・OP等)'}.get(g,g)
        sub=[r for r in rows if r['dist']==dist and r['cls']==gg and r.get('pst')]
        if len(sub)<200: continue
        def tr(st):
            s=[r for r in sub if r['pst']==st]; return f"{st}{sum(r['fin']<=3 for r in s)/len(s)*100:.0f}%" if s else ''
        P_(f"- 川崎ダ{dist}m・{g}の過去の複勝率(事前脚質別): "+" / ".join(tr(s) for s in ['逃げ','先行','中団','後方']))
    P_("\n|枠|馬番|馬名|騎手|斤量|過去走数|過去5走の1角平均位置|脚質(事前)|1〜3番手に行く目安|位置データ最新走|前走|川崎経験|\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    leads=0; front=0; judged=0
    for h in R['horses']:
        nm=h['name'].strip(); L=merged(nm)[-5:]; A=allruns.get(nm,[])
        latest=L[-1][0] if L else None
        if len(L)>=2:
            f=sum(x[1] for x in L)/len(L); p=sum(x[2] for x in L)/len(L); lab=label(p,f); gp=goprob(f); judged+=1
            leads+= lab=='逃げ'; front+= lab in('逃げ','先行')
            pos=f"{p:.1f}番手({f*100:.0f}%)"; lb=lab; gps=f"約{gp}%"
        else: pos="-"; lb="判定不能"; gps="-"
        ol=oldlab(nm); stats[(ol=='判定不能',lb=='判定不能')]+=1
        if ol!=lb: chg.append((nm,rno,ol,lb))
        ld='-'; note=''
        if latest:
            ld=latest[2:] if False else latest
            if latest<'2026-10-01': note=' ⚠3か月超'
        else: note=' ⚠位置データなし'
        if not L or latest is None or latest<'2026-10-01': nodata.append((nm,rno,latest))
        wk=web.get(nm); 
        if not (wk and wk.get('ok')): note+=' (Web取得失敗)'
        _,last=lastrun(nm)
        kw=[x for x in A if x[1]=='川崎']; kwd=[x for x in kw if x[2]==dist]
        P_(f"|{h['waku']}|{h['um']}|{nm}|{h['jockey']}|{h['kg']}|{len(L)}|{pos}|{lb}|{gps}|{ld}{note}|{last}|川崎{len(kw)}走/同距離{len(kwd)}走|")
    P_(f"\n- 逃げ型{leads}頭、逃げ+先行型{front}頭(判定できた{judged}頭/{len(R['horses'])}頭)")
    summary.append((rno,R['title'],dist,len(R['horses']),leads,front,judged))
open(P+"kawasaki_0102_v2.md","w",encoding="utf-8").write("\n".join(out))
json.dump(dict(chg=chg,summary=summary,nodata=nodata,stats={str(k):v for k,v in stats.items()}),open("kw_v2_summary.json","w",encoding="utf-8"),ensure_ascii=False)
print("変化",len(chg));[print(x) for x in chg]
print("summary");[print(x) for x in summary]
print("stats(旧判定不能,新判定不能):",dict(stats))
print("3か月超/なし:",len(nodata));print(nodata)
