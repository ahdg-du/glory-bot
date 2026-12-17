# automation.py — GLORY farm automation: daily check-in, mail claim, wallet, presence keep-alive, nickname
import os
import json
import time
import threading
import traceback

import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

import guest_generator as gg

urllib3.disable_warnings()

DATA_DIR = os.environ.get("DATA_DIR", "/opt/glory/data")
AUTO_FILE = os.path.join(DATA_DIR, "automation.json")
DEFAULT_STATE = {"presence": True, "checkin_hour": 5, "last_checkin": "", "last_checkin_result": {}, "presence_running": False}


def load_state():
    try:
        with open(AUTO_FILE) as f:
            st = json.load(f)
    except Exception:
        st = dict(DEFAULT_STATE)
    for k, v in DEFAULT_STATE.items():
        st.setdefault(k, v)
    return st


def save_state(st):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(AUTO_FILE, "w") as f:
        json.dump(st, f, indent=1)


def call_service(jwt, server, path, body=b"", timeout=12):
    payload = AES.new(bytes(gg.Config.AES_KEY), AES.MODE_CBC, bytes(gg.Config.AES_IV)).encrypt(pad(body, 16))
    hdrs = {
        "Authorization": f"Bearer {jwt}",
        "X-Unity-Version": "2018.4.12f1", "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())), "ReleaseVersion": gg.Config.RELEASE_VER,
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    }
    r = requests.post(f"{server.rstrip('/')}/{path}", headers=hdrs, data=payload, timeout=timeout, verify=False)
    return r.status_code, r.content


def _pdict(content):
    try:
        return gg.decode_protobuf_dict(content) or {}
    except Exception:
        return {}


def _unw(v):
    if isinstance(v, dict):
        return v.get("data")
    return v


def wallet(jwt, server):
    """GetWallet -> field1 = gold, field3 = diamond-ish counters (raw)."""
    sc, ct = call_service(jwt, server, "GetWallet")
    if sc != 200:
        return {"error": f"HTTP {sc}"}
    d = _pdict(ct)
    if not d:
        return {"error": "empty"}
    out = {}
    for k, v in d.items():
        if k == "1":
            out["gold"] = int(_unw(v) or 0)
        elif k == "2" and isinstance(v, dict) and v.get("data"):
            out["wallet2"] = v["data"].hex()
        else:
            val = _unw(v)
            if isinstance(val, int):
                out[f"f{k}"] = val
    return out


def mail_list(jwt, server, limit=10):
    """GetMailList -> repeated field1: {1: mail_id, 3: title, 17: body, 5: sender-ish}."""
    sc, ct = call_service(jwt, server, "GetMailList")
    if sc != 200:
        return {"error": f"HTTP {sc}"}
    d = _pdict(ct)
    items = d.get("1")
    mails = []
    if isinstance(items, list):
        raw_list = [i.get("data") if isinstance(i, dict) else i for i in items]
    elif items is not None:
        raw_list = [items.get("data") if isinstance(items, dict) else items]
    else:
        raw_list = []
    for raw in raw_list[:limit]:
        m = _pdict(raw)
        title = _unw(m.get("3"))
        if isinstance(title, (bytes, bytearray)):
            title = title.decode("utf-8", "replace")
        mail_id = _unw(m.get("1"))
        mails.append({"id": int(mail_id) if isinstance(mail_id, int) else 0, "title": (title or "")[:80]})
    return {"count": len(mails), "mails": mails}


def read_mail(jwt, server, mail_id):
    body = gg.encode_varint(0x08) + gg.encode_varint(int(mail_id))
    sc, ct = call_service(jwt, server, "ReadMail", body)
    return {"ok": sc == 200, "code": sc, "resp": ct[:64].hex()}


def attendance_signin(jwt, server):
    sc, ct = call_service(jwt, server, "AttendanceSignin")
    lst_sc, lst_ct = call_service(jwt, server, "GetAttendanceList")
    return {"signin": sc, "list": lst_sc, "list_bytes": len(lst_ct)}


def modify_nickname(jwt, server, uid, name):
    """MajorModifyNickname — probe layouts; server result code decides."""
    nb = name.encode("utf-8")
    variants = [
        gg.encode_varint(0x08) + gg.encode_varint(int(uid)) + gg.encode_varint(0x12) + gg.encode_varint(len(nb)) + nb,
        gg.encode_varint(0x12) + gg.encode_varint(len(nb)) + nb,
    ]
    for body in variants:
        try:
            sc, ct = call_service(jwt, server, "MajorModifyNickname", body)
        except Exception as e:
            return {"ok": False, "error": str(e)}
        if sc == 200 and ct:
            return {"ok": True, "code": sc, "resp": ct[:64].hex(), "layout": len(body)}
        if sc == 200:
            return {"ok": True, "code": sc, "resp": "", "layout": len(body)}
    return {"ok": False, "code": sc, "error": f"HTTP {sc}"}


def ensure_login(acc, relogin_hours=20, progress=None):
    """Return acc with a fresh-enough jwt; re-login only when stale or missing."""
    if acc.get("jwt_token") and (time.time() - acc.get("jwt_time", 0)) < relogin_hours * 3600:
        return acc
    try:
        import tg_bot as tb
        fresh = tb.login_farm_account(acc)
        if fresh:
            if progress:
                progress(f"🔄 re-login ঠিক আছে: {acc.get('uid')}")
            return fresh
    except Exception as e:
        if progress:
            progress(f"⚠️ re-login ব্যর্থ {acc.get('uid')}: {e}")
    return acc


def checkin_all(pool, progress=None):
    """Daily Check-in Farmer: fresh login + attendance + mail scan for every farm account."""
    results = {}
    for acc in pool:
        uid = str(acc.get("uid"))
        try:
            acc = ensure_login(acc, progress=progress)
            jwt = acc.get("jwt_token")
            server = (acc.get("server_url") or "").rstrip("/")
            if not jwt or not server:
                results[uid] = {"error": "no session"}
                continue
            at = attendance_signin(jwt, server)
            ml = mail_list(jwt, server, limit=3)
            results[uid] = {"attendance": at, "mail": ml.get("count", 0)}
            if progress:
                progress(f"✅ {uid}: check-in {at['signin']}, mail {ml.get('count', 0)}")
        except Exception as e:
            results[uid] = {"error": str(e)}
            if progress:
                progress(f"⚠️ {uid}: {e}")
        time.sleep(1.5)
    st = load_state()
    st["last_checkin"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    st["last_checkin_result"] = results
    save_state(st)
    return results


def presence_tick(pool, progress=None):
    """Presence Bot: heartbeat GetWallet on every farm account, refresh stale JWTs."""
    ok = fail = 0
    for acc in pool:
        try:
            acc = ensure_login(acc, progress=progress)
            jwt = acc.get("jwt_token")
            server = (acc.get("server_url") or "").rstrip("/")
            if not jwt or not server:
                fail += 1
                continue
            sc, _ = call_service(jwt, server, "GetWallet")
            if sc == 200:
                ok += 1
            else:
                fail += 1
        except Exception:
            fail += 1
        time.sleep(0.8)
    st = load_state()
    st["presence_running"] = True
    save_state(st)
    return {"ok": ok, "fail": fail}


def _automation_loop(progress=None):
    """Background: presence heartbeat every 10 min, check-in batch once a day."""
    last_checkin_day = ""
    while True:
        try:
            st = load_state()
            if st.get("presence"):
                import tg_bot as tb
                presence_tick(tb.farm_pool(), progress=progress)
            today = time.strftime("%Y-%m-%d")
            if today != last_checkin_day and time.gmtime().tm_hour == int(st.get("checkin_hour", 5)):
                import tg_bot as tb
                checkin_all(tb.farm_pool(), progress=progress)
                last_checkin_day = today
        except Exception:
            traceback.print_exc()
        time.sleep(600)


def start_background(progress=None):
    t = threading.Thread(target=_automation_loop, args=(progress,), daemon=True)
    t.start()
    return t
