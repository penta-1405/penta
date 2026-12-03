import os,time,math,threading
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests
from flask import Flask,jsonify,send_from_directory
app=Flask(__name__)
KEY=os.getenv('TALASANJ_KEY',''); lock=threading.Lock(); cache={}; errors={}; last={}; last_refresh=0
FIELDS=('usd','ounce','gram18','mazaneh','usdt')
def stamp(s):
 d=datetime.fromisoformat(s.replace('Z','+00:00')); return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d

def item(k,p,t,src,stale=False,method=''):
 p=float(p); d=stamp(t); age=(datetime.now(timezone.utc)-d).total_seconds()
 if not math.isfinite(p) or p<=0 or age< -300: raise ValueError('invalid quote')
 return dict(key=k,price=p,time=d.isoformat(),source=src,stale=bool(stale),method=method)
def fetch(url,headers=None):
 r=requests.get(url,headers=headers,timeout=(4,8));r.raise_for_status();return r.json()
def nerkh():
 d=fetch('https://nerkhara.com/api/v1/latest.json'); out=[]
 for x in d['items']:
  k={'usd':'usd','xau':'ounce','gold-18k':'gram18','gold-mesghal':'mazaneh','usdt':'usdt'}.get(x['id'])
  if k and x['unit']==('USD' if k=='ounce' else 'IRT'):
   try: out.append(item(k,x['price'],x['updated_utc'],'نرخ‌آرا',x.get('stale'),x.get('method','')))
   except (ValueError,TypeError,KeyError): pass
 return out
def tala():
 d=fetch('https://talasanj.info/api/v1/prices?unit=toman',{'Authorization':'Bearer '+KEY} if KEY else None);out=[]
 if d['unit']!='toman': raise ValueError('unit')
 for k in ('usd','gram18','mazaneh','ounce'):
  x=d['prices'].get(k,{})
  if k=='ounce' and x.get('unit')!='usd': continue
  try: out.append(item(k,x['price'],x.get('updated_at') or d['updated_at'],'طلاسنج'))
  except (ValueError,TypeError,KeyError): pass
 return out
def gold():
 d=fetch('https://api.gold-api.com/price/XAU');return [item('ounce',d['price'],d['updatedAt'],'Gold API')]
def stale(x):
 return x['stale'] or (datetime.now(timezone.utc)-stamp(x['time'])).total_seconds()>(900 if x['key']=='ounce' else 3600)
def refresh():
 global last_refresh
 now=time.monotonic()
 with lock:
  if now-last_refresh>=30 or not last_refresh:
   jobs=[('نرخ‌آرا',nerkh,60),('Gold API',gold,30),('طلاسنج',tala,30 if KEY else 3600)]
   with ThreadPoolExecutor(max_workers=3) as pool:
    pending={name:pool.submit(fn) for name,fn,interval in jobs if name not in last or now-last[name]>=interval}
    for name,f in pending.items():
     last[name]=now
     try:
      rows=f.result();errors.pop(name,None)
      if not rows: raise ValueError('no valid quotes')
      for x in rows: cache[(x['key'],name)]=x
     except Exception as e: errors[name]=type(e).__name__
   last_refresh=now
  result={}
  for k in FIELDS:
   rows=[dict(x) for (key,src),x in cache.items() if key==k]
   for x in rows: x['stale']=stale(x) or x['source'] in errors
   rows.sort(key=lambda x:(not x['stale'],x['method']!='derived',stamp(x['time'])),reverse=True)
   if rows: result[k]=rows[0]
  return dict(quotes=result,errors=dict(errors),server_time=datetime.now(timezone.utc).isoformat())
@app.get('/')
def index(): return send_from_directory(app.root_path,'index.html')
@app.get('/api/prices')
def prices():
 r=jsonify(refresh());r.headers['Cache-Control']='no-store';return r
@app.get('/health')
def health(): return {'status':'ok'}
if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','8000')))
