"""Check the two release entry points against the finished Linux installer."""
import hashlib
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
digest = hashlib.sha256((root / "vpngate.sh").read_bytes()).hexdigest()
assert (root / "SHA256SUMS").read_text().strip() == f"{digest}  vpngate.sh"
prefix = "https://github.com/toddtuijk-maker/vpngate-maintained/releases/download/"
urls = []
for name in ["install.sh", "skills/vpngate-maintained/SKILL.md"]:
    content = (root / name).read_text(encoding="utf8")
    assert re.findall(r"^sha=(\w+)$", content, re.M) == [digest], name
    url, = re.findall(r"^url=(\S+)$", content, re.M)
    assert url.startswith(prefix) and re.fullmatch(r"v[0-9.]+",url[len(prefix):]), name
    urls.append(url)
    if name.endswith(".md"):
        assert "/blob/" + url[len(prefix):] + "/ADVANCED.md" in content
assert urls[0] == urls[1]
print("Pinned installer and skill match",urls[0],digest)
