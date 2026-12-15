"""Bounded, private cache of previously qualified VPN Gate records."""
import csv
import io
import json
import os
import tempfile
import time
from pathlib import Path
import build_clash as bc

MAX_AGE=48*3600
CAP=24

def load(folder,cc,now):
    try:
        obj=json.loads((Path(folder)/('stable-'+cc+'.json')).read_text())
        return {ip:v for ip,v in obj.items() if 0<=now-v['listed']<MAX_AGE
                and v['record']['CountryShort']==cc and v['record']['IP']==ip}
    except (OSError,KeyError,AttributeError,TypeError,ValueError):
        return {}

def remember(folder,cc,admitted,state,fresh,now=None):
    now=time.time() if now is None else now
    pool=load(folder,cc,now)
    for _,_,_,row in admitted:
        ip=row['IP']
        r=state[ip].get('recent',[])
        if ip not in fresh or len(r)<3 or not all(r[-2:]) or sum(r)/len(r)<.8:
            continue
        pool[ip]=dict(listed=now,record={k:row[k] for k in bc.REQUIRED_CSV_FIELDS},
                      score=round((sum(r)+1)/(len(r)+2),4))
    keep=sorted(pool,key=lambda ip:(pool[ip]['score'],pool[ip]['listed']),reverse=True)[:CAP]
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=folder,delete=False) as f:
        json.dump({ip:pool[ip] for ip in keep},f)
    os.replace(f.name,Path(folder)/('stable-'+cc+'.json'))
    return len(keep)

def candidates(folder,cc,fresh,now=None):
    pool=load(folder,cc,time.time() if now is None else now)
    if not pool:return []
    out=io.StringIO()
    writer=csv.DictWriter(out,fieldnames=bc.REQUIRED_CSV_FIELDS)
    writer.writeheader()
    for ip,v in pool.items():
        if ip not in fresh:writer.writerow(v['record'])
    if set(pool)<=fresh:return []
    try:
        return bc.parse_rows(out.getvalue(),cc)
    except (ValueError,TypeError,csv.Error):
        return []
