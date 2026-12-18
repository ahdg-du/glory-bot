# OB56 Gateway TCP Handshake — Live Findings (updated)

## Confirmed facts

### Wire frames
- **Server→client**: `[cmd:1][len:4 BE][payload]`
  - cmd `0x0b`, payload `10 0b 20 0b` = protobuf `{2: 11, 4: 11}` (keystone/greeting)
- **Client→server**: `[cmd:1][region:1][len:4 BE][payload]`
  - Proof: `OnKeepAliveThread` @ 0x6d94354 calls
    `TCPSession2::Send(cmd=0x02, data=null, count=0, region=[singleton+0x18])`
    → matches legacy `0219` (cmd 0x02 + region 0x19 = BD). Same style as
    `7219`(OnLine), `9219`(reconnect), `0319`(BR), `0519`(team).
- Packet object built in Send: `{0x10: cmd byte, 0x11: region byte, 0x18: payload bytes}`

### SecPlayerLogin (cmd 0x1d)
- `SecPlayerLoginReq` protobuf body (serializer confirmed at 0x8843698 →
  0x8fe7a44 protobuf WriteTo path):
  `{1: area_id(3=WiFi/1=cellular), 2: "2.132.5", 3: arch(1-4), 4: is_new_client, 5: is_reconnect}`
- Envelope: wrapper 0x336fa74 builds `{0x10: 6, 0x18: req_bytes}` (ProtoReq-like,
  inner cmd/type = 6) and sends via session with cmd 0x1d.

## Live probes (VPS → 202.81.106.94:39699, ~20 variants)
| first pkt | server reply | after 2nd pkt |
|---|---|---|
| OnLine 7219 (valid JWT) | 9B keystone | close |
| OnLine 7219 (garbage) | identical 9B | close |
| 0219 keepalive | 9B keystone | close |
| 0x1d + protobuf body (plain/AES) | 9B keystone | close |
| 1d19 + protobuf/custom-binary (BE/LE/u16str, plain/AES) | 9B keystone | close |
| 0x1d/0x06 + ProtoReq{6, req} envelope (plain/AES) | 9B keystone | close |

Keystone is token-independent and arrives after ANY first client data.

## Remaining blocker
The exact client→server serializer is behind an il2cpp interface vtable call
in OnSendDataThread (0x6d929ac: `ldp x9, x1, [x8, #0x1f8]; blr x9`) and the
req→bytes conversion `0x8843698` (mode-dependent: 0x3de1c04 path vs protobuf
path). Next steps:
1. Resolve the vtable target of 0x6d929ac (il2cpp class vtables) → exact
   header bytes the client writes around the AES payload.
2. Check mode global at 0x884370c (`[class+0x30]`): decides protobuf vs
   custom serializer — value must match live server (OB56).
3. Re-probe with the exact frame once (1) lands.

## Session 2026-12-18 — ELF mapping fix + MajorLoginRes crypto fields (BREAKTHROUGH)

### 1. vaddr→file-offset mapping FIXED
ELF LOAD#2: `vaddr = file_offset + 0x4000`. dump.cs RVA = vaddr, so
**file_off = RVA − 0x4000**. Earlier disasms read at raw RVA (wrong function);
all previous single-function reads must be re-verified against this mapping.

### 2. MajorLoginRes response format (from HAR + our own live logins)
Response body (base64) = `[AES-CBC(static) head][plaintext protobuf tail]`.
Head is 64B in the real capture; tail parses fully as MajorLoginRes:
| field | meaning (real client) | ours (guest) |
|---|---|---|
| 1 | account_id (u64) | ✅ |
| 2/3/4 | lock/noti/ip region "BD" | partial |
| 5 | agora_environment "live" | ✅ |
| 8 | token = JWT (session token, TCPSession2 m_Token) | ✅ |
| 9 | ttl = 28800 (8h) | ✅ |
| 10 | server_url | ❌ missing for us |
| 16/24 | `;`-separated gateway list (`csoversea.stronghold.freefiremobile.com;34.126.76.45;34.87.x;...`) — exactly what ConnectTCPServerThread splits with `;` (0x3b) | ❌ missing for us |
| 21 | **kts** (u32, key timestamp) | ✅ |
| 22 | **ak** (16B) — TCP session AES key | ✅ |
| 23 | **aiv** (16B) — TCP session AES IV | ✅ |
| 25 | blacklist msg | ✅(real) |
| 27 | 32-char string (connection_seed?) | ✅ |

### 3. Client architecture confirmed (dump.cs)
- `MajorLoginRes {account_id, token, ttl, kts, ak[], aiv[], server_url, connection_seed...}`
- `ServiceConnectionManager.UpdateAccessValidInfo(kts, ak, aiv, accountID)`
- `AccessValidInfo {kts u32, ak byte[], aiv byte[], accountID u64}`
- `TCPSession2.ctor(token, tag, accessValidInfo)` → `m_Aes = CreateAes(ak, aiv)`
  → **per-session AES-128-CBC on TCP packets**, keys from MajorLoginRes.
- `TCPMsgPacket {Cmd u8, Region u8, Length i32, Data[]}` — header format matches
  our frames. Plus `TCPMsgPacket.accessValidInfo`, `NeedWatermark`,
  `WatermarkKey`, `SignTimestamp`.
- **Init/watermark gate**: `TCPMsgPacket.IsInitPackage(cmd)`, `GetInitPackageCmd()`,
  `CalcInitWatermark(serverAddr, serverPort, key) → u32`. TCPSession2 holds
  `NeedInitWatermark`, `m_WatermarkEnabled`, `m_WatermarkKey`, `m_InitSignTimestamp`.
  The FIRST packet (init) very likely must carry a watermark signature derived
  from addr+port+key — key source = ffanti/watermark config (SetInitWatermark).
- `TCPSession2.Send(cmd, data, byteCount, region)`; heartbeat via IsHeartbeatPackage.

### 4. Probe9 live (VPS, fresh JWT for 8581959528 → new kts/ak/aiv)
- Our own MajorLogin works; ak/aiv/kts extracted per login. Missing fields
  10/16/24 for our guest accounts (likely region/ChooseRegion dependent).
- Gateways from real capture: `csoversea.stronghold.freefiremobile.com`
  (→34.87.109.50), `34.126.76.45` — **unreachable from VPS (TCP timeout)**.
  Only `202.81.106.143:39698` accepts.
- On .143:39698, IDENTICAL 9-byte keystone `{2:11,4:11}` for: plain frame,
  payload-AES(ak,aiv), full-frame-AES, legacy 7219+token frames.
  → AES layer alone doesn't change the verdict; reject is at
  watermark/init/header level, or IP-fenced per gateway.

### 5. Remaining unknowns
1. `GetInitPackageCmd()` value + init package body layout (real body behind
   thunk 0x898d1cc, method idx 0x278d5 — needs method-pointer resolution).
2. `CalcInitWatermark(serverAddr, port, key)` algorithm (same thunk path).
3. Watermark key source (SetInitWatermarkConfig ← ffanti config).
4. Whether .143 even serves the lobby service (34.x may be the real lobby,
   VPS-blocked). A real-device PCAP decides both framing AND host in one shot.

## Session 2026-12-18b — GetLoginData CRACKED (200) + like-drop isolation

### GetLoginData 500 root cause: REGION COHERENCE
- Our VPS-created accounts have JWT `lock_region: EUROPE, country_code: GB`
  (server assigns region by SOURCE IP at creation; ChooseRegion → 400
  `BR_ACCOUNT_UPDATE_REGION_FAILED` afterwards — region is locked).
- The real capture's device JWT: `lock_region: BD`.
- GetLoginData returns **500 `\n` for EVERY payload variant** (as-is replay of a
  request that returned 200 from the phone included!) as long as request
  field 26 ≠ JWT lock_region.
- **Working recipe**: swap request field 26 (and region strings) to the JWT's
  lock_region + fresh field-3 timestamp → **200**, full LoginData protobuf:
  - field 1 account_id, 4 nickname, 14 **session gateway** (`ip:39698`),
    32 backup gateway (`:39800`), 44 IDC list, 16/39/79/92 service urls,
    88 sha1-ish, 34 blob. Real device responses additionally carry field 55
    (22-char key, candidate watermark key) — ours omits it.
- curl replay of the exact phone bytes still 500 → NOT TLS-fingerprint, it is
  content (region) gating.
- `AccountGenerator.create_one` NEW accounts come out `lock_region: BD`
  (correct!) with `aes_ak`/`iv_i`/`functional_addrs` — GLD should work with
  field 26=BD for them.
- ⚠️ ops: an account logged in with a DIFFERENT device than the one used at
  creation gets `Protection Bypass` immediately (8583112463 died this way).
  create_one must persist its creation device into devices.json.

### LikeProfile isolation (target 19467315083, fresh Level-2 account)
- Real capture format confirmed: `protobuf {1: target_uid, 2: region_str}`
  AES(static) — byte-identical to our send_like.
- Sent from EUROPE-locked liker with `BD` and with `EUROPE`, and after a
  CheckHackBehavior replay (200) — **likes still silently dropped**
  (GetPlayerPersonalShow field 21 absent, GetLikedRecord `\n\x00`).
- Conclusion stands: liker needs TCP-gateway gameplay/presence state.

### TCP keystone — ruled out layers
On the SESSION-ASSIGNED gateway (field 14, e.g. 98.98.162.34:39698) with the
matched session ak/aiv: plain frame, payload-AES, full-frame-AES, heartbeat-
then-login → all identical 9B `{2:11,4:11}`. Remaining unknowns:
`GetInitPackageCmd()` value, `CalcInitWatermark(serverAddr, port, key)`
algorithm, watermark key source (field 55 / ffanti). Real bodies behind
thunk 0x898d1cc (method idx 0x278d5 / 0x278d6) — need method-pointer
resolution via the OB56 metadata pipeline.

### Working scripts
- `probes/tcp_probe10_gld_replay.py` — GLD replay/variant builder.
- VPS /tmp: `gld_new1.bin`, `gld_new2.bin` (real GLD plaintexts),
  `chb1.bin` (real CheckHackBehavior plaintext), `gld_resp_ours.bin`
  (our first 200 GLD response).
