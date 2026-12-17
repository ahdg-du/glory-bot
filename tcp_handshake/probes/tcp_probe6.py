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

# custom binary serialization of SecPlayerLoginReq (declaration order)
def cust(be=True, slen=4):
    e = '!' if be else '<'
    b = struct.pack(e+'I', 3)                      # area_id
    vb = "2.132.5".encode()
    b += (struct.pack(e+'I', len(vb)) if slen==4 else struct.pack(e+'H', len(vb))) + vb  # client_version_code
    b += struct.pack(e+'I', 4)                     # client_architecture
    b += struct.pack(e+'I', 1)                     # is_new_client
    b += struct.pack(e+'I', 0)                     # is_reconnect
    return b

def probe(tag, pkt_after_onl=None, first_pkt=None, wait=4):
    s=socket.create_connection((H,P),timeout=8)
    if first_pkt: s.sendall(first_pkt); rd(s,tag+'-first',3)
    else: s.sendall(onl()); rd(s,tag+'-onl',3)
    if pkt_after_onl:
        s.sendall(pkt_after_onl); rd(s,tag+'-r1'); rd(s,tag+'-r2',wait)
    s.close()

pb_be = cust(True,4); pb_le = cust(False,4); pb_h = cust(True,2)
ea = AES.new(KEY,AES.MODE_CBC,IV).encrypt(pad(pb_be,16))
print("== E1: 1d19|len|custom-BE-plain ==");   probe('E1', bytes.fromhex('1d19')+len(pb_be).to_bytes(4,'big')+pb_be)
print("== E2: 1d19|len|custom-BE-AES ==");     probe('E2', bytes.fromhex('1d19')+len(ea).to_bytes(4,'big')+ea)
print("== E3: 1d19|len|custom-LE-plain ==");   probe('E3', bytes.fromhex('1d19')+len(pb_le).to_bytes(4,'big')+pb_le)
print("== E4: 1d19|len|custom-BE-u16str ==");  probe('E4', bytes.fromhex('1d19')+len(pb_h).to_bytes(4,'big')+pb_h)
print("== F1: keepalive 0219 first ==");       probe('F1', first_pkt=bytes.fromhex('0219'), wait=5)
print("== F2: 0219 then OnLine then wait ==")
s=socket.create_connection((H,P),timeout=8); s.sendall(bytes.fromhex('0219')); rd(s,'F2-ka',3)
s.sendall(onl()); rd(s,'F2-onl',3); rd(s,'F2-wait',5); s.close()
