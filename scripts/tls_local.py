"""Validate subscription names and issue a short-lived leaf under a local CA."""
import os,sys,ipaddress,socket,re,subprocess as sp,tempfile,secrets,ssl
from pathlib import Path

def domain(value):
    name=value.rstrip('.').lower().encode('idna').decode('ascii')
    if not 3<=len(name)<=253 or '.' not in name or name.split('.')[-1].isdigit():
        raise ValueError('invalid domain')
    if not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',s) for s in name.split('.')):
        raise ValueError('invalid domain')
    return name

def addresses(name):
    out={x[4][0] for x in socket.getaddrinfo(name,443,type=socket.SOCK_STREAM)}
    if not out or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in out):
        raise ValueError('public addresses required')
    return out

def validate(name,ip):
    name=domain(name)
    if addresses(name)!={ip}:raise ValueError('DNS mismatch')
    return name

def issue(root,host,force=False):
    import fcntl
    name=domain(host)
    root.mkdir(mode=0o700,exist_ok=True)
    root.chmod(0o700)
    with (root/'lock').open('a') as lock,tempfile.TemporaryDirectory(dir=root) as d:
        fcntl.flock(lock,fcntl.LOCK_EX)
        tmp=Path(d)
        ca=root/'root.crt'
        cak=root/'root.key'
        key=root/'privkey.pem'
        cert=root/'fullchain.pem'
        def run(*args,check=True):
            return sp.run(['openssl',*map(str,args)],check=check,stdout=sp.PIPE,stderr=sp.PIPE).returncode==0
        def new_key(p):
            dest=tmp/p.name
            run('genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-256','-out',dest)
            dest.chmod(0o600)
            os.replace(dest,p)
        if not ca.exists():
            if cert.exists():raise ValueError('restore the existing CA before renewal')
            if not cak.exists():new_key(cak)
            run('req','-x509','-new','-sha256','-days',3650,'-key',cak,'-out',tmp/'root.crt',
                '-subj','/CN=VPN Gate Local CA '+secrets.token_hex(5),
                '-addext','basicConstraints=critical,CA:TRUE,pathlen:0',
                '-addext','keyUsage=critical,keyCertSign,cRLSign',
                '-addext','nameConstraints=critical,permitted;DNS:'+name)
            os.replace(tmp/'root.crt',ca)
        if not cak.exists() or not run('x509','-in',ca,'-noout','-checkend',91*86400,check=False):
            raise ValueError('CA key missing or root expires within 91 days. Plan a trust rotation.')
        if not force and cert.exists() and key.exists() and run('x509','-in',cert,'-noout','-checkend',30*86400,check=False):
            if run('verify','-CAfile',ca,'-verify_hostname',name,cert,check=False):
                ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(cert,key)
                return False
        if not key.exists():new_key(key)
        run('req','-new','-key',key,'-subj','/CN=VPN Gate','-out',tmp/'leaf.csr')
        ext=tmp/'leaf.ext'
        ext.write_text('basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:'+name+
            '\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\n')
        leaf=tmp/'leaf.pem'
        run('x509','-req','-days',90,'-sha256','-in',tmp/'leaf.csr','-CA',ca,'-CAkey',cak,
            '-set_serial','0x'+secrets.token_hex(16),'-extfile',ext,'-out',leaf)
        run('verify','-purpose','sslserver','-CAfile',ca,'-verify_hostname',name,leaf)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(leaf,key)
        os.replace(leaf,cert)
        return True

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1]=='validate':
        try:print(validate(sys.argv[2],sys.argv[3]))
        except (ValueError,OSError,UnicodeError):raise SystemExit('域名无效或 DNS 未就绪。请让域名只解析至本机公网 IPv4，关闭代理和其他 A/AAAA 记录。')
    elif sys.argv[1] in ('init','renew'):
        host=Path('/opt/vpngate-gw/hostname').read_text().strip()
        changed=issue(Path('/opt/vpngate-sub/self'),host)
        if changed and sys.argv[1]=='renew':
            sp.run(['systemctl','restart','vpngate-sub.service'],check=True)
