# ESP32 Agent — Quick Start (PowerShell)
# Right-click → Run with PowerShell

cd E:\hermes-visual-demo
$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
Start-Process -WindowStyle Hidden -FilePath $python -ArgumentList "esp32_agent.py --no-browser"
Start-Sleep 3
Start-Process "http://localhost:8080"
