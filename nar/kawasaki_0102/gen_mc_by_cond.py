import sqlite3,sys,importlib.util,json,re,collections,datetime
import numpy as np
SP="C:/Users/westr/AppData/Local/Temp/claude/s/745648762884/scratchpad/"
def load(name,path):
    s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
mc=load('mc','C:/Users/westr/norishiko_ai/nar/nar_mc_predict.py')
sc=load('sc','C:/Users/westr/norishiko_ai/nar/scoring_nar.py')
N=sqlite3.connect('file:C:/Users/westr/norishiko_ai/nar_keiba.db?mode=ro',uri=True)
K=sqlite3.connect('file:C:/Users/westr/norishiko_ai/keiba.db?mode=ro',uri=True)
T=json.load(open('kw_0102.json',encoding='utf-8'))
CLS={1:'',2:'',3:'C3',4:'C3',5:'',6:'C2',7:'C2',8:'C2',9:'C1',10:'B3',11:'',12:'C1'}
CLSLAB={1:'他',2:'他',3:'C3',4:'C3',5:'他',6:'C2',7:'C2',8:'C2',9:'C1',10:'B',11:'他',12:'C1'}
STYLE_MAP={'逃げ':'逃げ','先行':'先行','中団':'中団','後方':'差し','判定不能':'中団'}
# ---- parse v2 md
md=open('kawasaki_0102_v2.md',encoding='utf-8').read()
H={}  # rno -> list of dict
cur=None
for line in md.split('\n'):
    m=re.match(r'## (\d+)R ',line)
    if m: cur=int(m[1]); H[cur]=[]; continue
    if cur and re.match(r'\|\d+\|\d+\|',line):
        c=line.strip().strip('|').split('|')
        nrun=int(c[5]); pos=c[6]; lab=c[7]; gp=c[8]; lat=c[9]; last=c[10]; kwx=c[11]
        mm=re.match(r'([\d.]+)番手\((\d+)%\)',pos)
        avgp=float(mm[1]) if mm else None; frac=int(mm[2])/100 if mm else None
        gpn=int(re.search(r'\d+',gp)[0]) if re.search(r'\d+',gp) else None
        latd=re.match(r'(\d{4}-\d\d-\d\d)',lat); latd=latd[1] if latd else None
        flag_old='⚠3か月超' in lat; flag_none=('位置データなし' in lat) or latd is None; flag_web='Web取得失敗' in lat
        lm=re.match(r'(\d\d)-(\d\d) (\S+?)(\d+)m (\d+)着/(\d+)頭',last)
        lastinfo=None
        if lm: lastinfo=dict(date=f"2026-{lm[1]}-{lm[2]}",venue=lm[3],dist=int(lm[4]),fin=int(lm[5]),heads=int(lm[6]))
        kn=re.match(r'川崎(\d+)走/同距離(\d+)走',kwx)
        H[cur].append(dict(waku=int(c[0]),um=int(c[1]),name=c[2],jockey=c[3],kg=c[4],nrun=nrun,avgp=avgp,frac=frac,label=lab,gp=gpn,latest=latd,
            flag=(lab=='判定不能') or flag_old or flag_none or flag_web,flag_old=flag_old,flag_none=flag_none,flag_web=flag_web,last=last,lastinfo=lastinfo,kw=int(kn[1]),kwd=int(kn[2])))
# ---- waku tables (class-level inside/outside)
wk=open(SP+'kawasaki_style_waku.md',encoding='utf-8').read()
WK={}; dist=None; sect=None; cls=None
for line in wk.split('\n'):
    m=re.match(r'## 川崎ダート(\d+)m',line)
    if m: dist=int(m[1]); sect=None; continue
    if line.startswith('### 枠順別'): sect='waku'; continue
    if line.startswith('### 年代'):
        sect='year'; continue
    if sect=='year' and line.startswith('- 2025-26'): WK[(dist,'trend')]=line[2:].strip(); continue
    if sect=='waku':
        m=re.match(r'\*\*(.+?)\((\d+)レース\)\*\*',line)
        if m: cls=m[1].split('(')[0]; continue
        m=re.match(r'\|(内|外)\((\d)-(\d)\)\|(\d+)\|[\d.]+\|([\d.]+)\|',line)
        if m: WK[(dist,cls,m[1])]=(float(m[5]),int(m[4]))
# ---- front-half time by distance (nar_laps)
FH={}
for d in (900,1400,1500,1600,2000):
    rows=N.execute("""select c.condition,c.date,(coalesce(l.lap1,0)+coalesce(l.lap2,0)+coalesce(l.lap3,0)+coalesce(l.lap4,0)+coalesce(l.lap5,0)+coalesce(l.lap6,0)+coalesce(l.lap7,0)+coalesce(l.lap8,0)+coalesce(l.lap9,0)+coalesce(l.lap10,0)) as tot,l.agari_3f
      from nar_races c join nar_laps l using(race_id) where c.venue_cd=45 and c.distance=? and l.lap1 is not null and l.agari_3f is not null and c.date>='2025-01-01'""",(d,)).fetchall()
    fr=[(c,dt,t-a) for c,dt,t,a in rows if t and a]
    def st(v): v=np.array(v); return (len(v),float(np.median(v)),float(np.percentile(v,25)),float(np.percentile(v,75))) if len(v) else None
    FH[d]=dict(all=st([x[2] for x in fr]),heavy=st([x[2] for x in fr if x[0] in('重','不')]),good=st([x[2] for x in fr if x[0] in('良','稍')]))
# ---- MC
def pace_w(horses):
    n=len(horses); n_nige=sum(h['style']=='逃げ' for h in horses); n_front=sum(h['style'] in('逃げ','先行') for h in horses)
    pH,pM,pS=0.25,0.40,0.35
    if n_nige>=3:
        adj=min(0.20,0.08*(n_nige-1)); pH=min(0.55,pH+adj); pS=max(0.10,pS-adj*0.7); pM=max(0.20,pM-adj*0.3)
    elif n_nige==2: pH=min(0.50,pH+0.08); pS=max(0.15,pS-0.05)
    elif n_nige==0: pH=max(0.05,pH-0.10); pS=min(0.55,pS+0.10)
    if n_front/n>0.5: pH=min(0.5,pH+0.05); pS=max(0.1,pS-0.05)
    if n>=13: pH=min(0.5,pH+0.05); pS=max(0.1,pS-0.04)
    elif n<=8: pH=max(0.05,pH-0.05); pS=min(0.55,pS+0.04)
    t=pH+pM+pS; return pH/t,pM/t,pS/t
def sim(horses,tc,P,fa,n_mc,seed):
    rng=np.random.default_rng(seed); n=len(horses)
    heavy=tc in('重','不良'); hv=3.0 if tc=='不良' else 2.0
    g0=np.zeros(n)
    for i,h in enumerate(horses):
        st=h['style']; v=mc.STYLE_DEF[st][P]; l3=h['last3f'] or 36.0
        g=(75.0*v/100-70)*0.45+(34.0-l3)*1.5; bon=0.0
        if P=='S': bon+= 2.0 if st=='逃げ' else (0.5 if st=='先行' else 0)
        if st in('逃げ','先行'): bon+=fa
        elif st in('差し','追い込み'): bon-=fa*0.5
        if heavy:
            if st=='逃げ': bon+=hv
            elif st=='先行': bon+=hv*0.6
            elif st in('差し','追い込み'): bon-=hv*0.5
        if h['gate']>=6 and st in('逃げ','先行'):
            if any(hh['gate']<=4 and hh['style'] in('逃げ','先行') for j2,hh in enumerate(horses) if j2!=i):
                if P=='H': g-=1.0
        g0[i]=g+bon
    c=np.zeros((n,3)); noise=rng.normal(0,5,(n_mc,n)); order=np.argsort(-(g0+noise),axis=1)
    for pos in range(3): np.add.at(c[:,pos],order[:,pos],1)
    return c/n_mc
def run_mc(horses,tc,fa,n_mc=10000):
    w=pace_w(horses); res={P:sim(horses,tc,P,fa,n_mc,42+i) for i,P in enumerate('HMS')}
    tot=sum(w[i]*res[P] for i,P in enumerate('HMS')); return w,res,tot
TC=sys.argv[1]; FA0=mc.COURSE_ADV_NAR[45]; FA1=3.0
OUT=[]; R={}
for rid,Rr in sorted(T.items(),key=lambda kv:kv[1]['rno']):
    rno=Rr['rno']; d=int(re.search(r'ダ(\d+)m',Rr['data1']).group(1)); tt=Rr['data1'].split('発走')[0].strip()
    hs=[h for h in H[rno]]
    cancel={x['um'] for x in Rr['horses'] if x.get('cancel')}
    hs=[h for h in hs if h['um'] not in cancel]
    for h in hs:
        h['style']=STYLE_MAP[h['label']]
        l=mc.get_last3f_nar(N,h['name'],d)
        if l==36.0:
            x=mc.get_last3f_jra(K,h['name'],d)
            if x: l=x
        h['last3f']=l; h['gate']=mc.umaban_to_gate(h['um'])
    w,res0,tot0=run_mc(hs,TC,FA0); _,res1,tot1=run_mc(hs,TC,FA1)
    n=len(hs)
    t3_0=tot0.sum(axis=1); t3_1=tot1.sum(axis=1)
    rk0=(-t3_0).argsort().argsort()+1; rk1=(-t3_1).argsort().argsort()+1
    # v3.3
    ri=dict(date='2027-01-02',class_code=CLS[rno],distance=d,venue_cd=45,entries=[dict(horse_name=h['name'],jockey=h['jockey']) for h in hs])
    sres=[]
    for h in hs:
        s,b=sc.score_horse(N,h['name'],ri); sres.append((s,b))
    for i,h in enumerate(hs):
        h['score']=round(sres[i][0],2); h['nodata']=(sres[i][1].get('note')=='過去データなし'); h['bk']=sres[i][1]
        h['p1_0']=tot0[i,0];h['p2_0']=tot0[i,1];h['p3_0']=tot0[i,2];h['t3_0']=t3_0[i];h['t3_1']=t3_1[i];h['p1_1']=tot1[i,0];h['rk0']=int(rk0[i]);h['rk1']=int(rk1[i])
        h['H']=(res0['H'][i,0],res0['H'][i].sum());h['M']=(res0['M'][i,0],res0['M'][i].sum());h['S']=(res0['S'][i,0],res0['S'][i].sum())
    order=sorted(range(n),key=lambda i:-hs[i]['score'])
    for r,i in enumerate(order): hs[i]['srank']=r+1
    s1=hs[order[0]]; s2=hs[order[1]]; gap=round(s1['score']-s2['score'],2)
    cond={}
    cc=CLS[rno]
    cond['score>=5.5']=s1['score']>=5.5; cond['2位差>=2.0']=gap>=2.0; cond['C3除外ok']=not cc.startswith('C3'); cond['class_code有']=bool(cc); cond['データあり']=not s1['nodata']
    cond_ok=all(cond.values())
    R[rno]=dict(rid=rid,title=Rr['title'],tt=tt,d=d,hs=hs,w=w,gap=gap,s1=s1,s2=s2,cond=cond,cond_ok=cond_ok,cc=cc)
# ---- picks
def n_front(hs): return sum(h['style'] in('逃げ','先行') and h['label']!='判定不能' for h in hs)
for rno,r in R.items():
    hs=r['hs']; nf=n_front(hs)
    for h in hs:
        rec=sc.get_recent_results(N,h['name'],'2027-01-02',n=5)
        t3n=sum(1 for x in rec if x[0] is not None and x[0]<=3)
        a=(h['rk0']<=3 and h['rk1']<=3); b=(h['srank']<=2 and not h['nodata'])
        c1=(h['gp'] is not None and h['gp']>=33); c2=(h['label'] in('中団','後方') and t3n>=2)
        c=(c1 or c2) and h['label']!='判定不能'
        h['crit']=(a,b,c); h['ncrit']=a+b+c; h['c_kind']=('前に行ける' if c1 else ('後方でも3着内2回以上' if c2 else ''))
        h['t3recent']=t3n
        # concern
        li=h['lastinfo']; days=(datetime.date(2027,1,1)-datetime.date.fromisoformat(li['date'])).days if li else None
        h['days']=days
        o=(WK.get((r['d'],CLSLAB[rno],'外')),WK.get((r['d'],CLSLAB[rno],'内')))
        if h['label']=='後方': cn='後方脚質は川崎で不利(同距離・同クラスの後方は複勝率が低い)'
        elif h['waku']>=7 and o[0] and o[1] and o[0][0]<o[1][0]: cn=f"外枠(枠{h['waku']})。川崎{r['d']}m・{CLSLAB[rno]}は外{o[0][0]:.0f}%/内{o[1][0]:.0f}%でやや外不利"
        elif li and li['fin']>=8: cn=f"前走{li['fin']}着/{li['heads']}頭と大敗"
        elif days and days>60: cn=f"前走から{days}日の休み明け"
        elif h['kwd']==0: cn=f"川崎{r['d']}mの経験なし"
        elif h['label'] in('逃げ','先行') and nf>=5: cn=f"先行勢が{nf}頭いて競り合う恐れ"
        else: cn='MCは実力の参考。クラス差・調子は十分見ていない'
        h['concern']=cn
    cands=[h for h in hs if not h['flag'] and h['ncrit']>=2]
    cands.sort(key=lambda h:(-h['ncrit'],-h['t3_0'],h['um']))
    r['picks']=cands[:2]
    r['flagged_top']=[h for h in hs if h['flag'] and (h['rk0']<=3 or h['srank']<=2)]
    nj=sum(h['label']=='判定不能' for h in hs); fresh=sum(not h['flag'] for h in hs)/len(hs)
    r['fresh']=fresh; r['nj']=nj; r['meanrun']=float(np.mean([h['nrun'] for h in hs]))
    r['data_ok']=(fresh>=0.85 and r['meanrun']>=3.0 and nj<=1)
    t=sorted([h['t3_0'] for h in hs],reverse=True); r['mcgap']=t[0]-t[1]
    r['nnige']=sum(h['label']=='逃げ' for h in hs); r['nfront']=sum(h['label'] in('逃げ','先行') for h in hs)
    r['paceread']=abs(r['nnige']-1)
def avg_rank(vals,reverse):
    idx=sorted(range(len(vals)),key=lambda i:vals[i],reverse=reverse); rk=[0]*len(vals); i=0
    while i<len(idx):
        j=i
        while j+1<len(idx) and vals[idx[j+1]]==vals[idx[i]]: j+=1
        for k in range(i,j+1): rk[idx[k]]=(i+j)/2+1
        i=j+1
    return rk
rn=sorted(R); r1=avg_rank([R[x]['gap'] for x in rn],True); r2=avg_rank([R[x]['mcgap'] for x in rn],True); r3=avg_rank([R[x]['paceread'] for x in rn],False)
for k,x in enumerate(rn): R[x]['rsum']=r1[k]+r2[k]+r3[k]; R[x]['read']=R[x]['rsum']+(0 if R[x]['data_ok'] else 100)
okr=sorted([x for x in rn if R[x]['data_ok']],key=lambda x:R[x]['read'])
rec=okr[:4]
rest=sorted([x for x in rn if x not in rec],key=lambda x:-R[x]['read']); skip=rest[:3]
# ---- write md
def f1(x): return f"{x*100:.1f}%"
def pace_lab(w): return ['ハイ','ミドル','スロー'][int(np.argmax(w))]
O=[]; A=O.append
def fhs(d):
    if d not in FH: return '(川崎該当距離の前半タイム: 取得なし)'
    f=FH[d]; a=f['all']; hv=f['heavy']; gd=f['good']
    L=f"2025年以降の川崎ダ{d}m 前半(ゴール前3Fを除く部分={d-600}m)の中央値{a[1]:.1f}秒(n={a[0]})"
    if hv: L+=f" / 重・不良{hv[1]:.1f}秒(n={hv[0]})"
    if gd: L+=f" / 良・稍重{gd[1]:.1f}秒(n={gd[0]})"
    return L
A("# 2027-01-02(土) 川崎 全12R 展開予想・MC・推せる馬(オッズ・馬体重なし)\n")
A("作成日: 2027-01-01。**馬体重は未発表(当日の発走前に発表)。オッズは前日発売中で、変動します。期待値(払戻の割に走るか)は見ていません。買い目の根拠ではなく、的中の保証もありません。**\n")
A("## 前提・ルール(結果を見て変えない)\n")
A("- 脚質は kawasaki_0102_v2.md(直近走の通過順位を取り直した最新版)を使用。MC用の対応: 逃げ→逃げ / 先行→先行 / 中団→中団 / 後方→差し / 判定不能→中団(判定不能と注記)")
A(f"- MCは nar_mc_predict.py の式の複製(10,000回、ペースH/M/Sを重み付け、シード固定)。馬場は**重**で計算(川崎は2026-11/12の全60レースが重・不良だったため。1/1の馬場は未定)。前有利の係数: 既定=川崎+0.3 / 強化版=+3.0(強化版は東京大賞典で検討したが**未検証**)")
A("- 上がり3Fは nar_mc_predict.py と同じ方法(同距離±400mの直近5走平均、なければJRA、なければ36.0)")
A("- v3.3スコアは scoring_nar.py の score_horse をそのまま使用(オッズを使う要素は元々なし。オッズは買い条件の判定でのみ使用)。クラスコード: 2R=C3, 3-5R=C2, 6-8R=C1, 9R(B1B2)=B2, 10R(C1C2)=C2, 12R=B3(併合クラスは下の方)、1R・11R(3歳)は空欄(本番ロジックでは『class_code不明』で除外扱い)")
A("- 推せる馬の基準(各1個): (a)MC総合3着内率が既定・強化版の両方で上位3位以内 (b)v3.3スコア上位2位以内 (c)過去平均位置から前に行ける(行く目安≥33%)、または中団/後方でも直近5走で3着内2回以上。**2個以上満たす馬を、個数が多い順(同数ならMC既定の3着内率順)に最大2頭**。判定不能・位置データなし・⚠(3か月超)・Web取得失敗の馬は対象外")
A("- おすすめレース基準: データ十分(判定できた馬かつ位置データが新しい馬が85%以上、位置データ走数の平均≥3.0、判定不能≤1頭)を満たすレースのうち、『v3.3の1位2位差が大きい』『MC既定の3着内率1位−2位差が大きい』『逃げ型が1頭に近い(展開が読みやすい)』の3指標の順位合計が小さい上位4つ。見送り=データ不足レースを優先し、順位合計が大きい3つ")
A("- NAR(南関東)にはJRAのような隊列シミュレーターは無く、ここの展開予想は『脚質ラベルの頭数+過去ペース傾向+MC』による代替手法です\n")
A("## (A) 全レース1行の展開メモ\n")
A("|R|レース|距離・頭数|逃げ/先行型|想定ペース(重み H/M/S)|展開メモ|データ|\n|---|---|---|---|---|---|---|")
for x in rn:
    r=R[x]; hs=r['hs']
    nige=[h for h in hs if h['label']=='逃げ']; sen=[h for h in hs if h['label']=='先行']
    memo=('逃げ型=' + ('・'.join(f"{h['um']}{h['name']}" for h in nige) if nige else 'なし'))
    if not nige: memo+='(逃げ不在でスロー寄り。前に行ける馬が楽に先行しうる)'
    elif len(nige)==1: memo+='(単騎逃げ濃厚で読みやすい)'
    elif len(nige)==2: memo+='(2頭で競る可能性)'
    else: memo+='(複数で競りハイペース寄り)'
    A(f"|{x}|{r['title']}|ダ{r['d']}m {len(hs)}頭|{len(nige)}/{len(sen)}|{pace_lab(r['w'])}({r['w'][0]:.2f}/{r['w'][1]:.2f}/{r['w'][2]:.2f})|{memo}|新{round(r['fresh']*len(hs))}/{len(hs)}頭 判定不能{r['nj']}|")
A("\n想定ペースは『逃げ型・先行型の頭数と出走頭数』から式で出した重みの最大値で、実際の展開予知ではありません。\n")
A("## (B) レースごとの推せる馬\n")
for x in rn:
    r=R[x]; A(f"### {x}R {r['title']} ダ{r['d']}m {r['tt']}")
    if r['picks']:
        for h in r['picks']:
            a,b,c=h['crit']; ks=[n for n,v in zip(['MC両版3着内上位3','v3.3上位2','前に行ける/後方でも実績'],[a,b,c]) if v]
            A(f"- **{h['um']}番 {h['name']}**({h['jockey']}、{h['style'] if h['label']!='判定不能' else '判定不能'}) 満たした基準 {h['ncrit']}/3: {' + '.join(ks)}。MC3着内 既定{f1(h['t3_0'])}({h['rk0']}位)/強化{f1(h['t3_1'])}({h['rk1']}位)、v3.3 {h['score']}点({h['srank']}位)、前走{h['last']}。**懸念**: {h['concern']}")
    else: A("- 推せる馬なし(2個以上満たす馬がいない/対象外のみ)")
    if r['flagged_top']:
        A("- 参考(データ不足で推せない上位馬): "+'、'.join(f"{h['um']}{h['name']}({'判定不能' if h['label']=='判定不能' else '位置データ古い/なし'})" for h in r['flagged_top']))
    A("")
A("## (C) おすすめ・見送りレース\n")
A("|R|レース|データ十分|v3.3 1-2位差|MC3着内1-2位差|逃げ型数|順位合計|\n|---|---|---|---|---|---|---|")
for x in rn:
    r=R[x]; A(f"|{x}|{r['title']}|{'○' if r['data_ok'] else '×'}(新{r['fresh']*100:.0f}%/平均{r['meanrun']:.1f}走/判定不能{r['nj']})|{r['gap']}|{r['mcgap']*100:.1f}pt|{r['nnige']}|{r['rsum']:.1f}|")
A(f"\n- **おすすめ**: "+'、'.join(f"{x}R {R[x]['title']}" for x in rec))
A(f"- **見送り(参考のみ)**: "+'、'.join(f"{x}R {R[x]['title']}" for x in skip))
A(f"- データ不足(×)のレース: "+('、'.join(f"{x}R" for x in rn if not R[x]['data_ok']) or 'なし')+"\n")
A("## (D) レース別詳細\n")
for x in rn:
    r=R[x]; hs=r['hs']; A(f"### {x}R {r['title']} {r['tt']} ダ{r['d']}m {len(hs)}頭")
    A(f"- ペース重み H/M/S = {r['w'][0]:.2f}/{r['w'][1]:.2f}/{r['w'][2]:.2f}(想定{pace_lab(r['w'])})。{fhs(r['d'])}")
    cl=CLSLAB[x]; ins=WK.get((r['d'],cl,'内')); out=WK.get((r['d'],cl,'外'))
    tr=WK.get((r['d'],'trend'),'')
    if ins and out: A(f"- 枠: 川崎ダ{r['d']}m・{cl}の複勝率 内枠(1-3){ins[0]:.1f}% / 外枠(6-8){out[0]:.1f}%。{tr}")
    A(f"- v3.3: 1位 {r['s1']['um']}{r['s1']['name']} {r['s1']['score']}点 / 2位 {r['s2']['um']}{r['s2']['name']} {r['s2']['score']}点 / 差 {r['gap']}。オッズ以外の条件: "+' '.join(f"{k}={'○' if v else '×'}" for k,v in r['cond'].items())+f" → **{'オッズ(5.0-25.0倍)次第で買い条件に入りうる' if r['cond_ok'] else '買い条件に入らない(オッズ以前に不成立)'}**")
    A("\n|枠|番|馬名|騎手|脚質(MC用)|信頼|H p1/3着内|M p1/3着内|S p1/3着内|既定 勝|連対内|3着内率|順位|強化 3着内率|順位|v3.3|順位|基準|\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for h in sorted(hs,key=lambda h:h['rk0']):
        lab=h['label'] if h['label']!='判定不能' else '判定不能→中団'
        rel='低(判定不能)' if h['label']=='判定不能' else ('低(位置データなし)' if h['flag_none'] else ('低(⚠3か月超)' if h['flag_old'] else ('低(Web失敗)' if h['flag_web'] else ('中(過去走少)' if h['nrun']<=2 else '○'))))
        cr=''.join('○' if v else '-' for v in h['crit'])
        A(f"|{h['waku']}|{h['um']}|{h['name']}|{h['jockey']}|{lab}|{rel}|{f1(h['H'][0])}/{f1(h['H'][1])}|{f1(h['M'][0])}/{f1(h['M'][1])}|{f1(h['S'][0])}/{f1(h['S'][1])}|{f1(h['p1_0'])}|{f1(h['p1_0']+h['p2_0'])}|{f1(h['t3_0'])}|{h['rk0']}|{f1(h['t3_1'])}|{h['rk1']}|{h['score']}{'(データなし)' if h['nodata'] else ''}|{h['srank']}|{cr}|")
    moved=[h for h in hs if abs(h['rk0']-h['rk1'])>=2]
    A("\n前有利を強めた(+3.0)ときの順位の動き(3着内率順位が2つ以上動いた馬): "+('、'.join(f"{h['um']}{h['name']}({h['rk0']}位→{h['rk1']}位)" for h in moved) or '2つ以上動いた馬なし')+"\n")
A("## (E) 注意書き\n")
for s in ["馬体重は当日発表で、オッズも変動するため、期待値(払戻の割に走るか)は見ていません。買い目の根拠ではなく、的中の保証もありません。",
 "MCは実力の参考です。クラス差・調子・斤量・騎手の差を十分見ていません。強化版(+3.0)は検討しただけで未検証です。",
 "位置データ(通過順位)は一部Webから取り直したもので、欠損・古い(⚠3か月超)・取得失敗の馬は信頼が低く、推す対象から外しています。判定不能馬はMC上中団扱いです。",
 "3歳戦(1R・2R・5R)は過去走が少なく確度が低いです。",
 "v3.3の買い条件(score5.5以上/オッズ5.0-25.0倍/2位差2.0以上/C3除外)はオッズ必須なので、最終判定はオッズ発表後です。ここでは『オッズ以外の条件』のみの表示で、実弾判断ではありません。",
  "馬体重の発表は今回の計算に関係しません(馬体重は使っていません)。",
 "閾値・ルールは事前に固定し、結果を見て変えていません。"]: A("- "+s)
open(f'source_mc_{TC}.md','w',encoding='utf-8').write('\n'.join(O))
# summary json
S=dict(rec=rec,skip=skip,fh={d:FH[d] for d in FH},trend={k[0]:v for k,v in WK.items() if k[1]=='trend'},
  races={x:dict(title=R[x]['title'],w=R[x]['w'],gap=R[x]['gap'],cond_ok=R[x]['cond_ok'],cond=R[x]['cond'],data_ok=R[x]['data_ok'],nnige=R[x]['nnige'],nfront=R[x]['nfront'],
     picks=[(h['um'],h['name'],h['ncrit'],h['crit'],round(h['t3_0'],3),round(h['t3_1'],3),h['score'],h['concern']) for h in R[x]['picks']],
     s1=(R[x]['s1']['um'],R[x]['s1']['name'],R[x]['s1']['score']),s2=(R[x]['s2']['um'],R[x]['s2']['name'],R[x]['s2']['score']),
     mctop=[(h['um'],h['name'],round(h['t3_0'],3),round(h['t3_1'],3)) for h in sorted(R[x]['hs'],key=lambda h:h['rk0'])[:3]],rsum=R[x]['rsum'],fresh=R[x]['fresh'],mcgap=R[x]['mcgap']) for x in rn})
json.dump(S,open(f'summary_{TC}.json','w',encoding='utf-8'),ensure_ascii=False,indent=1,default=float)
print('done')
