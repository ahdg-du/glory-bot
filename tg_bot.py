#!/usr/bin/env python3
# GLORY Telegram Bot — @xaaap_bot
# Commands: /start /ping /status | !bfb <region> <uid> [count]  -> likes via account farm
import os, json, time, uuid, random, re, threading, warnings, urllib3
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import guest_generator as gg
import automation as auto

urllib3.disable_warnings()
warnings.filterwarnings("ignore")

DATA_DIR = os.environ.get("DATA_DIR", "/opt/glory/data")
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"
FARM_FILE = os.path.join(DATA_DIR, "farm_accounts.json")
USED_FILE = os.path.join(DATA_DIR, "like_usage.json")
os.makedirs(DATA_DIR, exist_ok=True)

_lock = threading.Lock()
LIKE_WORKERS = max(1, int(os.environ.get("LIKE_WORKERS", "10")))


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


def farm_pool(region: str = None, include_flagged: bool = False):
    pool = _load(FARM_FILE, [])
    if not include_flagged:
        pool = [a for a in pool if not a.get("flagged")]
    if region:
        pool = [a for a in pool if a.get("region", "").upper() == region.upper()]
    return pool


def mark_flagged(acc: dict):
    acc["flagged"] = True
    with _lock:
        pool = _load(FARM_FILE, [])
        for a in pool:
            if a.get("uid") == acc.get("uid"):
                a["flagged"] = True
        _save(FARM_FILE, pool)


DEV_FILE = os.path.join(DATA_DIR, "devices.json")
LOGIN_COOLDOWN = int(os.environ.get("LOGIN_COOLDOWN", "7200"))


def _persistent_device(acc: dict) -> dict:
    """Every account keeps ONE device identity forever — like a real phone."""
    uid = str(acc["uid"])
    with _lock:
        devs = _load(DEV_FILE, {})
        d = devs.get(uid)
        if not d or not d.get("unique_device_id"):
            dev = random.choice(gg.DEVICES)
            d = {
                "unique_device_id": f"Google|{uuid.uuid4()}",
                "client_ip": random.choice(gg.REGIONAL_IPS.get(acc.get("region", "BD").upper(), gg.REGIONAL_IPS["BD"])),
                "brand": dev[0].split()[0] if dev[0] else "Samsung",
                "model": dev[0],
                "system_software": dev[1],
                "gpu_renderer": dev[2],
                "gpu_version": dev[3],
            }
            devs[uid] = d
            _save(DEV_FILE, devs)
    return d


def login_farm_account(acc: dict) -> dict:
    """Re-login a farm account with its persistent device identity."""
    if acc.get("jwt_token") and acc.get("last_login") and time.time() - acc.get("last_login", 0) < LOGIN_COOLDOWN:
        return acc
    api = gg.GarenaClient()
    region = acc.get("region", "BD")
    release_v, game_version, login_url, gop_url, app_version = gg.fetch_version_config(region, api.session)
    try:
        tok = api.grant_token(int(acc["uid"]), acc["password"], gop_url, app_version)
    except Exception:
        tok = None
    if not tok:
        mark_flagged(acc)
        return {}
    dev = _persistent_device(acc)
    dev_prof = {
        "model": dev["model"],
        "system_software": dev.get("system_software", "Android 13"),
        "gpu_renderer": dev.get("gpu_renderer", ""),
        "gpu_version": dev.get("gpu_version", ""),
    }
    try:
        mp, lp = gg.build_login_and_data_payloads(
            tok["access_token"], tok["open_id"], tok.get("platform", 4),
            game_version, gg.Config.REGION_LANG.get(region.upper(), "en"), region,
            dev["client_ip"], device_id=dev["unique_device_id"], device_profile=dev_prof)
    except Exception:
        mark_flagged(acc)
        return {}
    res = api.major_login(mp, login_url, release_v)
    if not res:
        mark_flagged(acc)
        return {}
    jwt = _gd(res, 8)
    server = _gd(res, 10) or "https://clientbp.ppmainecoonghj.com"
    if not jwt:
        mark_flagged(acc)
        return {}
    acc["jwt_token"] = jwt
    acc["server_url"] = server
    acc["last_login"] = int(time.time())
    with _lock:
        pool = _load(FARM_FILE, [])
        for a in pool:
            if a.get("uid") == acc.get("uid"):
                a["jwt_token"] = jwt
                a["server_url"] = server
                a["last_login"] = acc["last_login"]
        _save(FARM_FILE, pool)
    return acc


def create_farm_account(region: str) -> dict:
    rec = gg.AccountGenerator.create_one(region=region, prefix="BFB", active_mode=True)
    if not rec or not rec.get("uid"):
        return {}
    acc = {"uid": str(rec["uid"]), "password": rec["password"], "region": region.upper(),
           "jwt_token": rec.get("jwt_token", ""), "server_url": rec.get("server_url", ""),
           "last_login": int(time.time())}
    pool = _load(FARM_FILE, [])
    pool.append(acc)
    _save(FARM_FILE, pool)
    return acc


def _server_of(acc: dict) -> str:
    s = acc.get("server_url")
    if isinstance(s, str) and s.startswith("http"):
        return s.rstrip("/")
    return "https://clientbp.ppmainecoonghj.com"


def send_like(acc: dict, target_uid: int, region: str) -> int:
    jwt = acc.get("jwt_token")
    server = _server_of(acc)
    if not jwt:
        return 0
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
        return resp.status_code
    except Exception:
        return 0


def get_profile(target_uid: int) -> dict:
    """Fetch full profile info via GetPlayerPersonalShow using a farm account."""
    pool = farm_pool()
    accs = sorted([a for a in pool if a.get("jwt_token")],
                  key=lambda a: a.get("last_login") or time.time(), reverse=True)[:5]
    if not accs:
        fresh = create_farm_account("BD")
        if fresh:
            accs = [fresh]
    for acc in accs:
        for attempt in range(2):
            jwt = acc.get("jwt_token")
            if not jwt:
                break
            server = _server_of(acc)
            body = gg.encode_varint(0x08) + gg.encode_varint(int(target_uid))
            payload = AES.new(bytes(gg.Config.AES_KEY), AES.MODE_CBC, bytes(gg.Config.AES_IV)).encrypt(pad(body, 16))
            hdrs = {
                "Authorization": f"Bearer {jwt}",
                "X-Unity-Version": "2018.4.12f1", "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())), "ReleaseVersion": gg.Config.RELEASE_VER,
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            }
            try:
                resp = requests.post(f"{server}/GetPlayerPersonalShow", headers=hdrs, data=payload, timeout=10, verify=False)
            except Exception:
                break
            if resp.status_code == 200 and resp.content:
                d = gg.decode_protobuf_dict(resp.content)
                if d and "1" in d:
                    return _build_profile(d, target_uid)
                break
            if resp.status_code == 401 and attempt == 0:
                acc = login_farm_account(acc) or acc
                continue
            break
    return {}


def _build_profile(d: dict, target_uid: int) -> dict:
    basic_raw = d["1"]["data"] if isinstance(d["1"], dict) else d["1"]
    b = gg.decode_protobuf_dict(basic_raw) or {}

    def _unw(k):
        v = b.get(str(k))
        if isinstance(v, dict):
            return v.get("data")
        return v

    def _vi(k, dv=None):
        try:
            return int(_unw(k))
        except Exception:
            return dv

    def _vs(k):
        v = _unw(k)
        if isinstance(v, (bytes, bytearray)):
            return v.decode("utf-8", "replace")
        return v if isinstance(v, str) else ""

    out = {
        "uid": _vi(1, target_uid),
        "nickname": _vs(3),
        "region": _vs(5),
        "level": _vi(6, 0),
        "exp": _vi(7, 0),
        "liked": _vi(21, 0),
        "rank": _vi(14, 0),
        "ranking_points": _vi(15, 0),
        "cs_rank": _vi(30, 0),
        "cs_points": _vi(31, 0),
        "has_elite_pass": _vi(17, 0),
        "last_login": _vi(24, 0),
    }
    # clan basic info (response field 6)
    if "6" in d and isinstance(d["6"], dict):
        c = gg.decode_protobuf_dict(d["6"]["data"]) or {}
        name = c.get("2")
        if isinstance(name, dict):
            name = name.get("data")
        if isinstance(name, (bytes, bytearray)):
            out["clan_name"] = name.decode("utf-8", "replace")
        elif isinstance(name, str):
            out["clan_name"] = name
        cid = c.get("1")
        if isinstance(cid, dict):
            cid = cid.get("data")
        if cid is not None:
            out["clan_id"] = cid
    return out


def format_profile(p: dict) -> str:
    import datetime
    ll = ""
    if p.get("last_login"):
        try:
            ll = datetime.datetime.utcfromtimestamp(p["last_login"]).strftime("%Y-%m-%d %H:%M UTC")
        except Exception:
            ll = str(p["last_login"])
    lines = [
        "👤 <b>PROFILE INFO</b>",
        "━━━━━━━━━━━━━━━",
        f"🆔 UID: <b>{p.get('uid', '?')}</b>",
        f"📛 নাম: <b>{p.get('nickname') or '?'}</b>",
        f"🌍 রিজিওন: <b>{p.get('region') or '?'}</b>",
        f"⭐ লেভেল: <b>{p.get('level', '?')}</b>  (EXP {p.get('exp', 0)})",
        f"👍 লাইক: <b>{p.get('liked', 0)}</b>",
        f"🏆 BR র‍্যাংক পয়েন্ট: <b>{p.get('ranking_points', 0)}</b>",
        f"⚔️ CS পয়েন্ট: <b>{p.get('cs_points', 0)}</b>",
    ]
    if p.get("clan_name"):
        lines.append(f"🛡️ গিল্ড: <b>{p['clan_name']}</b>")
    if p.get("has_elite_pass"):
        lines.append("💎 এলিট পাস: আছে")
    if ll:
        lines.append(f"🕓 শেষ লগইন: {ll}")
    return "\n".join(lines)


def deliver_likes(target_uid: int, region: str, count: int, progress=None):
    region = (region or "BD").upper()
    today = time.strftime("%Y-%m-%d")
    with _lock:
        usage = _load(USED_FILE, {})
        used_uids = set(usage.get(today, {}).get(str(target_uid), []))
    attempted = set()
    done, fails = 0, 0

    def try_like(acc: dict) -> dict:
        a = acc
        if not a.get("jwt_token"):
            a = login_farm_account(a) or a
        st = send_like(a, target_uid, region)
        if st == 200:
            return a
        if st in (0, 401):
            a2 = login_farm_account(a)
            if a2 and send_like(a2, target_uid, region) == 200:
                return a2
        return {}

    def mark_used(acc: dict):
        with _lock:
            usage = _load(USED_FILE, {})
            usage.setdefault(today, {}).setdefault(str(target_uid), [])
            if acc["uid"] not in usage[today][str(target_uid)]:
                usage[today][str(target_uid)].append(acc["uid"])
            _save(USED_FILE, usage)
        used_uids.add(acc["uid"])

    for wave in range(4):
        if done >= count:
            break
        with _lock:
            pool = _load(FARM_FILE, [])
        cands = sorted([a for a in pool
                        if a["uid"] not in used_uids
                        and a["uid"] not in attempted
                        and a.get("region", "").upper() == region],
                       key=lambda a: a.get("last_login") or time.time(), reverse=True)
        need = count - done
        while len(cands) < need + 2 and fails < 6:
            if progress and done == 0 and not cands:
                progress(f"🏭 নতুন অ্যাকাউন্ট বানাচ্ছি... ({done}/{count} done)")
            na = create_farm_account(region)
            if not na:
                fails += 1
                time.sleep(2)
                continue
            cands.append(na)
        if not cands:
            break
        batch = cands[:max(need * 2, 4)]
        attempted.update(a["uid"] for a in batch)
        with ThreadPoolExecutor(max_workers=min(LIKE_WORKERS, len(batch))) as ex:
            futs = [ex.submit(try_like, a) for a in batch]
            for fu in as_completed(futs):
                res = fu.result()
                if res:
                    mark_used(res)
                    done += 1
                    if done >= count:
                        for f2 in futs:
                            f2.cancel()
                        break
                else:
                    fails += 1
        if fails >= 10 and done == 0:
            break
        if progress and done < count:
            progress(f"👍 {done}/{count} like delivered")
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
                   "/info uid — প্রোফাইলের ফুল ইনফো\n"
                   "!farm — সব ফার্ম অ্যাকাউন্টে ডেইলি চেক-ইন\n"
                   "!wallet — ফার্ম পুলের মোট গোল্ড\n"
                   "!mail — ফার্ম মেইল স্ক্যান\n"
                   "!presence on/off — প্রেজেন্স হার্টবিট\n"
                   "/status — ফার্ম পুল দেখাও\n/ping — বট লাইভ কিনা চেক")
        return
    if low.startswith("/ping"):
        send(chat, "✅ লাইভ — @xaaap_bot, OB56 ইঞ্জিন চালু")
        return
    if low.startswith("/status"):
        pool = _load(FARM_FILE, [])
        usage = _load(USED_FILE, {})
        today = usage.get(time.strftime("%Y-%m-%d"), {})
        st = auto.load_state()
        send(chat, f"📊 ফার্ম পুল: <b>{len(pool)}</b> অ্যাকাউন্ট\n"
                   f"আজকের লাইক টার্গেট: <b>{len(today)}</b>\n"
                   f"🤖 Presence: <b>{'চালু' if st.get('presence') else 'বন্ধ'}</b>\n"
                   f"📅 শেষ চেক-ইন: {st.get('last_checkin') or '—'}")
        return
    if low.startswith(("!farm", "/farm")):
        pool = _load(FARM_FILE, [])
        if not pool:
            send(chat, "❌ ফার্ম পুল খালি।")
            return
        send(chat, f"🤖 <b>{len(pool)}</b> অ্যাকাউন্টে ডেইলি চেক-ইন চালু...")
        res = auto.checkin_all(pool, progress=lambda t: send(chat, t))
        ok = sum(1 for r in res.values() if "error" not in r)
        send(chat, f"✅ ফার্ম সম্পন্ন — <b>{ok}/{len(pool)}</b> অ্যাকাউন্ট সফল")
        return
    if low.startswith(("!wallet", "/wallet")):
        pool = _load(FARM_FILE, [])
        tot, ok = 0, 0
        for acc in pool:
            jwt = acc.get("jwt_token")
            server = (acc.get("server_url") or "").rstrip("/")
            if jwt and server:
                w = auto.wallet(jwt, server)
                if "gold" in w:
                    tot += w["gold"]
                    ok += 1
            time.sleep(0.5)
        send(chat, f"💰 ওয়ালেট — <b>{ok}</b> অ্যাকাউন্ট, মোট গোল্ড: <b>{tot:,}</b>")
        return
    if low.startswith(("!mail", "/mail")):
        pool = _load(FARM_FILE, [])
        lines = []
        for acc in pool[:3]:
            jwt = acc.get("jwt_token")
            server = (acc.get("server_url") or "").rstrip("/")
            if jwt and server:
                ml = auto.mail_list(jwt, server, limit=3)
                if "mails" in ml:
                    lines.append(f"🆔 {acc.get('uid')}: {ml['count']} মেইল — " +
                                 "; ".join(m["title"][:25] for m in ml["mails"][:2]))
            time.sleep(0.5)
        send(chat, "📬 <b>মেইল</b>\n" + ("\n".join(lines) if lines else "— কিছু নেই"))
        return
    if low.startswith(("!presence", "/presence")):
        arg = low.split()[-1] if " " in low else ""
        st = auto.load_state()
        if arg in ("on", "off"):
            st["presence"] = (arg == "on")
            auto.save_state(st)
        send(chat, f"🤖 Presence Bot: <b>{'চালু' if st.get('presence') else 'বন্ধ'}</b> (প্রতি ১০ মিনিটে হার্টবিট)")
        return
    mi = re.match(r"^[!。/]?info\s+(\d{6,15})\s*$", low)
    if mi:
        uid = int(mi.group(1))
        send(chat, "🔎 প্রোফাইল আনছি...")
        p = get_profile(uid)
        if p and p.get("nickname"):
            send(chat, format_profile(p))
        else:
            send(chat, "❌ প্রোফাইল পাওয়া যায়নি — UID আর রিজিওন চেক করো।")
        return
    m = re.match(r"^[!。/]?bfb\s+([a-z]{2,4})\s+(\d{6,15})(?:\s+(\d{1,2}))?\s*$", low)
    if not m:
        send(chat, "❓ ফরম্যাট: <code>!bfb bd 123456789 5</code>")
        return
    region, uid = m.group(1).upper(), int(m.group(2))
    count = min(int(m.group(3) or 5), 20)
    prof = get_profile(uid)
    if prof and prof.get("nickname"):
        send(chat,
             "🎯 <b>টার্গেট পাওয়া গেছে</b>\n"
             f"🆔 UID: <b>{prof.get('uid', uid)}</b>\n"
             f"📛 নাম: <b>{prof['nickname']}</b>\n"
             f"🌍 রিজিওন: <b>{prof.get('region') or region}</b> | ⭐ লেভেল: <b>{prof.get('level', 0)}</b>\n"
             f"👍 বর্তমান লাইক: <b>{prof.get('liked', 0)}</b>\n\n"
             f"🚀 <b>{count}</b> like পাঠাচ্ছি ({region}) — একবারে সমান্তরালভাবে...")
    else:
        send(chat, f"🚀 কাজ শুরু — <b>{count}</b> like → <b>{uid}</b> ({region})")

    state = {"last": 0}

    def progress(t):
        now = time.time()
        if now - state["last"] > 12:
            state["last"] = now
            tg("sendMessage", chat_id=chat, text=t)

    done = deliver_likes(uid, region, count, progress)
    if done > 0:
        p2 = get_profile(uid)
        now_likes = p2.get("liked", "?") if p2 else "?"
        send(chat, f"✅ সম্পন্ন — <b>{done}/{count}</b> like delivered → <b>{uid}</b>\n"
                   f"👍 এখন মোট লাইক: <b>{now_likes}</b>")
    else:
        send(chat, f"❌ ব্যর্থ — এখনই লাইক দেওয়া গেল না (সার্ভার বা অ্যাকাউন্ট সমস্যা)। পরে আবার চেষ্টা করো।")


def main():
    threading.Thread(target=auto.start_background, args=(lambda t: None,), daemon=True).start()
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
