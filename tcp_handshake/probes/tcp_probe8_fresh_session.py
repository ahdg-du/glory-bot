#!/usr/bin/env python3
# OB56 gateway probe: fresh register -> MajorLogin -> GetLoginData (full dump)
# -> immediate TCP connect to gateway addr from login-data -> send SecPlayerLogin frame.
import socket, ssl, time, json, sys, random, uuid

sys.path.insert(0, "/opt/glory")
import guest_generator as gg  # noqa: E402

REGION = "BD"
TARGET_UID_LIKE = None


def dump_fields(d, prefix="", out=None):
    if out is None:
        out = {}
    if not isinstance(d, dict):
        return out
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            data = v.get("data", v)
            if isinstance(data, dict):
                dump_fields(data, key + ".", out)
            else:
                out[key] = data.hex() if isinstance(data, (bytes, bytearray)) else data
        else:
            out[key] = v.hex() if isinstance(v, (bytes, bytearray)) else v
    return out


def main():
    api = gg.GarenaClient()
    release_v, game_version, login_url, gop_url, app_version = gg.fetch_version_config(REGION, api.session)
    lang = gg.Config.REGION_LANG.get(REGION, "en")

    print("[1] register guest ...")
    password = gg.generate_password()
    uid = api.register_account(password, gop_url, app_version)
    if not uid:
        print("register FAILED"); return
    print("    uid:", uid)

    print("[2] grant_token ...")
    tok = api.grant_token(uid, password, gop_url, app_version)
    if not tok:
        print("grant_token FAILED"); return

    client_ip = random.choice(gg.REGIONAL_IPS.get(REGION, gg.REGIONAL_IPS["BD"]))
    device_id = f"Google|{uuid.uuid4()}"
    dev = random.choice(gg.DEVICES)
    dev_prof = {"model": dev[0], "system_software": dev[1], "gpu_renderer": dev[2], "gpu_version": dev[3]}

    print("[3] major_register ...")
    nick = gg.generate_random_name("BFB")
    mreg = api.major_register(release_v, tok["access_token"], tok["open_id"], nick, game_version, login_url, lang)
    print("    mreg:", bool(mreg))

    print("[4] major_login ...")
    mp, lp = gg.build_login_and_data_payloads(
        tok["access_token"], tok["open_id"], tok.get("platform", 4),
        game_version, lang, REGION, client_ip, device_id=device_id, device_profile=dev_prof)
    res = api.major_login(mp, login_url, release_v)
    if not res:
        print("major_login FAILED (protection bypass?)"); return
    jwt = gg.decode_protobuf_dict  # placeholder
    jwt = None
    for k in ("8", 8):
        if k in res:
            jwt = res[k]["data"] if isinstance(res[k], dict) else res[k]
            break
    server_url = None
    for k in ("10", 10):
        if k in res:
            server_url = res[k]["data"] if isinstance(res[k], dict) else res[k]
            break
    server_url = (server_url or "https://clientbp.ppmainecoonghj.com").decode() if isinstance(server_url, (bytes, bytearray)) else (server_url or "https://clientbp.ppmainecoonghj.com")
    print("    jwt len:", len(jwt) if jwt else 0, "| server:", server_url)
    if not jwt:
        print("no jwt"); return

    print("[5] GetLoginData ...")
    ld = api.get_login_data(lp, jwt, server_url, release_v)
    if not ld:
        print("GetLoginData FAILED/empty"); return
    fields = dump_fields(ld)
    print("    --- GetLoginData fields ---")
    for k in sorted(fields, key=lambda x: [int(p) if p.isdigit() else p for p in x.split(".")]):
        v = fields[k]
        if isinstance(v, str) and len(v) > 80:
            v = v[:80] + "..."
        print(f"    {k} = {v}")

    gateway = None
    for k, v in fields.items():
        if isinstance(v, str) and ":" in v and v.split(":")[-1].isdigit() and "." in v:
            gateway = v
            break
    if not gateway:
        gateway = "202.81.106.94:39699"
    print("[6] gateway:", gateway)

    host, port = gateway.split(":")
    port = int(port)
    frame = bytes.fromhex(
        "1d1900000020800106c2011a08031207322e3133322e351a0961726d36342d76386120012800")
    payload_token = json.dumps({"jwt": jwt if isinstance(jwt, str) else jwt.decode(), "uid": uid})

    def tcp_test(name, first_bytes, wait=4):
        try:
            s = socket.create_connection((host, port), timeout=6)
            s.settimeout(wait)
            if first_bytes:
                s.sendall(first_bytes)
            data = b""
            t0 = time.time()
            while time.time() - t0 < wait:
                try:
                    chunk = s.recv(4096)
                except socket.timeout:
                    break
                if not chunk:
                    break
                data += chunk
                if len(data) >= 9:
                    break
            s.close()
            print(f"    [{name}] reply {len(data)}B: {data.hex()}")
            return data
        except Exception as ex:
            print(f"    [{name}] error: {ex}")
            return b""

    print("[7] TCP tests (immediately after GetLoginData):")
    tcp_test("sec-login-frame", frame)
    tcp_test("keepalive-0219", bytes.fromhex("0219"))
    tcp_test("online-7219+uid", bytes.fromhex("7219") + int(uid).to_bytes(8, "big"))


if __name__ == "__main__":
    main()
