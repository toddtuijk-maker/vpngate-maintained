"""Build the installer using only an explicit file allowlist."""
import tarfile,io,base64,hashlib
from pathlib import Path
base=out=Path(__file__).resolve().parent
buf=io.BytesIO()
names=['LICENSE','REVISION','apply.sh','repair.sh','units/apply.conf','units/vpngate-gw','tests/sanity.py','tests/failover.py','tests/subscriptions.py','tests/resilience.py']
names+=['scripts/'+n+'.py' for n in 'ports monitor tls_local history_cache peer build_clash check entries harvest regional serve'.split()]
names+=['units/vpngate-'+n+'.service' for n in 'gw sub check harvest cert pulse notify'.split()]
names+=['units/vpngate-'+n+'.timer' for n in 'check harvest cert'.split()]
files=[base/n for n in sorted(names)]
def checked(s):return s.encode('utf8')
with tarfile.open(fileobj=buf,mode='w') as t:
 for f in files:
  data=checked(f.read_text(encoding='utf-8-sig'))
  if f.suffix=='.py':compile(data,str(f),'exec')
  ti=tarfile.TarInfo(f.relative_to(base).as_posix())
  ti.size=len(data)
  ti.mode=0o755 if f.suffix=='.sh' else 0o644
  t.addfile(ti,io.BytesIO(data))
import gzip
blob=gzip.compress(buf.getvalue(), compresslevel=9,mtime=0)
header=(base/'installer.sh.in').read_text(encoding='utf-8-sig').replace('@PAYLOAD_HASH@',hashlib.sha256(blob).hexdigest()).rstrip()
assert header.endswith('# BEGIN_PAYLOAD')
body=checked(header+'\n')+base64.encodebytes(blob)
(out/'vpngate.sh').write_bytes(body)
(out/'SHA256SUMS').write_bytes((hashlib.sha256(body).hexdigest()+'  vpngate.sh\n').encode('ascii'))
