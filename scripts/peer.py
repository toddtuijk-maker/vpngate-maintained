"""Optional secondary gateway. Accept only an independently authenticated peer."""
import tls_local,socket,base64,ipaddress,http.client,ssl,re,urllib.parse,json,time
from pathlib import Path

def parse_url(url,local):
    match=re.fullmatch(r'https://([a-z0-9.-]+):([0-9]{1,5})/s/([0-9a-f]{48})/?',url)
    if not match:raise ValueError('Use a v2ray subscription URL from a second gateway')
    ip,p,token=match.groups()
    try:a=ipaddress.IPv4Address(ip)
    except ValueError:ip=tls_local.domain(ip)
    else:
        if not a.is_global or a.is_multicast:raise ValueError('peer address')
    if ip==local or not 1<=int(p)<=65535:raise ValueError('invalid peer')
    return ip,int(p),token

def decode(body,host):
    if len(body)>32768:raise ValueError('oversize')
    items=[]
    names=set()
    ports=set()
    for line in base64.b64decode(body,validate=True).decode().splitlines():
        u=urllib.parse.urlsplit(line)
        if u.hostname!=host:continue
        if (u.scheme!='ss' or not u.port or u.port in ports or u.path or u.query or u.password is not None):
            raise ValueError('invalid node')
        name=urllib.parse.unquote(u.fragment)
        if name in names or not re.fullmatch(r'(日韩自动|日本 JP( 0[1-7])?|韩国 KR( 0[1-7])?)',name):
            raise ValueError('invalid label')
        auth=base64.b64decode(u.username+'='*(-len(u.username)%4),altchars=b'-_',validate=True).decode()
        if not re.fullmatch(r'chacha20-ietf-poly1305:[A-Za-z0-9_-]{20,128}',auth):raise ValueError('invalid cipher')
        region='JP' if 'JP' in name else 'KR' if 'KR' in name else ''
        names.add(name)
        ports.add(u.port)
        items.append(('备用 '+name,u.port,auth.split(':')[1],region,host))
    if not 1<=len(items)<=17:raise ValueError('no local peer entries')
    return items

def fetch(url,local):
    ip,p,token=parse_url(url,local)
    c=http.client.HTTPSConnection(ip,p,timeout=7,context=ssl.create_default_context())
    try:
        remote=tls_local.addresses(ip)
        if len(remote)!=1 or remote & tls_local.addresses(local):raise ValueError('peer must be independent')
        sock=socket.create_connection((next(iter(remote)),p),timeout=7)
        c.sock=ssl.create_default_context().wrap_socket(sock,server_hostname=ip)
        c.request('GET','/s/'+token+'?local=1')
        r=c.getresponse()
        if r.status!=200:raise ValueError('peer unavailable')
        return decode(r.read(32769),ip)
    finally:c.close()

def render(kind,items,ha):
    if not items:raise ValueError('no healthy nodes')
    if kind==b'clash':
        groups=[]
        if ha:
            for title,region in [('双机 日韩自动',''),('双机 日本','JP'),('双机 韩国','KR')]:
                members=[n for n,_,_,cc,_ in items if cc==region]
                if not members:continue
                # Interleave machines to fail over to the peer after a lost primary.
                a=[n for n in members if not n.startswith('备用 ')]
                b=[n for n in members if n.startswith('备用 ')]
                order=[n for i in range(max(len(a),len(b))) for n in a[i:i+1]+b[i:i+1]]
                groups.append((title,order))
        q=lambda n:json.dumps(n,ensure_ascii=False)
        lines=['mixed-port: 7890','allow-lan: false','mode: rule','log-level: warning','ipv6: false','proxies:']
        for n,p,k,c,host in items:
            lines.extend([f'  - name: {q(n)}','    type: ss',f'    server: {host}',f'    port: {p}','    cipher: chacha20-ietf-poly1305',f'    password: {q(k)}','    udp: false'])
        lines.extend(['proxy-groups:','  - name: "VPN Gate"','    type: select','    proxies:'])
        lines.extend('      - '+q(g[0]) for g in groups+items)
        for title,order in groups:
            lines.extend(['  - name: '+q(title),'    type: fallback','    url: "https://www.google.com/generate_204"','    interval: 35','    timeout: 5500','    lazy: false','    proxies:'])
            lines.extend('      - '+q(n) for n in order)
        lines.extend(['rules:','  - MATCH,VPN Gate'])
        return ('\n'.join(lines)+'\n').encode()
    lines=[]
    for n,p,k,c,host in items:
        auth=base64.urlsafe_b64encode(('chacha20-ietf-poly1305:'+k).encode()).decode().rstrip('=')
        lines.append(f'ss://{auth}@{host}:{p}#'+urllib.parse.quote(n,safe=''))
    return base64.b64encode(('\n'.join(lines)+'\n').encode())

if __name__=='__main__':
    import getpass,sys,os
    from monitor import endpoint
    op=sys.argv[1]
    p=Path('/opt/vpngate-sub')/('peer' if op=='peer' else 'webhook.json')
    os.umask(0o077)
    value=''
    if sys.argv[2]!='off':
        if not sys.stdin.isatty():raise SystemExit('请用交互式终端，防止秘密写入日志')
        if op=='peer':
            value=getpass.getpass('输入同一管理员控制的备用机 v2ray 私密订阅地址（隐藏输入） ')
            try:result=fetch(value,sys.argv[3])
            except Exception:raise SystemExit('备用机校验失败，旧设置未修改。请核对 HTTPS、地址与订阅。')
            print('备用机校验通过，候选数',len(result))
            print('所有本机订阅持有者都会得到备用入口口令。请确认两台服务器的使用者范围一致。')
        else:
            url=getpass.getpass('请输入管理员 HTTPS JSON Webhook 地址（隐藏输入） ')
            try:
                endpoint(url)
                threshold=int(input('可用数低于多少时通知 [默认 5] ') or 5)
                if not 1<=threshold<=17:raise ValueError()
            except ValueError:raise SystemExit('检查 HTTPS 地址和数量（1–17）')
            value=json.dumps(dict(url=url,threshold=threshold))
            print('启用后会向此地址发送故障和恢复通知，含数量、阈值、事件与时间。')
        if input('确认启用？[y/N] ').lower()!='y':raise SystemExit('未修改')
    import tempfile
    with tempfile.NamedTemporaryFile('w',dir=p.parent,delete=False) as f:
        f.write(value)
    os.replace(f.name,p)
    print('设置已保存' if value else '已关闭')
