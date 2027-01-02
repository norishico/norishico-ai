import re,json,requests,time,sys,os
S='https://www.nankankeiba.com'
H={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36','Accept-Language':'ja,en;q=0.9'}
OUT='kw_recent_pos.json'
class Block(Exception): pass
def get(url,params=None):
    r=requests.get(url,params=params,headers=H,timeout=15)
    if r.status_code in (429,403,503): raise Block(f'HTTP {r.status_code} {url}')
    if r.status_code!=200: return None
    return r.content.decode('shift_jis',errors='replace')
def cl(s): return re.sub(r'<[^>]+>','',s).replace('\u3000',' ').strip()
def parse(html):
    tgt=None
    for t in re.findall(r'<table[^>]*>([\s\S]*?)</table>',html,re.I):
        if 'コーナー' in t and '通過順' in t and '年月日' in t: tgt=t;break
    if not tgt: return None
    recs=[]
    for row in re.findall(r'<tr[^>]*>([\s\S]*?)</tr>',tgt,re.I):
        c=re.findall(r'<td[^>]*>([\s\S]*?)</td>',row,re.I)
        if len(c)<13: continue
        m=re.match(r'^(\d{2})/(\d{2})/(\d{2})$',cl(c[0]))
        if not m: continue
        date=f'20{m[1]}-{m[2]}-{m[3]}'
        fh=re.search(r'(\d+)\s*(?:<[^>]+>)*\s*着(?:<[^>]+>)*\s*/\s*(\d+)',c[8])
        fin=int(fh[1]) if fh else None; heads=int(fh[2]) if fh else None
        pos=cl(c[12]); parts=[int(x) for x in pos.split('-')] if re.match(r'^\d+(-\d+)+$',pos) else None
        recs.append(dict(date=date,venue=cl(c[1]),race=cl(c[2]),dist_raw=cl(c[4]),cond=cl(c[5]),
            finish_raw=cl(c[8]),fin=fin,heads=heads,pos_raw=pos,pos=parts))
    return recs
T=json.load(open('kw_0102.json',encoding='utf-8'))
names=[]
for R in T.values():
    for h in R['horses']:
        n=h['name'].strip()
        if n not in names: names.append(n)
res=json.load(open(OUT,encoding='utf-8')) if os.path.exists(OUT) else {}
print(len(names),'horses; already',len(res)); sys.stdout.flush()
for i,n in enumerate(names):
    if n in res and res[n].get('ok'): continue
    try:
        h=get(S+'/uma_search/result.do',{'UMA_NAME':n,'METHOD':'Search'}); time.sleep(1.2)
        if h is None: res[n]={'ok':False,'why':'search http error'}; print(i,n,'FAIL search');continue
        ids=list(dict.fromkeys(re.findall(r'/uma_info/(\d+)\.do',h)))
        if not ids: res[n]={'ok':False,'why':'search no hit'}; print(i,n,'NOHIT');continue
        p=get(f'{S}/uma_info/{ids[0]}.do'); time.sleep(1.2)
        if p is None: res[n]={'ok':False,'why':'uma_info http error','id':ids[0]}; print(i,n,'FAIL info');continue
        recs=parse(p)
        if recs is None: res[n]={'ok':False,'why':'no history table','id':ids[0]}; print(i,n,'NOTABLE');continue
        res[n]={'ok':True,'id':ids[0],'n_ids':len(ids),'ids':ids[:5],'recs':recs}
        print(i,n,len(recs),'recs','ids',len(ids),'latest',recs[0]['date'] if recs else '-')
    except Block as e:
        print('BLOCK',e); json.dump(res,open(OUT,'w',encoding='utf-8'),ensure_ascii=False); sys.exit(2)
    except Exception as e:
        res[n]={'ok':False,'why':f'exc {e}'}; print(i,n,'EXC',e)
    sys.stdout.flush()
    if i%10==0: json.dump(res,open(OUT,'w',encoding='utf-8'),ensure_ascii=False)
json.dump(res,open(OUT,'w',encoding='utf-8'),ensure_ascii=False)
print('done')
