import socket, ssl, time, json, struct, sys, os
sys.path.insert(0, '/opt/glory')
os.chdir('/opt/glory')
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg

DATA = '/opt/glory/data'
acc = json.load(open(f'{DATA}/farm_accounts.json'))[0]
uid = int(acc['uid'])
jwt = acc['jwt_token']
KEY = bytes(gg.Config.AES_KEY); IV = bytes(gg.Config.AES_IV)
HOST, PORT = '202.81.106.94', 39699

def aes(b):
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(b, 16))

ts = int(time.time())
enc = aes(jwt.encode())
onl = bytes.fromhex('7219') + uid.to_bytes(8,'big') + ts.to_bytes(4,'big') + b'\x00'*4 + len(enc).to_bytes(4,'big') + enc
ka = bytes.fromhex('0219')

pcap = []
def log_pkt(direction, data):
    pcap.append((direction, time.time(), data))
    print(f"[{direction}] {len(data)}B: {data.hex()}")

s = socket.create_connection((HOST, PORT), timeout=10)
s.settimeout(6)
print(f"connected {HOST}:{PORT}")
log_pkt('C', onl)
s.sendall(onl)
try:
    r1 = s.recv(65536)
    log_pkt('S', r1)
except socket.timeout:
    print('[S] timeout after OnLine')
try:
    log_pkt('C', ka)
    s.sendall(ka)
    r2 = s.recv(65536)
    if r2: log_pkt('S', r2)
except socket.timeout:
    print('[S] timeout after KA')
try:
    s.settimeout(5)
    r3 = s.recv(65536)
    if r3: log_pkt('S', r3)
except socket.timeout:
    print('[S] no more data')
s.close()

# write pcap (linktype RAW, fake IPs 10.0.0.1 <-> 10.0.0.2)
with open(f'{DATA}/tcp_capture.pcap','wb') as f:
    f.write(struct.pack('<IHHiIII', 0xa1b2c3d4, 2, 4, 0, 0, 65535, 101))
    def mk(direction, t, payload):
        sip, dip = ('10.0.0.1','10.0.0.2') if direction=='C' else ('10.0.0.2','10.0.0.1')
        sport, dport = (40000, PORT) if direction=='C' else (PORT, 40000)
        ip = struct.pack('!BBHHHBBH4s4s', 0x45,0,20+len(payload),0,0,64,6,0,
                         socket.inet_aton(sip), socket.inet_aton(dip))
        tcp = struct.pack('!HHIIBBHHH', sport,dport,1,1,5<<4,0x18,8192,0,0)
        pkt = ip+tcp+payload
        f.write(struct.pack('<IIII', int(t), int((t%1)*1e6), len(pkt), len(pkt)))
        f.write(pkt)
    for d,t,p in pcap: mk(d,t,p)
print('pcap saved:', f'{DATA}/tcp_capture.pcap')
