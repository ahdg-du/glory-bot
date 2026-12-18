# OB56 Gateway TCP Handshake — Full Protocol Cracked (static RE verified)

## STATUS
Init frame format is FULLY known and byte-exact (verified against
`TCPMsgPacket::Serialize` disassembly in this build). Live gateway STILL
rejects every first frame with the same 9-byte frame regardless of payload —
blocker is connection-level (most likely source-IP gate), NOT frame format.

## 1. Wire formats (verified from disassembly)

### Server → client (`TCPMsgPacket::Unserialize` 0x8843cb4)
`[cmd:1][len:int32 BE][data]`
- 9B reply `0b00000004100b200b` = cmd 0x0b, len 4, protobuf `{2:11, 4:11}`.

### Client → server (`TCPMsgPacket::Serialize` 0x8843d9c — reads exactly:)
```
Write(Cmd byte)                       [packet+0x10]
Write(Region byte)                    [packet+0x11]
if (cmd-0x65) <= 0x31  (init cmds 0x65..0x96):
    if accessValidInfo != null:
        Write_LEBstr(accessValidInfo.accountID.ToString())   u64 [avi+0x28]
        Write_LEBstr(accessValidInfo.kts.ToString())         u32 [avi+0x10]
        if NeedWatermark [0x3c]:
            wm = (WatermarkEnabled[0x3d] && !IsNullOrEmpty(WatermarkKey[0x40]))
                 ? CalcInitWatermark(ServerAddr[0x30], ServerPort[0x38], key) : 0
            Write_LEBstr(wm.ToString())
        Write_LEBstr(SignTimestamp.ToString())               u32 [0x48]  (ALWAYS for init)
if Data != null [0x18]:
    Write_LEBstr(Length.ToString())                          int [0x14]
    Write(Data bytes)   (raw, no length prefix; tail-call vtable 0x1f8)
```
LEBstr = BinaryWriter.Write(string) = LEB128 byte-length + UTF8 bytes.
NO 4-byte length prefix on client frames. Confirmed — prefix variants all fail.

### Heartbeat / init cmd ranges (verified)
- `IsHeartbeatPackage(cmd)` = `(u32)(cmd - 0x97) < 0x69`  → 0x97..0xFF
- `IsInitPackage(cmd)`     = `(u32)(cmd - 0x65) < 0x32`  → 0x65..0x96
- `GetInitPackageCmd()` returns any value in 0x65..0x96 (random; callee args 0x65,0x96).

### `CalcInitWatermark(serverAddr, port, key)` (0x884400c)
CRC32 (SharpZipLib Crc32, zlib poly 0xEDB88320, table found at file_off 0x20710cc):
- crc = 0xFFFFFFFF; update with 6 bytes [ip0..ip3, port>>8, port&0xFF]
  (IP via TryParse or DNS first A record, must be IPv4);
- if key NOT parseable as an IP → crc.Update(UTF8(key));
- result = crc ^ 0xFFFFFFFF (decimal string).

### Init Data payload (`ServiceConnectionHandler::OnConnected` 0x336ea40)
Data = `Encoding.GetBytes(HttpManager.GetToken())` — the JWT from
MajorLoginRes field 8, plain UTF8 bytes. `TCPSession2::Send` (0x6d8e9e0)
AES-encrypts any non-null payload before Serialize:
AES-128-CBC(key=ak, iv=aiv, PKCS7) — session keys from GetLoginData f22/f23.
So on the wire: Data = AES(session_ak, session_aiv, PKCS7(jwt_utf8)).

### Lobby connect flow (`ServiceConnectionManager::ConnectToLobbyService` 0x33717e8)
- Single caller at 0x63353bc passes url from a login-response message field
  at obj+0x50 → parse (0x883b3e8) → `ServiceConnectionHandler.Connect(addr, port)`.
- Creates LobbyServiceConnectionHandler(token=GetToken(), …, accessValidInfo,
  needInitWatermark), then SetInitWatermark(m_WatermarkEnabled, m_WatermarkKey).
- No pre-connect hello; first client bytes on the wire = init frame.

## 2. Live probe matrix (VPS 198.244.167.26 → gateways 148.222.66.x:39698/9, 202.81.106.x:39698-39801)
EVERY variant below → identical instant 9B `0b00000004100b200b`, then socket
close on any 2nd send. Silent connect → nothing for ≥6s. Junk (4 bytes),
zeros, correct frames — indistinguishable:

- cmd 0x65/0x72/0x96, region 0x00–0xFF sweep (261 conns) — uniform
- accountID = account_id vs uid; kts = server_time vs 0; signTimestamp = now vs 0
- wm absent vs "0"; Data = AES(jwt) session key / static key / raw jwt
- whole-frame AES, 4B BE length prefixes (total & data-scoped)
- 2nd frame SecPlayerLogin (0x1d) envelope {2:6,3:req} plain & AES → 0 bytes, close
- Fresh account (created seconds earlier), fresh JWT, fresh ak/iv → same 9B

## 3. Login-side findings (separate real bug found this run)
- Old guest accounts now get **"Protection Bypass"** from MajorLogin
  (response protobuf contains string "Protection Bypass"; gl_major_login maps
  it to "BANNED"). NOT IP-based: brand-new accounts log in fine from the same
  VPS IP. Per-account/device flag — devices.json reuse + heavy probing is the
  likely trigger. Fix direction: rotate device_id/client_ip per account, cool
  down re-login frequency, treat PB as retry-later not banned.
- Grant endpoint (100067.connect.garena.com) still returns 200 for flagged
  accounts; only MajorLogin challenges.

## 4. Conclusion + what is needed next
The gateway rejects at connection level BEFORE parsing any payload
(payload-independence proven over 500+ connections, multiple fresh sessions,
multiple gateway IPs). Remaining hypotheses, in order:
1. **Source-IP gate** (geofence/ASN): gateways accept only BD/residential
   ranges; OVH datacenter IP always rejected. TEST NEEDED: run the exact init
   frame from a BD-residential/proxy exit, or capture a real device's first
   TCP frames (PCAP) to compare bytes vs ours.
2. Unknown pre-init transport feature (TLS wrapper on some ports — TLS probes
   timed out or 9B'd; try 39800/39801 with real SNI from a device capture).
3. Per-connection ticket from another endpoint we haven't traced (nothing in
   Connect/OnConnected path shows one).

Once ANY first-frame variant from a real device capture is available, compare
byte-for-byte with the format above — the difference is the missing gate.
