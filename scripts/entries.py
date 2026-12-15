import json,re,ports
def entries(read):
    items=[]
    for n,p,k,c in [('日韩自动',443,'auto',''),('日本 JP',2053,'jp','JP'),('韩国 KR',2054,'kr','KR')]:
        items.append((n,p,read(k),c))
    for x in json.loads(read('extra')):
        cc=x['cc']
        assert cc in ('JP','KR') and x['i'] in range(1,8)
        assert x['port']==(21400 if cc=='JP' else 21500)+x['i']
        country='日本' if cc=='JP' else '韩国'
        items.append((f'{country} {cc} {x["i"]:02d}',x['port'],x['password'],cc))
    assert len(items)==len({p for n,p,k,c in items})==17
    assert all(re.fullmatch('[A-Za-z0-9_-]{20,}',k) for n,p,k,c in items)
    m=ports.load()
    return [(n,m[p],k,c) for n,p,k,c in items if m[p]]
