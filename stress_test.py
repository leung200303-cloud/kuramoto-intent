#!/usr/bin/env python3
"""
ESP32 Agent v1.0 — 100-Round Stability Stress Test
===================================================
Tests: ESP32 heartbeat, HID latency, VLM health, SQLite throughput

Usage: python stress_test.py [--rounds 100]
"""

import sys, time, sqlite3, urllib.request, json
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from workflow_esp32_agent import ESP32HID, find_esp32, ActionLogger

ROUNDS = int(sys.argv[2]) if '--rounds' in sys.argv and len(sys.argv)>2 else 100
VLM_URL = 'http://127.0.0.1:1234/health'

logger = ActionLogger().init_db()

print('='*60)
print(f'  🧪 ESP32 Agent · {ROUNDS}-Round Stress Test')
print('='*60)

# Connect ESP32
port = find_esp32()
if not port:
    print('❌ ESP32 not found! Aborting.')
    sys.exit(1)

h = ESP32HID(port)
h.open()
h.start_heartbeat(interval=3, logger=logger)
print(f'ESP32: {port} | Heartbeat: 3s | VLM: port 1234\n')

# Stats
results = {'ok': 0, 'fail': 0, 'vlm_ok': 0, 'vlm_fail': 0, 'latencies': []}
t_start = time.time()

for rnd in range(1, ROUNDS + 1):
    t0 = time.time()
    errors = []
    
    # 1. PING
    try:
        if not h.ping():
            errors.append('PING')
    except Exception as e:
        errors.append(f'PING:{e}')
    
    # 2. Minimal HID (1px move — non-disruptive)
    try:
        h.move(1, 0)
    except Exception as e:
        errors.append(f'MOVE:{e}')
    
    # 3. WAIT 50ms
    try:
        h.wait_ms(50)
    except Exception as e:
        errors.append(f'WAIT:{e}')
    
    # 4. VLM health check (every 10 rounds)
    if rnd % 10 == 0:
        try:
            resp = urllib.request.urlopen(VLM_URL, timeout=3)
            if json.loads(resp.read()).get('status') == 'ok':
                results['vlm_ok'] += 1
            else:
                results['vlm_fail'] += 1
                errors.append('VLM:unhealthy')
        except Exception as e:
            results['vlm_fail'] += 1
            errors.append(f'VLM:{e}')
    
    lat = int((time.time() - t0) * 1000)
    results['latencies'].append(lat)
    
    if errors:
        results['fail'] += 1
        logger.log_action('STRESS_FAIL', {'round': rnd, 'errors': errors}, 
                         'FAIL', lat, 'error', 'stress_test')
        print(f'  [{rnd:3d}/{ROUNDS}] ❌ {errors} ({lat}ms)')
    else:
        results['ok'] += 1
        lat_ok = results['latencies'][-10:] if len(results['latencies'])>=10 else results['latencies']
        avg_lat = sum(lat_ok) // len(lat_ok)
        if rnd % 10 == 0 or rnd <= 3 or rnd == ROUNDS:
            vlm_status = f' | VLM:{"✅" if rnd%10==0 and "VLM" not in str(errors) else "⏭️"}'
            print(f'  [{rnd:3d}/{ROUNDS}] ✅ avg_lat={avg_lat}ms | HB_age={h.last_pong_age:.1f}s{vlm_status}')
    
    # Shorter interval between rounds
    time.sleep(0.3)

h.stop_heartbeat()
h.close()
total_s = int(time.time() - t_start)

# === Results ===
print()
print('='*60)
print('  📊 STRESS TEST RESULTS')
print('='*60)

avg_lat = sum(results['latencies']) // len(results['latencies'])
max_lat = max(results['latencies'])
min_lat = min(results['latencies'])
rate = round(results['ok'] / ROUNDS * 100, 1)

print(f'  Rounds:      {ROUNDS}')
print(f'  Success:     {results["ok"]}/{ROUNDS} ({rate}%)')
print(f'  Failed:      {results["fail"]}/{ROUNDS}')
print(f'  Avg latency: {avg_lat}ms')
print(f'  Min/Max:     {min_lat}ms / {max_lat}ms')
print(f'  Total time:  {total_s}s')
print(f'  VLM checks:  {results["vlm_ok"]} OK / {results["vlm_fail"]} FAIL')

# SQLite check
db = sqlite3.connect(str(logger.db_path))
total_actions = db.execute('SELECT COUNT(*) FROM actions').fetchone()[0]
stress_actions = db.execute("SELECT COUNT(*) FROM actions WHERE node_label='stress_test'").fetchone()[0]
hb_ok = db.execute("SELECT COUNT(*) FROM heartbeats WHERE status='ok'").fetchone()[0]
hb_fail = db.execute("SELECT COUNT(*) FROM heartbeats WHERE status='fail'").fetchone()[0]
db.close()

print(f'\n  SQLite:')
print(f'    Total actions: {total_actions}')
print(f'    Stress actions: {stress_actions}')
print(f'    Heartbeats: {hb_ok} OK / {hb_fail} FAIL')

# Verdict
print()
if rate >= 99:
    print('  ✅ STABILITY: EXCELLENT (≥99%)')
elif rate >= 95:
    print('  ✅ STABILITY: GOOD (≥95%)')
elif rate >= 90:
    print('  ⚠️  STABILITY: ACCEPTABLE (≥90%)')
else:
    print('  ❌ STABILITY: NEEDS INVESTIGATION (<90%)')

print('='*60)

# Save report
report = {
    'rounds': ROUNDS,
    'success_rate': rate,
    'avg_latency_ms': avg_lat,
    'min_latency_ms': min_lat,
    'max_latency_ms': max_lat,
    'total_time_s': total_s,
    'vlm_checks_ok': results['vlm_ok'],
    'vlm_checks_fail': results['vlm_fail'],
    'heartbeats_ok': hb_ok,
    'heartbeats_fail': hb_fail,
    'total_sqlite_actions': total_actions,
}
(ROOT / 'stress_report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
print(f'  Report saved: stress_report.json')
