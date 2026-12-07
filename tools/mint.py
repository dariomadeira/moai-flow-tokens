import re, ssl, socket, base64, json, time, urllib.request, concurrent.futures

UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36"
HOST="cdn.cvattv.com.ar"
SEED="/live/c6eds/TelefeHD/SA_Live_dash_enc/TelefeHD.mpd"
REDIRECTORS=["201.235.66.114","201.235.66.122","201.235.66.115","201.235.66.123"]

def getlist(u):
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=25)
        return r.read().decode('utf-8','replace')
    except Exception as e:
        print("list err",u,str(e)[:50],flush=True); return ""

raw = getlist("https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/countries/AR/data.txt") + "\n" + \
      getlist("https://api.proxyscrape.com/v2/?request=getproxies&protocol=http&country=AR&timeout=10000") + "\n" + \
      getlist("https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks5&country=AR&timeout=10000") + "\n" + \
      getlist("https://api.proxyscrape.com/v2/?request=getproxies&protocol=socks4&country=AR&timeout=10000")
items=[]
for line in raw.splitlines():
    line=line.strip()
    m=re.match(r'^(?:(https?|socks4|socks5)://)?(\d+\.\d+\.\d+\.\d+):(\d+)$',line)
    if m: items.append((m.group(1) or 'http',m.group(2),int(m.group(3))))
items=list(dict.fromkeys(items))
print("proxies",len(items),flush=True)

def socks4(ph,pp,ip,dport,t=7):
    s=socket.create_connection((ph,pp),t); s.settimeout(t)
    s.sendall(b'\x04\x01'+dport.to_bytes(2,'big')+socket.inet_aton(ip)+b'\x00')
    r=s.recv(8)
    if len(r)<2 or r[1]!=90: s.close(); raise Exception('s4')
    return s
def socks5(ph,pp,ip,dport,t=7):
    s=socket.create_connection((ph,pp),t); s.settimeout(t)
    s.sendall(b'\x05\x01\x00')
    if s.recv(2)!=b'\x05\x00': s.close(); raise Exception('s5a')
    s.sendall(b'\x05\x01\x00\x01'+socket.inet_aton(ip)+dport.to_bytes(2,'big'))
    rep=s.recv(4)
    if len(rep)<2 or rep[1]!=0: s.close(); raise Exception('s5c')
    if rep[3]==1: s.recv(6)
    elif rep[3]==3:
        ln=s.recv(1)[0]; s.recv(ln+2)
    elif rep[3]==4: s.recv(18)
    return s
def connect(proto,ph,pp,ip,dport,t=7):
    if proto=='socks4': return socks4(ph,pp,ip,dport,t)
    if proto=='socks5': return socks5(ph,pp,ip,dport,t)
    s=socket.create_connection((ph,pp),t); s.settimeout(t)
    s.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n"%(ip,dport,ip,dport)).encode())
    resp=b''
    while b'\r\n\r\n' not in resp:
        c=s.recv(4096)
        if not c: break
        resp+=c
    if b' 200' not in resp.split(b'\r\n')[0]: s.close(); raise Exception('http')
    return s

def dec(loc):
    m=re.search(r'/tok_([^/]+)',loc or '')
    if not m: return None
    p=m.group(1).split('.')
    try: return json.loads(base64.urlsafe_b64decode(p[1]+'='*(-len(p[1])%4)))
    except: return None

def mint(proto,ph,pp,ip):
    try:
        s=connect(proto,ph,pp,ip,443)
        ctx=ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
        ss=ctx.wrap_socket(s,server_hostname=HOST)
        ss.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: %s\r\nConnection: close\r\n\r\n"%(SEED,HOST,UA)).encode())
        data=b''
        while b'\r\n\r\n' not in data:
            c=ss.recv(4096)
            if not c: break
            data+=c
        ss.close()
        head=data.split(b'\r\n\r\n')[0].decode('latin1')
        for l in head.split('\r\n'):
            if l.lower().startswith('location:'):
                loc=l.split(':',1)[1].strip()
                if 'tok_' in loc: return loc
        return None
    except Exception:
        return None

def work(p):
    proto,ph,pp=p
    for ip in REDIRECTORS:
        loc=mint(proto,ph,pp,ip)
        if not loc: continue
        info=dec(loc)
        if not info: continue
        return {"host":re.match(r'https?://([^/:]+)',loc).group(1),
                "tok":re.search(r'(tok_[^/]+)',loc).group(1),
                "exp":int(info.get('exp') or 0),
                "sip":info.get('sip'),"redirector":ip,
                "proxy":ph+":"+str(pp)}
    return None

# Solo entrypoints de CDN que sirven token: flow-cdn-gcp y el pool qwilt.
# Los nodos edge-* entregan el 302 pero después no reproducen el MPD.
GOOD = lambda h: h == "flow-cdn-gcp.app.flow.com.ar" or h.endswith(".qwilted-cds.cqloud.com")

out=[]; seen=set()
with concurrent.futures.ThreadPoolExecutor(max_workers=60) as ex:
    for r in ex.map(work,items):
        if not r: continue
        if not GOOD(r['host']): continue
        if r['sip'] in seen: continue
        seen.add(r['sip']); out.append(r)
        print("MINT",r['sip'],r['redirector'],r['host'],flush=True)
        if len(out)>=14: break

print("total",len(out),flush=True)
doc={"updated":int(time.time()),"tokens":out}
json.dump(doc,open("tokens.json","w"),indent=1)

# tokens.txt: formato plano que consume el plugin (host|tok|exp por linea).
with open("tokens.txt","w") as f:
    f.write("# host|tok|exp  (generado %d)\n" % doc["updated"])
    for t in out:
        f.write("%s|%s|%d\n" % (t["host"],t["tok"],t["exp"]))
print("tokens.txt lines",len(out),flush=True)
