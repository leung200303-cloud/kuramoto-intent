# P5 Real Engine Dry-Run Test Report

**Project**: E:/hermes-visual-demo/ 自動煉製工廠 v1.0
**Timestamp**: 2026-07-05T02:55:56
**Mode**: Real PTCF Engine (Dry-Run, ~5-10min runtime)
**Status**: ALL PASS
**Totals**: 18 tests | PASS=18 | FAIL=0

---

## 2. Collection Test — 5 real samples

- [OK] PASS 2a. Exactly 5 samples
  - Got: 5
- [OK] PASS 2b. All have required fields (id/input/output/recovery_pct/level_tag)
- [OK] PASS 2c. level_tag classified correctly
  - Tags: ['困难', '困难', '困难', '困难', '困难']
- [OK] PASS 2d. recovery_pct in [0, 100]
  - Values: [14.3, 12.5, 0.0, 4.5, 45.5]
- [OK] PASS 2e. JSON serializable
- [OK] PASS 2f. Samples saved to disk
  - Total on disk: 53

## 3. Training Test — 2 grid combos, candidate package structure

- [OK] PASS 3a. run_training completed without error
  - error=None
- [OK] PASS 3b. Has session_id
  - id=train_20260705_025555
- [OK] PASS 3c. At least 1 candidate
  - Got: 2
- [OK] PASS 3d. candidates/ directory has JSON files
  - Files: ['E:\\hermes-visual-demo\\candidates\\candidate_001.json', 'E:\\hermes-visual-demo\\candidates\\candidate_002.json', 'E:\\hermes-visual-demo\\candidates\\candidate_003.json', 'E:\\hermes-visual-demo\\candidates\\candidate_004.json', 'E:\\hermes-visual-demo\\candidates\\candidate_005.json', 'E:\\hermes-visual-demo\\candidates\\candidate_006.json', 'E:\\hermes-visual-demo\\candidates\\candidate_007.json', 'E:\\hermes-visual-demo\\candidates\\candidate_008.json', 'E:\\hermes-visual-demo\\candidates\\candidate_009.json', 'E:\\hermes-visual-demo\\candidates\\candidate_010.json', 'E:\\hermes-visual-demo\\candidates\\candidate_011.json', 'E:\\hermes-visual-demo\\candidates\\candidate_012.json', 'E:\\hermes-visual-demo\\candidates\\candidate_013.json', 'E:\\hermes-visual-demo\\candidates\\candidate_014.json']
- [OK] PASS 3e. Top candidate has all required fields
  - Top1: candidate_013 score=42.9106
- [OK] PASS 3f. JSON serializable
- [OK] PASS 3g. Gridded params present in candidate
  - Expected: ['kappa_0', 'gamma_tau'], Got: ['kappa_0', 'gamma_tau']

## 1. Stability — 1 real cycle (collect→train→audit→package)

- [OK] PASS 1a. Collection produced >=5 samples
  - Got: 5
- [OK] PASS 1b. Training produced candidates
  - Top candidates: 2
- [OK] PASS 1c. Audit completed
  - Results: 0 items
- [OK] PASS 1d. load_qualified_candidate returns list
  - Staging count: 0
- [OK] PASS 1e. Full cycle within 600s
  - Time: 1.4s

---
*Report: 2026-07-05T02:55:56 | Real PTCFEngine Dry-Run*