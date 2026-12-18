# tcp_probe10.py — GetLoginData replay variants from real capture
import sys, os, json, time, base64, uuid, random
sys.path.insert(0, '/opt/glory')
import warnings; warnings.filterwarnings('ignore')
import guest_generator as gg
import requests, urllib3; urllib3.disable_warnings()
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

KEY = b'4>!?DMF*4U+:T$.4'; IV = b'tru1*eN!tIC.b}j~'
DATA = '/opt/glory/data'

def enc(body):
    return base64.b64encode(AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(body, 16)))

def parse_fields(buf):
    out = []; i = 0
    while i < len(buf):
        key = 0; s = 0
        while True:
            b = buf[i]; i += 1; key |= (b & 0x7f) << s; s += 7
            if not b & 0x80: break
        fn, wt = key >> 3, key & 7
        if wt == 0:
            v = 0; s2 = 0
            while True:
                b = buf[i]; i += 1; v |= (b & 0x7f) << s2; s2 += 7
                if not b & 0x80: break
            out.append([fn, 0, v])
        elif wt == 2:
            ln = 0; s2 = 0
            while True:
                b = buf[i]; i += 1; ln |= (b & 0x7f) << s2; s2 += 7
                if not b & 0x80: break
            out.append([fn, 2, bytes(buf[i:i+ln])]); i += ln
        elif wt == 5: out.append([fn, 5, bytes(buf[i:i+4])]); i += 4
        elif wt == 1: out.append([fn, 1, bytes(buf[i:i+8])]); i += 8
        else: break
    return out

def build(fl):
    out = bytearray()
    def var(n):
        b = bytearray()
        while True:
            x = n & 0x7f; n >>= 7
            if n: b.append(x | 0x80)
            else: b.append(x); break
        return bytes(b)
    for fn, wt, v in fl:
        if wt == 0: out += var(fn << 3) + var(v)
        elif wt == 2: out += var(fn << 3 | 2) + var(len(v)) + v
        elif wt == 5: out += var(fn << 3 | 5) + v
        elif wt == 1: out += var(fn << 3 | 1) + v
    return bytes(out)

def set_field(fl, fn, val, wt=2):
    for f in fl:
        if f[0] == fn: f[1], f[2] = wt, val; return
    fl.append([fn, wt, val])

def del_field(fl, fn):
    return [f for f in fl if f[0] != fn]

def persistent_device(uid, region):
    fp = os.path.join(DATA, 'devices.json')
    devs = json.load(open(fp)) if os.path.exists(fp) else {}
    d = devs.get(str(uid))
    if not d:
        dev = random.choice(gg.DEVICES)
        d = {'unique_device_id': f'Google|{uuid.uuid4()}',
             'client_ip': random.choice(gg.REGIONAL_IPS.get(region, gg.REGIONAL_IPS['BD'])),
             'brand': dev[0].split()[0] if dev[0] else 'Samsung', 'model': dev[0],
             'system_software': dev[1], 'gpu_renderer': dev[2], 'gpu_version': dev[3]}
        devs[str(uid)] = d
        json.dump(devs, open(fp, 'w'))
    return d

def main():
    base = parse_fields(open('/tmp/gld_new2.bin', 'rb').read())
    print(f"base fields: {len(base)}")
    accs = [a for a in json.load(open(os.path.join(DATA, 'farm_accounts.json'))) if not a.get('flagged')]
    acc = accs[0]; uid, pw, region = acc['uid'], acc['password'], acc.get('region', 'BD')
    api = gg.GarenaClient()
    release_v, game_version, login_url, gop_url, app_version = gg.fetch_version_config(region, api.session)
    tok = api.grant_token(int(uid), pw, gop_url, app_version)
    if not tok: print('grant_token fail'); return
    dev = persistent_device(uid, region)
    dev_prof = {'model': dev['model'], 'system_software': dev.get('system_software', 'Android 13'),
                'gpu_renderer': dev.get('gpu_renderer', ''), 'gpu_version': dev.get('gpu_version', '')}
    mp, lp = gg.build_login_and_data_payloads(
        tok['access_token'], tok['open_id'], tok.get('platform', 4), game_version,
        gg.Config.REGION_LANG.get(region.upper(), 'en'), region, dev['client_ip'],
        device_id=dev['unique_device_id'], device_profile=dev_prof)
    res = api.major_login(mp, login_url, release_v)
    if not res: print('major_login fail'); return
    jwt = res.get('8') or res.get(8)
    if isinstance(jwt, dict): jwt = jwt.get('data', '')
    try:
        ok = api.choose_region(region, jwt, login_url, release_v)
        print('choose_region:', ok)
    except Exception as e:
        print('choose_region err:', e)
    res = api.major_login(mp, login_url, release_v)
    if not res: print('major_login 2 fail'); return
    if isinstance(jwt, dict): jwt = jwt.get('data', '')
    if isinstance(jwt, bytes): jwt = jwt.decode('utf8', 'replace')
    jwt = str(jwt).strip()
    if not jwt.startswith('eyJ'): print('jwt suspicious:', jwt[:40]); 
    print(f"jwt len: {len(jwt)} head: {jwt[:20]}")

    now = time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())
    variants = {}
    v = parse_fields(open('/tmp/gld_new2.bin', 'rb').read())
    variants['A_asis'] = build(v)
    v = parse_fields(open('/tmp/gld_new2.bin', 'rb').read()); set_field(v, 3, now.encode())
    variants['B_fresh_ts'] = build(v)
    v = parse_fields(open('/tmp/gld_new2.bin', 'rb').read())
    set_field(v, 3, now.encode()); set_field(v, 22, str(tok['open_id']).encode())
    set_field(v, 29, str(tok['access_token']).encode())
    variants['C_ours_tokens'] = build(v)
    v2 = parse_fields(variants['C_ours_tokens']); del_field(v2, 108)
    variants['D_no108'] = build(v2)
    v2 = parse_fields(variants['C_ours_tokens']); del_field(v2, 94)
    variants['E_no94'] = build(v2)
    v2 = parse_fields(open('/tmp/gld_new2.bin', 'rb').read())
    set_field(v2, 3, now.encode()); set_field(v2, 20, '198.244.167.26'.encode())
    variants['F_peer_ip'] = build(v2)
    v2 = parse_fields(open('/tmp/gld_new2.bin', 'rb').read()); del_field(v2, 20)
    variants['G_no_ipfield'] = build(v2)

    url = 'https://clientbp.ppmainecoonghj.com/GetLoginData'
    for name, body in variants.items():
        ct = enc(body)
        hdrs = {
            'Host': 'clientbp.ppmainecoonghj.com',
            'User-Agent': 'UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)',
            'Accept': '*/*', 'Accept-Encoding': 'deflate, gzip',
            'X-GA-SV': str(int(time.time())), 'Authorization': f'Bearer {jwt}',
            'X-GA': 'v1 1', 'ReleaseVersion': release_v,
            'Content-Type': 'application/x-www-form-urlencoded',
            'X-Unity-Version': '2018.4.12f1',
        }
        try:
            r = requests.post(url, headers=hdrs, data=ct, verify=False, timeout=12)
            head = r.content[:80]
            print(f"{name}: status={r.status_code} len={len(r.content)} head={head.hex()[:60]} | {head[:40]}")
        except Exception as e:
            print(f"{name}: error {e}")

if __name__ == '__main__':
    main()
