#!/usr/bin/env python3
"""Collect and rank Japanese and Korean VPN Gate candidates.

The systemd service uses Mihomo probes, validated HTTPS exit country,
and a recent success history. regional.py produces the final listeners
and same-country failover chains. apply.sh applies valid changes by HUP.
See README.md for the supported deployment and recovery commands.
"""
import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import build_clash as bc
import history_cache

# ---- filled in by main() from CLI args ----
DIR = None
STATE_PATH = LOG_PATH = CONFIG = NEWCFG = None
STD_POOL = MIHOMO = SERVICE = None
COUNTRIES = ["JP", "KR"]
PIN_PORTS = {}  # country -> port, filled by main()
TOP_N = 8
CONCURRENCY = 4
TEST_TIMEOUT = 25
SS_PORT = 443
PIN_PORT = 2053
PUBLIC_HOST = "YOUR_SERVER_ADDRESS"
NO_RESTART = False
UR_URL = None      # optional URnetwork fallback proxy URL (v0.5.0)
UR_PORT = 2055     # UR-entry listener port when UR_URL is set


def log(msg):
    line = "[%s] %s" % (time.strftime("%F %T"), msg)
    print(line, flush=True)
    if LOG_PATH:
        fd = os.open(LOG_PATH, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a") as f:
            f.write(line + "\n")


def write_private_file(path, text, encoding=None):
    """Atomic 0600 write: same-dir temp file + os.replace, so a crash
    mid-write never leaves a truncated credential-bearing file and an
    existing loose-mode file is replaced, not truncated in place."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------------- OpenVPN liveness test (reference client) ----------------

# Node configs come from VPN Gate's volunteer-submitted public list, i.e.
# untrusted input, and this script typically runs as root from cron.
# A config carrying `script-security 2` + an `up` directive would execute
# arbitrary commands on the gateway during the liveness test. Strip every
# directive that can run code, touch the host (routes/DNS/files/process),
# or read local files before the config reaches the openvpn binary, and
# force --script-security 0 on the command line as a second belt.
# Inline blocks (<ca>, <cert>, <key>, <tls-auth>, ...) are kept verbatim;
# VPN Gate configs always inline their key material.
_DANGEROUS_DIRECTIVES = frozenset("""
    script-security up down route-up route-pre-down ipchange learn-address
    plugin management client-connect client-disconnect auth-user-pass-verify
    tls-verify log log-append status writepid daemon user group chroot cd
    config ifconfig-up ifconfig-down route route-gateway redirect-gateway
    dhcp-option register-dns block-outside-dns service setenv setenv-safe
    auth-user-pass askpass ca cert key pkcs12 secret tls-auth tls-crypt
    crl-verify extra-certs dh
""".split())


def sanitize_ovpn_config(cfg_text):
    out, in_block = [], False
    for line in cfg_text.splitlines():
        s = line.strip()
        if in_block:
            out.append(line)
            if s.startswith("</"):
                in_block = False
            continue
        if s.startswith("<") and not s.startswith("</"):
            in_block = True
            out.append(line)
            continue
        if not s or s.startswith(("#", ";")):
            out.append(line)
            continue
        directive = s.split(None, 1)[0].lstrip("-").lower()
        if directive in _DANGEROUS_DIRECTIVES or \
                directive.startswith("management-"):
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def test_ovpn_config(cfg_text, timeout):
    """Alive = "Initialization Sequence Completed" appears within timeout.
    Dead reasons: AUTH_FAILED / timeout / exit:<error line>.
    --route-nopull is deliberate: a test tunnel must never touch the
    gateway host's routing table (tests run concurrently on the box)."""
    d = tempfile.mkdtemp(prefix="ovpntest-")
    try:
        cfg = os.path.join(d, "node.ovpn")
        pwf = os.path.join(d, "pass.txt")
        with open(cfg, "w") as f:
            f.write(sanitize_ovpn_config(cfg_text))
        with open(pwf, "w") as f:
            f.write("vpn\nvpn\n")  # VPN Gate's public credentials
        proc = subprocess.Popen(
            ["openvpn", "--config", cfg, "--auth-user-pass", pwf,
             "--auth-retry", "nointeract", "--route-nopull",
             "--script-security", "0", "--verb", "3"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace")
        lines = []

        def drain():
            try:
                for line in proc.stdout:
                    lines.append(line)
            except Exception:
                pass

        threading.Thread(target=drain, daemon=True).start()
        verdict = None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            blob = "".join(lines)
            if "Initialization Sequence Completed" in blob:
                verdict = (True, "ok")
                break
            if "AUTH_FAILED" in blob:
                verdict = (False, "AUTH_FAILED")
                break
            if proc.poll() is not None:
                break
            time.sleep(0.4)
        if verdict is None:
            blob = "".join(lines)
            if "Initialization Sequence Completed" in blob:
                verdict = (True, "ok")
            elif "AUTH_FAILED" in blob:
                verdict = (False, "AUTH_FAILED")
            elif proc.poll() is not None:
                err = ""
                for l in lines:
                    if any(k in l for k in ("ERROR", "Error", "Cannot",
                                            "failed", "TLS handshake")):
                        err = l.strip()
                verdict = (False, "exit: %s" % (err[:140] or "exited-no-init"))
            else:
                verdict = (False, "timeout")
        try:
            proc.kill()
            proc.wait(timeout=4)
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        return verdict
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_row(row, timeout):
    cfg = base64.b64decode(row["OpenVPN_ConfigData_Base64"]).decode(
        "utf-8", errors="replace")
    return test_ovpn_config(cfg, timeout)


# ---------------- config building blocks ----------------

def node_name(r, country):
    # Shared rule with build_clash: cleaned hostname + hash suffix, so
    # truncation can never make two nodes share a name.
    return bc.node_name(country, r)


def _suffix(country):
    # Single-country runs keep the legacy group names (优选/钉死/...);
    # multi-country runs suffix every per-country group with -CC.
    return "" if len(COUNTRIES) == 1 else "-" + country


def proxy_block(name, r):
    try:
        o = bc.parse_ovpn(r["OpenVPN_ConfigData_Base64"])
    except Exception:
        return None
    if not o["server"] or not o["ca"]:
        return None
    proto = o["proto"] or ""
    if not (proto.startswith("tcp") or proto.startswith("udp")):
        return None
    if not (o["port"] and 1 <= o["port"] <= 65535):
        return None
    if not all(bc.safe_token(o[k]) for k in ("server", "cipher", "auth")):
        return None
    p = []
    p.append("  - name: \"%s\"" % name)
    p.append("    type: openvpn")
    p.append("    server: %s" % o["server"])
    p.append("    port: %d" % o["port"])
    p.append("    proto: %s" % o["proto"])
    p.append("    udp: %s" % ("true" if o["proto"] == "udp" else "false"))
    p.append("    username: \"vpn\"")
    p.append("    password: \"vpn\"")
    p.append("    cipher: %s" % o["cipher"])
    # Only the node's own declared cipher: Mihomo 1.19.34 uses the
    # first data-ciphers entry, so listing GCM ahead of a CBC node's
    # cipher handshakes fine but blackholes all data traffic
    # (verified 2026-12-10: GCM-first = dial timeout, CBC = works).
    p.append("    data-ciphers: [%s]" % o["cipher"])
    p.append("    data-ciphers-fallback: %s" % o["cipher"])
    p.append("    auth: %s" % o["auth"])
    p.append("    comp-lzo: \"no\"")
    p.append("    ca: |")
    p.append(bc.yq(o["ca"], 6))
    if o["cert"]:
        p.append("    cert: |")
        p.append(bc.yq(o["cert"], 6))
    if o["key"]:
        p.append("    key: |")
        p.append(bc.yq(o["key"], 6))
    return "\n".join(p)


def extract_blocks(pool_text):
    """Split a build_clash-style YAML into (name, block) proxy entries."""
    head = pool_text.partition("\nproxy-groups:")[0]
    if "\nproxies:\n" not in head:
        return []
    seg = head.split("\nproxies:\n", 1)[1]
    blocks, cur = [], None
    for line in seg.splitlines():
        if line.startswith("  - name: \""):
            if cur:
                blocks.append(cur)
            cur = [line]
        elif cur is not None:
            cur.append(line)
    if cur:
        blocks.append(cur)
    out = []
    for b in blocks:
        name = b[0].split("\"")[1]
        out.append((name, "\n".join(b).rstrip()))
    return out


def urltest_group(name, members, indent_list=True):
    lines = ["  - name: \"%s\"" % name,
             "    type: url-test",
             "    url: \"https://1.1.1.1/cdn-cgi/trace\"",
             "    expected-status: 200",
             "    interval: 180",
             "    tolerance: 80",
             "    lazy: false",
             "    proxies:"]
    lines += ["      - \"%s\"" % m for m in members]
    return "\n".join(lines)


def _fallback_group(name, members):
    lines = ["  - name: \"%s\"" % name,
             "    type: fallback",
             "    url: \"https://1.1.1.1/cdn-cgi/trace\"",
             "    expected-status: 200",
             "    interval: 180",
             "    lazy: false",
             "    proxies:"]
    lines += ["      - \"%s\"" % m for m in members]
    # REJECT tail: all-dead must reject, not hard-dial first member
    # (mihomo fallback returns proxies[0] when none alive)
    lines.append("      - REJECT")
    return "\n".join(lines)


def build_gateway_config(pref_by_country, backup_blocks, backup_names,
                         pins, ss_pw, pin_pws, ur_block=None, ur_pw=None):
    """pref_by_country: country -> (blocks, names); pins: country -> pin
    node name; pin_pws: country -> pinned listener password."""
    groups, pref_blocks_all, all_names = [], [], []
    auto_country_groups = []
    for country in COUNTRIES:
        blocks, names = pref_by_country.get(country, ([], []))
        if not names:
            continue
        pref_blocks_all += blocks
        all_names += names
        sfx = _suffix(country)
        groups.append(urltest_group("优选" + sfx, names))
        members = ["优选" + sfx]
        if backup_names:
            members.append("备胎组")
        if len(COUNTRIES) > 1:
            groups.append(_fallback_group("自动切换" + sfx, members))
            auto_country_groups.append("自动切换" + sfx)
    if backup_names:
        groups.append(urltest_group("备胎组", backup_names))
        all_names += backup_names
    # UR fallback (v0.5.0): tail of the TOTAL auto fallback only, before
    # the REJECT _fallback_group appends. Per-country groups and pinned
    # groups never carry UR -- pinned work must not drift IP.
    ur_tail = [bc.UR_PROXY_NAME] if ur_block else []
    if len(COUNTRIES) == 1:
        members = ["优选"] + (["备胎组"] if backup_names else []) + ur_tail
        groups.append(_fallback_group("自动切换", members))
    elif auto_country_groups:
        groups.append(_fallback_group("自动切换",
                                      auto_country_groups + ur_tail))
    for country in COUNTRIES:
        pin_name = pins.get(country)
        if not pin_name:
            continue
        # Pinned fallback with REJECT tail: truly fail-closed (only the
        # pinned node, never jumps IP, dead = reject not hard-dial),
        # and the 180s IP-literal health check forces Mihomo to redial
        # after its OpenVPN outbound is dropped by the peer (EOF ~1min
        # in, issue #1) instead of staying dead until the next harvest.
        groups.append(_fallback_group("钉死" + _suffix(country), [pin_name]))
    sel = ["  - name: \"节点选择\"",
           "    type: select",
           "    proxies:",
           "      - \"自动切换\""]
    sel += ["      - \"%s\"" % g for g in auto_country_groups]
    if ur_block:
        sel.append("      - \"%s\"" % bc.UR_PROXY_NAME)
    sel += ["      - \"%s\"" % n for n in all_names]
    groups.append("\n".join(sel))

    listeners = ["listeners:",
                 "  - name: gw-ss",
                 "    type: shadowsocks",
                 "    port: %d" % SS_PORT,
                 "    cipher: chacha20-ietf-poly1305",
                 "    password: \"%s\"" % ss_pw,
                 "    udp: false",
                 "    proxy: \"自动切换\""]
    for country in COUNTRIES:
        if country not in pins:
            continue
        listeners += ["  - name: pinned-%s-ss" % country.lower(),
                      "    type: shadowsocks",
                      "    port: %d" % PIN_PORTS[country],
                      "    cipher: chacha20-ietf-poly1305",
                      "    password: \"%s\"" % pin_pws[country],
                      "    udp: false",
                      "    proxy: \"钉死%s\"" % _suffix(country)]

    if ur_block and ur_pw:
        listeners += ["  - name: ur-ss",
                      "    type: shadowsocks",
                      "    port: %d" % UR_PORT,
                      "    cipher: chacha20-ietf-poly1305",
                      "    password: \"%s\"" % ur_pw,
                      "    udp: false",
                      "    proxy: \"%s\"" % bc.UR_PROXY_NAME]
    return ("mixed-port: 7890\nallow-lan: false\nmode: rule\n"
            "log-level: warning\nipv6: false\n" + GW_DNS + "\nproxies:\n"
            + "\n".join(pref_blocks_all + backup_blocks
                         + ([ur_block] if ur_block else []))
            + "\n\nproxy-groups:\n" + "\n".join(groups)
            + "\n\nrules:\n  - MATCH,节点选择\n\n"
            + "\n".join(listeners) + "\n")


# ---------------- state & passwords ----------------

def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"nodes": {}, "pinned": None}


def _atomic_private_write(path, data):
    """Atomically write bytes/text to path at mode 0600 via an
    unpredictable same-directory temp file (mkstemp: O_EXCL, random
    suffix). A predictable tmp.<pid> name could be pre-planted as a
    symlink in a writable --dir and followed/truncated by a root run."""
    if isinstance(data, str):
        data = data.encode()
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def save_state(state):
    # Avoid indefinite growth as volunteer addresses rotate.
    cutoff=time.time()-30*86400
    state["nodes"]={k:v for k,v in state.get("nodes",{}).items() if v.get("last_seen",0)>=cutoff}
    _atomic_private_write(
        STATE_PATH, json.dumps(state, ensure_ascii=False, indent=1))


def _write_password(path, pw):
    _atomic_private_write(path, pw + "\n")


def save_explicit_password(path, password):
    import fcntl
    with open(path + ".lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _write_password(path, password)


def get_password(path, explicit, label):
    """Explicit CLI value wins; then the saved file; else generate a
    random one, save it 0600, and print it ONCE. The whole read-or-
    generate runs under an flock on path+'.lock' so two concurrent
    harvests cannot each generate a password and overwrite each other
    (clients would keep the loser's password and fail auth)."""
    import fcntl
    with open(path + ".lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if explicit:
            return explicit
        try:
            with open(path) as f:
                pw = f.read().strip()
            if pw:
                return pw
        except FileNotFoundError:
            pass
        pw = secrets.token_urlsafe(18)
        _write_password(path, pw)
        log("NEW %s PASSWORD saved in %s (mode 0600)" % (label, path))
        return pw


def ss_link(name, pw, port):
    import base64 as b64
    raw = ("chacha20-ietf-poly1305:%s" % pw).encode()
    enc = b64.urlsafe_b64encode(raw).decode().rstrip("=")
    from urllib.parse import quote
    return "ss://%s@%s:%d#%s" % (enc, PUBLIC_HOST, port, quote(name))


GW_DNS = 'dns:\n  enable: true\n  listen: 127.0.0.1:1053\n  ipv6: false\n  enhanced-mode: redir-host\n  nameserver:\n    - https://8.8.8.8/dns-query#自动切换\n    - https://1.1.1.1/dns-query#自动切换\n  proxy-server-nameserver:\n    - 223.5.5.5\n    - 8.8.8.8\n  default-nameserver:\n    - 223.5.5.5\n'

CL_DNS = 'dns:\n  enable: true\n  ipv6: false\n  enhanced-mode: fake-ip\n  fake-ip-range: 198.18.0.1/16\n  nameserver:\n    - https://8.8.8.8/dns-query#节点选择\n    - https://1.1.1.1/dns-query#节点选择\n  default-nameserver:\n    - 223.5.5.5\n'


def write_client_files(ss_pw, pin_pws, ur_pw=None):
    label = "日韩" if COUNTRIES == ["JP", "KR"] else "/".join(COUNTRIES)
    import ports as slot_ports
    wire=slot_ports.load()
    auto = """mixed-port: 7890
allow-lan: false
mode: rule
log-level: warning
ipv6: false
""" + CL_DNS + """proxies:
  - name: "%s家宽网关"
    type: ss
    server: %s
    port: %d
    cipher: chacha20-ietf-poly1305
    password: "%s"
    udp: false
proxy-groups:
  - name: "节点选择"
    type: select
    proxies: ["%s家宽网关", DIRECT]
rules:
  - MATCH,节点选择
""" % (label, PUBLIC_HOST, wire[SS_PORT], ss_pw, label)
    write_private_file(os.path.join(DIR, "client.yaml"), auto)
    for country in COUNTRIES:
        if country not in pin_pws:
            continue
        pinned = auto.replace("%s家宽网关" % label, "%s家宽钉死" % country)
        if not wire[PIN_PORTS[country]]:continue
        pinned = pinned.replace("port: %d" % wire[SS_PORT],
                                "port: %d" % wire[PIN_PORTS[country]])
        pinned = pinned.replace('password: "%s"' % ss_pw,
                                'password: "%s"' % pin_pws[country])
        write_private_file(os.path.join(DIR, "client-pinned-%s.yaml"
                                        % country.lower()), pinned)
        if country == COUNTRIES[0]:
            # legacy filename keeps pointing at the first country's pin
            write_private_file(os.path.join(DIR, "client-pinned.yaml"),
                               pinned)
    if ur_pw:
        ur_client = auto.replace("%s家宽网关" % label, "UR兜底出口")
        ur_client = ur_client.replace("port: %d" % SS_PORT,
                                      "port: %d" % UR_PORT)
        ur_client = ur_client.replace('password: "%s"' % ss_pw,
                                      'password: "%s"' % ur_pw)
        write_private_file(os.path.join(DIR, "client-ur.yaml"), ur_client)
    if PUBLIC_HOST == "YOUR_SERVER_ADDRESS":
        log("WARN: --public-host not set; client files carry the "
            "YOUR_SERVER_ADDRESS placeholder -- set it before handing "
            "the client files/links to the user")


# ---------------- production-path check (for pin candidates) ----------------

def _exit_ok(ip, country):
    """True if ip is a non-hosting exit in the target country."""
    try:
        import urllib.request
        req = urllib.request.Request(
            bc.ip_api_url("/json/%s?fields=status,countryCode,hosting" % ip))
        with urllib.request.urlopen(req, timeout=10) as resp:
            d = json.loads(resp.read().decode("utf-8", errors="replace"))
        return (d.get("status") == "success"
                and d.get("countryCode") == country
                and d.get("hosting") is False)
    except Exception:
        return False


def mihomo_path_test(r, country, observed=None):
    """Verify a node carries traffic through Mihomo's own OpenVPN stack
    (the production path), via a throwaway Mihomo instance on loopback.
    Pass if the exit IP seen through the tunnel is the node's own IP,
    or (issue #1) a different residential IP in the target country:
    some volunteers' egress differs from the listed IP (same ISP,
    hosting=false) and strict equality false-kills good nodes.
    The instance is killed via its Popen handle -- never by name."""
    block = proxy_block(node_name(r, country), r)
    if not block:
        return False
    # OS-assigned free port: a fixed 18000+pid%400 window collides with
    # leftover test instances / parallel harvests and fails silently.
    import socket
    with socket.socket() as _s:
        _s.bind(("127.0.0.1", 0))
        port = _s.getsockname()[1]
    d = tempfile.mkdtemp(prefix="gwtest-")
    cfg = os.path.join(d, "c.yaml")
    text = ("mixed-port: %d\nallow-lan: false\nmode: rule\n"
            "log-level: warning\nipv6: false\n\nproxies:\n%s\n\n"
            "proxy-groups:\n  - name: g\n    type: select\n"
            "    proxies: [\"%s\"]\nrules:\n  - MATCH,g\n"
            % (port, block, node_name(r, country)))
    with open(cfg, "w") as f:
        f.write(text)
    proc = subprocess.Popen([MIHOMO, "-d", d, "-f", cfg],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        time.sleep(2)
        for _ in range(1):
            try:
                # HTTPS on purpose: the request travels through the
                # candidate node itself, and a plain-HTTP echo service
                # could be spoofed by that node to fake its exit IP.
                import re,ipaddress
                out = subprocess.run(
                    ["curl","-fsS","--noproxy","","--max-time",str(TEST_TIMEOUT),"-x",
                     "http://127.0.0.1:%d" % port,"https://1.1.1.1/cdn-cgi/trace"],
                    capture_output=True, text=True, timeout=30)
                trace=dict(re.findall(r"^(loc|ip)=([A-Z0-9.]+)$",out.stdout,re.M))
                seen=trace.get("ip","")
                if out.returncode or trace.get("loc")!=country or not ipaddress.IPv4Address(seen).is_global or seen==PUBLIC_HOST:
                    return False
                if observed is not None:observed[r["IP"]]=seen
                return seen==r["IP"] or _exit_ok(seen,country)
            except Exception:
                pass
        return False
    finally:
        try:
            proc.kill()
            proc.wait(timeout=4)
        except Exception:
            pass
        shutil.rmtree(d, ignore_errors=True)


# ---------------- activation with rollback ----------------


def _systemctl_restart():
    """Restart with a hard timeout: a wedged systemd must not hang the
    cron harvest forever (the next run would pile up behind it)."""
    try:
        return subprocess.run(["systemctl", "restart", SERVICE], timeout=30).returncode == 0
    except Exception as e:
        log("WARN: systemctl restart failed/timed out: %s" % e)
        return False

def _atomic_copy_private(src, dst):
    """Copy src onto dst atomically (same-dir temp + os.replace) at
    mode 0600 -- configs carry listener passwords, and a copy killed
    mid-way must never leave a truncated active config."""
    with open(src, "rb") as fsrc:
        data = fsrc.read()
    _atomic_private_write(dst, data)


def activate():
    try:
        r = subprocess.run([MIHOMO, "-t", "-d", DIR, "-f", NEWCFG],
                           capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        log("FAIL: config validation timed out")
        return False
    except OSError as e:
        log("FAIL: cannot run mihomo for validation (%s); keeping old config" % e)
        return False
    if r.returncode != 0:
        log("FAIL: mihomo -t rejected new config; keeping old config. %s"
            % (r.stdout + r.stderr).strip()[:300])
        return False
    had_config = os.path.exists(CONFIG)
    if had_config:
        try:
            _atomic_copy_private(CONFIG, CONFIG + ".bak")
        except OSError as e:
            log("FAIL: cannot back up current config (%s); not swapping" % e)
            return False
    os.replace(NEWCFG, CONFIG)
    try:
        os.chmod(CONFIG, 0o600)
    except OSError:
        pass
    if NO_RESTART:
        log("OK: config validated and swapped (restart skipped by "
            "--no-restart; restart your supervisor yourself)")
        return True
    restarted = _systemctl_restart()
    time.sleep(3)
    try:
        active = subprocess.run(["systemctl", "is-active", "--quiet",
                                 SERVICE], timeout=30).returncode == 0
    except Exception:
        active = False
    if restarted and active:
        log("OK: config refreshed, service active")
        return True
    log("FAIL: restart or active check failed; rolling back")
    if had_config:
        try:
            _atomic_copy_private(CONFIG + ".bak", CONFIG)
        except OSError as e:
            log("FAIL: rollback could not restore old config (%s); "
                "new config left in place, service state unverified" % e)
            return False
        if not _systemctl_restart():
            log("FAIL: restored config but rollback restart failed")
        else:
            try:
                back = subprocess.run(["systemctl", "is-active", "--quiet",
                                       SERVICE], timeout=30).returncode == 0
            except Exception:
                back = False
            log("rollback restart %s" % ("active" if back else
                                         "done but service not active"))
    else:
        # First install: no old config to restore. Move the failed new
        # config back to the pending slot so a later manual service
        # start does not pick up a config that never came up cleanly.
        try:
            os.replace(CONFIG, NEWCFG)
            log("FAIL: first-install activation failed; new config moved "
                "back to %s, no active config left behind" % NEWCFG)
        except OSError as e:
            log("FAIL: could not move failed first-install config back (%s)" % e)
    return False


# ---------------- main harvest ----------------

def harvest_country(raw, country, state):
    """One country's harvest: (blocks, names, pin_name, stats) or None."""
    nodes_state = state.setdefault("nodes", {})
    rows = bc.parse_rows(raw, country) if raw else []
    fresh={x[3]['IP'] for x in rows}
    cached=history_cache.candidates(DIR,country,fresh)
    if cached:
        rows.extend(cached)
        log("Retesting %d cached candidates [%s]"%(len(cached),country))
    cand = [x for x in rows
            if not x[3]["HostName"].startswith("public-vpn")]
    cand_rows = {x[3]["IP"]: x for x in cand}
    log("candidates: %d %s non-public nodes (of %d total)"
        % (len(cand), country, len(rows)))
    if not cand:
        log("ERROR: %s no candidates" % country)
        return None

    verdicts, degraded, _ = bc.ip_check([r["IP"] for (_, _, _, r) in cand])
    if degraded:
        log("WARN: ip_check degraded (some verdicts unknown)")

    observed = {}
    timings = {}
    def _test(item):
        (_, _, _, r) = item
        try:
            start=time.monotonic()
            passed=mihomo_path_test(r,country,observed)
            timings[r["IP"]]=round(time.monotonic()-start,3)
            return r["IP"], (True, "ok") if passed else (False, "path")
        except Exception as e:
            return r["IP"], (False, "exception: %s" % e)

    results = {}
    with ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
        for ip, verdict in ex.map(_test, cand):
            results[ip] = verdict

    now = time.time()
    alive_ips = []
    dead_reasons = {}
    for (_, _, _, r) in cand:
        ip = r["IP"]
        alive, reason = results[ip]
        ent = nodes_state.setdefault(
            ip, {"hostname": r["HostName"], "first_seen": now,
                 "last_seen": now, "last_alive": None, "alive_count": 0,
                 "last_result": ""})
        ent["hostname"] = r["HostName"]
        ent["country"] = country
        ent["last_seen"] = now
        old=ent.get("recent",[1]*min(3,ent.get("alive_count",0)))
        ent["recent"]=(old+[int(alive)])[-12:]
        if alive and ip in timings:
            ent["path_s"]=round(ent.get("path_s",timings[ip])*0.6+timings[ip]*0.4,3)
        ent["last_result"] = "alive" if alive else "dead:" + reason
        if alive:
            ent["last_alive"] = now
            ent["alive_count"] = int(ent.get("alive_count", 0)) + 1
            alive_ips.append(ip)
        else:
            key = reason.split(":")[0]
            dead_reasons[key] = dead_reasons.get(key, 0) + 1
    log("tested alive: %d/%d; dead reasons: %s"
        % (len(alive_ips), len(cand),
           json.dumps(dead_reasons, ensure_ascii=False)))

    def _admit_key(item):
        (_, _, _, r) = item
        v = verdicts.get(r["IP"])
        tier = 0 if (v and not v["proxy"]) else 1
        stat=nodes_state.get(r["IP"],{})
        recent=stat.get("recent",[1])
        score=(sum(recent)+1)/(len(recent)+2)
        return (-score, tier, round(stat.get("path_s",15)*3), -item[0])

    # Known-good (alive + hosting=false) is the only pin-eligible tier.
    # Unclassified candidates are counted but never used as backups.
    admitted = [x for x in cand
                if results[x[3]["IP"]][0]
                and verdicts.get(x[3]["IP"])
                and not verdicts[x[3]["IP"]]["hosting"]]
    # A cache hit never bypasses the live probe or the reputation check.
    admitted.sort(key=lambda x:(x[3]['IP'] not in fresh,_admit_key(x)))
    seen_exits=set()
    distinct=[]
    for item in admitted:
        ip=item[3]["IP"]
        if observed.get(ip) and observed[ip] not in seen_exits:
            seen_exits.add(observed[ip])
            distinct.append(item)
    admitted=distinct
    count=history_cache.remember(DIR,country,admitted,nodes_state,fresh)
    log("Stable cache [%s] %d. Distinct eligible exits %d"%(country,count,len(admitted)))
    unknown_alive = [x for x in cand
                     if results[x[3]["IP"]][0]
                     and not verdicts.get(x[3]["IP"])]
    unknown_alive.sort(key=_admit_key)
    ip_pass = sum(1 for x in cand
                  if verdicts.get(x[3]["IP"])
                  and not verdicts[x[3]["IP"]]["hosting"])
    log("ip-pass (hosting=false): %d; admitted (alive+pass): %d; "
        "unknown-verdict alive (excluded): %d"
        % (ip_pass, len(admitted), len(unknown_alive)))

    # --- pinned target: switch ONLY when dead/delisted ---
    pinned = state.get("pinned_by_country", {}).get(country)
    switch_reason = None
    if pinned:
        pip = pinned["ip"]
        if pip not in cand_rows:
            switch_reason = "delisted"
        elif not results[pip][0]:
            switch_reason = results[pip][1]
        elif pip not in {x[3]["IP"] for x in admitted}:
            switch_reason = "no longer admitted"
    else:
        switch_reason = "initial"

    pin_cands, seen_ips = [], set()
    if pinned and switch_reason is None:
        pin_cands.append(cand_rows[pinned["ip"]])
        seen_ips.add(pinned["ip"])
    for x in admitted:
        if x[3]["IP"] not in seen_ips:
            pin_cands.append(x)
            seen_ips.add(x[3]["IP"])
    if not pin_cands:
        log("ERROR: %s zero admitted candidates" % country)
        return None

    chosen_pin = None
    for item in pin_cands[:4]:
        ok_gw = mihomo_path_test(item[3], country)
        log("pin gw-path test [%s] %s (%s): %s"
            % (country, item[3]["HostName"], item[3]["IP"],
               "PASS" if ok_gw else "FAIL"))
        if ok_gw:
            chosen_pin = item
            break
    if chosen_pin is None:
        log("ERROR: no candidate passed the gw-path test")
        return None
    if pinned and switch_reason is None \
            and chosen_pin[3]["IP"] == pinned["ip"]:
        pin_row = chosen_pin
        pinned.update(hostname=pin_row[3]["HostName"], name=node_name(pin_row[3], country))
        log("pinned kept [%s]: %s (%s, alive_count=%d)"
            % (country, pinned["ip"], pinned["hostname"],
               int(nodes_state.get(pinned["ip"], {}).get("alive_count", 0))))
    else:
        if switch_reason is None:
            switch_reason = "gw-path-failed"
        old_ip = pinned["ip"] if pinned else "none"
        cr = chosen_pin[3]
        pinned = {"ip": cr["IP"], "hostname": cr["HostName"],
                  "name": node_name(cr, country), "since": now}
        state.setdefault("pinned_by_country", {})[country] = pinned
        log("PINNED SWITCH [%s]: %s -> %s, reason: %s"
            % (country, old_ip, cr["IP"], switch_reason))
        pin_row = chosen_pin

    # Select up to 18 verified candidates, retaining the preferred name for rendering.
    preferred = admitted[:18]
    pref_ips = {x[3]["IP"] for x in preferred}
    if pin_row is not None and pin_row[3]["IP"] not in pref_ips:
        preferred.append(pin_row)
        log("pinned node appended to preferred proxies (slot guarantee)")

    blocks, pool_names = [], []
    for item in preferred:
        r = item[3]
        b = proxy_block(node_name(r, country), r)
        if b:
            blocks.append(b)
            pool_names.append(node_name(r, country))
    if not blocks:
        log("ERROR: %s preferred pool rendered empty" % country)
        return None
    if pinned["name"] not in pool_names:
        log("ERROR: %s pinned node did not render into the pool" % country)
        return None
    stats = {"candidates": len(cand), "alive": len(alive_ips),
             "ip_pass": ip_pass, "admitted": len(admitted),
             "unknown_demoted": sum(1 for x in preferred
                                    if not verdicts.get(x[3]["IP"])),
             "pool": len(pool_names), "pinned": pinned["ip"]}
    return blocks, pool_names, pinned["name"], stats



def run(args):
    log("harvest start (countries=%s)" % ",".join(COUNTRIES))
    state = load_state()
    # migrate legacy single pin (pre-v0.4 state) into per-country map
    legacy = state.get("pinned")
    if legacy and not state.get("pinned_by_country"):
        cc = str(legacy.get("name", "JP")).split("-")[0].upper()
        if cc not in COUNTRIES:
            cc = COUNTRIES[0]
        state["pinned_by_country"] = {cc: legacy}
        log("migrated legacy pinned %s -> pinned_by_country[%s]"
            % (legacy.get("ip"), cc))
    # Snapshot pin state: if activation fails the old config keeps
    # running, so the recorded pins must stay the old ones too.
    import copy
    pins_snapshot = copy.deepcopy(state.get("pinned_by_country"))
    legacy_snapshot = copy.deepcopy(state.get("pinned"))
    try:
        raw=bc.fetch_csv_text(None)
    except (SystemExit,OSError,ValueError):
        raw=None
        log("Feed unavailable. Revalidating stable cache only")
    pref_by_country, pins, all_stats = {}, {}, {}
    for country in COUNTRIES:
        got = harvest_country(raw, country, state)
        if got is None:
            log("WARN: country %s produced no pool this round" % country)
            continue
        blocks, names, pin_name, stats = got
        pref_by_country[country] = (blocks, names)
        pins[country] = pin_name
        all_stats[country] = stats
    # Quarantine a bad country's harvest. Keep its last pool only while
    # live probes and fallback still operate, never borrow a foreign exit.
    if pref_by_country and os.path.isfile(CONFIG):
        import re
        old=open(CONFIG,encoding="utf8").read().partition("\nproxies:\n")[2].partition("\nproxy-groups:\n")[0]
        for cc in COUNTRIES:
            if len(pref_by_country.get(cc,([],[]))[1])>=2:continue
            blocks=[b.rstrip() for b in re.split(r'(?=^  - name: ")',old,flags=re.M) if b.startswith('  - name: "'+cc+'-')]
            names=[b.split('"')[1] for b in blocks]
            if len(names)>=2:
                pref_by_country[cc]=(blocks,names)
                pins[cc]=names[0]
                all_stats.pop(cc,None)
                log("Holding previous %s pool, insufficient new candidates"%cc)
    if not pref_by_country:
        log("ERROR: no country produced a pool; keeping previous config")
        return 1
    if len(pref_by_country) < len(COUNTRIES):
        log("WARN: partial harvest, pools for %s only"
            % ",".join(pref_by_country))

    if len(pins) != len(COUNTRIES) or any(len(x[1])<2 for x in pref_by_country.values()):
        log("Incomplete refresh, keeping last valid config")
        return 1
    # Only use independently tested JP/KR candidates, with no unverified backup tier.
    backup_blocks, backup_names = [], []
    # --- passwords, config, client files ---
    ss_pw = get_password(os.path.join(DIR, "sspass.txt"),
                         args.ss_password, "gateway")
    pin_pws = {}
    for country in pins:
        # first country keeps the legacy password file so existing
        # clients keep working across the v0.4 upgrade
        fname = ("sspass-pinned.txt" if country == COUNTRIES[0]
                 else "sspass-pinned-%s.txt" % country.lower())
        explicit = args.pin_password if country == COUNTRIES[0] else None
        pin_pws[country] = get_password(os.path.join(DIR, fname),
                                        explicit, "pinned-%s" % country)
    ur_block = ur_pw = None
    if UR_URL:
        status, detail = bc.check_ur_exit(UR_URL)
        log("UR exit check: %s (%s)" % (status, detail))
        if status == "hosting":
            log("WARN: UR exit on hosting network this round; "
                "dropping UR fallback, pools + REJECT only")
        else:
            ur_block = bc.ur_proxy_block(UR_URL)
            ur_pw = get_password(os.path.join(DIR, "sspass-ur.txt"),
                                 None, "ur")
    text = build_gateway_config(pref_by_country, backup_blocks,
                                backup_names, pins, ss_pw, pin_pws,
                                ur_block, ur_pw)
    from regional import regional
    text = regional(text)
    write_private_file(NEWCFG, text, encoding="utf-8")
    ok = activate()
    publish_failed = False
    if ok:
        # Publish client files + explicit passwords only once the new
        # config is actually live; on failure the running config, the
        # client files, the password files and the pin state all stay
        # at the previous generation.
        try:
            if args.ss_password:
                save_explicit_password(os.path.join(DIR, "sspass.txt"),
                                       args.ss_password)
            if args.pin_password and COUNTRIES[0] in pin_pws:
                save_explicit_password(
                    os.path.join(DIR, "sspass-pinned.txt"),
                    args.pin_password)
            write_client_files(ss_pw, pin_pws, ur_pw)
            log("client entries written to %s" % DIR)
        except OSError as e:
            log("FAIL: config activated but publishing client files "
                "failed (%s); client files may be stale" % e)
            publish_failed = True
    if not ok:
        if pins_snapshot is None:
            state.pop("pinned_by_country", None)
        else:
            state["pinned_by_country"] = pins_snapshot
        state["pinned"] = legacy_snapshot
    else:
        # keep legacy "pinned" pointing at first country's pin
        first_pin = state.get("pinned_by_country", {}).get(COUNTRIES[0])
        if first_pin:
            state["pinned"] = first_pin
    save_state(state)
    for country, stats in all_stats.items():
        log("pool[%s]: %s" % (country,
                              ", ".join(pref_by_country[country][1])))
        log("harvest done[%(country)s]: candidates=%(candidates)d alive=%(alive)d "
            "ip_pass=%(ip_pass)d admitted=%(admitted)d unknown_demoted=%(unknown_demoted)d pool=%(pool)d "
            "pinned=%(pinned)s" % dict(stats, country=country))
    log("harvest done: countries=%s activated=%s"
        % (",".join(all_stats), ok))
    return 0 if (ok and not publish_failed) else 1


def main():
    global DIR, STATE_PATH, LOG_PATH, CONFIG, NEWCFG, STD_POOL
    global MIHOMO, SERVICE, COUNTRIES, TOP_N, CONCURRENCY, TEST_TIMEOUT
    global SS_PORT, PIN_PORT, PIN_PORTS, PUBLIC_HOST, NO_RESTART
    global UR_URL, UR_PORT
    ap = argparse.ArgumentParser(
        description="Harvest-tested VPN Gate pool builder for a Mihomo "
                    "gateway (see ../SKILL.md).")
    ap.add_argument("--dir", default=os.environ.get(
        "VPNGATE_GW_DIR", os.path.join(os.getcwd(), "vpngate-gw")),
        help="gateway working dir (config, state, logs, passwords) "
             "(default: $VPNGATE_GW_DIR or ./vpngate-gw)")
    ap.add_argument("--country", default="JP,KR",
                    help="country code(s), comma-separated (default: JP,KR "
                         "dual pool; RU/TH thin spare pools; single code = "
                         "legacy single pool)")
    ap.add_argument("--mihomo", default="mihomo",
                    help="path to the Mihomo binary, >= 1.19.34 "
                         "(default: mihomo on PATH)")
    ap.add_argument("--service", default="vpngate-gw",
                    help="systemd unit restarted after a config swap "
                         "(default: vpngate-gw)")
    ap.add_argument("--no-restart", action="store_true",
                    help="validate and swap the config but do not restart "
                         "anything (non-systemd setups)")
    ap.add_argument("--ss-port", type=int, default=443,
                    help="auto-pool Shadowsocks listener port (default: 443)")
    ap.add_argument("--pin-port", type=int, default=2053,
                    help="first pinned-entry listener port; further "
                         "countries take consecutive ports (default: 2053, "
                         "so JP=2053 KR=2054)")
    ap.add_argument("--pin-ports", default=None,
                    help="explicit pinned ports, comma-separated, one per "
                         "country in --country order (overrides --pin-port)")
    ap.add_argument("--ss-password", default=None,
                    help="auto-pool listener password (default: read "
                         "<dir>/sspass.txt, else generate + print once)")
    ap.add_argument("--pin-password", default=None,
                    help="first-country pinned listener password (default: read "
                         "<dir>/sspass-pinned.txt, else generate + print once; "
                         "other countries use sspass-pinned-<cc>.txt)")
    ap.add_argument("--public-host", default="YOUR_SERVER_ADDRESS",
                    help="gateway public IP/domain written into the client "
                         "files and ss:// links")
    ap.add_argument("--ur-proxy-file", default=None,
                    help="file holding the optional URnetwork hosted-proxy "
                         "URL (default: <dir>/ur-proxy.txt if present, "
                         "keep mode 0600; or $VPNGATE_UR_PROXY)")
    ap.add_argument("--ur-port", type=int, default=2055,
                    help="UR-entry listener port when UR is configured "
                         "(default: 2055)")
    ap.add_argument("--no-ur", action="store_true",
                    help="ignore any UR proxy config (env/file)")
    ap.add_argument("--top-n", type=int, default=8,
                    help="preferred pool size per country (default: 8)")
    ap.add_argument("--concurrency", type=int, default=4,
                    help="parallel OpenVPN tests (default: 4)")
    ap.add_argument("--test-timeout", type=int, default=25,
                    help="per-node OpenVPN test timeout, seconds (default: 25)")
    args = ap.parse_args()
    if args.top_n < 1:
        ap.error("--top-n must be >= 1")
    if not 1 <= args.concurrency <= 64:
        ap.error("--concurrency must be in 1..64")
    if not 1 <= args.test_timeout <= 600:
        ap.error("--test-timeout must be in 1..600")

    DIR = os.path.abspath(args.dir)
    os.makedirs(DIR, exist_ok=True)
    STATE_PATH = os.path.join(DIR, "harvest_state.json")
    LOG_PATH = os.path.join(DIR, "harvest.log")
    CONFIG = os.path.join(DIR, "config.yaml")
    NEWCFG = os.path.join(DIR, "config.new.yaml")
    STD_POOL = os.path.join(DIR, "pool.std.yaml")
    MIHOMO = args.mihomo
    SERVICE = args.service
    COUNTRIES = bc.parse_countries(args.country)
    if not COUNTRIES:
        log("ERROR: no country given")
        return 1
    TOP_N = args.top_n
    CONCURRENCY = args.concurrency
    TEST_TIMEOUT = args.test_timeout
    SS_PORT = args.ss_port
    PIN_PORT = args.pin_port
    if args.pin_ports:
        try:
            ports = [int(value) for value in args.pin_ports.split(",")]
        except ValueError:
            ap.error("--pin-ports requires comma-separated integers")
        if len(ports) != len(COUNTRIES):
            log("ERROR: --pin-ports needs one port per country (%d)"
                % len(COUNTRIES))
            return 1
    else:
        ports = [PIN_PORT + i for i in range(len(COUNTRIES))]
    PIN_PORTS = dict(zip(COUNTRIES, ports))
    UR_PORT = args.ur_port
    UR_URL = None if args.no_ur else bc.load_ur_proxy(
        None, args.ur_proxy_file, os.path.join(DIR, "ur-proxy.txt"))
    if UR_URL:
        try:
            bc.parse_ur_proxy(UR_URL)
        except ValueError as e:
            log("ERROR: %s" % e)
            return 1
        log("UR fallback configured (entry port %d)" % UR_PORT)
    all_ports = ports + [SS_PORT] + ([UR_PORT] if UR_URL else [])
    if any(port < 1 or port > 65535 or port == 7890 for port in all_ports):
        ap.error("listener ports must be in 1..65535 and distinct from mixed-port 7890")
    if len(set(all_ports)) != len(all_ports):
        log("ERROR: listener ports collide (ss=%d pins=%s ur=%s)"
            % (SS_PORT, ports, UR_PORT if UR_URL else "-"))
        return 1
    PUBLIC_HOST = args.public_host
    NO_RESTART = args.no_restart

    return run(args)


if __name__ == "__main__":
    sys.exit(main())
