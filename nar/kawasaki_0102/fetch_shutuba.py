import requests,json,time,sys,re
from bs4 import BeautifulSoup
H={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36','Referer':'https://nar.netkeiba.com/'}
PFX=sys.argv[1]  # e.g. 2027450102
OUT=sys.argv[2]
T={}
for n in range(1,13):
    rid=f"{PFX}{n:02d}"
    r=requests.get(f"https://nar.netkeiba.com/race/shutuba.html?race_id={rid}",headers=H,timeout=15)
    ct=r.headers.get('content-type') or ''
    s=BeautifulSoup(r.content.decode('utf-8' if 'utf' in ct.lower() else 'euc-jp',errors='replace'),'html.parser')
    nm=s.select_one('.RaceName'); d1=s.select_one('.RaceData01')
    rows=s.select('tr.HorseList')
    if not nm or not rows: print(rid,'NO DATA',r.status_code); time.sleep(0.5); continue
    hs=[]
    for x in rows:
        g=lambda sel:(x.select_one(sel).get_text(" ",strip=True) if x.select_one(sel) else '')
        tds=x.find_all('td')
        cancel='Cancel' in (x.get('class') or []) or bool(x.select_one('.Cancel_Txt'))
        waku=int(tds[0].get_text(strip=True) or 0) if tds[0].get_text(strip=True).isdigit() else None
        um=int(tds[1].get_text(strip=True)) if tds[1].get_text(strip=True).isdigit() else None
        kg=tds[5].get_text(strip=True) if len(tds)>5 else ''
        od=g('.Popular span') or g('td.Popular')
        hs.append(dict(waku=waku,um=um,name=g('.HorseName'),sexage=g('.Age'),kg=kg,jockey=g('.Jockey a') or g('.Jockey'),odds=re.sub(r'[^\d.]','',od) if od else '',cancel=cancel))
    hs=[h for h in hs if h['name'] and h['um']]
    T[rid]=dict(rno=n,title=nm.get_text(strip=True),data1=d1.get_text(" ",strip=True) if d1 else '',horses=hs)
    print(rid,n,T[rid]['title'],len(hs),'頭',T[rid]['data1'][:40]); sys.stdout.flush()
    time.sleep(0.5)
json.dump(T,open(OUT,'w',encoding='utf-8'),ensure_ascii=False)
print('saved',len(T),'races')
