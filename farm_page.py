# farm_page.py — self-contained Farm Pool web page + API for the GLORY dashboard
import json
import os
import threading

from aiohttp import web

import automation as auto

DATA_DIR = os.environ.get("DATA_DIR", "/opt/glory/data")
FARM_FILE = os.path.join(DATA_DIR, "farm_accounts.json")

_STATE = {"running": False, "log": []}


def _pool():
    try:
        with open(FARM_FILE) as f:
            return [a for a in json.load(f) if not a.get("flagged")]
    except Exception:
        return []


def _log(t):
    _STATE["log"] = ([t] + _STATE["log"])[:40]


async def api_farm_pool(request):
    pool = _pool()
    st = auto.load_state()
    try:
        with open(FARM_FILE) as f:
            all_accounts = json.load(f)
    except Exception:
        all_accounts = []
    return web.json_response({
        "count": len(pool),
        "accounts": [{"uid": a.get("uid"), "region": a.get("region"), "has_jwt": bool(a.get("jwt_token")), "flagged": bool(a.get("flagged"))} for a in all_accounts],
        "presence": st.get("presence"),
        "last_checkin": st.get("last_checkin"),
        "last_checkin_result": st.get("last_checkin_result", {}),
        "running": _STATE["running"],
    })


async def api_farm_checkin(request):
    if _STATE["running"]:
        return web.json_response({"ok": False, "error": "একটা রান চলছে, অপেক্ষা করো"}, status=409)
    pool = _pool()
    if not pool:
        return web.json_response({"ok": False, "error": "ফার্ম পুল খালি"}, status=400)
    _STATE["running"] = True
    _log("▶️ চেক-ইন শুরু — %d অ্যাকাউন্ট" % len(pool))

    def run():
        try:
            auto.checkin_all(pool, progress=_log)
        finally:
            _STATE["running"] = False
            _log("✅ চেক-ইন রান শেষ")

    threading.Thread(target=run, daemon=True).start()
    return web.json_response({"ok": True, "started": len(pool)})


async def api_farm_presence(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    st = auto.load_state()
    if "presence" in body:
        st["presence"] = bool(body["presence"])
        auto.save_state(st)
    return web.json_response({"ok": True, "presence": st.get("presence")})


async def api_farm_logs(request):
    return web.json_response({"logs": _STATE["log"]})


async def serve_farm(request):
    return web.Response(text=PAGE, content_type="text/html")


PAGE = """<!DOCTYPE html>
<html lang="bn"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BFB GLORY — ফার্ম পুল</title>
<link href="https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@400;600;700&family=Orbitron:wght@700;900&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0;font-family:'Hind Siliguri',sans-serif}
body{min-height:100vh;background:#070707;color:#eee;padding:24px}
h1{font-family:Orbitron;color:#ffb84d;font-size:22px;letter-spacing:2px;margin-bottom:6px}
.sub{color:#666;font-size:12px;margin-bottom:20px}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}
.card{flex:1;min-width:150px;background:#111;border:1px solid #222;border-radius:14px;padding:16px}
.card b{font-size:26px;color:#ffb84d;display:block}
.card span{color:#888;font-size:12px}
.btn{padding:10px 18px;border:0;border-radius:10px;cursor:pointer;font-weight:700;font-size:13px;background:linear-gradient(90deg,#ffb84d,#ff8c00);color:#000;margin-right:8px;margin-bottom:8px}
.btn.ghost{background:#1a1a1a;color:#ddd;border:1px solid #333}
.btn:disabled{opacity:.5;cursor:wait}
table{width:100%;border-collapse:collapse;background:#0d0d0d;border:1px solid #1e1e1e;border-radius:12px;overflow:hidden}
th,td{padding:10px 14px;text-align:left;border-bottom:1px solid #1a1a1a;font-size:13px}
th{color:#999;font-size:11px;text-transform:uppercase;letter-spacing:1px}
.ok{color:#7cff4a}.bad{color:#ff5d5d}
#log{background:#0a0a0a;border:1px solid #1e1e1e;border-radius:12px;padding:14px;max-height:260px;overflow:auto;font-size:12px;line-height:1.7;color:#9ad}
</style></head><body>
<h1>🤖 ফার্ম পুল — অটোমেশন</h1>
<div class="sub">BFB GLORY (OB56) · Daily Check-in Farmer · Presence Bot · Mail Scanner</div>
<div class="cards">
  <div class="card"><b id="c-pool">—</b><span>ফার্ম অ্যাকাউন্ট</span></div>
  <div class="card"><b id="c-pres">—</b><span>Presence Bot</span></div>
  <div class="card"><b id="c-last">—</b><span>শেষ চেক-ইন</span></div>
</div>
<div>
  <button class="btn" id="b-run" onclick="runCheckin()">▶ চেক-ইন চালাও</button>
  <button class="btn ghost" onclick="togglePresence()">presence on/off</button>
  <button class="btn ghost" onclick="load()">↻ রিফ্রেশ</button>
</div>
<table id="tbl"><thead><tr><th>UID</th><th>রিজিওন</th><th>সেশন</th><th>শেষ চেক-ইন রেজাল্ট</th></tr></thead><tbody></tbody></table>
<h2 style="margin:18px 0 8px;font-size:14px;color:#999">লাইভ লগ</h2>
<div id="log">—</div>
<script>
async function load(){
  const p = await (await fetch('/api/farm/pool')).json();
  document.getElementById('c-pool').textContent = p.count;
  document.getElementById('c-pres').textContent = p.presence ? 'চালু' : 'বন্ধ';
  document.getElementById('c-last').textContent = (p.last_checkin||'—').slice(5,16);
  const tb = document.querySelector('#tbl tbody'); tb.innerHTML='';
  (p.accounts||[]).forEach(a=>{
    const r=(p.last_checkin_result||{})[String(a.uid)];
    const txt = r ? (r.error? '<span class="bad">'+r.error+'</span>' : '<span class="ok">✓ check-in '+r.attendance.signin+'</span>') : '—';
    tb.insertAdjacentHTML('beforeend',`<tr><td>${a.uid}</td><td>${a.region||''}</td><td>${a.has_jwt?'<span class="ok">লাইভ</span>':'<span class="bad">নেই</span>'}</td><td>${txt}</td></tr>`);
  });
  document.getElementById('b-run').disabled = p.running;
  const lg = await (await fetch('/api/farm/logs')).json();
  document.getElementById('log').innerHTML = (lg.logs||[]).map(x=>'› '+x).join('<br>')||'—';
}
async function runCheckin(){
  const r = await (await fetch('/api/farm/checkin',{method:'POST'})).json();
  if(!r.ok) alert(r.error); setTimeout(load,1500); setTimeout(load,8000);
}
async function togglePresence(){
  const p = await (await fetch('/api/farm/pool')).json();
  await fetch('/api/farm/presence',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({presence:!p.presence})});
  load();
}
load(); setInterval(load, 15000);
</script></body></html>"""


def register_farm_routes(app):
    app.router.add_get("/farm", serve_farm)
    app.router.add_get("/api/farm/pool", api_farm_pool)
    app.router.add_post("/api/farm/checkin", api_farm_checkin)
    app.router.add_post("/api/farm/presence", api_farm_presence)
    app.router.add_get("/api/farm/logs", api_farm_logs)
