#!/usr/bin/env python3
# GLORY Telegram Bot — @xaaap_bot
# Commands: /start /ping /status | !bfb <region> <uid> [count]  -> likes via account farm
import os, json, time, uuid, random, re, threading, warnings, urllib3
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg

urllib3.disable_warnings()
warnings.filterwarnings("ignore")

DATA_DIR = os.environ.get("DATA_DIR", "/opt/glory/data")
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"
FARM_FILE = os.path.join(DATA_DIR, "farm_accounts.json")
USED_FILE = os.path.join(DATA_DIR, "like_usage.json")
os.makedirs(DATA_DIR, exist_ok=True)

_lock = threading.Lock()


def _gd(rj, k):
    if not rj:
        return None
    v = rj.get(str(k))
    if isinstance(v, dict) and "data" in v:
        return v["data"]
    if k in rj and not isinstance(rj[k], dict):
        return rj[k]
    if isinstance(v, dict):
        return v.get("data")
    return None


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def farm_pool(region: str = None):
    pool = _load(FARM_FILE, [])
    if region:
        pool = [a for a in pool if a.get("region", "").upper() == region.upper()]
    return pool


def login_farm_account(acc: dict) -> dict:
    """Re-login a farm account, return dict with fresh jwt_token/server_url or {}."""
    api = gg.GarenaClient()
    region = acc.get("region", "BD")
    release_v, game_version, login_url, gop_url, app_version = gg.fetch_version_config(region, api.session)
    lang = gg.Config.REGION_LANG.get(region.upper(), "en")
    tok = api.grant_token(int(acc["uid"]), acc["password"], gop_url, app_version)
    if not tok:
        return {}
    client_ip = random.choice(gg.REGIONAL_IPS.get(region.upper(), gg.REGIONAL_IPS["BD"]))
    device_id = f"Google|{uuid.uuid4()}"
    dev = random.choice(gg.DEVICES)
    dev_prof = {"model": dev[0], "system_software": dev[1], "gpu_renderer": dev[2], "gpu_version": dev[3]}
    try:
        mp, lp = gg.build_login_and_data_payloads(
            tok["access_token"], tok["open_id"], tok.get("platform", 4),
            game_version, lang, region, client_ip, device_id=device_id, device_profile=dev_prof)
    except Exception:
        return {}
    res = api.major_login(mp, login_url, release_v)
    if not res:
        return {}
    jwt = _gd(res, 8)
    server = _gd(res, 10) or "https://clientbp.ppmainecoonghj.com"
    if not jwt:
        return {}
    acc["jwt_token"] = jwt
    acc["server_url"] = server
    acc["last_login"] = int(time.time())
    return acc


def create_farm_account(region: str) -> dict:
    rec = gg.AccountGenerator.create_one(region=region, prefix="BFB", active_mode=True)
    if not rec or not rec.get("uid"):
        return {}
    acc = {"uid": str(rec["uid"]), "password": rec["password"], "region": region.upper(),
           "jwt_token": rec.get("jwt_token", ""), "server_url": rec.get("server_url", "")}
    pool = _load(FARM_FILE, [])
    pool.append(acc)
    _save(FARM_FILE, pool)
    return acc


def send_like(acc: dict, target_uid: int, region: str) -> bool:
    jwt = acc.get("jwt_token")
    server = (acc.get("server_url") or "https://clientbp.ppmainecoonghj.com").rstrip("/")
    if not jwt:
        return False
    body = gg.encode_varint(0x08) + gg.encode_varint(int(target_uid))
    r = region.encode()
    body += gg.encode_varint(0x12) + gg.encode_varint(len(r)) + r
    payload = AES.new(bytes(gg.Config.AES_KEY), AES.MODE_CBC, bytes(gg.Config.AES_IV)).encrypt(pad(body, 16))
    hdrs = {
        "Authorization": f"Bearer {jwt}",
        "X-Unity-Version": "2018.4.12f1", "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())), "ReleaseVersion": gg.Config.RELEASE_VER,
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    }
    try:
        resp = requests.post(f"{server}/LikeProfile", headers=hdrs, data=payload, timeout=10, verify=False)
        return resp.status_code == 200
    except Exception:
        return False


def deliver_likes(target_uid: int, region: str, count: int, progress=None):
    done, used_today, fails = 0, 0, 0
    usage = _load(USED_FILE, {})
    today = time.strftime("%Y-%m-%d")
    day_map = usage.get(today, {})
    used_uids = set(day_map.get(str(target_uid), []))

    pool_all = _load(FARM_FILE, [])
    attempts = 0
    while done < count and attempts < count * 3 and attempts < 40:
        attempts += 1
        with _lock:
            pool_all = _load(FARM_FILE, [])
        cand = None
        for a in pool_all:
            if a["uid"] in used_uids:
                continue
            if region and a.get("region", "").upper() != region.upper():
                continue
            cand = a
            break
        if cand is None:
            if progress:
                progress(f"🏭 নতুন অ্যাকাউন্ট বানাচ্ছি... ({done}/{count} done)")
            cand = create_farm_account(region or "BD")
            if not cand:
                fails += 1
                if fails >= 3:
                    break
                time.sleep(2)
                continue
        if not cand.get("jwt_token"):
            cand = login_farm_account(cand)
            if not cand:
                fails += 1
                time.sleep(1)
                continue
        ok = send_like(cand, target_uid, region or "BD")
        if not ok:
            cand2 = login_farm_account(cand)
            if cand2 and send_like(cand2, target_uid, region or "BD"):
                cand = cand2
                ok = True
        if ok:
            done += 1
            used_uids.add(cand["uid"])
            with _lock:
                usage = _load(USED_FILE, {})
                usage.setdefault(today, {}).setdefault(str(target_uid), [])
                if cand["uid"] not in usage[today][str(target_uid)]:
                    usage[today][str(target_uid)].append(cand["uid"])
                _save(USED_FILE, usage)
            if progress and done < count:
                progress(f"👍 {done}/{count} like delivered")
        else:
            fails += 1
            if fails >= 5 and done == 0:
                break
            time.sleep(1)
    return done


def tg(method: str, **kw):
    try:
        return requests.post(f"{API}/{method}", json=kw, timeout=15).json()
    except Exception:
        return {}


def send(chat, text):
    tg("sendMessage", chat_id=chat, text=text, parse_mode="HTML")


def handle(msg: dict):
    chat = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    if not text:
        return
    low = text.lower()
    if low.startswith("/start") or low.startswith("/help"):
        send(chat, "🖤 <b>GLORY BOT</b> (OB56)\n\n"
                   "<code>!bfb region uid [count]</code> — প্রোফাইলে লাইক পাঠাও\n"
                   "উদাহরণ: <code>!bfb bd 8581275388 5</code>\n\n"
                   "/status — ফার্ম পুল দেখাও\n/ping — বট লাইভ কিনা চেক")
        return
    if low.startswith("/ping"):
        send(chat, "✅ লাইভ — @xaaap_bot, OB56 ইঞ্জিন চালু")
        return
    if low.startswith("/status"):
        pool = _load(FARM_FILE, [])
        usage = _load(USED_FILE, {})
        today = usage.get(time.strftime("%Y-%m-%d"), {})
        send(chat, f"📊 ফার্ম পুল: <b>{len(pool)}</b> অ্যাকাউন্ট\n"
                   f"আজকের লাইক টার্গেট: <b>{len(today)}</b>")
        return
    m = re.match(r"^[!。]?bfb\s+([a-z]{2,4})\s+(\d{6,15})(?:\s+(\d{1,2}))?\s*$", low)
    if not m:
        send(chat, "❓ ফরম্যাট: <code>!bfb bd 123456789 5</code>")
        return
    region, uid = m.group(1).upper(), int(m.group(2))
    count = min(int(m.group(3) or 5), 20)
    send(chat, f"🚀 কাজ শুরু — <b>{count}</b> like → <b>{uid}</b> ({region})")

    state = {"last": 0}

    def progress(t):
        now = time.time()
        if now - state["last"] > 12:
            state["last"] = now
            tg("sendMessage", chat_id=chat, text=t)

    done = deliver_likes(uid, region, count, progress)
    if done > 0:
        send(chat, f"✅ সম্পন্ন — <b>{done}/{count}</b> like delivered → <b>{uid}</b>")
    else:
        send(chat, f"❌ ব্যর্থ — এখনই লাইক দেওয়া গেল না (সার্ভার বা অ্যাকাউন্ট সমস্যা)। পরে আবার চেষ্টা করো।")


def main():
    offset = 0
    while True:
        try:
            r = requests.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 30}, timeout=40).json()
            for u in r.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message")
                if not msg:
                    continue
                try:
                    handle(msg)
                except Exception as e:
                    try:
                        send(msg["chat"]["id"], f"⚠️ ভুল: {e}")
                    except Exception:
                        pass
        except Exception:
            time.sleep(3)


if __name__ == "__main__":
    main()
