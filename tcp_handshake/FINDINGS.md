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
