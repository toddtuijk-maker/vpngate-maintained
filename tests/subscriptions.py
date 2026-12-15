"""Verify subscription rendering with synthetic credentials and a temporary health file."""
from pathlib import Path
from unittest.mock import patch
import base64,os,time,json,re,sys,runpy,tempfile,asyncio
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import ports
def skip_server(task):task.close()
with tempfile.TemporaryDirectory() as dirname:
    tmp=Path(dirname)
    for k in ('token','auto','jp','kr'):(tmp/k).write_text('a'*48)
    extra=[dict(cc=cc,i=i,port=off+i,password='Z'*32) for off,cc in [(21400,'JP'),(21500,'KR')] for i in range(1,8)]
    (tmp/'extra').write_text(json.dumps(extra))
    (tmp/'excluded').write_text('')
    m={k:(0 if k in ports.PUBLIC else k) for k in ports.SLOTS}
    m.update({8443:28001,443:28002,2053:28003,2054:28004})
    with patch.dict(os.environ,{'CREDENTIALS_DIRECTORY':dirname,'VPNGATE_PUBLIC_HOST':'192.0.2.15'}),patch.object(ports,'load',return_value=m),patch.object(asyncio,'run',side_effect=skip_server):
        render=runpy.run_path(str(ROOT/'scripts/serve.py'))['render']
    health=tmp/'health'
    render.__globals__['Path']=lambda name:health
    for active in ([28002,28003,28004],[28002,28004],[28003]):
        health.write_text(json.dumps({'ports':active,'time':time.time()}))
        a,b=map(lambda k:base64.b64decode(render(k),validate=True),[b's',b'rocket'])
        assert a==b
        assert sorted(map(int,re.findall(rb'@192\.0\.2\.15:(\d+)#',a)))==active
        assert sorted(map(int,re.findall(rb'^    port: (\d+)$',render(b'clash'),re.M)))==active
    for active,ts in [([],time.time()),([28002],time.time()-1201)]:
        health.write_text(json.dumps({'ports':active,'time':ts}))
        try:render(b's')
        except ValueError:pass
        else:raise AssertionError('unsafe publication')
print('Three formats, remapping, disappearance, stale and empty health passed')
