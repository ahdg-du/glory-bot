import socket, time, json, sys, os
sys.path.insert(0, '/opt/glory'); os.chdir('/opt/glory')
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg
KEY = bytes(gg.Config.AES_KEY); IV = bytes(gg.Config.AES_IV)
def varint(v):
    o=b''
    while True:
        b=v&0x7f; v>>=7; o+=bytes([b|(0x80 if v else 0)])
        if not v: return o
def fn(n,wt): return varint((n<<3)|wt)
acc = json.load(open('/opt/glory/data/farm_accounts.json'))[0]
uid = int(acc['uid']); jwt = acc['jwt_token']
H,P = '202.81.106.94', 39699
def rd(s,tag,tmo=5):
    s.settimeout(tmo)
    try:
        r=s.recv(65536); print(f"[S:{tag}] {len(r)}B: {r.hex()}" if r else f"[S:{tag}] closed"); return r
    except socket.timeout: print(f"[S:{tag}] tmo"); return b''
def onl():
    ts=int(time.time()); enc=AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(jwt.encode(),16))
    return bytes.fromhex('7219')+uid.to_bytes(8,'big')+ts.to_bytes(4,'big')+b'\x00'*4+len(enc).to_bytes(4,'big')+enc
ver="2.132.5"; vb=ver.encode()
body=fn(1,0)+varint(3)+fn(2,2)+varint(len(vb))+vb+fn(3,0)+varint(4)+fn(4,0)+varint(1)+fn(5,0)+varint(0)
encb=AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(body,16))

print("== D1: 1d19 + len + AES(body) ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(onl()); rd(s,'d1a',3)
s.sendall(bytes.fromhex('1d19')+len(encb).to_bytes(4,'big')+encb); rd(s,'d1b'); rd(s,'d1c',3); s.close()

print("== D2: OnLine-style: 1d19|uid|ts|00000000|len|AES(body) ==")
ts=int(time.time())
pkt=bytes.fromhex('1d19')+uid.to_bytes(8,'big')+ts.to_bytes(4,'big')+b'\x00'*4+len(encb).to_bytes(4,'big')+encb
s=socket.create_connection((H,P),timeout=8); s.sendall(onl()); rd(s,'d2a',3)
s.sendall(pkt); rd(s,'d2b'); rd(s,'d2c',3); s.close()

print("== D3: OnLine-style with body 1d19|uid|ts|len|AES(body) ==")
pkt2=bytes.fromhex('1d19')+uid.to_bytes(8,'big')+ts.to_bytes(4,'big')+len(encb).to_bytes(4,'big')+encb
s=socket.create_connection((H,P),timeout=8); s.sendall(onl()); rd(s,'d3a',3)
s.sendall(pkt2); rd(s,'d3b'); rd(s,'d3c',3); s.close()

print("== D4: plain body with 1d19 prefix ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(onl()); rd(s,'d4a',3)
s.sendall(bytes.fromhex('1d19')+len(body).to_bytes(4,'big')+body); rd(s,'d4b'); rd(s,'d4c',3); s.close()
