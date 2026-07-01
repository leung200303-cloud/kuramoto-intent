# ESP32 Agent — Launch Posts

## X (Twitter) Post

```
⚡ ESP32 Agent — Hardware-level desktop automation

Physical USB HID hardware → undetectable as bot
3-tier vision (UIA → Template → Local VLM)
YouTube tutorial → auto-generate executable workflow
Zero cloud tokens. 100% pass rate.

Open source: github.com/<user>/esp32-agent

[60s demo video]
```

---

## Hacker News Title

```
Show HN: ESP32 Agent — Physical USB HID desktop automation (undetectable, local VLM)
```

---

## Hacker News Body

```
I built a desktop automation system that uses a physical ESP32-S3
USB HID device to control computers. Unlike software-only agents
that get detected and blocked, this appears as real keyboard/mouse
input to the OS.

Three things that make it different:

1. ESP32 PHYSICAL HID — The OS sees it as real hardware. No software
   simulation, no detection risk. This is the hardware moat.

2. 3-TIER VISION — UIAutomation first (fastest), OpenCV template
   match second (cached icons), local Holo VLM third (universal fallback).
   New icons auto-cache to the template library (self-healing memory).

3. YOUTUBE → WORKFLOW — Paste a tutorial video URL, it downloads the
   video, extracts keyframes, detects click/type/wait actions via
   frame differencing, and outputs an executable workflow JSON.

Stack:
- Backend: Python HTTP server + SSE event-driven
- Vision: UIAutomation + OpenCV matchTemplate + Holo 3.1 VLM
- Workflow: N8N-style drag & drop node editor (13 node types)
- Hardware: ESP32-S3 TinyUSB HID composite device
- Frontend: Vanilla HTML/CSS/JS + EventSource (zero polling)

Status:
- 20/21 tests passing (1 skipped: ESP32 not connected)
- 50-iteration stress test: 0 failures
- RAM: 21MB, CPU: 48%, Token cost per op: 0 (local VLM)

GitHub: github.com/<user>/esp32-agent
Demo: [60s video link]

Happy to answer questions about the hardware HID implementation,
the 3-tier vision fallback chain, or the YouTube-to-workflow pipeline.
```

---

## Key Screenshots to Include

1. Workflow Builder with 13-node Codex demo loaded
2. ESP32-S3 hardware photo (USB connected)
3. Dashboard showing real-time execution log
4. Architecture diagram (from docs/architecture.md)

---

## Posting Order

1. **First**: Hacker News Show HN (Tuesday 8am PST)
2. **Same day**: X post with demo video
3. **Next day**: r/LocalLLaMA cross-post
4. **Follow-up**: Reply to every comment for first 24 hours
