# ESP32 Agent — Architecture

## Design Principles

1. **Hardware isolation** — ESP32 physical HID, immune to software detection
2. **UIA-first, vision-fallback** — fastest path first, universal coverage as backup
3. **Node-driven events** — SSE replaces frontend polling, idle = zero requests
4. **Self-healing memory** — new icons auto-cached, gets faster over time
5. **Security by default** — 5-layer node chain active from first launch

## System Layers

```
┌─────────────────────────────────────────────────┐
│              📱 Mobile Monitor                    │
│         (SSE passive, same WiFi)                 │
├─────────────────────────────────────────────────┤
│              🖥️ Desktop App Shell                 │
│    Dashboard | Builder | Editor | Log | Settings  │
├─────────────────────────────────────────────────┤
│  🛡️ Security Layer                                │
│  Gateway → RateLimit → Sanitize → Audit → Perm   │
├─────────────────────────────────────────────────┤
│  🧠 Brain Layer                                   │
│  Task Decomposition | ABCD Routing | Decision     │
├─────────────────────────────────────────────────┤
│  👁️ Vision Layer (3-tier fallback)                │
│  UIA → Template Match → Holo VLM                  │
├─────────────────────────────────────────────────┤
│  🖱️ Action Layer                                  │
│  ESP32 USB HID: Click | Type | Combo | Move       │
├─────────────────────────────────────────────────┤
│  📊 Output Layer                                  │
│  Log | Stats | SQLite | Notification              │
└─────────────────────────────────────────────────┘
```

## Event-Driven Architecture

```
Workflow Node executes
   ↓ push_event("node_executed")
SSE Queue → all clients receive instantly
   ↓ EventSource.onmessage
Frontend updates engine status + refreshLog()
   ↓
IDLE → zero HTTP requests (keepalive comment only)
```

No `setInterval` polling. Frontend is purely passive.

## API Endpoints

| Endpoint | Method | Purpose |
|----------|------|------|
| `/api/events` | SSE | Real-time event stream (engine status, node execution, hardware changes) |
| `/api/stats` | GET | Brain/Vision/Action counts + success rate |
| `/api/log` | GET | Last 50 log lines |
| `/api/ping` | GET | ESP32 connectivity check |
| `/api/run` | GET | Trigger workflow engine |
| `/api/task?cmd=` | GET | Send custom task from mobile |

## ESP32 HID Protocol

Serial communication at 115200 8N1 over USB CDC:

| Command | Format | Example |
|------|------|------|
| PING | `PING` | → `PONG` |
| Mouse Move | `M:dx,dy[,wheel]` | `M:100,-50` |
| Click | `CLICK:btn` | `CLICK:left` |
| Type Text | `STR:text` | `STR:Hello World` |
| Combo Keys | `C:mod+key` | `C:ctrl+v` |
| Special Key | `K:key` | `K:enter` |
| Wait | `WAIT:ms` | `WAIT:500` |

## Workflow Node Types

| Category | Nodes |
|------|------|
| 🔵 Triggers | User Command, Cron Timer |
| 🟣 Brain | Task Decompose, ABCD Route, Decision |
| 🟢 Vision | UIA Read, Screenshot, Element Detect, Screen Parse (OmniParser), Dual Verify (UI-TARS) |
| 🟡 Action | Click, Type, Combo, Move, Wait, Wait UI Change (VideoAgentTrek) |
| 🔴 Control | Condition Branch, Retry Loop |
| 🛡️ Security | Gateway, RateLimit, Sanitize, Audit, PermCheck |
| ⚪ Output | Log, Stats, Notification |
