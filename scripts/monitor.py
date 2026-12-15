"""Schedule probes and optionally notify via a configured HTTPS JSON webhook."""
import json, time, sys, os, socket, ssl, subprocess, http.client, ipaddress
from urllib.parse import urlsplit
from pathlib import Path

HEALTH=Path('/var/lib/vpngate-health/ports.json')
SUB=Path('/opt/vpngate-sub')

def cadence(h):
    total=h.get('total',17)
    missing=total-len(h.get('ports',[]))
    if h.get('degraded') or missing>=max(1,total//4):return 30
    if missing or h.get('duplicates'):return 60
    return 120

def read_health(now):
    try:
        h=json.loads(HEALTH.read_text())
        if not 0<=now-h['time']<420 or not isinstance(h['ports'],list):return {}
        return h
    except (OSError,ValueError,KeyError,TypeError):return {}

def schedule():
    now=int(time.time())
    h=read_health(now)
    if not h or now-h['time']>=cadence(h):
        subprocess.run(['systemctl','--no-block','start','vpngate-check.service'],check=True)
    if (SUB/'webhook.json').stat().st_size:
        subprocess.run(['systemctl','--no-block','start','vpngate-notify.service'],check=True)

def endpoint(url):
    u=urlsplit(url)
    if (u.scheme!='https' or not u.hostname or u.username is not None or u.password is not None
        or u.fragment or not 1<=(u.port or 443)<=65535 or any(c.isspace() for c in url)):
        raise ValueError('HTTPS URL required')
    return u

def post(url,payload):
    u=endpoint(url)
    # No redirects, no HTTP proxy environment, no internal network recipients.
    addrs=socket.getaddrinfo(u.hostname,u.port or 443,type=socket.SOCK_STREAM)
    if not addrs or any(not ipaddress.ip_address(a[4][0]).is_global for a in addrs):
        raise ValueError('external endpoint required')
    conn=http.client.HTTPSConnection(u.hostname,u.port or 443,timeout=7)
    try:
        raw=socket.create_connection(addrs[0][4][:2],7)
        conn.sock=ssl.create_default_context().wrap_socket(raw,server_hostname=u.hostname)
        conn.request('POST',(u.path or '/')+('?' + u.query if u.query else ''),
                     json.dumps(payload).encode(),{'Content-Type':'application/json'})
        if not 200<=conn.getresponse().status<300:raise ValueError('webhook refused')
    finally:conn.close()

def transition(h,excluded,now,threshold,old):
    count=len(set(h.get('ports',[]))-excluded)
    stale=not h
    poor=stale or count<threshold
    state=dict(old)
    sample=h.get('time',0)
    if old.get('sample')!=sample:
        state.update(sample=sample,low=old.get('low',0)+1 if poor else 0)
    event=None
    if not poor and old.get('sent'):
        event='recovered'
    elif poor and (stale or count==0 or state.get('low',0)>=2):
        if not old.get('sent') or now-old.get('last',0)>=3600:
            event='stale' if stale else 'low'
    if event and now-old.get('attempt',0)>=120:
        state['attempt']=now
        return state,dict(event=event,available=count,threshold=threshold,time=now)
    return state,None

def notify():
    cred=Path(os.environ['CREDENTIALS_DIRECTORY'])
    conf=json.loads((cred/'webhook').read_text())
    excluded=set(map(int,(cred/'excluded').read_text().split()))
    status=Path(os.environ['STATE_DIRECTORY'])/'notify.json'
    try:old=json.loads(status.read_text())
    except (ValueError,OSError):old={}
    now=int(time.time())
    state,event=transition(read_health(now),excluded,now,conf['threshold'],old)
    if event:
        try:
            post(conf['url'],event)
            state.update(last=now,sent=event['event']!='recovered')
        except Exception:print('Webhook delivery failed. Will retry without exposing the endpoint.',flush=True)
    temp=status.with_suffix('.tmp')
    temp.write_text(json.dumps(state))
    os.replace(temp,status)

if __name__=='__main__':
    if sys.argv[1]=='pulse':schedule()
    elif sys.argv[1]=='notify':notify()
    elif sys.argv[1]=='status':
        h=read_health(int(time.time()))
        print('下一轮检测目标间隔约',cadence(h),'秒')
        for key,name in [('webhook.json','故障通知'),('peer','双机订阅')]:
            p=SUB/key
            print(name,'已配置' if p.exists() and p.stat().st_size else '关闭')
        for cc in ('JP','KR'):
            p=Path('/var/lib/vpngate-gw')/('stable-'+cc+'.json')
            try:print(cc,'近 48 小时稳定候选',sum(0<=time.time()-v['listed']<172800 for v in json.loads(p.read_text()).values()))
            except (ValueError,KeyError,OSError):print(cc,'暂无有效缓存')
