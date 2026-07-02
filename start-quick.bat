@echo off
cd /d E:\hermes-visual-demo
start python esp32_agent.py --no-browser
timeout /t 3 /nobreak >nul
start http://localhost:8080
