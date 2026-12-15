import asyncio,base64,ssl,hmac,urllib.parse,re,json,time,os,ipaddress
from pathlib import Path
from entries import entries
import ports
d=Path(os.environ['CREDENTIALS_DIRECTORY'])
def get(key):
    return (d/key).read_text().strip()
from tls_local import domain
server=os.environ['VPNGATE_PUBLIC_HOST']
try:server=str(ipaddress.IPv4Address(server))
except ValueError:server=domain(server)
secret=get('token').encode()
assert re.fullmatch(b'[0-9a-f]{48}',secret)
nodes=entries(get)
excluded=set(map(int,get('excluded').split()))
import peer
peer_url=get('peer') if (d/'peer').exists() else ''
remote=[]
last_success=0

async def refresh_peer():
    global remote,last_success
    while True:
        try:
            remote=await asyncio.to_thread(peer.fetch,peer_url,server)
            last_success=time.monotonic()
        except Exception:
            print('Peer refresh failed; local subscription remains independent',flush=True)
        await asyncio.sleep(120)

def render(kind,local_only=False):
    available=[]
    try:
        audit=json.loads(Path('/var/lib/vpngate-health/ports.json').read_text())
        if abs(time.time()-audit['time'])<=420:
            available=[(*e,server) for e in nodes if e[1] in audit['ports'] and e[1] not in excluded]
    except (OSError,TypeError,ValueError,KeyError):
        pass
    ha=bool(peer_url and not local_only)
    if ha and time.monotonic()-last_success<=420:
        available.extend(remote)
    return peer.render(kind,available,ha)
async def serve(r,w):
    try:
        header=await asyncio.wait_for(r.readuntil(b'\r\n\r\n'),6)
        method,target,version=header.split(b'\r\n',1)[0].split()
        m=re.fullmatch(rb'/(s|clash|rocket)/([a-f0-9]{48})/?',target.split(b'?',1)[0])
        status=b'404 Not Found';body=b'';mime=b'text/plain'
        if method in (b'GET',b'HEAD') and m and hmac.compare_digest(m[2],secret):
            try:
                body=render(m[1],target.endswith(b'?local=1'));status=b'200 OK'
                if m[1]==b'clash':mime=b'application/yaml'
            except (OSError,ValueError,KeyError,TypeError):
                status=b'503 Service Unavailable'
        w.write(b'HTTP/1.1 '+status+b'\r\nContent-Type: '+mime+b'; charset=utf-8\r\nCache-Control: private, no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\nContent-Length: '+str(len(body)).encode()+b'\r\n\r\n')
        if method==b'GET':w.write(body)
        await w.drain()
    except (TimeoutError,ValueError,ConnectionError,asyncio.IncompleteReadError,asyncio.LimitOverrunError,ssl.SSLError):
        pass
    finally:w.close()
async def main():
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(d/'cert',d/'key')
    ctx.set_alpn_protocols(['http/1.1'])
    task=asyncio.create_task(refresh_peer()) if peer_url else None
    server=await asyncio.start_server(serve,'0.0.0.0',ports.load()[8443],ssl=ctx,ssl_handshake_timeout=6,limit=16384)
    async with server:await server.serve_forever()
asyncio.run(main())
