#!/usr/bin/env python3
"""Zero-dependency CLI client for the local SSPA (Smart Serial Port Assistant) HTTP API.

Auto-discovers port and token from Windows HKCU\\Software\\SSPA\\SSPA\\AgentBridge
when SSPA_URL / SSPA_TOKEN are not provided.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


def read_windows_sspa_config():
    port = 27680
    token = ""
    require_token = True
    if sys.platform != "win32":
        return port, token, require_token
    try:
        import winreg

        key_path = r"Software\SSPA\SSPA\AgentBridge"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            try:
                val, _ = winreg.QueryValueEx(key, "port")
                port = int(val)
            except OSError:
                pass
            try:
                val, _ = winreg.QueryValueEx(key, "token")
                token = str(val).strip()
            except OSError:
                pass
            try:
                val, _ = winreg.QueryValueEx(key, "requireToken")
                if isinstance(val, str):
                    require_token = val.lower() not in ("false", "0", "no")
                else:
                    require_token = bool(val)
            except OSError:
                pass
    except OSError:
        pass
    return port, token, require_token


def resolve_connection(args):
    reg_port, reg_token, reg_req = read_windows_sspa_config()
    base_url = args.url or os.environ.get("SSPA_URL", "").strip()
    if not base_url:
        base_url = f"http://127.0.0.1:{reg_port}"
    base_url = base_url.rstrip("/")

    token = args.token if args.token is not None else os.environ.get("SSPA_TOKEN", "").strip()
    if not token and reg_req:
        token = reg_token
    return base_url, token


def http_json(base_url, token, method, path, body=None, timeout=65):
    url = base_url + path
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"ok": False, "error": raw or str(e)}
        return e.code, payload
    except urllib.error.URLError as e:
        return 0, {
            "ok": False,
            "error": f"Cannot connect to SSPA at {base_url}: {e.reason}. Ensure SSPA is running and Agent Bridge is enabled.",
        }


def main():
    parser = argparse.ArgumentParser(description="SSPA local Agent API CLI helper")
    parser.add_argument("--url", default=None, help="SSPA base URL (default: auto-detect or http://127.0.0.1:27680)")
    parser.add_argument("--token", default=None, help="Bearer token (default: SSPA_TOKEN env or Windows registry)")

    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health", help="Check SSPA bridge health")
    sub.add_parser("ports", help="List physical and virtual serial ports")
    sub.add_parser("status", help="Get current serial port status")

    p_open = sub.add_parser("open", help="Open a serial port")
    p_open.add_argument("port", help="Port name, e.g. COM3")
    p_open.add_argument("--baud", type=int, default=0, help="Baud rate (default: keep current UI baud)")
    p_open.add_argument("--rts", choices=["true", "false"], default=None)
    p_open.add_argument("--dtr", choices=["true", "false"], default=None)

    sub.add_parser("close", help="Close current serial port")

    p_send = sub.add_parser("send", help="Send text or hex data")
    p_send.add_argument("data", help="Text or hex string")
    p_send.add_argument("--hex", action="store_true", help="Send as hex bytes")
    p_send.add_argument("--crlf", action="store_true", help="Append \\r\\n in text mode")

    p_read = sub.add_parser("read", help="Read serial receive buffer incrementally")
    p_read.add_argument("--cursor", type=int, default=-1, help="Previous nextCursor (-1 for latest tail)")
    p_read.add_argument("--max-bytes", type=int, default=8192, help="Maximum bytes to read")
    p_read.add_argument("--format", choices=["text", "hex", "both"], default="text")

    p_sw = sub.add_parser("send-wait", help="Send command and wait for response")
    p_sw.add_argument("data", help="Command or hex payload")
    p_sw.add_argument("--hex", action="store_true", help="Send as hex bytes")
    p_sw.add_argument("--no-crlf", action="store_true", help="Do not append \\r\\n in text mode")
    p_sw.add_argument("--expect", default="", help="Substring or regex to wait for")
    p_sw.add_argument("--regex", action="store_true", help="Treat --expect as regular expression")
    p_sw.add_argument("--timeout", type=int, default=3000, help="Total timeout in ms")
    p_sw.add_argument("--idle", type=int, default=-1, help="Idle finish window in ms")
    p_sw.add_argument("--format", choices=["text", "hex", "both"], default="text")

    sub.add_parser("clear", help="Clear receive display and buffer")

    p_wf = sub.add_parser("waveform", help="Read waveform snapshot")
    p_wf.add_argument("--max-samples", type=int, default=50)

    sub.add_parser("vsp-list", help="List HWGOGE virtual serial port pairs")

    p_vadd = sub.add_parser("vsp-add", help="Create a HWGOGE virtual serial port pair")
    p_vadd.add_argument("port_a", help="First port, e.g. COM10")
    p_vadd.add_argument("port_b", help="Second port, e.g. COM11")

    p_vrm = sub.add_parser("vsp-remove", help="Remove a HWGOGE virtual serial port pair")
    p_vrm.add_argument("--bus", type=int, default=-1, help="Bus number")
    p_vrm.add_argument("--port", default="", help="Any port name in the pair, e.g. COM10")

    sub.add_parser("vsp-reset", help="Remove all HWGOGE virtual serial port pairs")

    args = parser.parse_args()
    base_url, token = resolve_connection(args)

    if args.cmd == "health":
        code, data = http_json(base_url, "", "GET", "/health")
    elif args.cmd == "ports":
        code, data = http_json(base_url, token, "GET", "/api/ports")
    elif args.cmd == "status":
        code, data = http_json(base_url, token, "GET", "/api/status")
    elif args.cmd == "open":
        body = {"port": args.port}
        if args.baud > 0:
            body["baudRate"] = args.baud
        if args.rts is not None:
            body["rts"] = args.rts == "true"
        if args.dtr is not None:
            body["dtr"] = args.dtr == "true"
        code, data = http_json(base_url, token, "POST", "/api/open", body)
    elif args.cmd == "close":
        code, data = http_json(base_url, token, "POST", "/api/close", {})
    elif args.cmd == "send":
        body = {"data": args.data, "hex": args.hex, "appendCrlf": args.crlf}
        code, data = http_json(base_url, token, "POST", "/api/send", body)
    elif args.cmd == "read":
        qs = urllib.parse.urlencode(
            {"cursor": args.cursor, "maxBytes": args.max_bytes, "format": args.format}
        )
        code, data = http_json(base_url, token, "GET", f"/api/read?{qs}")
    elif args.cmd == "send-wait":
        body = {
            "data": args.data,
            "hex": args.hex,
            "appendCrlf": (not args.no_crlf) and (not args.hex),
            "expect": args.expect,
            "regex": args.regex,
            "timeoutMs": args.timeout,
            "format": args.format,
        }
        if args.idle >= 0:
            body["idleMs"] = args.idle
        code, data = http_json(
            base_url, token, "POST", "/api/send_and_wait", body, timeout=max(10, args.timeout / 1000.0 + 10)
        )
    elif args.cmd == "clear":
        code, data = http_json(base_url, token, "POST", "/api/clear", {})
    elif args.cmd == "waveform":
        code, data = http_json(base_url, token, "GET", f"/api/waveform?maxSamples={args.max_samples}")
    elif args.cmd == "vsp-list":
        code, data = http_json(base_url, token, "GET", "/api/virtual_ports")
    elif args.cmd == "vsp-add":
        code, data = http_json(
            base_url, token, "POST", "/api/virtual_ports/add", {"portA": args.port_a, "portB": args.port_b}
        )
    elif args.cmd == "vsp-remove":
        body = {}
        if args.bus >= 0:
            body["busNum"] = args.bus
        if args.port:
            body["port"] = args.port
        code, data = http_json(base_url, token, "POST", "/api/virtual_ports/remove", body)
    elif args.cmd == "vsp-reset":
        code, data = http_json(base_url, token, "POST", "/api/virtual_ports/reset", {})
    else:
        parser.error("Unknown command")
        return 2

    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0 if (code == 200 and data.get("ok", True)) else 1


if __name__ == "__main__":
    sys.exit(main())
