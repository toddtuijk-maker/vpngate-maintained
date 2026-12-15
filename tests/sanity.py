"""Offline regression tests. No subscription secrets or public network needed."""
import json,sys,socket,tempfile,re,ast
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'scripts'))
import ports,regional,entries
for p in root.glob('scripts/*.py'):ast.parse(p.read_text(encoding='utf8'),str(p))
busy=socket.socket()
busy.bind(('0.0.0.0',0));busy.listen()
taken=busy.getsockname()[1]
m=ports.choose('auto',spec=f'{taken},26001-26004',webroot=True)
assert [m[k] for k in [8443,443,2053,2054]]==list(range(26001,26005))
assert taken not in m.values() and sum(bool(n) for n in m.values())==6
for spec in ['0','x','-1','4-2','65536','80,27000','27000,27000']:
    try:ports.choose('auto',spec=spec,webroot=True)
    except (SystemExit,ValueError):pass
    else:raise AssertionError(spec)
choices=iter(['80','65536','nonsense',str(taken),'27001','27001','27002','27003','27004']+['0']*14)
manual=ports.choose('manual',lambda _:next(choices),webroot=True)
assert [manual[k] for k in (8443,443,2053,2054)]==list(range(27001,27005))
busy.close()
print('Automatic, manual, invalid, occupied, repeated, restricted port tests passed')
for mapping in [manual,m,{k:k for k in ports.SLOTS}]:
    for tls in ('public','webroot','self'):
        with redirect_stdout(StringIO()) as screen:
            ports.show(mapping,tls)
        public,local=screen.getvalue().split('公网 TCP 端口\n')[1].split('仅本机使用')
        expected=[mapping[k] for k in [8443,*ports.PUBLIC] if mapping[k]]
        if tls!='self':expected.append(80)
        assert sorted(map(int,re.findall(r'\d+',public)))==sorted(expected)
        assert list(map(int,re.findall(r'\d+',local)))==[mapping[7890],mapping[1053]]
        for k,country in [(2053,'日本'),(2054,'韩国')]:
            assert re.search(rf'{country}\s+{mapping[k]}\b',public)
print('Public and local port summaries, webroot and self-signed modes passed')
with tempfile.TemporaryDirectory() as temp:
    t=Path(temp)
    extra=[dict(cc=cc,i=i,port=off+i,password='Q'*32) for off,cc in [(21400,'JP'),(21500,'KR')] for i in range(1,8)]
    (t/'extra.json').write_text(json.dumps(extra))
    for mapping in [manual,m,{k:k for k in ports.SLOTS}]:
        (t/'ports.json').write_text(json.dumps(mapping))
        assert ports.load(t/'ports.json')==mapping
        for count in [2,6,10,18]:
            px=gr=ls=''
            for cc,off in [('JP',1),('KR',2)]:
                gr+=f'  - name: "优选-{cc}"\n'
                for i in range(count):
                    px+=f'  - name: "{cc}-{i}"\n    type: openvpn\n    server: 192.0.{off}.{i+1}\n'
                    gr+=f'      - "{cc}-{i}"\n'
            for p,k in [(443,'自动切换'),(2053,'钉死-JP'),(2054,'钉死-KR')]:
                ls+=f'  - name: "in{p}"\n    port: {p}\n    proxy: "{k}"\n'
            text='mixed-port: 7890\nhttps://8.8.8.8/dns-query#自动切换\nhttps://1.1.1.1/dns-query#自动切换\nproxies:\n'+px+'\nproxy-groups:\n'+gr+'\nlisteners:\n'+ls
            with patch.object(regional,'Path',return_value=t),patch.object(ports,'load',return_value=mapping):
                out=regional.regional(text)
                (t/'config.yaml').write_text(out,encoding='utf8')
                assert regional.regional(text)==out
                if count==18:
                    from time import time
                    health=t/'health.json'
                    health.write_text(json.dumps(dict(time=time(),history={str(mapping[2053]):[None,None]})))
                    changed=regional.regional(text)
                    def first(doc,k):
                        return doc.split('  - name: "'+k+'"\n')[1].split('    proxies:\n')[1].splitlines()[0]
                    assert first(changed,'JP-Pool')!=first(out,'JP-Pool')
                    assert first(changed,'KR-Pool')==first(out,'KR-Pool')
                    health.unlink()
                items=entries.entries(lambda k:json.dumps(extra) if k=='extra' else 'X'*32)
                assert sorted(x[1] for x in items)==sorted(map(int,re.findall(r'^    port: (\d+)$',out,re.M)))
                assert '    port: 0\n' not in out and 'DIRECT' not in out
                assert out.count('type: fallback')==17
                try:regional.regional(text.replace('      - "JP-1"','      - "KR-1"'))
                except ValueError:pass
                else:raise AssertionError('cross-country slot accepted')
print('Small and full pools, same-country, consistent ports, stable re-render passed')
