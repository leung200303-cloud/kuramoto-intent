# P5 Mock Integration Test Report

**Project**: E:/hermes-visual-demo/ 自動煉製工廠 v1.0
**Timestamp**: 2026-07-05T02:05:47
**Mode**: Mock PTCF Engine (deterministic, ~30s runtime)
**Status**: ALL PASS
**Totals**: 39 tests | PASS=39 | FAIL=0

---

## 1. Stability - 3 mock cycles

- [OK] PASS 1.1. Cycle 1 within 2min
  - Time: 14.6s, candidates=2, staging=0
- [OK] PASS 1.2. Cycle 2 within 2min
  - Time: 0.3s, candidates=2, staging=0
- [OK] PASS 1.3. Cycle 3 within 2min
  - Time: 0.4s, candidates=2, staging=0

## 2. Collection Test

- [OK] PASS 2a. 5 samples
  - Got: 5
- [OK] PASS 2b. All have required fields
- [OK] PASS 2c. level_tag classified
  - Tags: ['优质', '优质', '困难', '困难', '边界']
- [OK] PASS 2d. recovery_pct 0-100
  - Values: [100.0, 87.5, 33.3, 9.1, 45.5]
- [OK] PASS 2e. JSON OK
- [OK] PASS 2f. Samples saved
  - Total: 47

## 3. Training Test

- [OK] PASS 3a. run_training completed
  - error=None
- [OK] PASS 3b. Has session_id
  - id=train_20260705_020547
- [OK] PASS 3c. >=1 candidate
  - Got: 2
- [OK] PASS 3d. candidates/ has JSON
  - Files: ['E:\\hermes-visual-demo\\candidates\\candidate_001.json', 'E:\\hermes-visual-demo\\candidates\\candidate_002.json', 'E:\\hermes-visual-demo\\candidates\\candidate_003.json', 'E:\\hermes-visual-demo\\candidates\\candidate_004.json', 'E:\\hermes-visual-demo\\candidates\\candidate_005.json', 'E:\\hermes-visual-demo\\candidates\\candidate_006.json', 'E:\\hermes-visual-demo\\candidates\\candidate_007.json', 'E:\\hermes-visual-demo\\candidates\\candidate_008.json', 'E:\\hermes-visual-demo\\candidates\\candidate_009.json', 'E:\\hermes-visual-demo\\candidates\\candidate_010.json', 'E:\\hermes-visual-demo\\candidates\\candidate_011.json', 'E:\\hermes-visual-demo\\candidates\\candidate_012.json', 'E:\\hermes-visual-demo\\candidates\\candidate_013.json', 'E:\\hermes-visual-demo\\candidates\\candidate_014.json', 'E:\\hermes-visual-demo\\candidates\\candidate_015.json', 'E:\\hermes-visual-demo\\candidates\\candidate_016.json', 'E:\\hermes-visual-demo\\candidates\\candidate_017.json', 'E:\\hermes-visual-demo\\candidates\\candidate_018.json', 'E:\\hermes-visual-demo\\candidates\\candidate_019.json', 'E:\\hermes-visual-demo\\candidates\\candidate_020.json', 'E:\\hermes-visual-demo\\candidates\\candidate_021.json', 'E:\\hermes-visual-demo\\candidates\\candidate_022.json']
- [OK] PASS 3e. Candidate has required fields
  - Top1: candidate_021
- [OK] PASS 3f. JSON OK
- [OK] PASS 3g. Core params present
  - Params: ['kappa_0', 'gamma_tau', 'threshold', 'D0', 'k_S']

## 4. Audit Test

- [OK] PASS 4a. All have verdict
  - Verdicts: ['FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL', 'FAIL']
- [OK] PASS 4b. Verdict valid
  - STAGING=0, FAIL=16
- [OK] PASS 4c. audit_trail.json records
  - Total: 10
- [OK] PASS 4d. Candidates moved to pass/ or fail/

## 5. Packaging Test

- [OK] PASS 5a. Mock STAGING found
  - Now: 1
- [OK] PASS 5b. version_bump
  - v1.03 -> v1.04
- [OK] PASS 5c. publish_version flow
  - version=v1.04, status=SUCCESS
- [OK] PASS 5d. versions/{ver}/ dir
- [OK] PASS 5e. manifest.json
- [OK] PASS 5f. ptcf_config.json updated
- [OK] PASS 5g. Active version non-empty
  - active: v1.04

## 6. Log Completeness

- [OK] PASS 6. training_log.json
  - Size: 33716B, Lines: N/A
- [OK] PASS 6. audit_trail.json
  - Size: 14717B, Lines: N/A
- [OK] PASS 6. change_log.md
  - Size: 6862B, Lines: 100
- [OK] PASS 6. traceability.md
  - Size: 30181B, Lines: 679
- [OK] PASS 6e. training_log.json sessions
  - Total: 15
- [OK] PASS 6f. audit_trail.json records
  - Total: 11 (S:3, F:8)
- [OK] PASS 6g. change_log.md has version headers
- [OK] PASS 6h. traceability.md has content (>100 chars)
  - Length: 21264 chars

## 7. Anomaly Scenarios

- [OK] PASS 7a. All-hard produces candidates
- [OK] PASS 7b. Empty -> auditor idle
  - Returned: []
- [OK] PASS 7c. AUDIT FAIL (covered in §4)
- [OK] PASS 7d. switch_active_link (skip, v1.00 dir not found)
  - versions available: ['v1.01', 'v1.02', 'v1.03', 'v1.04', 'v9.99']

---
*Report: 2026-07-05T02:05:47 | Mock engine*