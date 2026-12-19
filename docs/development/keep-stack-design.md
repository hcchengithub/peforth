# `peforth_run_forth` `keep_stack` 與統一輸出預算（Output Budgeting）設計規範

> **狀態**：Implemented  
> **建立日期**：2026-12-16  
> **相關檔案**：`ai.py`、`auxiliary.f`、`config.yaml`、`diagnostic_log.py`、`test_all.py`、`projectk.py`  

---

## 1. 背景與問題起點

本架構演進源於同一天內連續發現的三個環環相扣的實測問題：

1. **診斷黑盒子失明（`with-timeline ai-context` 顯示 `"{}"`）**：
   - 模型靜默呼叫兩次 `peforth_search_sessions` 撈回 8 KB+ 歷史記錄（`prompt_tokens` 增加近 2.9k），但執行 `/with-timeline ai-context` 卻只看到 `"content": "{}"`。
   - 根因：`tool_result_submitted` 原本只記時間戳沒存回傳內容，而 `with-timeline` 一律從 `ai-diagnostics.sqlite3` 重建並以 `"{}"` 覆蓋掉活在記憶體的 `ai_messages`。
   - 已修復為：所有工具回傳結果透過 `contents` 表（SHA-256 去重）並受 `logging.max_output_bytes` 保護寫入 `ai-diagnostics.sqlite3`，且活在記憶體的 session 用 `with-timeline` 時會以 `ai_messages` 回填，保證 `with-timeline` 永遠是超集合。
2. **AI 呼叫 Forth Word 後在 `DStack` 堆積垃圾與 Token 雪球膨脹**：
   - 實測 `user-profile ( -- text )` 時，AI 讀完資料後忘記照指示 `drop`，導致 `vm.dstack` 留下垃圾。
   - 檢查 `/.s` 後發現這不是單一 word 的問題：`system_info`、`run_pwsh`（含整份長篇 Markdown 檔）、`user-profile` 同時堆了 4 坨在 `vm.dstack`。
   - 由於每次 `peforth_run_forth` 都將整個 `vm.dstack` 序列化回傳給 LLM，前幾輪的殘留物件在後續每次工具呼叫都被**重複序列化送進 context**，導致單次 session 暴漲至 ~86.9k input tokens。
   - 即使 AI 記得補 `drop`，也必須**額外多跑一輪完整的 LLM round-trip**，結構上完全不合理。
3. **原本散落各處的 6 套截斷規則缺乏整體規劃**：
   - 舊實作一路開發下來陸續加了 `_OUTPUT_LIMIT = 64 KB`（`ai.py`）、`output_limit = 65536`（`auxiliary.f`）、`logging.max_output_bytes = 256 KB`（DB）、Stateless HTTP 400 重試（頭尾 800 字）、`ai-distill` 600 字，卻反而漏掉 `peforth_run_forth` 送給 LLM 的 `stdout`/`dstack` 本身完全沒有事前截斷。

---

## 2. `keep_stack` 設計規範（Deterministic Stack Hygiene）

### 2.1 為什麼否決其他候選方案

| 候選方案 | 否決原因 |
| :--- | :--- |
| **改用 `TStack` 回傳給 AI** | `projectk.py` 中 `RStack`=控制流、`TStack`=單一 `Task` 內部暫存區（`ai:` / `herdr:` 的計時器、`[for]`/`[begin]` 都在用）、`DStack`=唯一公開資料傳遞介面。`peforth_run_forth` 與外層 `(ai)` 共用同一個 `Task`，硬借 `TStack` 會與外層狀態衝突，也會逼 Forth words 分裂成人/AI 兩種介面。 |
| **假設每個 AI Task 開始時 `DStack` 為空並直接清空** | 使用者呼叫 AI 前，`DStack` 上可能本來就有工作資料，粗暴清空不可接受。 |
| **由 Word 靜態屬性決定（如 `safe=True`）** | `system_info`、`run_pwsh`、`user-profile` 皆為中性工具；留不留取決於**呼叫意圖（call-site intent）**，而非 word 本身的靜態屬性。 |
| **僅靠使用者下 One-shot Modifier（如 `with-stack`）** | 在 Forth 腳本管線雖 100% deterministic，但在 `chat>` 日常聊天時，使用者隨口說「幫我把結果放 TOS / 幫我 `dropall`」卻沒先下 modifier 會導致體驗卡頓。 |
| **放在 `(ai)` 整輪結束才清** | 無法阻擋同一個 turn 內連續多次 `peforth_run_forth` 重複序列化殘留 `dstack` 造成的 token 滾雪球。 |

### 2.2 最終定案：`peforth_run_forth` 新增 `keep_stack`（預設 `false` + 完整快照還原）

- **Schema 定義（`ai.py` `TOOLS_DEFINITION`，`AGENTS_TOOLS_DEFINITION` 自動同步）**：
  - `peforth_run_forth` 新增可選布林參數 `keep_stack`（不列入 `required`，省略時預設 `False`）。
  - **不修改 `SYSTEM_PROMPT`**：原本 `SYSTEM_PROMPT` 就無任何清 stack 指示，說明統一收斂在 `keep_stack` 參數 schema 內（單一真相來源，且關閉工具時不佔 token）。
- **失敗模式反轉**：
  - **日常查詢與執行（95%）**：AI 什麼都不用傳（預設 `false`），執行完把結果回傳給 AI 看，系統**自動還原現場**，零垃圾、零額外 round-trip、零滾雪球。
  - **刻意要修改/留值在 `DStack`（5%）**：使用者明確要求「放 TOS / 留在 stack / `drop` / `dropall`」時，AI 設 `keep_stack: true`。
- **完整快照還原語意（優於「僅裁水位」）**：
  1. 執行 `vm.evaluate(source)` 前拍下淺拷貝：`dstack_before = list(vm.dstack)`。
  2. 在 `finally` 區塊內：
     - 先擷取 `post_dstack = [repr(x) for x in vm.dstack]` 與記錄 `forth_execution_finished`（確保 `verbose` 模式仍可讀取執行後 TOS）；
     - 若 `not keep_stack`（無論正常結束、執行報錯或被使用者取消），立即原位還原 `vm.dstack[:] = dstack_before`。
     - **優點**：不只清掉多推的垃圾，也防止 AI 查詢時誤用 `.` 把使用者原有 TOS pop 掉；同時字典定義（`: foo ... ;`）存在 `vm.words`，不受還原影響。
  3. 回傳 JSON 契約：
     ```json
     {
       "stdout": "...",
       "dstack": ["..."],
       "dstack_kept": false,
       "error": null
     }
     ```
- **對 Forth Word 設計的解鎖**：
  - `user-profile`、`system_info`、`run_pwsh` 等皆可保持最道地的 Forth `( ... -- val )` 寫法；人類照常接管線（如 `user-profile clipboard!`），AI 單次呼叫讀完且不留垃圾。

---

## 3. 統一輸出預算架構（三個消費者、兩把尺、一個氣囊）

### 3.1 核心原則：對人不設限，只在 AI 與 Logging 兩個出口設閘門

```
                     ┌──▶ 1. 人類 / Forth VM（本機執行）：完全不設限
  Forth / Tool 執行 ──┼──▶ 2. LLM（API Context）：尺 1（64 KiB，Head+Tail + tmp_dir 溢出）
                     └──▶ 3. Diagnostics DB（硬碟）：尺 2（64 KiB + SHA-256 去重）
```

### 3.2 各層職責總覽

| 層級 / 設定 | 位置 | 保護對象 | 行為與策略 |
| :--- | :--- | :--- | :--- |
| **本機執行（對人不設限）** | `ai.py` (`_run_process`, `_http_result`)、`auxiliary.f` (`(pwsh)`, `(bash)`, `(sudo)`) | 人類與 Forth 腳本 | **移除所有寫死的 64 KB 截斷**（保留回傳 dict 中 `"truncated": False` 以維持既有欄位相容）。人類跑 `run_pwsh`、`run_http`、`pwsh` 皆拿完整資料。 |
| **尺 1：`ai.max_tool_result_bytes`**（預設 `65536` / 64 KiB；`0` = 不限） | `config.yaml`、`ai.py` (`_prepare_tool_result_for_llm`) | **LLM Token 與 Context Window** | **所有工具送進 LLM 前的唯一閘門**（涵蓋 Stateful & Stateless 全部工具）：<br>1. 超過 64 KiB 時，將**完整未截斷原文**寫入 `runtime.tmp_dir/tool_output_<op>_<call_id>.txt`。<br>2. 送給 LLM 的版本採 **Head + Tail（60% 頭 + 40% 尾）** 保留開頭脈絡與結尾錯誤/Traceback，並附上溢出檔路徑讓 AI 按需切片讀取。<br>3. 對 `peforth_run_forth` 優先裁切內部 `stdout`/`dstack`，**維持外層 JSON 合法**（含 `"truncated": true`、`"original_bytes"`、`"overflow_file"`），確保 LLM 與 `ai-distill` 皆可正常解析。 |
| **尺 2：`logging.max_output_bytes`**（預設 `65536` / 64 KiB；`0` = 不限） | `config.yaml`、`ai.py` (`_truncate_text_by_bytes`, `_log_tool_result_submitted`, `_build_forth_exec_log_payload`) | **硬碟 `ai-diagnostics.sqlite3`** | **單筆大輸出寫入 DB 的上限**（含 `forth_execution_finished.stdout`、`verbose` 欄位、`tool_result_submitted`），搭配 `contents` 表 **SHA-256 去重**。Run-in Rack / QT Lab 批次環境可在 `config.yaml` 調更小（如 `8192`）或設 `logging.level: "disabled"`。 |
| **安全氣囊（HTTP 400 重試）** | `ai.py` (`_truncate_latest_oversized_tool_results`) | **長對話壓線撞 Context 上限** | 免設定。就算單次工具輸出小於 64 KiB，當整場 Stateless 對話累積多輪剛好壓線觸發 HTTP 400 `context_length_exceeded` 時，不動舊歷史，只將最新一輪超過 2,000 字元的 tool output 壓成頭 800 + 尾 800 字元後自動重試一次。 |

### 3.3 `config.yaml` 對照配置

```yaml
ai:
  max_tool_result_bytes: 65536  # 64 KiB; single tool result cap sent to LLM (overflow -> tmp_dir; 0 = unlimited)

logging:
  level: "normal"               # "disabled" | "normal" | "verbose"
  max_output_bytes: 65536       # 64 KiB; single event cap stored in ai-diagnostics.sqlite3 (0 = unlimited)
```

兩把尺皆可於 `system_info` 的 `config` 區段即時檢視（`ai.max_tool_result_bytes` 與 `logging.max_output_bytes`）。

---

## 4. 設計問答與決策脈絡（Architecture Q&A）

以下保留設計討論過程中的核心提問與結論，供日後維護者與 AI 查閱背後的「Why」：

### Q1：為什麼原本用 `/with-timeline ai-context` 看不到 `peforth_search_sessions` 讀了什麼，反而不加 `with-timeline` 比較完整？
- **原因**：`with-timeline` 原本是為「重開機或 `/ai-use` 召回舊 local session（記憶體裡沒有 tool calls）」設計的，所以會去 `ai-diagnostics.sqlite3` 重建。但過去 `tool_result_submitted` 沒把非 Forth 工具結果存進 DB，重建時只好填 `"{}"` 維持格式合法，反而覆蓋掉了活在記憶體裡的 `ai_messages`。
- **結論**：`with-timeline ai-context` 只是把資料放到 TOS（**0 LLM token**），理應永遠是超集合。修正後：寫入端統一落盤（受 `logging.max_output_bytes` + SHA-256 去重保護），讀取端還原 `content_text`，且活在記憶體的 session 會以 `ai_messages` 回填。

### Q2：Run-in Rack / QT Lab 跑大量 Batch、CLKK Cloud 又要收 Session Memory，把工具結果寫進 Diagnostics DB 會不會爆掉？
- **不會混在一起**：
  1. 送上 CLKK Cloud 的 Session Memory（`ai-promote` / `ai-distill`）本來就會透過 `distill_messages_for_promotion` 濾掉 `search_words` / `search_sessions` / `read_skill` 這些查詢雜訊，不會跟著膨脹。
  2. 本機 `ai-diagnostics.sqlite3` 的 `contents` 表有 `(content_type, sha256)` 去重——跑 1,000 次 batch 重複讀同一個 skill 或 word，資料庫裡**只存 1 份**。
  3. 真正怕爆掉應該用 **設定檔控「量」**（`logging.max_output_bytes` 調小、設 `disabled`、或定期清理），而不是在程式碼裡把關鍵除錯證據變空、閹割掉黑盒子的「質」。

### Q3：如果 AI 執行完 `peforth_run_forth`，回傳的 `stdout` 非常大，AI 會不會很聰明地「只看需要的部分」而不佔那麼多 token？
- **不會！** LLM 沒有選擇性不讀已送入 prompt 的能力。只要 host 塞進 `role: "tool"` 訊息裡的每一個字元，都會被 API tokenizer 全部轉成 input tokens、**全額計費並佔滿 context window**，超過上限就會直接吃 HTTP 400。
- 因此控管 tool output 大小**100% 是 Host（`ai.py`）的責任**，這也是建立「尺 1（`ai.max_tool_result_bytes`）」統一閘門的根本原因。

### Q4：既然有了尺 1（64 KiB），為什麼還要留著 Stateless 的 HTTP 400 重試（`_truncate_latest_oversized_tool_results`）？
- 兩者防的是不同情境：
  - **尺 1（事前限速）**：防止**單次**工具呼叫噴出數百 KB 直接爆掉或狂燒 token（且超長自動寫 `tmp_dir` 讓 AI 有路可退）。
  - **HTTP 400 重試（事後氣囊）**：假設已經聊了 40 輪累積到 125k tokens（離 128k 只剩 3k），第 41 輪工具只回傳 10 KB（完全沒超過尺 1），卻剛好壓垮最後一根稻草觸發 HTTP 400。這時氣囊把最新一輪壓成頭尾 800 字重試一次，就能把整場對話救回來。

### Q5：Diagnostics Logging 隨時都在寫事件，`logging.max_output_bytes`（64 KiB）到底是「單筆上限」還是「整個 DB 總上限」？超過時會發生什麼事？
- 它是**「單筆大輸出欄位」的上限**，不是整個 DB 的總量上限。
- 實測 888 次 runtime / 208 turns / 7,914 筆事件的真實資料庫（總共僅 7.32 MB）顯示：隨時在寫的狀態事件（`http_request_started` 平均 65 B、`sse_stream_completed` 平均 130 B、`ai_turn_started` 平均 51 B）幾乎不佔空間；真正的大戶只有 `forth_execution_finished.stdout` 與 `tool_result`。
- **超過上限時**：完全不報錯、不中斷、不影響終端畫面或 `DStack`；僅在寫入 SQLite 時保留前 `max_output_bytes` 個 UTF-8 bytes（不切半中文字），尾巴加上 `...[truncated N bytes]`，並在該筆 `timeline.payload_json` 記下 `truncated: true` 與 `original_bytes`。

### Q6：為什麼最後把「尺 1」與「尺 2」的預設值都對齊為 64 KiB（`65536`）？
- 過去 `logging.max_output_bytes` 設為 256 KiB，跟尺 1（64 KiB）並列檢視時顯得偏寬鬆：`tool_result_submitted` 經過尺 1 後本來就不超過 64 KiB，且超過 64 KiB 的完整原文已經會自動落地到 `runtime.tmp_dir` 供人或 AI 查閱。
- 兩把尺統一預設為 **64 KiB（`65536`）**，心智模型最簡單一致；未來若在開發機想留更長原始 `stdout` 進 DB，或是在 Run-in Rack 想壓到 8 KiB，隨時可在 `config.yaml` 獨立調整。

---


### Q7：呼叫 AI 前若 `vm.dstack` 本來就有既有巨物，為什麼「只展開 TOS」或「Delta Stack 切片」都不適合作為通用解法？
- **問題場景**：`keep_stack: false` 根治了「AI 執行完留下垃圾、越滾越大」的問題；64 KiB 閘門也限制了單次傳輸上限。但若使用者在呼叫 AI 之前，自己先在 `vm.dstack` 留了大物件（例如 40 KB），目前 `post_dstack = [repr(x) for x in vm.dstack]` 在每一次 tool call 依然會序列化底層既有物件。
- **曾考慮的直覺解法與盲點**：
  1. **靜態深度切片（Delta Stack，`vm.dstack[depth_before:]`）**：
     - 在 Forth 裡，Word 吃掉 3 個、留下 2 個全新結果 `( a b c -- x y )` 是常態。
     - 此時 `depth_after (3) < depth_before (4)`，靜態數值切片會直接得到空串列 `[]`，明明全新計算出來的 `x` 與 `y` 反而被丟失。
  2. **只送棧頂（TOS）**：
     - 若 Word 執行了純消耗運算 `( a b c -- )` 或純 `stdout` 輸出，執行完畢時棧頂露出來的剛好就是底層原有的巨物。
     - 這會導致巨物依然被序列化送給 LLM，甚至讓 LLM 產生幻覺，誤以為底層巨物是剛剛那段代碼的回傳值。
     - 同時，傳統回傳雙值或多值的 Forth 詞（如 `/mod ( n1 n2 -- rem quot )`）的第二回傳值會被隱匿。
- **結論**：企圖在 Tool 執行完後的「出口」去猜測哪些項目是舊垃圾、哪些是新產物，在動態多變的 Forth Stack 語義下充滿矛盾與漏洞。

### Q8：為什麼確立「Chat Mode 下 Data Stack 隨時都應該是空的」才是根本解法？`with-dstack` 與 Suspend/Resume/Cancel 架構如何運作？
- **根本認知**：
  - `keep_stack=false` 本身在哲學上就已經武斷地違背了傳統 Forth「接力式 Stack 狀態機」的特性。
  - 做出這個設計，其實在架構上就等於承認：**在 Chat Mode 中，AI 的 Tool Calling 本質上是「無狀態殘留的 Function Call 沙箱」，而不是交互依賴的連續堆疊**。
  - 因此，根本解法不是在出口寫複雜的防禦程式，而是**在「進入 AI Turn 的入口」把守好邊界**。
- **具體機制設計**：
  1. **`with-dstack` 前綴詞（明確授權）**：
     - 若使用者是刻意運算好資料留在 stack 上要餵給 AI 分析，使用一貫的單次修飾詞前綴：
       ```forth
       with-dstack ai: 幫我分析目前 stack 上的這筆資料
       ```
     - 系統讀到 `with-dstack` 時，直接安靜放行，AI 透過 `dstack` 接收該資料。
  2. **非空檢測與 Suspend 掛起（防呆攔截）**：
     - 若使用者在 Chat Mode 發話（或執行 `ai:`）時沒有帶 `with-dstack` 前綴，但此時 `len(vm.dstack) > 0`：
     - 系統**不使用簡陋的 `input()` 逼人就地二選一**，而是**直接進入 Suspend（掛起）狀態**，發出終端通知並交還控制權：
       ```text
       [Data Stack Guard] Data stack is not empty (N item(s)). AI turn suspended.
         /.s                inspect the stack
         /dropall resume    clear the stack and continue  (not sure? type this)
         /resume            keep the stack and continue
         /cancel            abort this AI turn
         To pass the stack on purpose, ask with: /with-dstack ai: <your question>
       ```
     - 此警告只會出現在 Chat Mode，所以提示中的指令都帶 `/` 前綴；標題行以加粗橘色顯示，指令清單為同色不加粗（與敏感資料警告同色）。
     - 使用者可以自由用 `/.s` 檢查堆疊、確認是不是歷史殘留巨物，或手動清掉。
  3. **現成任務控制命令承接**：
     - **`resume`**：使用者處理好堆疊（或確認要帶值執行）後，恢復 AI 任務繼續。
     - **`cancel`**：使用者發現是誤留或放棄發話，安全取消該 AI 任務。
- **架構連帶優勢**：
  - 在入口守住「預設為空」之後，`peforth_run_forth` 現有的 `post_dstack = [repr(x) for x in vm.dstack]` 與 `keep_stack=false` 恢復邏輯完全不需要改動：
    - 入口為空時，`post_dstack` 裡的所有項目 100% 都是 AI 該次自己算出來的結果。
    - 完整保留多值回傳能力，不用閹割成只送 TOS。
    - 既有巨物從源頭就被擋下，徹底消滅無意識的 Token 浪費與重複序列化。

### Q9：這個設計最後是怎麼落地的？有哪些地方不是從程式碼一眼看得出來的？
- **檢查點在 `ai_turn` 入口**，AI 尚未被呼叫之前；不在 `peforth_run_forth` 內。因此 `post_dstack` 與 `keep_stack` 的邏輯完全沒有改動，這正是 Q8 的主張。
- **只擋使用者發起的 turn**。AI 在 tool 內再呼叫的子代理（`in_ai_task`）不檢查；`with_dstack` 選項也不會傳進子代理。
- **`with-dstack` 是一次性修飾詞**，與 `with-model` 等同族，在該 turn 啟動時被消費，不會殘留到下一個 turn。
- **`cancel` 取代了 `cancel-task` 與 `ai-cancel`**，不保留別名。沒有任務可取消時只印提示，不再拋 `KernelError`。
- **既有測試若先把東西放在 stack 上再呼叫 `(ai)`，必須加 `with-dstack`**，否則會被這個 guard 攔下而暫停。新寫這類測試時要注意。
- **peforth 與 ChatLKK_CLI 兩邊同步實作**；本文件兩邊各存一份，內容相同。

## 5. 驗證範圍

- `test_all.py`：
  - `TestLocalSessionRecall.test_tool_result_submitted_persisted_truncated_and_recalled_by_with_timeline`：驗證 `contents` SHA-256 去重、`logging.max_output_bytes` 截斷、`with-timeline` 還原與記憶體回填。
  - `TestLocalSessionRecall.test_peforth_run_forth_keep_stack_default_restore_and_opt_in`：驗證 Stateful / Stateless 的 `keep_stack` schema、預設快照還原（推值／誤 pop／報錯）、`keep_stack=True` 保留與 `dropall`。
  - `TestLocalSessionRecall.test_unified_output_budget_human_uncapped_and_llm_gate_with_tmp_overflow`：驗證人類呼叫 `run_pwsh` / `_http_result` 超過 64 KB **不被截斷**；AI 經由 `_prepare_tool_result_for_llm` 超過 `ai.max_tool_result_bytes` 時，保留 Head+Tail、維持 `peforth_run_forth` 外層 JSON 合法、並在 `runtime.tmp_dir` 寫出完整未截斷的 overflow 暫存檔。
