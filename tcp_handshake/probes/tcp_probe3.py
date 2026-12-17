import socket, time, json, sys, os
sys.path.insert(0, '/opt/glory')
os.chdir('/opt/glory')
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg

KEY = bytes(gg.Config.AES_KEY); IV = bytes(gg.Config.AES_IV)
def frame(cmd, payload): return bytes([cmd]) + len(payload).to_bytes(4,'big') + payload
def varint(v):
    out = b''
    while True:
        b7 = v & 0x7f; v >>= 7
        out += bytes([b7 | (0x80 if v else 0)])
        if not v: return out
def fn(n, wt): return varint((n<<3)|wt)

acc = json.load(open('/opt/glory/data/farm_accounts.json'))[0]
uid = int(acc['uid']); jwt = acc['jwt_token']
HOST, PORT = '202.81.106.94', 39699

def rd(s, tag, tmo=5):
    s.settimeout(tmo)
    try:
        r = s.recv(65536)
        print(f"[S:{tag}] {len(r)}B: {r.hex()}" if r else f"[S:{tag}] closed")
        return r
    except socket.timeout:
        print(f"[S:{tag}] timeout"); return b''

def onl_pkt():
    ts = int(time.time())
    enc = AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(jwt.encode(),16))
    return bytes.fromhex('7219') + uid.to_bytes(8,'big') + ts.to_bytes(4,'big') + b'\x00'*4 + len(enc).to_bytes(4,'big') + enc

ver = "2.132.5"; vb = ver.encode()
body = fn(1,0)+varint(3) + fn(2,2)+varint(len(vb))+vb + fn(3,0)+varint(4) + fn(4,0)+varint(1) + fn(5,0)+varint(0)
enc_body = AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(body,16))

print("=== run A: OnLine -> 1d(plain) -> 1d(AES) ===")
s = socket.create_connection((HOST,PORT), timeout=10)
s.sendall(onl_pkt()); rd(s,'A1')
s.sendall(frame(0x1d, body)); rd(s,'A2-plain')
s.sendall(frame(0x1d, enc_body)); rd(s,'A3-aes')
s.close()

print("=== run B: OnLine -> 1d(AES) w/ token field ===")
body2 = body + fn(6,2)+varint(len(jwt))+jwt.encode()
enc2 = AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(body2,16))
s = socket.create_connection((HOST,PORT), timeout=10)
s.sendall(onl_pkt()); rd(s,'B1')
s.sendall(frame(0x1d, enc2)); rd(s,'B2')
time.sleep(1); rd(s,'B3')
s.close()
