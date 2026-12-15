"""Offline checks for adaptation, webhook state, HA, retention, and domain TLS."""
from pathlib import Path
from unittest.mock import patch
import sys,os,ssl,socket,threading,tempfile,subprocess as sp,json,base64,hashlib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import monitor as mon,peer,tls_local as tls,history_cache as cache
def health(n,t):
    return dict(ports=list(range(1,n+1)),total=17,time=t)
assert [mon.cadence(health(n,1)) for n in (17,16,12)]==[120,60,30]
assert mon.cadence(dict(health(17,1),degraded=[1]))==30
a,e=mon.transition(health(4,1),set(),10000,5,{})
assert e is None
a,e=mon.transition(health(4,1),set(),10100,5,a)
assert e is None
a,e=mon.transition(health(4,2),set(),10200,5,a)
assert e['event']=='low' and set(e)=={'event','available','threshold','time'}
a.update(sent=True,last=10200)
a,e=mon.transition(health(2,3),set(),10500,5,a)
assert not e
a,e=mon.transition(health(6,4),set(),10600,5,a)
assert e['event']=='recovered'
assert mon.transition({},set(),10600,5,{})[1]['event']=='stale'
assert mon.transition(health(1,3),{1},12000,1,{})[1]['available']==0
print('Probe intervals, low count, debounce, alert suppression, recovery and stale data OK')
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    r=dict.fromkeys(cache.bc.REQUIRED_CSV_FIELDS,'1')
    r.update(IP='1.1.1.1',CountryShort='JP',HostName='test')
    state={'1.1.1.1':dict(recent=[1,1])}
    args=(p,'JP',[(1,1,1,r)],state,{'1.1.1.1'})
    assert cache.remember(*args,now=100)==0
    state[r['IP']]['recent'].append(1)
    assert cache.remember(*args,now=100)==1
    assert not cache.load(p,'KR',101)
    assert not cache.load(p,'JP',100+cache.MAX_AGE)
    assert cache.remember(*args[:-1],set(),now=500)==1
    assert cache.load(p,'JP',500)[r['IP']]['listed']==100
    assert not cache.candidates(p,'JP',set(),now=501) # malformed OpenVPN profile
print('Cache expiry, candidate validation and no stale re-aging OK')
def sample(host):
    return [(name,port,'k'*32,cc,host) for name,port,cc in [('日韩自动',443,''),('日本 JP',2053,'JP'),('韩国 KR',2054,'KR')]]
first=sample('a.example.org')
second=sample('b.example.org')
others=peer.decode(peer.render(b's',second,False),'b.example.org')
assert len(others)==3
both=first+others
assert len(peer.decode(peer.render(b's',both,True),'a.example.org'))==3
assert all(i[4]=='b.example.org' for i in others)
assert len(base64.b64decode(peer.render(b'rocket',both,True)).splitlines())==6
raw=peer.render(b'clash',both,True)
assert '备用 日本 JP' in raw.decode()
jp=raw.decode().split('  - name: "双机 日本"')[1].split('  - name:')[0]
assert 'KR' not in jp and '备用 日本 JP' in jp
assert b'b.example.org' in peer.render(b'clash',others,True)
for bad in ('http://b.example.org:8443/s/','https://127.0.0.1:8443/s/','https://a.example.org:8443/s/','https://user@b.example.org:8443/s/'):
    try:peer.parse_url(bad+'a'*48,'a.example.org')
    except ValueError:pass
    else:raise AssertionError('unsafe peer accepted')
if len(sys.argv)>1:
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'config.yaml'
        for group in (both,first,others):
            f.write_bytes(peer.render(b'clash',group,True))
            sp.run([sys.argv[1],'-t','-d',d,'-f',str(f)],check=True,stdout=sp.DEVNULL)
print('Two hosts sharing ports, filtered peer import, fallback groups, single-host loss OK')
with patch.object(tls,'addresses',return_value={'1.1.1.1'}):
    assert tls.validate('SUB.Example.Org','1.1.1.1')=='sub.example.org'
    for bad in ('x.example.com:123','http://bad.org','a/../b.com','*.*','1.2.3.4','-bad.test','a\n.local'):
        try:tls.validate(bad,'1.1.1.1')
        except (ValueError,UnicodeError):pass
        else:raise AssertionError(bad)
    try:tls.validate('a.example.org','8.8.8.8')
    except ValueError:pass
    else:raise AssertionError('DNS mismatch accepted')
if sys.platform=='linux':
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'self'
        name='sub.example.org'
        assert tls.issue(p,name)
        ca=p/'root.crt'
        root=ca.read_bytes()
        original=(p/'fullchain.pem').read_bytes()
        assert not tls.issue(p,name)
        assert tls.issue(p,name,force=True)
        assert root==ca.read_bytes() and (p/'fullchain.pem').read_bytes()!=original
        for key in ('root.key','privkey.pem'):
            assert not (p/key).stat().st_mode&0o077
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(p/'fullchain.pem',p/'privkey.pem')
        a,b=socket.socketpair()
        def handshake():
            with ctx.wrap_socket(a,server_side=True) as server:server.sendall(b'OK')
        th=threading.Thread(target=handshake);th.start()
        with ssl.create_default_context(cafile=str(ca)).wrap_socket(b,server_hostname=name) as client:
            assert client.recv(2)==b'OK'
        th.join()
        print('Linux OpenSSL root reuse, simulated renewal, key permissions and TLS handshake OK')
print('Domain input and DNS mismatch OK')
