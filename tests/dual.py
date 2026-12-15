"""Linux-only two-gateway drill. Every socket and health URL stays on loopback."""
import http.server,threading,sys,secrets,json,time,socket,tempfile,subprocess as sp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import peer

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        self.send_response(204)
        self.end_headers()
    do_HEAD=do_GET
def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        return s.getsockname()[1]

core=str(Path(sys.argv[1]).resolve())
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
url='http://127.0.0.1:%d/ping'%server.server_port
threading.Thread(target=server.serve_forever,daemon=True).start()
procs=[]
def start(d,name,text):
    p=Path(d)/name
    p.mkdir()
    file=p/'config.yaml'
    file.write_text(text,encoding='utf8')
    proc=sp.Popen([core,'-d',str(p),'-f',str(file)],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    procs.append(proc)
    time.sleep(.6)
    if proc.poll() is not None:raise RuntimeError('core failed to start')
    return proc

def stop(p):
    if p.poll() is None:
        p.terminate()
        try:p.wait(timeout=4)
        except sp.TimeoutExpired:p.kill();p.wait()

def ok(p):
    r=sp.run(['curl','--noproxy','','-x','http://127.0.0.1:'+str(p),'-s','-m','3','-w','%{http_code}',url],capture_output=True)
    return r.returncode==0 and r.stdout==b'204'
with tempfile.TemporaryDirectory() as d:
    try:
        endpoints=[]
        for i in range(2):
            p=port()
            key=secrets.token_urlsafe(24)
            label=['日本 JP','备用 日本 JP'][i]
            endpoints.append((label,p,key,'JP','127.0.0.1'))
            listener=dict(type='shadowsocks',name='local',listen='127.0.0.1',port=p,cipher='chacha20-ietf-poly1305',password=key,udp=False,proxy='DIRECT')
            start(d,'gw'+str(i),json.dumps(dict(listeners=[listener],rules=['MATCH,REJECT'])))
        m=port()
        cfg=peer.render(b'clash',endpoints,True).decode().replace('mixed-port: 7890','mixed-port: '+str(m))
        cfg=cfg.replace('https://www.google.com/generate_204',url).replace('interval: 35','interval: 2').replace('timeout: 5500','timeout: 1000')
        start(d,'client',cfg)
        time.sleep(3)
        assert ok(m),'initial group connection failed'
        stop(procs[0])
        time.sleep(5)
        assert ok(m),'secondary connection failed'
        stop(procs[1])
        time.sleep(3)
        assert not ok(m),'both down should block'
        print('Two loopback gateways: initial / secondary-only / both down passed')
    finally:
        for proc in procs:stop(proc)
        server.shutdown();server.server_close()
