"""Test authenticated listeners as a local client. No privileged network changes."""
from pathlib import Path
import tempfile,socket,subprocess as sp,os,json,time,re,ipaddress,concurrent.futures,sys
from entries import entries
root=Path('/var/lib/vpngate-gw')
status=root/'health.json'
data=entries(lambda k:(root/{'auto':'sspass.txt','jp':'sspass-pinned.txt','kr':'sspass-pinned-kr.txt','extra':'extra.json'}[k]).read_text().strip())
def probe(item):
    label,p,pw,cc=item
    def curl(url):
        return sp.run(['curl','--noproxy','','--proxy','http://127.0.0.1:'+str(ports[p]),'-fsS','-m','9','-w','\n%{http_code}',url],capture_output=True,text=True,timeout=12)
    try:
        start=time.monotonic()
        r=curl('https://www.google.com/generate_204')
        if r.returncode or not r.stdout.endswith('\n204'):
            r=curl('https://cp.cloudflare.com/generate_204')
            if r.returncode or not r.stdout.endswith('\n204'):return p,None
        ms=int((time.monotonic()-start)*1000)
        tr=curl('https://1.1.1.1/cdn-cgi/trace')
        vals=dict(re.findall(r'^(ip|loc)=([A-Z0-9.]+)',tr.stdout,re.M))
        if tr.returncode or not tr.stdout.endswith('\n200') or vals.get('loc') not in ([cc] if cc else ['JP','KR']):return p,None
        ip=vals['ip']
        if not ipaddress.IPv4Address(ip).is_global or ip==os.getenv('VPNGATE_PUBLIC_HOST'):return p,None
        return p,[ip,ms]
    except Exception:return p,None
def run():
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as temp:
        proxies=[];listeners=[];sockets=[]
        for label,p,pw,cc in data:
            s=socket.socket()
            s.bind(('127.0.0.1',0))
            sockets.append(s)
            ports[p]=s.getsockname()[1]
            proxies.append(dict(name='S'+str(p),type='ss',server='127.0.0.1',port=p,cipher='chacha20-ietf-poly1305',password=pw,udp=False))
            listeners.append(dict(name='L'+str(p),type='http',listen='127.0.0.1',port=ports[p],proxy='S'+str(p)))
        file=Path(temp)/'config.yaml'
        file.write_text(json.dumps({'mode':'rule','log-level':'silent','ipv6':False,'proxies':proxies,'listeners':listeners,'rules':['MATCH,REJECT']}))
        for s in sockets:s.close()
        proc=sp.Popen(['/opt/vpngate-gw/mihomo','-d',temp,'-f',str(file)],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        try:
            time.sleep(1)
            if proc.poll() is not None:raise RuntimeError('local test client failed')
            old={}
            try:
                old=json.loads(status.read_text())
                hist=old['history'] if time.time()-old['time']<1200 else {}
            except (FileNotFoundError,KeyError,ValueError):hist={}
            for cycle in range(2 if not hist else 1):
                if cycle:time.sleep(4)
                with concurrent.futures.ThreadPoolExecutor(4) as pool:results=dict(pool.map(probe,data))
                for p,v in results.items():
                    hist[str(p)]=(hist.get(str(p),[])+[v])[-6:]
                print('Verified HTTPS and exit country',sum(bool(x) for x in results.values()),'of',len(data),flush=True)
            good=[];ips=set();duplicates=[]
            for label,p,pw,cc in data:
                h=hist[str(p)]
                if not h[-1] or sum(bool(x) for x in h)<2 or sum(bool(x) for x in h)/len(h)<0.65:continue
                ip=h[-1][0]
                if ip in ips:duplicates.append(p);continue
                ips.add(ip);good.append(p)
            tmp=status.with_suffix('.new')
            tmp.write_text(json.dumps(dict(time=int(time.time()),ports=good,history=hist,duplicates=duplicates)))
            tmp.chmod(0o600)
            os.replace(tmp,status)
            # Only repeated failures can request an early refill.
            degraded=[p for _,p,_,_ in data if hist[str(p)][-4:].count(None)>=2 or
                      (p in duplicates and p in old.get('duplicates',[]))]
            target=Path('/var/lib/vpngate-health/ports.json')
            ready=target.with_suffix('.new')
            ready.write_text(json.dumps(dict(time=int(time.time()),ports=good,degraded=degraded,total=len(data),duplicates=duplicates)))
            ready.chmod(0o644)
            os.replace(ready,target)
            print('Eligible ports:',good,flush=True)
        finally:
            proc.terminate()
            try:proc.wait(timeout=4)
            except sp.TimeoutExpired:proc.kill();proc.wait()
ports={}
if __name__=='__main__':run()
