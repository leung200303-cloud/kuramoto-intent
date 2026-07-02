# ═══════════════════════════════════════════════════════════
# ESP32 Agent — Dockerfile
# 基於 python:3.11-slim，安裝依賴，複製專案，暴露 8080 port
# ═══════════════════════════════════════════════════════════

FROM python:3.11-slim

LABEL maintainer="ESP32 Agent Team"
LABEL description="ESP32 Agent — 事件驅動 ESP32 串口控制面板"
LABEL version="1.0.0"

# ── 避免 Python 產生 .pyc / 緩衝 stdout ──
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# ── 系統依賴（opencv-python 需要 libgl1 + libglib2.0）──
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# ── 建立工作目錄 ──
WORKDIR /app

# ── 先複製 requirements.txt，利用 Docker layer cache ──
COPY requirements.txt .

# ── 安裝 Python 依賴 ──
RUN pip install --no-cache-dir -r requirements.txt

# ── 複製專案程式碼 ──
COPY esp32_agent.py .
COPY app-shell.html .
COPY crash_reporter.py .
COPY tray.py .

# ── 暴露 HTTP 服務埠 ──
EXPOSE 8080

# ── 啟動 ──
CMD ["python", "esp32_agent.py"]
