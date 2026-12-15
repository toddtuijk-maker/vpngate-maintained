"""Port assignments use stable slot IDs. Only values go on the wire."""
import json, os, socket, sys
from pathlib import Path
PUBLIC=[443,2053,2054,*range(21401,21408),*range(21501,21508)]
SLOTS=[8443,*PUBLIC,7890,1053]
FILE=Path('/opt/vpngate-gw/ports.json')
LABEL={8443:'HTTPS 订阅',443:'日韩自动',2053:'日本 JP',2054:'韩国 KR',7890:'本机混合代理',1053:'本机 DNS'}
def label(i):
    return LABEL.get(i,('日本 JP ' if i<21500 else '韩国 KR ')+f'{i%100:02d}')
def valid(m):
    return (set(m)==set(SLOTS) and len(set(m.values())-{0})==sum(bool(n) for n in m.values()) and m[443]>0 and
            all(type(v)==int and (1<=v<=65535 or (k in PUBLIC and v==0)) and v!=80 and (k!=8443 or v>=1024) for k,v in m.items()))
def load(path=FILE):
    if not path.exists():return {p:p for p in SLOTS}
    m={int(k):v for k,v in json.loads(path.read_text()).items()}
    if not valid(m):raise ValueError('端口表无效，拒绝替换现有端口')
    return m
def allowed(spec):
    if not spec.strip():return []
    result=[]
    for part in spec.split(','):
        a,x,b=part.strip().partition('-')
        if not a.isdigit() or (x and not b.isdigit()):raise ValueError('端口清单必须是数字或范围')
        low,high=int(a),int(b or a)
        if not 1<=low<=high<=65535:raise ValueError('范围不合法')
        result.extend(range(low,high+1))
        if len(result)>65535:raise ValueError('端口清单过长')
    return list(dict.fromkeys(p for p in result if p!=80))
def choose(mode,ask=input,spec='',webroot=False):
    limits=allowed(spec)
    if spec.strip() and len(limits)<2:raise SystemExit('除 TCP 80 外至少需 2 个不同端口')
    if mode not in ('auto','manual'):raise ValueError('invalid mode')
    held=[]
    def reserve(k,v):
        if (k!=80 and v==80) or v<1 or v>65535 or (k==8443 and v<1024):return False
        tmp=[]
        try:
            for t in ([socket.SOCK_STREAM,socket.SOCK_DGRAM] if k==1053 else [socket.SOCK_STREAM]):
                s=socket.socket(socket.AF_INET,t)
                tmp.append(s)
                if os.name=='posix' and t==socket.SOCK_STREAM:s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
                s.bind(('0.0.0.0',v))
                if t==socket.SOCK_STREAM:s.listen(1)
            held.extend(tmp)
            return True
        except OSError:
            for s in tmp:s.close()
            return False
    try:
        if not webroot and not reserve(80,80):raise SystemExit('TCP 80 已占用。公信证书需要用它验证。已有网站请参考 README 中的 VG_WEBROOT 用法。')
        m={}
        pool=iter(n for n in range(22000,32000) if n not in SLOTS)
        for k in [8443,443,2053,2054,*[base+i for i in range(1,8) for base in (21400,21500)],7890,1053]:
            n=k
            if limits and mode=="auto" and k in [8443,*PUBLIC]:
                # Keep preferred ports when possible; skip occupied or reserved ones.
                n=next((q for q in ([k] if k in limits else [])+limits if q not in m.values() and reserve(k,q)),0)
                if not n and k in (8443,443):raise SystemExit("可用端口不足，需要订阅端口 ≥1024 和至少一个代理端口")
                m[k]=n
                continue
            while True:
                if mode=='manual' and k in [8443,*PUBLIC]:
                    x=ask(f'{label(k)} 端口 [默认 {k}]：').strip()
                    if x=='0' and k in PUBLIC[1:]:n=0;break
                    if x and (not x.isascii() or not x.isdigit() or len(x)>5):
                        print('请输入合法数字',file=sys.stderr);continue
                    n=int(x or k)
                if (k not in PUBLIC+[8443] or not limits or n in limits) and n not in m.values() and reserve(k,n):break
                if mode=='manual' and k in [8443,*PUBLIC]:
                    print('端口不在允许范围、无效、重复或已占用，订阅端口须 ≥1024，请重选',file=sys.stderr)
                else:
                    n=next(pool,None)
                    if n is None:raise SystemExit('缺少可用端口，未安装')
            m[k]=n
        if not valid(m):raise ValueError('invalid assignments')
        return m
    finally:
        for s in held:s.close()
def show(m,mode=''):
    if not mode:
        modefile=FILE.parent/'tls-mode'
        mode=modefile.read_text().strip() if modefile.is_file() else 'public'
    if mode=='self':print('  自签模式无需开放 80')
    print('公网 TCP 端口')
    if mode!='self':print('  证书签发和续期    80')
    print('  HTTPS 订阅       ',m[8443])
    print('  日韩自动         ',m[443])
    for name,slots in [('日本',[2053,*range(21401,21408)]),('韩国',[2054,*range(21501,21508)])]:
        ports=[str(m[k]) for k in slots if m[k]]
        if ports:print('  '+name+'              '+', '.join(ports))
    print('仅本机使用，请勿对外开放',m[7890],m[1053])
if __name__=='__main__':
    op=sys.argv[1]
    if op in ('auto','manual'):
        try:m=choose(op,lambda message:input(message),sys.argv[3] if len(sys.argv)>3 else '',len(sys.argv)>4 and sys.argv[4] in ('webroot','self'))
        except ValueError as e:raise SystemExit(str(e))
        Path(sys.argv[2]).write_text(json.dumps(m)+'\n')
        show(m,sys.argv[4] if len(sys.argv)>4 else 'public')
    elif op=='show':show(load())
    elif op=='list':
        m=load();print(*(m[k] for k in PUBLIC if m[k]))
    elif op=='sub':print(load()[8443])
    else:raise SystemExit(2)
