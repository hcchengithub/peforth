# `aside` 模式開發計畫書（`aside:` / `with-aside`）

## 1. 背景與設計目的

本設計旨在解決兩個實際使用場景的共同痛點：**「需要借用現有對話上下文來問答，但絕不能污染原 session，也不要產生新的持久化 session 垃圾」**。

1. **Batch 批次自動化重複使用母版 Session**
   - 先預備好一個包含完整背景知識、規則與範例的 `local_<id>` 作為「唯讀母版（template）」。
   - 在 batch 腳本中透過統一的 `-e` 入口搭配靜默版 `(ai-use)` 與 `aside:` 重複執行（可於前方加上 `: nokia2 ;` 靜音提示音）：
     ```bash
     f -e : nokia2 ; s" <session_id>" (ai-use) aside: <prompt>
     ```
   - 每次執行都能帶著母版的上下文回答問題，但結束後**不會**將新 turn 寫回 `<session_id>`，也**不會**在 `ai-sessions` 清單中產生新的 `local_*` 垃圾。

2. **日常對話中的「岔開話題（Aside）」**
   - 在對話進行到一半時，突然想順便問一個跟當下上下文有關（或無關）的旁支問題，但不希望這個岔題與 AI 回覆混進主對話脈絡。
   - 在 Forth 模式或 `/forth` 下使用：
     ```forth
     aside: 這段錯誤訊息的英文怎麼翻比較自然？
     with-aside ai: 這段錯誤訊息的英文怎麼翻比較自然？
     ```
   - 問完後繼續主對話，主線上下文完全不受干擾。

---

## 2. `Subagent` vs. `Aside` 核心差異

| 面向 | `subagent:` / `(subagent)` | `aside`（`aside:` / `with-aside`） |
| :--- | :--- | :--- |
| **初始上下文** | **空白開局**（只有 System Prompt + 本次 Prompt，不讀 `ai_messages`） | **唯讀借用**當前（或 `(ai-use)` 載入的）完整 `ai_messages` 副本 |
| **對主對話記憶體的影響** | 不修改 `vm.host["ai_messages"]`（但在工具內呼叫時結果會回傳給父層 AI） | **Immutable Copy**：`copy.deepcopy` 到區域變數執行，從頭到尾不寫入 `vm.host["ai_messages"]` |
| **對原 Session DB 的影響** | 不寫入原 session | 不寫入原 session |
| **Diagnostics DB 紀錄** | `remote_session_id = "subagent_<16-hex>"` | `remote_session_id = "aside_<16-hex>"`（`metadata_json` 記錄 `kind: "aside"` 與 `aside_from`） |
| **是否出現在 `ai-sessions`** | 否 | 否 |
| **適用場景** | 獨立委派任務（如 `herdr:`、`ai-cleanup:`） | Batch 重複套用母版、日常對話岔開話題 |

---

## 3. 技術實作設計

### 3.1 零風險記憶體隔離（不需「事後還原」）
- 若採用「先改 `vm.host["ai_messages"]`、結束後再還原」的作法，一旦中途發生網路錯誤、Exception 或 Ctrl+C 中斷，記憶體就可能殘留污染。
- 因此 `aside` 模式採用 **Immutable Copy**：
  - 在 `_stateless_turn_loop` 中，當 `aside=True` 時，使用 `copy.deepcopy(vm.host.get("ai_messages") or [...])` 建立區域變數 `messages`，並將本次 user prompt 加入該區域變數後送出請求。
  - 全程不寫回 `vm.host["ai_messages"]`，無論成功或失敗都零污染。

### 3.2 Diagnostics Logging 與事後清理
- 為了保留完整除錯線索（HTTP 請求、tool calls、stdout/stderr、錯誤訊息），`aside` 照常寫入 `ai-diagnostics.sqlite3`。
- `remote_session_id` 統一使用 `aside_<16-hex>`，並在 `turns.metadata_json` 標記：
  ```json
  {"kind": "aside", "aside_from": "local_xxx", "model": "...", "provider": "..."}
  ```
- 好處：
  - 出錯時可透過 `ai-diagnostics-query` 查 `aside_%` 或 `aside_from` 完整還原現場。
  - 日後資料庫瘦身時，可直接依 `remote_session_id LIKE 'aside_%'` 精準清理，絕不誤傷 `local_%` 主對話。

### 3.3 CLI 與 Forth 介面（收斂為單一 `-e` 入口）
1. **CLI 介面（`repl.f`）**：
   - CLI 只保留 `-h`、`-i`、`-l`、`-e`（移除冗餘的 `-c`、`-id`、`-a/--aside`），所有單次或批次組合皆透過 `-e` 呼叫 Forth words。
   - 若 `-e` 執行了 AI turn，結束後依最後執行的 session scope 自動於 `stderr` 輸出：
     - 正常對話：`SESSION_ID=<id>`（`local_<16-hex>` 或遠端 `sess_<id>`）
     - `aside` 對話：`ASIDE_FROM=<id>`（若有來源 session）與 `ASIDE_ID=aside_<16-hex>`
   - 純 Forth `-e` 不輸出任何 session ID 至 `stderr`。
2. **靜默 `(ai-use)` vs. 互動 `ai-use`（`ai.f`）**：
   - `(ai-use)` 靜默召回 remote 或 local session 供 batch / 腳本使用，不污染 `stdout`。
   - `ai-use` 給互動時人看，召回後印出 `Using session ...` / `Using local session ...`。
3. **Forth 前綴詞與巨集（`ai.f`）**：
   - `with-aside`（`safe=True`）透過 `vm.host["ai_pending_turn_options"]["aside"] = True` 設定單輪有效（與 `with-model`、`with-reasoning` 同機制），執行後自動重置。
   - `aside:` 為 `with-aside` + `ai:` 的語法糖，在 `chat>` 下亦可直接以 `/aside: <prompt>` 使用；未載入母版時直接記為 `aside_*`，避免在 `ai-sessions` 留下一堆 1-turn `local_*` 垃圾。
4. **`peforth` 在 Stateful（Remote `sess_...`）模式下的行為**：
   - 若使用者目前正處於 `ai_active_session_id`（Stateful 模式），執行 `aside:` / `with-aside ai:` 時**絕不能**呼叫遠端 Stateful API（否則雲端 session 會被寫入該輪對話）。而是從本地 SQLite mirror（`sessions.sqlite3`）讀出該 remote session 的歷史訊息轉為臨時 `messages`，改走 Stateless（`/chat/completions`）完成本次 aside 問答，並於 `aside_from` 記錄來源 `sess_...`。
