import re,json,ports,time
from pathlib import Path
def regional(text):
    header,rest=text.split('\nproxies:\n',1)
    proxies,rest=rest.split('\nproxy-groups:\n',1)
    groups,listeners=rest.split('\nlisteners:\n',1)
    header=header.replace('https://8.8.8.8/dns-query#自动切换','https://8.8.8.8/dns-query#KR-Pool').replace('https://1.1.1.1/dns-query#自动切换','https://1.1.1.1/dns-query#JP-Pool')
    if '#自动切换' in header or '#JP-Pool' not in header or '#KR-Pool' not in header:
        raise ValueError('invalid DNS routing')
    mapping=ports.load()
    header=header.replace('mixed-port: 7890','mixed-port: '+str(mapping[7890])).replace('127.0.0.1:1053','127.0.0.1:'+str(mapping[1053]))
    pools={}
    auto=[]
    root=Path('/var/lib/vpngate-gw')
    extra=json.loads((root/'extra.json').read_text())
    old=(root/'config.yaml').read_text() if (root/'config.yaml').exists() else ''
    # Keep successful slots sticky, rotate the primary for repeatedly broken slots.
    try:
        health=json.loads((root/'health.json').read_text())
        degraded={int(k) for k,h in health['history'].items()
                  if (h[-2:]==[None,None] or h[-4:].count(None)>=2 or int(k) in health.get('duplicates',[])) and abs(time.time()-health['time'])<600}
    except (ValueError,OSError,KeyError,TypeError):
        degraded=set()
    for cc in ('JP','KR'):
        block=groups.split('  - name: "优选-'+cc+'"\n',1)[1].split('\n  - name:',1)[0]
        names=list(dict.fromkeys(re.findall(r'^      - "([A-Za-z0-9._-]+)"$',block,re.M)))[:18]
        if len(names)<2 or any(not n.startswith(cc+'-') for n in names):
            raise ValueError('too few tested candidates for '+cc)
        # Preserve working assignments across harvests, including the auto slot.
        keys=[cc+'-Pool', 'Auto-Pool']+[cc+'-'+str(i) for i in range(1,8)]
        slots=[2053 if cc=='JP' else 2054,443]+[(21400 if cc=='JP' else 21500)+i for i in range(1,8)]
        avoid={}
        prim={}
        remaining=names.copy()
        for k in keys[:min(9,len(names)-1)]:
            prior=old.partition('\nproxy-groups:\n')[2].partition('  - name: "'+k+'"\n')[2].split('\n  - name:',1)[0]
            picks=re.findall(r'^      - "('+cc+r'-[A-Za-z0-9._-]+)"$',prior,re.M)
            if picks and mapping[slots[keys.index(k)]] in degraded:
                avoid[k]=picks[0]
                continue
            if picks and picks[0] in remaining:
                prim[k]=picks[0]
                remaining.remove(picks[0])
        # Use verified standbys before recycling any suspect primary.
        remaining.sort(key=lambda name:name in avoid.values())
        for k in keys[:min(9,len(names)-1)]:
            if k not in prim:
                prim[k]=remaining.pop(1 if len(remaining)>1 and remaining[0]==avoid.get(k) else 0)
        for i,k in enumerate(keys):
            n=prim.get(k,names[i%len(names)])
            spares=remaining[i%len(remaining):]+remaining[:i%len(remaining)]
            others=list(dict.fromkeys([n]+spares+names))
            others[1:]=sorted(others[1:],key=lambda name:name in avoid.values())
            if k=='Auto-Pool':auto.append(others[:2])
            else:pools[k]=others[:3]
        listeners=listeners.replace('proxy: "钉死-'+cc+'"','proxy: "'+cc+'-Pool"')
    pools['Auto-Pool']=[auto[0][0],auto[1][0],auto[0][1],auto[1][1]]
    listeners=listeners.replace('proxy: "自动切换"','proxy: "Auto-Pool"')
    assert re.findall(r'^    proxy: "([^"]+)"',listeners,re.M)==['Auto-Pool','JP-Pool','KR-Pool']
    for row in extra:
        key=row['cc']+'-'+str(row['i'])
        assert key in pools and re.fullmatch('[A-Za-z0-9_-]{32}',row['password'])
        listeners+=f'''  - name: "gw-{key}"
    type: shadowsocks
    port: {row["port"]}
    cipher: chacha20-ietf-poly1305
    password: "{row["password"]}"
    udp: false
    proxy: "{key}"
'''
    listeners=re.sub(r'^    port: (\d+)$',lambda m:'    port: '+str(mapping[int(m[1])]),listeners,flags=re.M)
    listeners=''.join(b for b in re.split(r'(?=^  - name: ")',listeners,flags=re.M) if not re.search(r'^    port: 0$',b,re.M))
    assert sorted(map(int,re.findall(r'^    port: (\d+)$',listeners,re.M)))==sorted(mapping[k] for k in ports.PUBLIC if mapping[k])
    for k,ns in pools.items():
        if k!='Auto-Pool' and any(not n.startswith(k[:2]+'-') for n in ns):raise ValueError('cross-country fallback denied')
    allnames={n for members in pools.values() for n in members}
    blocks={b.split('"',2)[1]:b.rstrip() for b in re.split(r'(?=^  - name: ")',proxies,flags=re.M) if b.strip()}
    picked='\n'.join(blocks[n] for n in sorted(allnames))
    assert len(allnames)==picked.count('    type: openvpn') and len(pools)==17
    assert len(set(re.findall(r'^    server: (.+)$',picked,re.M)))==len(allnames)
    rendered=[]
    for j,(group,nodes) in enumerate(pools.items()):
        seconds=24+j
        rendered.append(f'''  - name: "{group}"
    type: fallback
    url: "https://1.1.1.1/cdn-cgi/trace"
    expected-status: 200-399
    interval: {seconds}
    timeout: 5000
    max-failed-times: 1
    lazy: false
    proxies:
'''+''.join('      - "'+n+'"\n' for n in nodes)+'      - REJECT')
    return header+'\nproxies:\n'+picked+'\n\nproxy-groups:\n'+'\n'.join(rendered)+'\n\nrules:\n  - MATCH,Auto-Pool\n\nlisteners:\n'+listeners
