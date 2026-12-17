import socket, time, json, sys, os
sys.path.insert(0, '/opt/glory')
os.chdir('/opt/glory')
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg

KEY = bytes(gg.Config.AES_KEY); IV = bytes(gg.Config.AES_IV)
def frame(cmd, payload):
    return bytes([cmd]) + len(payload).to_bytes(4,'big') + payload

def varint(v):
    out = b''
    while True:
        b7 = v & 0x7f; v >>= 7
        out += bytes([b7 | (0x80 if v else 0)])
        if not v: return out
def field_num(n, wt): return varint((n<<3)|wt)

acc = json.load(open('/opt/glory/data/farm_accounts.json'))[0]
uid = int(acc['uid']); jwt = acc['jwt_token']

ver = "2.132.5"
vb = ver.encode()
body = field_num(1,0)+varint(3)                # area_id = 3 (wifi)
body += field_num(2,2)+varint(len(vb))+vb      # client_version_code
body += field_num(3,0)+varint(4)               # client_architecture
body += field_num(4,0)+varint(1)               # is_new_client
body += field_num(5,0)+varint(0)               # is_reconnect

HOST, PORT = '202.81.106.94', 39699
s = socket.create_connection((HOST, PORT), timeout=10)
s.settimeout(6)
g = s.recv(4096)
print(f"[S] greet {len(g)}B: {g.hex()}")
print("[C] cmd 0x1d plain:", body.hex())
s.sendall(frame(0x1d, body))
try:
    r = s.recv(65536)
    print(f"[S] {len(r)}B: {r.hex()}" if r else "[S] closed")
except socket.timeout:
    print("[S] timeout")

enc = AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(body,16))
print("[C] cmd 0x1d AES:", enc.hex()[:80], '...')
s.sendall(frame(0x1d, enc))
try:
    r = s.recv(65536)
    print(f"[S] {len(r)}B: {r.hex()}" if r else "[S] closed")
except socket.timeout:
    print("[S] timeout")
# keepalive per framing: cmd 0x02 empty
s.sendall(frame(0x02, b''))
try:
    r = s.recv(65536)
    print(f"[S] {len(r)}B: {r.hex()}" if r else "[S] closed")
except socket.timeout:
    print("[S] timeout")
s.close()
