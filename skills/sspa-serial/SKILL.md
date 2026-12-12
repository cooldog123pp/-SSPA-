---
name: sspa-serial
description: Connect to and control the local SSPA (Smart Serial Port Assistant) desktop application over MCP or local HTTP REST API to list/open/close serial ports, send text or hex commands, run interactive AT/Shell send-and-wait debugging, read incremental serial logs, inspect real-time waveform samples, and manage HWGOGE virtual serial port pairs on Windows. Use whenever the user asks to debug a serial device, MCU, AT module, embedded board, UART log, or virtual COM port via SSPA.
---

# SSPA Serial Port Assistant Skill

Use this skill to control a running local **SSPA (Smart Serial Port Assistant)** instance so the user can observe every command, response, and waveform live in the SSPA GUI while you assist with hardware/embedded debugging.

## Prerequisites & Connection Discovery

SSPA exposes a local-only bridge on `127.0.0.1` (default port `27680`), configurable from SSPA's top menu bar: **Agent接口**.

### Option A: Native MCP Tools (Preferred if configured)
If the `sspa` MCP server is connected in your environment, call the `sspa_*` tools directly:
- `sspa_list_ports`
- `sspa_get_status`
- `sspa_open_port`
- `sspa_close_port`
- `sspa_send_data`
- `sspa_read_data`
- `sspa_send_and_wait`
- `sspa_clear_receive`
- `sspa_get_waveform`
- `sspa_list_virtual_ports`
- `sspa_add_virtual_port_pair`
- `sspa_remove_virtual_port_pair`

Users can copy the ready-made MCP config directly from SSPA → **Agent接口**:
- **Streamable HTTP MCP**: `POST http://127.0.0.1:27680/mcp` with `Authorization: Bearer <token>`
- **stdio MCP bridge**: `SSPA.exe --mcp-stdio --port 27680 --token <token>`

### Option B: Local HTTP REST API via Helper Script (Zero-dependency fallback)
If MCP is not configured, use the bundled zero-dependency Python helper `scripts/sspa_cli.py` (uses Python standard library only).

On Windows, `scripts/sspa_cli.py` automatically discovers the port and token from SSPA's local user settings (`HKCU\Software\SSPA\SSPA\AgentBridge`) when `SSPA_URL` / `SSPA_TOKEN` are not explicitly set. You can also override them with environment variables or CLI flags:
- `SSPA_URL` (default: `http://127.0.0.1:27680`)
- `SSPA_TOKEN` (from SSPA → **Agent接口** → 访问 Token)

Quick health check:
```bash
python scripts/sspa_cli.py health
python scripts/sspa_cli.py status
python scripts/sspa_cli.py ports
```

If Python is unavailable, call the REST API directly with `curl` or PowerShell `Invoke-RestMethod`:
```powershell
$headers = @{ Authorization = "Bearer $env:SSPA_TOKEN" }
Invoke-RestMethod "http://127.0.0.1:27680/api/status" -Headers $headers
```

Full machine-readable endpoint list is always served at `GET http://127.0.0.1:27680/openapi.json`.

---

## Standard Debugging Workflow

Follow this disciplined sequence to avoid corrupting the user's session or flooding context:

1. **Verify connection & current state first**
   - Call `sspa_get_status` (or `python scripts/sspa_cli.py status`).
   - If unreachable, ask the user to start SSPA and open **Agent接口** to verify the service is running.
   - If `isOpen` is already `true` on the target port, **do not close or reopen it** unless the user asked to change port or baud rate.
2. **Select and open a port (only when needed)**
   - Call `sspa_list_ports` to inspect `physicalPorts`, `virtualPairs`, and `otherVirtualPorts`.
   - Call `sspa_open_port` with `port` (e.g. `COM3`) and `baudRate` (e.g. `115200`, supports `110`–`50000000`; SSPA uses `8N1`, no flow control).
3. **Interactive commands (AT / U-Boot / RTOS / Linux Shell)**
   - Prefer `sspa_send_and_wait` over separate send + sleep + read.
   - Set `appendCrlf: true` for text commands and provide `expect` (plain substring or `regex: true`) plus a realistic `timeoutMs` (typically `2000`–`5000` ms).
   - Example (AT check):
     ```bash
     python scripts/sspa_cli.py send-wait "AT" --expect "OK" --timeout 2000
     ```
   - Example (Shell command with prompt match):
     ```bash
     python scripts/sspa_cli.py send-wait "uname -a" --expect "[#$>] $" --regex --timeout 3000
     ```
   - If the device prints variable-length output without a fixed prompt, omit `--expect` and use `--idle 300` (returns once the line is quiet for 300 ms).
4. **Incremental log reading (avoid duplicate history)**
   - Always capture `nextCursor` from `sspa_read_data` / `sspa_send_and_wait` and pass it back on the next `sspa_read_data(cursor=...)` call.
   - Never pull giant buffers blindly; keep `maxBytes` reasonable (default `8192`).
   - Example:
     ```bash
     python scripts/sspa_cli.py read --max-bytes 4096
     python scripts/sspa_cli.py read --cursor 1280 --max-bytes 4096
     ```
5. **Binary / Hex protocol debugging**
   - Pass `hex: true` when sending hex frames (spaces/colons/commas are ignored, must have even hex digits):
     ```bash
     python scripts/sspa_cli.py send "AA 55 01 02 0D" --hex
     python scripts/sspa_cli.py send-wait "AA 55 01 00" --hex --format both --idle 200 --timeout 2000
     ```
   - Request `format: "hex"` or `format: "both"` when reading binary frames so raw bytes are not lost to UTF-8 decoding.
6. **Real-time waveform analysis**
   - Call `sspa_get_waveform` (or `python scripts/sspa_cli.py waveform --max-samples 100`) to inspect bit-field definitions, frame count, and each variable's `latest`, `min`, `max`, `avg`, and `recentSamples`.
7. **Virtual serial port loopback testing (Windows)**
   - List pairs: `sspa_list_virtual_ports` / `python scripts/sspa_cli.py vsp-list`
   - Create pair (`COM1`–`COM50`): `sspa_add_virtual_port_pair(portA="COM10", portB="COM11")` / `python scripts/sspa_cli.py vsp-add COM10 COM11`
   - Remove pair: `sspa_remove_virtual_port_pair(port="COM10")` / `python scripts/sspa_cli.py vsp-remove --port COM10`
   - Note: First virtual-port write operation triggers a one-time Windows UAC prompt on the host; subsequent operations reuse the elevated session without re-prompting.

---

## REST Endpoint Reference

All `/api/*` and `/mcp` endpoints require `Authorization: Bearer <token>` when token auth is enabled in SSPA (`/health` and `/openapi.json` are always accessible locally).

| Method & Path | Body / Query | Purpose |
| --- | --- | --- |
| `GET /health` | — | Check if SSPA Agent Bridge is alive and whether auth/readOnly is enabled |
| `GET /openapi.json` | — | Fetch OpenAPI 3.0 endpoint summary |
| `POST /mcp` | JSON-RPC 2.0 | MCP Streamable HTTP (`initialize`, `tools/list`, `tools/call`, `ping`) |
| `GET /api/ports` | — | List physical, HWGOGE virtual pairs, and other virtual ports |
| `GET /api/status` | — | Current port, baud rate, RX/TX counters, `rxCursor`, pin states, mode |
| `POST /api/open` | `{"port":"COM3","baudRate":115200,"rts":false,"dtr":true}` | Open serial port |
| `POST /api/close` | `{}` | Close serial port |
| `POST /api/send` | `{"data":"AT","hex":false,"appendCrlf":true}` | Send text or hex bytes |
| `GET /api/read` | `?cursor=-1&maxBytes=8192&format=text` | Incremental read (`text` / `hex` / `both`) |
| `POST /api/send_and_wait` | `{"data":"AT","appendCrlf":true,"expect":"OK","regex":false,"timeoutMs":3000,"idleMs":250,"format":"text"}` | Send and wait for match/idle/timeout |
| `POST /api/clear` | `{}` | Clear SSPA receive display & buffer |
| `GET /api/waveform` | `?maxSamples=50` | Read waveform state and recent variable samples |
| `GET /api/virtual_ports` | — | List HWGOGE virtual port pairs & driver status |
| `POST /api/virtual_ports/add` | `{"portA":"COM10","portB":"COM11"}` | Create virtual serial port pair |
| `POST /api/virtual_ports/remove` | `{"busNum":0}` or `{"port":"COM10"}` | Remove one virtual serial port pair |
| `POST /api/virtual_ports/reset` | `{}` | Remove all HWGOGE virtual serial ports |

---

## Safety & Troubleshooting Guidelines

- **Read-only mode**: If SSPA returns an error stating it is in read-only mode (`只读模式`), do not retry write calls; inform the user and ask them to uncheck 只读模式 in **Agent接口** if they want you to send commands.
- **Unauthorized (HTTP 401)**: Token mismatch. Ask the user to verify `SSPA_TOKEN` or copy the latest MCP config from SSPA → **Agent接口**.
- **Do not clear user logs unprompted**: Avoid calling `sspa_clear_receive` unless the user asks or you explicitly need a clean capture window.
- **Dangerous hardware actions**: Before sending firmware-erase, reboot, factory-reset, or high-power actuator commands over UART, confirm with the user unless they explicitly requested that action.
