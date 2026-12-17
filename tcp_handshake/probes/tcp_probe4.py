import socket, time, json, sys, os
sys.path.insert(0, '/opt/glory'); os.chdir('/opt/glory')
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg
KEY = bytes(gg.Config.AES_KEY); IV = bytes(gg.Config.AES_IV)
def frame(cmd, p): return bytes([cmd]) + len(p).to_bytes(4,'big') + p
def varint(v):
    o=b''
    while True:
        b=v&0x7f; v>>=7; o+=bytes([b|(0x80 if v else 0)])
        if not v: return o
def fn(n,wt): return varint((n<<3)|wt)
acc = json.load(open('/opt/glory/data/farm_accounts.json'))[0]
uid = int(acc['uid']); jwt = acc['jwt_token']
H,P = '202.81.106.94', 39699
def rd(s,tag,tmo=4):
    s.settimeout(tmo)
    try:
        r=s.recv(65536); print(f"[S:{tag}] {len(r)}B: {r.hex()}" if r else f"[S:{tag}] closed"); return r
    except socket.timeout: print(f"[S:{tag}] tmo"); return b''
def onl(tok):
    ts=int(time.time()); enc=AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(tok.encode(),16))
    return bytes.fromhex('7219')+uid.to_bytes(8,'big')+ts.to_bytes(4,'big')+b'\x00'*4+len(enc).to_bytes(4,'big')+enc
ver="2.132.5"; vb=ver.encode()
body=fn(1,0)+varint(3)+fn(2,2)+varint(len(vb))+vb+fn(3,0)+varint(4)+fn(4,0)+varint(1)+fn(5,0)+varint(0)
encb=AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(body,16))

print("== C1: garbage token ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(onl("GARBAGE_TOKEN_XYZ")); rd(s,'c1'); s.close()
print("== C2: valid OnLine, wait longer, no extra send ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(onl(jwt)); rd(s,'c2a',3); rd(s,'c2b',4); s.close()
print("== C3: 1d(AES) first, no OnLine ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(frame(0x1d,encb)); rd(s,'c3',5); s.close()
print("== C4: OnLine -> 0b echo ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(onl(jwt)); rd(s,'c4a',3)
s.sendall(frame(0x0b,b'')); rd(s,'c4b'); s.close()
print("== C5: OnLine -> UserLogin gin (data=AES(jwt)) ==")
jb=jwt.encode(); encl=AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(jb,16))
ul = fn(1,2)+varint(len(encl))+encl
s=socket.create_connection((H,P),timeout=8); s.sendall(onl(jwt)); rd(s,'c5a',3)
s.sendall(frame(0x1d, AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(ul,16)))); rd(s,'c5b'); s.close()
