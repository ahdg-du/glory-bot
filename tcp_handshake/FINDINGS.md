# OB56 Gateway TCP Handshake — Live Findings (2026-01-17)

## Setup
- Target: `202.81.106.94:39699` (functional_addrs, login-data field 14, BD)
- Auth token: farm-account JWT (MajorLogin), AES-128-CBC OB56 KEY/IV

## Live capture (gateway_capture.pcap)
```
C->S  854B  7219 | uid(8B BE) | ts(4B BE) | 00000000 | len(4B BE) | AES(jwt)
S->C    9B  0b 00000004 10 0b 20 0b
C->S    2B  0219            (old keepalive)
S->C    (close)
```

## Decoded 9-byte response
- Frame format confirmed: `[cmd:1][len:4 BE][payload]`
- cmd = `0x0b`, payload = 4 bytes `10 0b 20 0b`
- Payload parses as protobuf `{2: 11, 4: 11}` (tags 0x10, 0x20, both varint 11)
- **Token-independent**: garbage token produces the identical 9B reply → server
  keystone/greeting, not a token validation result.
- **Sent on first data** (also seen when cmd 0x1d sent first, C3).
- After the 9B packet the server waits; every probe payload we tried
  (0x1d plain / AES / with-token, 0x0b echo, gin UserLogin) → immediate close.
  Correct next packet NOT yet identified.

## From libil2cpp.so (method bodies in asm/)
- `TCPSession2` resolved addresses in `resolved_addrs.txt`
  (metadata v31 token → .rela.dyn addend → codeGenModule methodPointers, base 0xa7fe198).
- `SecPlayerLoginReq` fields: area_id u32 (3 = WiFi, 1 = cellular),
  client_version_code str, client_architecture u32, is_new_client u32,
  is_reconnect u32.
- `SecPlayerLogin(Boolean isReconnect)` @ 0x6334b00:
  - builds SecPlayerLoginReq (.ctor @ 0x40cf4fc)
  - area_id from network-reachability check (==4 → 3, else 1)
  - client_architecture = f(SystemInfo), clamped {1..4}
  - is_new_client = !this->0x26 (first login = 1)
  - sends with **cmd = 0x1d**, w2 = 6, w5 = 1 → call 0x336fa74
- `TCPSession2.Send(cmd, data, count, region)` @ 0x6d8e9e0: builds packet
  object {0x10: byte cmd, 0x11: byte region, 0x18: byte[] payload},
  payload AES-encrypted via `Encrypt` when watermark global (0x1c21) set.
- `CreateAes(key, iv)` @ 0x6d914e8, `Encrypt(aes, data)` @ 0x6d92228.

## Next steps to crack the post-9B step
1. Disassemble 0x336fa74 (Send wrapper from SecPlayerLogin) → exact wire
   serialization of the cmd 0x1d packet (header bytes around the AES body).
2. Disassemble TCPUnSerializeHandler target (OnRecvDataThread dispatcher) to
   learn what the client expects after the 0x0b keystone.
3. Re-probe with correct serialization once step 1 gives the header layout.
