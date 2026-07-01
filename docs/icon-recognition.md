# 圖標識別三層架構

## 決策樹

```
用戶指令: "點擊生成按鈕"
         ↓
    ┌────────────────┐
    │ ① UIA 底層讀取  │ ← 優先！最快最穩
    │ 讀到內部名稱？   │
    └───────┬────────┘
      YES   │   NO (自繪Canvas/無底層資訊)
            ↓
    直接定位點擊       ┌─────────────────┐
            │         │ ② 模板匹配       │ ← 本地OpenCV
            │         │ 庫入面有呢個圖標？ │
            │         └───────┬─────────┘
            │           YES   │   NO
            │                 ↓
            │         直接定位點擊    ┌──────────────────┐
            │                 │     │ ③ Holo VLM 語義識別│ ← 萬能兜底
            │                 │     │ 讀圖形含義         │
            │                 │     └───────┬──────────┘
            │                 │             ↓
            │                 │     識別成功 → 點擊
            │                 │         │
            │                 │    自動存入模板庫 (自愈記憶)
            │                 │         │
            └─────────────────┴─────────┘
                          ↓
                   🎯 雙重校驗 (OCR + Bounds ±15px)
                          ↓
                   ⏳ 等界面變化 (確認操作有效)
```

## 三層對比

| 層級 | 技術 | 速度 | 適用場景 | 限制 |
|------|------|:--:|------|------|
| ① UIA | Windows UI Automation | 最快 | 原生控件 (按鈕/輸入框) | Canvas/自繪界面讀唔到 |
| ② Template | OpenCV 圖像匹配 | 快 | 預先截圖嘅已知圖標 | 新圖標要人手加 |
| ③ VLM | Holo 3.1 多模態 | 慢但準 | 任何畫面任何圖標 | GPU 佔用 |

## VideoAgentTrek Frame-Diff (⏳ 等界面變化)

用於偵測 UI 變化、判斷界面何時穩定：

```
Frame N → Frame N+1: pixel diff
  diff > 10,000px → 顯著變化 (加載中)
  diff < 1,000px → 趨於穩定
  diff ≈ 0      → 界面靜止 → 繼續下一步
```

參考: VideoAgentTrek 論文 (大規模屏幕錄製影片拆解 GUI 操作模塊)

## 自愈記憶機制

```
第一次遇到新圖標:
  VLM 識別 → 點擊成功 → 自動裁剪 → 存入 template_lib/
  
第二次開同一軟件:
  Template 匹配 → 直接定位 → 唔使 VLM
```

## 對標技術棧

| 你嘅層級 | 開源方案 (僅參考) | 星數 |
|------|------|:--:|
| 畫面解析 | microsoft/OmniParser | ⭐21k |
| GUI Grounding | bytedance/UI-TARS | ⭐10k |
| Windows UIA | Python-UIAutomation-for-Windows | ⭐3.5k |
| Windows Agent | microsoft/UFO | ⭐16k |
| Frame-Diff | VideoAgentTrek | paper |
| 影片→Workflow | SkillForge | 商業 |

## Codex 示例

| 圖標 | UIA 讀到？ | Template 有？ | VLM 識別 |
|------|:--:|:--:|:--:|
| 🆕 新建項目 | ❌ (自繪) | ✅ (預存) | ✅ |
| ▶️ 執行/生成 | ❌ (自繪) | ✅ (預存) | ✅ |
| ⚙️ 設定 | ❌ (自繪) | ✅ | ✅ |
| 🗑️ 刪除 | ❌ (自繪) | ✅ | ✅ |
| 💾 儲存 | ✅ (原生控件) | - | - |
