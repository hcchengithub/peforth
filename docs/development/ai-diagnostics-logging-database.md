# peforth Diagnostics Logging SQLite Database

本文介紹 peforth 自己的 SQLite 診斷記錄資料庫：它的用途、即時監看方式、資料模型，以及如何用於事後除錯。文件中的 schema 與 monitor 行為以目前 peforth 原始碼為準；未來若 schema 版本或實作改變，欄位和操作說明也應一併更新。

## 1. 範圍與名詞

peforth 使用兩種目的不同的本機 SQLite 資料庫，本文只談第一種：

- **Diagnostics logging database**（本文範圍）：記錄 peforth runtime、AI turn 和執行 timeline，用於即時觀察及除錯。預設路徑為 `~/.peforth/db/ai-diagnostics.sqlite3`；設定 `PEFORTH_CONFIG_DIR` 時，使用該設定目錄下的 `db/ai-diagnostics.sqlite3`。
- **OpenAI sessions mirror database**（本文不介紹）：快取 OpenAI Agents API stateful sessions 的資料。它有不同的用途及 schema，不是本文所說的 diagnostics database。

Diagnostics database 的紀錄可包含不同類型的 session ID，包括本機 stateless 對話，也可能包含 remote session 識別資料。因此「本文不介紹 mirror database」不代表 diagnostics database 中不會出現 remote session ID；兩者是依用途及資料模型區分，不是單憑 ID 判斷資料庫。

本文使用下列名詞：

- **Runtime**：一次 peforth 程序執行所識別的執行脈絡。
- **Session**：跨一個或多個 AI turns 的對話脈絡。
- **Turn**：一次 AI 請求及其結果。
- **Timeline event**：runtime 或 turn 執行時寫入的一筆有序事件。
- **Content**：以文字形式保存、由其他資料列透過 `content_id` 參照的內容。

## 2. 用途與記錄邊界

Diagnostics database 的目的不只是保存最後一段回答。它也保留 runtime、turn、timeline event，以及 prompt、instructions、output 等內容的關聯，讓使用者可以：

1. **執行時觀察活動**：使用 monitor 查看已記錄的事件，並留意之後新增的事件。
2. **事後追查**：由 runtime、session 或 turn 定位相關記錄，按照事件次序了解已記錄的執行過程。
3. **檢視輸入與結果**：從 `turns` 的 content references 找出 prompt、instructions 和 output，並查看 event 的狀態、錯誤、HTTP 或工具相關欄位。

這是一份診斷記錄，不是完整、可逐指令重播的執行錄影。實際可還原的細節取決於當時寫入的事件和內容；某些 payload 可能是摘要、結構化 metadata 或 content ID，而不是原始完整資料。若某事件或內容沒有被記錄，單靠 database 也無法補回。

## 3. Database 結構與資料模型

目前 schema version 為 **4**（`PRAGMA user_version`）。Database 使用 migration 演進；不同版本建立的舊檔案可能尚未包含目前所有欄位。以下介紹目前主要表格及其用途，詳細欄位以 `diagnostic_log.py` 的 schema/migration 為準。

### 3.1 主要資料表

| Table | 職責 | 主要欄位／關係 |
|---|---|---|
| `runtimes` | 記錄 peforth 執行脈絡及主機、程序、版本等資訊。 | `runtime_id` 為主鍵；包含 `process_id`、`environment`、`os_name`、`hostname`、`machine_id`、`working_directory`、`started_at`、`finished_at`、`exit_status` 等。 |
| `turns` | 記錄每個 AI turn 的開始/結束、所屬 runtime/session、狀態與錯誤。 | `turn_id` 為主鍵；`runtime_id` 指向 runtime；`remote_session_id` 保存此 turn 所屬的 session 識別字串；`prompt_content_id`、`instructions_content_id`、`output_content_id` 參照 `contents`。 |
| `timeline` | 記錄 runtime/turn 的有序診斷事件。 | `event_id` 為主鍵；含 `runtime_id`、可為空的 `turn_id`、`recorded_at`、`sequence_no`、`event_type`、session/remote turn/call 識別、HTTP/耗時/錯誤欄位、`content_id` 及 `payload_json`。 |
| `contents` | 保存可由其他記錄參照的文字內容。 | `content_id` 為主鍵；含 `content_type`、`content_text`、UTF-8 byte 數 `content_size`、`content_hash` 和建立時間。以 `(content_type, content_hash)` 唯一約束實作同型別內容的去重。 |
| `local_sessions` | 保存本機 session 的描述與彙總資料。 | `session_id` 為主鍵；含 `description`、建立/最近活動時間、`turn_count` 和 `updated_at`。它是輔助索引/摘要，不取代 `turns` 的 turn 記錄。 |

`turns` 與 `timeline` 有外鍵連到 `runtimes`、`contents` 等資料；並建立了依 runtime、session、turn、事件類型及時間查詢的索引。`local_sessions` 的摘要可由 turns 計算；列出本機 sessions 時，程式會從 `turns` 重建資料並在需要時更新摘要。因此新 turn 已寫入而摘要尚未刷新時，直接查 `local_sessions` 可能暫時看不到最新彙總；確認 turn 歷史時應查 `turns`。

### 3.2 關聯概觀

```mermaid
flowchart LR
    subgraph EXEC["執行脈絡"]
        direction LR
        R["runtimes<br/>runtime_id PK"]
        T["turns<br/>turn_id PK<br/>runtime_id FK<br/>remote_session_id"]
    end

    subgraph EVENTS["事件記錄"]
        E["timeline<br/>event_id PK<br/>runtime_id FK<br/>turn_id nullable FK<br/>session_id"]
    end

    subgraph STORE["內容儲存"]
        C["contents<br/>content_id PK<br/>content_type<br/>content_text<br/>content_hash"]
    end

    subgraph SUMMARY["Session 摘要"]
        L["local_sessions<br/>session_id PK<br/>description / turn_count"]
    end

    R -->|runtime_id| T
    R -->|runtime_id| E
    T -.->|turn_id；event 可不屬於 turn| E
    T -->|prompt_content_id| C
    T -->|instructions_content_id| C
    T -->|output_content_id| C
    E -.->|content_id，可選| C
    E -.->|payload_json 可能含 content ID| C
    T -.->|由 turns 彙整；非 FK| L

    classDef runtime fill:#dbeafe,stroke:#2563eb,color:#172554,stroke-width:2px;
    classDef turn fill:#dcfce7,stroke:#16a34a,color:#14532d,stroke-width:2px;
    classDef event fill:#fef3c7,stroke:#d97706,color:#78350f,stroke-width:2px;
    classDef content fill:#f3e8ff,stroke:#9333ea,color:#581c87,stroke-width:2px;
    classDef summary fill:#fce7f3,stroke:#db2777,color:#831843,stroke-width:2px;

    class R runtime
    class T turn
    class E event
    class C content
    class L summary
    style EXEC fill:#eff6ff,stroke:#93c5fd,stroke-width:1px
    style EVENTS fill:#fffbeb,stroke:#fcd34d,stroke-width:1px
    style STORE fill:#faf5ff,stroke:#d8b4fe,stroke-width:1px
    style SUMMARY fill:#fdf2f8,stroke:#f9a8d4,stroke-width:1px
```

一個 runtime 可以包含多個 turns；同一 session 也可能跨 runtime。`timeline` 中有些事件不屬於單一 turn（`turn_id` 可空），所以只查 `turns` 的 timeline join 可能漏掉 runtime 層級事件。`contents` 的直接參照欄位也不是所有內容的唯一入口：某些事件的 `payload_json` 會包含例如 stdout/stderr 的 content ID，查完整事件內容時要依 payload 的格式再追查。

### 3.3 Content 雜湊與去重

寫入文字內容時，peforth 會計算 UTF-8 編碼的 SHA-256 digest，將 `(content_type, content_hash)` 作為唯一鍵。相同型別且雜湊相同的文字會重用既有 `content_id`，避免重複儲存相同內容。不同 `content_type` 的內容即使文字相同，也不會因這個唯一約束而共用同一列。這是內容儲存的去重機制，不代表 timeline events 本身也會因此消失或合併。

### 3.4 Session ID 與 turn 分組

常見的 session ID 前綴包括：

- `local_<...>`：本機 stateless 對話。
- `fork_<...>`：從既有脈絡分支出的本機對話。
- `subagent_<...>`：隔離的 subagent 工作脈絡。
- `aside_<...>`：隔離的 aside/單次工作脈絡。
- `sess_...`：remote Agents API session 的識別字串；本文不介紹其 mirror database。

前綴有助於辨識脈絡，但查詢時應以完整 ID 關聯資料，不要只靠前綴。尤其同一 runtime 中可能先後開始不同的 `local_...` sessions；列出 turn 歷史時應按 `turns.remote_session_id` 過濾，而非只按 `runtime_id`。

## 4. 即時監看：`run-monitor`

peforth 提供 `run-monitor`，在前景啟動 diagnostics logging monitor。它使用目前 Python VENV 和設定的 diagnostics database；按 **Ctrl-C** 可停止並回到 Forth。

常見用法是在兩個終端並排工作：

1. 一個終端執行 `f`／peforth，進行對話或執行工作。
2. 另一個終端啟動 peforth 並執行 `run-monitor`。
3. Monitor 顯示 timeline 活動；peforth 有新事件寫入時，monitor 會在後續輪詢中輸出。

也可以直接執行 monitor script：

```powershell
python tools/peforth_logging_monitor.py
```

Monitor 預設每 **0.5 秒**輪詢一次 timeline。啟動時會先輸出資料庫中既有的事件歷史，再等待新增活動；所以它不是只顯示啟動後新增的內容。輸出會以時間、runtime 短 ID 和事件類型呈現，並可能顯示 operation、HTTP status、耗時、錯誤訊息或 subagent 資訊。連續相同的顯示事件可能合併成一行並附上重複次數。

預設 watchdog 也會監看開啟中的 runtime/turn 進度，並可用 Windows Message Box 提醒疑似停滯或 orphan 的工作。`--watchdog-off` 可關閉 watchdog 提醒，但保留 logging monitor。這是基於資料庫事件與程序狀態的監督提示，不應將提示本身當成工作必然失敗的證明。Monitor 以唯讀方式查詢資料，不負責產生診斷事件；事件由 peforth 執行流程寫入 database。SQLite WAL 讓活動中的資料庫可供讀者查詢，但 monitor 的實際偵測方式是依 `timeline.event_id` 輪詢，不是直接 tail WAL 檔案。

其他 CLI 選項可用：

```powershell
python tools/peforth_logging_monitor.py --help
```

## 5. 事後 Debug 與歷史還原

建議從較大的範圍逐步縮小：

1. 由 `runtimes` 找到目標執行脈絡（例如依 `started_at`、`environment`、`working_directory` 篩選）。
2. 由 `turns` 按 session ID 找到相關 turns，再記下目標 `turn_id`。
3. 以 `timeline.turn_id` 查該 turn 的事件，依 `event_id` 或 `sequence_no` 排序。
4. 用 `turns` 的 content IDs join `contents`，查看 prompt、instructions 和 output。
5. 若事件有 `content_id`，或 `payload_json` 包含 content ID，再查相應 `contents` 資料。

Diagnostics CLI 提供唯讀查詢及匯出工具：

```powershell
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> list-runtimes
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> runtime-timeline <runtime-id>
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> session-timeline <session-id>
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> turn-timeline <turn-id>
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> show-turn <turn-id>
python tools/ai_diagnostics.py <path-to-ai-diagnostics.sqlite3> export-turn <turn-id>
```

`show-turn` 顯示 turn 及其 prompt、instructions、output；`export-turn` 另外包含 turn timeline 和關聯的 subagent turns。工具以 SQLite read-only/query-only 模式開啟資料庫。

在 Forth 中，`with-timeline` 是一次性修飾字，可要求 `ai-context` 或指定 session 的 context 從 diagnostics database 重建完整 timeline（包含 function calls 與 tool results），而不改動記憶體中的 `ai_messages`：

```forth
with-timeline ai-context
with-timeline ai-session-context local_0123456789abcdef
```

對指定 session 的重建結果取決於 diagnostics database 中已有的 turn/event 記錄；它是方便檢視上下文的功能，不是執行重播器。

### 5.1 範例 SQL

以下查詢可用 SQLite 工具執行。請將 `?` 換成參數值，或以你所用 SQLite client 的參數綁定方式提供。

列出某個 session 的 turns：

```sql
SELECT turn_id, runtime_id, started_at, ended_at, status, output_status,
       prompt_content_id, instructions_content_id, output_content_id
FROM turns
WHERE remote_session_id = ?
ORDER BY started_at, turn_id;
```

查看指定 turn 的事件：

```sql
SELECT event_id, recorded_at, sequence_no, event_type, operation,
       http_status, elapsed_ms, error_type, error_message, payload_json
FROM timeline
WHERE turn_id = ?
ORDER BY sequence_no, event_id;
```

把指定 turn 的 prompt、instructions 和 output 展開：

```sql
SELECT t.turn_id, t.status, t.output_status,
       p.content_text AS prompt,
       i.content_text AS instructions,
       o.content_text AS output
FROM turns AS t
LEFT JOIN contents AS p ON p.content_id = t.prompt_content_id
LEFT JOIN contents AS i ON i.content_id = t.instructions_content_id
LEFT JOIN contents AS o ON o.content_id = t.output_content_id
WHERE t.turn_id = ?;
```

檢查 schema 版本及欄位：

```sql
PRAGMA user_version;
PRAGMA table_info(timeline);
```

### 5.2 解讀結果的注意事項

- 要分開看 `turns.status` 與 `turns.output_status`：它們描述 turn 結果與輸出情況，不是同一欄位。
- `timeline` 是事件記錄，不保證每個 event 都有 `turn_id`，也不保證所有 payload 都是完整原始資料。
- 遇到錯誤時，檢查 turn 的 `error_type`／`error_message`，再對照 timeline 的事件順序、HTTP 狀態與相關 payload/content。
- 如果一個 runtime 含多個 session，查詢時同時使用 session ID 和 turn ID 可避免串錯上下文。
- 全資料庫 `contents` row 數與一個 turn 參照到的內容數是兩個不同統計範圍；直接數 `turns` 的 content 欄位也可能漏掉 timeline 或 JSON payload 間接參照的內容。

## 6. 儲存、並行與敏感資料

Writer 以 SQLite **WAL** journal mode 寫入，並啟用 foreign keys；讀取端可以唯讀連線查詢。WAL 是 SQLite 的並行讀寫機制，不是另外一份診斷資料庫。使用中的 database 旁可能有 `-wal` 和 `-shm` 檔案，不應在資料庫開啟時任意刪除或只複製主 `.sqlite3` 檔作為備份。備份活動中的 SQLite database 時，應使用 SQLite online backup API 或 peforth 提供的安全備份功能，並驗證備份完整性。

Diagnostics data 可能包含使用者 prompt、agent instructions、回答、URL、工具結果、錯誤細節以及 runtime/主機資訊。它可能含敏感資料；分享 database、SQL 結果或 monitor 輸出前，應檢查並遮蔽機密、個資和內部路徑。文件範例使用佔位符，不代表可公開實際 database 內容。

## 7. 小結

peforth diagnostics logging database 以 `runtimes`、`turns`、`timeline` 和 `contents` 保存可關聯的診斷歷史，並以 `local_sessions` 提供本機 session 摘要。`run-monitor` 可在執行時查看既有及新增事件；CLI、SQL 和 `with-timeline` 則支援事後定位 turn、檢視內容及理解已記錄的執行脈絡。它的價值在於讓 debug 有跡可循，但它不是完整重播系統，也不同於 OpenAI Agents API sessions 的 mirror database。
