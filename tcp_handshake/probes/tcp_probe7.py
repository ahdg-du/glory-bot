import socket, time, json, sys, os, struct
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
env = fn(1,0)+varint(6) + fn(2,2)+varint(len(body))+body     # ProtoReq{cmd:6, data:req}
envA = AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(env,16))

def run(tag, pkt, onl_first=True):
    s=socket.create_connection((H,P),timeout=8)
    if onl_first: s.sendall(onl()); rd(s,tag+'-onl',3)
    s.sendall(pkt); rd(s,tag+'-r1'); rd(s,tag+'-r2',4); s.close()

print("== G1: frame(0x1d, env-plain) ==");        run('G1', bytes([0x1d])+len(env).to_bytes(4,'big')+env)
print("== G2: frame(0x06, env-plain) ==");        run('G2', bytes([0x06])+len(env).to_bytes(4,'big')+env)
print("== G3: frame(0x06, env-AES) ==");          run('G3', bytes([0x06])+len(envA).to_bytes(4,'big')+envA)
print("== G4: 1d19|len|env-AES ==");              run('G4', bytes.fromhex('1d19')+len(envA).to_bytes(4,'big')+envA)
print("== G5: 0619|len|env-AES ==");              run('G5', bytes.fromhex('0619')+len(envA).to_bytes(4,'big')+envA)
print("== G6: frame(0x1d, env-AES) no onl ==");   run('G6', bytes([0x1d])+len(envA).to_bytes(4,'big')+envA, onl_first=False)
