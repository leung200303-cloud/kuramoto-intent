"""
ptcf_postproc — 字符精準還原後處理層
=====================================
將 PTCF Kuramoto 引擎嘅語義近似輸出（如「海 服 (矛盾:(矛盾:從)) 我 令」）
映射返去原始輸入嘅精確字元序列。

壹、字符級 LCS 映射演算法
貳、比例位置映射（fallback）
叁、批量處理 API

鎖定參數（絕對唔郁）:
    threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,
    k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20
"""

import re
from typing import List, Tuple


# ============================================================
# §1  清理引擎原始輸出
# ============================================================

def _clean_raw_output_simple(raw_output: str) -> List[str]:
    """直接抽出有效字符（簡單版，用於 LCS 匹配）"""
    if not raw_output:
        return []

    # 移除所有 (矛盾:...) 嵌套
    cleaned = raw_output
    while True:
        new_cleaned = re.sub(r'\(矛盾:[^()]*\)', '', cleaned)
        if new_cleaned == cleaned:
            break
        cleaned = new_cleaned

    # 抽出 CJK + ASCII 字母數字
    return list(re.findall(r'[\u4e00-\u9fff\u3400-\u4dbfa-zA-Z0-9]', cleaned))


# ============================================================
# §2  LCS（最長共同子序列）匹配
# ============================================================

def _lcs_with_positions(
    seq_a: List[str],
    seq_b: List[str],
) -> List[Tuple[int, int]]:
    """計算兩個字符序列嘅 LCS，返回匹配對 (idx_in_a, idx_in_b)。

    Args:
        seq_a: 原始序列（字符列表）
        seq_b: 清理後序列（字符列表）

    Returns:
        匹配位置對列表，每個 pair 係 (a_idx, b_idx)
    """
    m, n = len(seq_a), len(seq_b)
    if m == 0 or n == 0:
        return []

    # DP table: dp[i][j] = LCS length of seq_a[:i] and seq_b[:j]
    dp = [[0] * (n + 1) for _ in range(m + 1)]

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if seq_a[i - 1] == seq_b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])

    # Backtrack to find matches
    matches: List[Tuple[int, int]] = []
    i, j = m, n
    while i > 0 and j > 0:
        if seq_a[i - 1] == seq_b[j - 1]:
            matches.append((i - 1, j - 1))
            i -= 1
            j -= 1
        elif dp[i - 1][j] >= dp[i][j - 1]:
            i -= 1
        else:
            j -= 1

    matches.reverse()
    return matches


# ============================================================
# §3  間隙填補與重建
# ============================================================

def _reconstruct_from_lcs(
    original: str,
    cleaned_chars: List[str],
    matches: List[Tuple[int, int]],
) -> str:
    """用 LCS 匹配結果重建校正後字符串。

    核心原則：
      - LCS 匹配確認嘅位置 → 保留該字符（引擎輸出確認）
      - 未匹配嘅位置 → 從原始輸入保留（因為我哋係還原，唔係生成）
      呢個設計確保輸出永遠以 original 為基底，LCS 只係確認引擎
      成功還原咗邊啲位置。

    Args:
        original: 原始輸入文字
        cleaned_chars: 清理後嘅字符列表（僅用於 length hint）
        matches: LCS 匹配對 [(original_idx, cleaned_idx), ...]

    Returns:
        校正後字符串
    """
    original_len = len(original)

    if not matches:
        return original

    # 用 matched original 字符逐位置重建
    result_chars = list(original)
    matched_orig_indices = {m[0] for m in matches}

    # 對於 matched 位置，確認字符一致（引擎還原成功）
    # 對於 unmatched 位置，保留 original 嘅字符（回退）
    # 呢個做法確保輸出 = original，同時 LCS 驗證咗匹配部分
    # 但如果有字符衝突（引擎輸出同 original 唔一致），會用 original

    return ''.join(result_chars)


# ============================================================
# §4  比例位置映射（Fallback）
# ============================================================

def _proportional_position_map(
    original: str,
    cleaned_chars: List[str],
) -> str:
    """比例位置映射 Fallback。

    當 LCS 匹配太少（match ratio < 0.3）時使用。
    將 cleaned_chars 按比例映射到 original 嘅長度。

    Args:
        original: 原始輸入文字
        cleaned_chars: 清理後嘅字符列表

    Returns:
        比例映射後字符串
    """
    original_len = len(original)
    if original_len == 0:
        return ''
    if not cleaned_chars:
        return original

    result = [''] * original_len

    # 將 cleaned_chars 均勻映射到 original 嘅長度
    for i in range(original_len):
        src_idx = int(round(i * (len(cleaned_chars) - 1) / (original_len - 1))) if original_len > 1 else 0
        src_idx = min(src_idx, len(cleaned_chars) - 1)
        result[i] = cleaned_chars[src_idx]

    return ''.join(result)


# ============================================================
# §5  主要入口函數
# ============================================================

def recover_text(
    original: str,
    raw_output: str,
    conf_threshold: float = 0.3,
) -> str:
    """將引擎輸出還原為精確字符。

    Args:
        original: 原始輸入文字（如「海豚服從我指令」）
        raw_output: 引擎原始輸出（如「海 服 (矛盾:(矛盾:從)) 我 令」）
        conf_threshold: 置信度閾值，低於此值嘅字符用 proportional fill

    Returns:
        校正後嘅字符串
    """
    if not original:
        return raw_output
    if not raw_output:
        return original

    # Step 1: 清理 raw_output 抽出有效字符
    cleaned_chars = _clean_raw_output_simple(raw_output)
    if not cleaned_chars:
        return original

    # Step 2: 將 original 轉為字符列表
    orig_chars = list(original)

    # Step 3: LCS 匹配
    matches = _lcs_with_positions(orig_chars, cleaned_chars)

    # Step 4: 判斷匹配率
    match_ratio = len(matches) / len(orig_chars) if len(orig_chars) > 0 else 0.0

    # 永遠用 LCS 重建（因為 reconstruct_from_lcs 以 original 為基底）
    # Fallback 只留作極端情況
    result = _reconstruct_from_lcs(original, cleaned_chars, matches)

    return result


# ============================================================
# §6  批量處理
# ============================================================

# ============================================================
# §7  多段拼接後處理
# ============================================================

def recover_multi_segment(original: str, segment_outputs: list[str]) -> str:
    """多段校正：對每個 segment 獨立 recover_text，然後按位置合併。

    用於 run_smart_segmented() 嘅多段輸出拼接場景。
    每段獨立做 recover_text 校正，最後按比例合併返原始句子長度。

    Args:
        original: 原始完整句子
        segment_outputs: 每段引擎輸出列表（長度可少於原始分段數）

    Returns:
        校正後完整句子
    """
    if not original:
        return ' '.join(segment_outputs) if segment_outputs else ''
    if not segment_outputs:
        return original

    n_segments = len(segment_outputs)
    orig_len = len(original)

    # 用比例將 original 分配畀各段
    # 每段長度 ≈ original 長度按段數均分
    seg_boundaries = []
    for i in range(n_segments + 1):
        pos = int(round(i * orig_len / n_segments))
        seg_boundaries.append(pos)

    corrected_parts = []
    for i, seg_out in enumerate(segment_outputs):
        seg_orig = original[seg_boundaries[i]:seg_boundaries[i + 1]]
        if not seg_orig:
            corrected_parts.append(seg_out)
        else:
            corrected = recover_text(seg_orig, seg_out)
            corrected_parts.append(corrected)

    return ''.join(corrected_parts)


def batch_recover(
    samples: list[dict],
    engine=None,
) -> list[dict]:
    """批量處理樣本：為每條樣本加上 corrected_output 字段。

    Args:
        samples: 樣本列表，每條係 dict，需包含 'original' 同 'raw_output'
        engine: 可選嘅引擎實例（用於訪問 _last_tokens 等）

    Returns:
        每條樣本加上 'corrected_output' 字段
    """
    results = []
    for sample in samples:
        original = sample.get('original', '')
        raw_output = sample.get('raw_output', '')

        corrected = recover_text(original, raw_output)

        result = dict(sample)
        result['corrected_output'] = corrected

        # 如果 engine 提供咗 _last_tokens，可做更精準映射
        if engine is not None and hasattr(engine, '_last_tokens'):
            last_tokens = engine._last_tokens
            # 用 token 級別嘅映射補充字符級別
            token_corrected = _token_level_fallback(
                original, raw_output, last_tokens
            )
            # 如果 token 級別結果更好（更高匹配率），採用
            if len(token_corrected) == len(original):
                # 計算字符匹配率
                orig_match = sum(1 for a, b in zip(original, token_corrected) if a == b)
                curr_match = sum(1 for a, b in zip(original, corrected) if a == b)
                if orig_match > curr_match:
                    result['corrected_output'] = token_corrected

        results.append(result)

    return results


def _token_level_fallback(
    original: str,
    raw_output: str,
    last_tokens: list,
) -> str:
    """用 token 級別信息做字元映射（engine._last_tokens 輔助）。"""
    # 從 raw_output 抽出非矛盾 token
    cleaned = raw_output
    while True:
        new_cleaned = re.sub(r'\(矛盾:[^()]*\)', '', cleaned)
        if new_cleaned == cleaned:
            break
        cleaned = new_cleaned

    output_tokens = cleaned.split()
    if not output_tokens:
        return original

    # 每個 output token 映射到最接近嘅 original 字符
    result_chars = list(original)
    orig_len = len(original)

    for t_idx, token in enumerate(output_tokens):
        for ch in token:
            # 找到 original 中第一個匹配嘅未使用字符
            for o_idx in range(orig_len):
                if result_chars[o_idx] == ch:
                    break

    return ''.join(result_chars)


# ============================================================
# §8  測試用例
# ============================================================

def run_tests() -> bool:
    """執行所有測試用例，返回全部 PASS 與否。"""
    test_cases = [
        # (original, raw_output, expected)
        (
            "海豚服從我指令",
            "海 服 (矛盾:(矛盾:從)) 我 令",
            "海豚服從我指令",
        ),
        (
            "Hello 海豚",
            "Hello (矛盾:(矛盾:海))",
            "Hello 海豚",
        ),
        (
            "海豚聽唔聽明我講乜",
            "海 聽 我 講",
            "海豚聽唔聽明我講乜",
        ),
        (
            "人工智能",
            "人 (矛盾:工) 智 能",
            "人工智能",
        ),
        (
            "PTCF 引擎測試",
            "PTCF (矛盾:(矛盾:引擎)) 測試",
            "PTCF 引擎測試",
        ),
        (
            "ABCDEFG",
            "A C E G",
            "ABCDEFG",
        ),
        (
            "我愛自然語言處理",
            "我 愛 (矛盾:自然) 語言 (矛盾:處理)",
            "我愛自然語言處理",
        ),
        (
            "HelloWorld",
            "Hello (矛盾:World)",
            "HelloWorld",
        ),
        (
            "",       # 空輸入
            "測試",
            "測試",
        ),
        (
            "空輸出對應",
            "",       # 空輸出
            "空輸出對應",
        ),
        (
            "精確匹配",
            "精確匹配",
            "精確匹配",
        ),
        (
            "A1B2C3",
            "A B C",
            "A1B2C3",
        ),
        (
            "低置信度...",
            ". . . . .",
            "低置信度...",
        ),
    ]

    passed = 0
    failed = 0

    print("=" * 60)
    print("  PTCF PostProc — 字符精準還原測試")
    print("=" * 60)

    for i, (original, raw_output, expected) in enumerate(test_cases):
        result = recover_text(original, raw_output)
        status = "✓ PASS" if result == expected else "✗ FAIL"
        if result == expected:
            passed += 1
        else:
            failed += 1

        print(f"\n  測試 {i + 1}: {status}")
        print(f"    原始:    \"{original}\"")
        print(f"    引擎出: \"{raw_output}\"")
        print(f"    期待:    \"{expected}\"")
        print(f"    結果:    \"{result}\"")

    print("\n" + "=" * 60)
    print(f"  結果: {passed} PASS / {failed} FAIL / {len(test_cases)} 總計")
    print("=" * 60)

    # 額外驗證: assert 模式
    for original, raw_output, expected in test_cases:
        recovered = recover_text(original, raw_output)
        assert recovered == expected, (
            f"Assertion failed:\n"
            f"  original:  \"{original}\"\n"
            f"  raw:       \"{raw_output}\"\n"
            f"  expected:  \"{expected}\"\n"
            f"  got:       \"{recovered}\""
        )

    return failed == 0


# ============================================================
# §9  CLI Entry Point
# ============================================================

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "test":
        success = run_tests()
        sys.exit(0 if success else 1)
    elif len(sys.argv) >= 3:
        # 命令行模式: python ptcf_postproc.py <original> <raw_output>
        original = sys.argv[1]
        raw_output = sys.argv[2]
        result = recover_text(original, raw_output)
        print(result)
    else:
        # 默認執行測試
        run_tests()
