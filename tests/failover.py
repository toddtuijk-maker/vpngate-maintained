"""Integration test. Clone generated groups on loopback and inject closed TCP targets."""
import concurrent.futures as futures
import os, re, socket, subprocess as sp, sys, tempfile, time, signal
from pathlib import Path
core=Path(sys.argv[1]).resolve()
src=Path(sys.argv[2]).read_text()
head,rest=src.split('\nproxies:\n',1)
proxies,groups=rest.split('\nproxy-groups:\n')
groups=groups.split('\nrules:')[0]
head=re.sub(r'^mixed-port: .+\n','',head,flags=re.M)
head=re.sub(r'^  listen: .+\n','',head,flags=re.M)
groups=re.sub(r'^    interval: \d+$','    interval: 5',groups,flags=re.M)
blocks={b.split('"')[1]:b.rstrip() for b in re.split(r'(?=^  - name: ")',proxies,flags=re.M) if b.strip()}
policy={}
for block in re.split(r'(?=^  - name: ")',groups,flags=re.M):
    if not block.strip():continue
    group=block.split('"')[1]
    ns=re.findall(r'^      - "([^"]+)"',block,re.M)
    if group!='Auto-Pool':
        assert len(ns)>=2 and all(n[:3]==group[:2]+'-' and n in blocks for n in ns)
        assert 'DIRECT' not in block
        policy[group]=ns
assert len(policy)==16
print('16 regional groups verified. Health intervals shortened for drill.',flush=True)
def reserve():
    s=socket.socket();s.bind(('127.0.0.1',0));return s
dead=reserve()
ports={}
listeners=''
for cc in ['JP','KR']:
    s=reserve();ports[cc]=s.getsockname()[1];s.close()
    listeners+=f'  - name: "Test{cc}"\n    type: http\n    listen: 127.0.0.1\n    port: {ports[cc]}\n    proxy: "{cc}-Pool"\n'
def write(bad):
    obj=blocks.copy()
    for n in bad:
        obj[n]=re.sub(r'^    server: .*$', '    server: 127.0.0.1',obj[n],flags=re.M)
        obj[n]=re.sub(r'^    port: .*$', '    port: '+str(dead.getsockname()[1]),obj[n],flags=re.M)
    cfg.write_text(head+'\nproxies:\n'+'\n'.join(obj.values())+'\nproxy-groups:\n'+groups+'\nrules:\n  - MATCH,REJECT\nlisteners:\n'+listeners)
def probe(cc):
    r=sp.run(['curl','-fsS','--noproxy','','-m','7','-x',f'http://127.0.0.1:{ports[cc]}','https://1.1.1.1/cdn-cgi/trace'],capture_output=True,text=True)
    t=dict(re.findall(r'^(loc|ip)=(.+)$',r.stdout,re.M))
    if t and t.get('loc')!=cc:raise ValueError('unexpected exit country')
    return t.get('ip')
def test():
    with futures.ThreadPoolExecutor(2) as pool:return dict(zip(ports,pool.map(probe,ports)))
with tempfile.TemporaryDirectory() as tmp:
    cfg=Path(tmp)/'config.yaml'
    write([])
    proc=sp.Popen([str(core),'-d',tmp,'-f',str(cfg)],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    try:
        first={}
        for i,bad in enumerate([[],[policy[c+'-Pool'][0] for c in ports],sum((policy[c+'-Pool'] for c in ports),[]),[]]):
            if i:write(bad);proc.send_signal(signal.SIGHUP)
            time.sleep(10)
            assert proc.poll() is None
            result=test()
            if i!=2 and not all(result.values()):time.sleep(5);result=test()
            if i==0:first=result
            if i==2:assert not any(result.values())
            else:
                assert all(result.values())
                if i==1:assert all(result[c]!=first[c] for c in ports)
            print(['JP/KR initial PASS','JP/KR failover to distinct same-country exits PASS','all regional candidates down: closed PASS','JP/KR recovery PASS'][i],flush=True)
    finally:proc.terminate();proc.wait(timeout=8)
