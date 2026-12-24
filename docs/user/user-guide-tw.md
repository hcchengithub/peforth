# peforth 2.1.4 使用者指南 (User Guide)

**適用版本：** `peforth v2.1.4`
> **"Forth drives Forth; Python provides host primitives."**  
> **"You describe what you want. AI writes the Forth."**

- **手冊架構：**
  - [Part I：日常使用](#part-i日常使用)（第 1–6 章：認識 peforth、快速開始與模型切換、Forth 互動與即時開發、Skills 專業指引、電腦操作與周邊工具、安全核准與任務控制）
  - [Part II：進階用途](#part-ii進階用途)（第 7–10 章：Runtime 與設定管理、Session 記憶與對話管理、診斷資料庫與 run-monitor、底層 Forth 與 Python 互通）
  - [附錄：常用指令與快捷鍵速查總表](#附錄peforth-常用指令速查總表)
- **英文版指南：** [English User Guide](user-guide-en.md)。
- **核心架構與底層原理：** 請參閱 [peforth 核心架構與開發者指南](../development/peforth-developer-guide-tw.md)。
- **為什麼 AI 能調用整個系統的 Forth Words：** 請參閱 [架構解析文件](why-ai-can-use-forth-words-as-functions-tw.md)。
- **快速安裝與環境需求：** 請參閱 repository 根目錄的 [README.md](../../README.md)。

---

# Part I：日常使用

> 本手冊預設讀者不需要預先精通 Forth 語言或編譯器技術。**Part I** 聚焦在終端機命令列與 `chat>` 互動介面下的日常工作，協助您運用自然語言搭配確定性的 Forth 工具完成各項任務。

---

## 第 1 章：認識 peforth

### 什麼是 peforth？
**peforth** 是一個以 Python 為宿主語言、專為 AI 協同設計的現代 Forth 程式設計環境。它結合了 Forth 語言極致精簡的堆疊虛擬機（Stack Machine）、即時互動解譯能力，以及 Python 龐大成熟的套件生態系。

### 透過 AI 探索 peforth 原始碼倉庫

若想取得以實際實作為依據的解說，可在 GitHub Copilot 或 Chrome 的 Gemini 側邊欄等具備 repository 上下文的程式助理中開啟 peforth 倉庫，並提供相關檔案。接著可以請助理沿著原始碼追查某項功能、解釋設計考量，或比對文件與實作。當使用指南沒有涵蓋某個細節時，這種方式尤其有用：使用指南適合作為操作參考，探索原始碼則可深入了解實作。

在傳統軟體中，Forth 通常運行在封閉且平坦的記憶體沙盒中；而在 peforth 裡：
- **Forth 負責主導邏輯與排程**：控制互動流程、編譯新詞、組織工作管線。
- **Python 負責提供底層原語與系統設施**：直接存取檔案系統、作業系統 API、網路協定與 SQLite 資料庫。

### peforth 與常見 AI CLI 的差異

| 比較維度 | 常見 AI CLI 工具 | peforth 環境 |
| :--- | :--- | :--- |
| **工具擴充性** | 工具選單固定，新增功能必須修改底層程式並手寫 JSON Schema | **元工具（Meta-Tool）機制**：只要詞典中存在的 Word，AI 均可立即調用 |
| **指令確定性** | 每次高度依賴 LLM 生成冗長程式碼，易受幻覺影響且不易重現 | **自然語言與確定性 Word 互轉**：將驗證好的邏輯封裝為 Word，執行精確且秒級重現 |
| **開發與除錯** | 需頻繁在文字編輯器、終端機與重啟程序之間切換 | **指尖即時除錯（On-the-go）**：在同一執行環境中隨手定義、單步堆疊測試、即時覆寫 |
| **系統透明度** | 外部工具多為黑箱呼叫，LLM 僅能閱讀字串描述 | **完全內省（Introspection）**：AI 與使用者可隨時查閱任何 Word 的堆疊效應與原始碼 |

### Words 與 Skills 的分工與協同

在 peforth 中，AI 的能力來自兩大支柱：
1. **Words（確定性執行工具）**：
   - 適合清晰、穩定、重複執行的操作（如資料轉換、檔案篩選、算術計算）。
   - 特點：精確、快速、緊湊、可自由組合。
2. **Skills（情境與專業指引）**：
   - 適合需要彈性判斷、複雜情境分析或多步驟操作的標準作業程序（SOP）。
   - 特點：以 Markdown 文件為主，提供背景知識、操作範例與注意事項。

簡言之：**Skills 指引 AI 思考，Words 協助 AI 精準執行**。

延伸閱讀：〈[以 Forth Word 作為 Agent 的能力](../tutor/words%20and%20skills/forth-words-as-agent-capabilities-tw.md)〉。
另請參閱：〈[peforth Words 的確定性：Agentic AI 缺漏的那塊拼圖](peforth-words-determinism-agentic-ai-tw.md) / [English version](peforth-words-determinism-agentic-ai-en.md)〉，透過 Notepad++ 操作示範 Forth word 與 Agentic AI Skill 如何保存、呼叫及改良成功經驗。

---

## 第 2 章：快速開始、基本操作與模型切換

### 啟動 peforth

在已完成安裝的終端機（PowerShell 或 Bash）中輸入：

```text
f
```

若環境中已配置有效的 AI Provider API Key，peforth 預設會直接進入 **`chat>` 對話模式**：

```text
p e f o r t h   v 2
2.1.4

Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth.
Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.

[Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt
chat>
```

> **提示：** 若啟動時未偵測到 API Key，系統會安全降級至原生 Forth 模式（提示符為 `>`）。此時 Forth 核心運算完全正常，待配置金鑰後即可使用 AI 功能。

### 用法一：命令列 One-shot（隨叫隨用，做完即返）

當您只需要查詢單一問題、執行一段批次處理，而不希望進入常駐的互動對話時，可在終端機使用 `f -e`：

1. **直接進行單次 AI 提問：**
   ```powershell
   f -e ai: 找出本機磁碟空間使用量，並換算成 GB 摘要列出
   ```
2. **指定單輪模型執行（不更改預設設定）：**
   ```powershell
   f -e gemini: 請用三點簡述目前目錄的 git status 差異
   ```
3. **接續先前的對話脈絡：**
   每次 `f -e` 執行 AI 對話後，`stderr` 會輸出該次對話識別碼，例如 `SESSION_ID=local_...`。使用 `ai-use <session-id>` 選取該 Session，再接上 `ai:` 提出下一個問題：
   ```powershell
   f -e ai-use local_a1b2c3d4e5f67890 ai: 根據剛才查出的資訊，撰寫一份確認清單
   ```
4. **批次任務唯讀借用母版（`aside:`）：**
   若已在某個 Session 中整理好分析規則，可用 `ai-use <session-id> aside:` 將它作為唯讀上下文，逐一分析多個檔案，而不把每個檔案的提問追加到來源 Session：
   ```powershell
   $sessionId = "local_a1b2c3d4e5f67890"
   Get-ChildItem .\logs\*.log | ForEach-Object {
       f -e ai-use $sessionId aside: 依照母版規則分析檔案 $($_.FullName)，列出錯誤與重點
   }
   ```
   `aside:` 適合把既有對話當作分析範本；每次命令列呼叫仍是獨立執行。若要在同一個互動 Session 中接續並記錄新內容，請使用 `ai-use <session-id> ai: <問題>`。

#### 命令列參數速查

| 參數 | 說明 | 範例 |
| :--- | :--- | :--- |
| `-h`, `--help` | 顯示命令列參數說明 | `f -h` |
| `-l <path>` | 預先載入指定的 Forth 檔案（可重複指定，於 `-e` 之前執行） | `f -l my-tools.f -e run-job` |
| `-i`, `--interactive` | 執行完指令或檔案後保持在互動模式 | `f -i -e ai: 盤點系統狀態` |
| `-e <tokens...>` | 執行後續的 Forth 字串或 AI 請求 | `f -e 1 2 + . cr` |

---

### 用法二：互動式 `chat>` 介面

在 `chat>` 模式下，您可以直接以自然語言與 AI 討論、排查問題，並由 AI 產出相應的 Forth 指令：

```text
chat> 幫我檢查目前工作目錄下哪些檔案超過 50MB
chat> 把清單整理成 Markdown 表格，並複製到剪貼簿
```

#### 核心操作慣例：
- **發送訊息**：輸入文字後按 **Enter** 送出。
- **多行輸入**：按下 **Ctrl+J**（或先按 **Esc** 再按 **Enter**）換行。
- **中斷處理**：按 **Esc** 或 **Ctrl+C** 中斷目前輸入或執行中的串流回應。
- **Token 統計顯示**：每輪串流回應結束後，頁尾會自動顯示該輪消耗的 Token 數量。

#### 前置 `/`：直接執行 Forth 指令
在 `chat>` 模式中，輸入行若以斜線 `/` 開頭（必須是該行第一個字元，前面無空白），該行不會送給 AI，而是直接由 peforth VM 解譯執行：

```forth
chat> /10 20 + . cr
30
chat> /: double dup + ;
chat> /25 double . cr
50
chat> /words
```

#### 切換模式：`chat>` 與 `>`
- 在 `chat>` 輸入 `/forth` 可切換至原生 Forth 提示符 `>`。
- 在 `>` 提示符輸入 `chat` 可返回 `chat>` 對話模式。

---

### 模型切換機制

peforth 支援靈活的模型切換機制，可依任務性質在不同 Provider 與模型間切換：

1. **常駐切換模型**：
   - 查詢目前模型與可用清單：輸入 `/model`
   - 切換指定模型：輸入 `/model <名稱或別名>`（例如 `/model Gemini 3.8 Flash`）
   - 自然語言切換：直接在 `chat>` 說「切換到 Gemini」或「switch to o3-mini」
2. **單輪臨時切換別名（One-shot Model Alias）**：
   在輸入時以 `<別名>:` 作為開頭，僅對該次回應臨時更換模型，結束後自動恢復原預設模型，不需手動切回：
   ```text
   chat> gemini: 這段文字請幫我快速翻譯成英文
   chat> luna: 仔細檢視這段演算法的時間複雜度
   ```
   常用單輪別名支援免加前導 `/`，系統會直接識別並指派給對應的模型執行。

---

## 第 3 章：Forth 入門與即時開發除錯（On-the-go）

### 資料堆疊（Data Stack）運作機制

Forth 採用後綴表示法（Reverse Polish Notation, RPN），所有資料傳遞皆透過**資料堆疊（Data Stack）**進行：

```forth
> 12 34 + . cr
46
```
- `12`、`34`：依序將數字推入堆疊。
- `+`：取出頂端兩個數字相加，將結果推回堆疊。
- `.`：取出堆疊頂端數值並印出。
- `cr`：輸出換行字元。

#### 常用堆疊操作詞速查：
- `dup`：複製堆疊頂端項目 `( x -- x x )`
- `drop`：丟棄堆疊頂端項目 `( x -- )`
- `swap`：交換頂端兩個項目 `( x1 x2 -- x2 x1 )`
- `over`：複製次頂端項目至頂端 `( x1 x2 -- x1 x2 x1 )`
- `rot`：將第三個項目旋轉至頂端 `( x1 x2 x3 -- x2 x3 x1 )`
- `.s`：非破壞性檢視當前堆疊所有內容（除錯必備）
- `dropall`：清空資料堆疊

---

### 定義新詞與即時開發（On-the-go Development）

使用冒號 `:` 開始定義新 Word，以分號 `;` 結束：

```forth
> : celsius>fahrenheit ( c -- f )
    9 * 5 / 32 + ;
> 100 celsius>fahrenheit . cr
212
```

#### 指尖上的除錯（Interactive Debugging）
Forth 的模組化粒度非常小，每個 Word 職責單一且資料都在堆疊上。除錯時不需要設定複雜的斷點或外部 Mock：
1. 將測試資料推入堆疊。
2. 逐一呼叫 Word 的內部步驟。
3. 隨時用 `.s` 檢查中間狀態。
4. 若有錯誤，直接重新定義該 Word，詞典會自動覆蓋生效。

---

### 詞典內省與自我文件化（Introspection）

peforth 具備完整的內省機制，任何 Word 都能在終端機直接查閱說明與實作：

- **`help <pattern>`**：查詢包含特定關鍵字的 Word 說明。
  ```forth
  chat> /help square
  ```
- **`words <pattern>`**：列出符合名稱過濾條件的所有 Words。
  ```forth
  chat> /words file
  ```
- **`see <word>`**：三階段反編譯器，顯示該 Word 的完整說明、物件中繼屬性與底層原始碼。
  ```forth
  chat> /see celsius>fahrenheit
  ```

---

### 讓 AI 協助設計與演化 Words

您不需要記憶所有 Forth 原語。您可以向 AI 描述業務目標與輸入輸出規格，讓 AI 幫您產出乾淨、具備註解與安全標記的 Word：

```text
chat> 請幫我寫一個 Forth word 叫做 count-files，輸入目錄路徑字串，輸出該目錄下的檔案總數。請包含 stack effect 與註解。
```

AI 產出後，您可以直接在終端測試該 Word；若發現 edge case，只需將問題症狀告訴 AI，AI 便能在 VM 內檢視源碼、修訂並重新測試。

---

## 第 4 章：Skills — 給 AI 的專業工作指引

### 什麼是 Skill？
Skill 是存放在 `skills/` 目錄下的專業指導手冊（通常為 `SKILL.md` 搭配相關參考資料與輔助腳本）。當任務涉及跨領域專業、多步驟診斷或特定環境規範時，AI 會透過 `peforth_read_skill` 動態載入指導手冊。

### 內建 Skills 介紹

1. **`peforth-forth`**：
   - 提供 peforth v2 Forth 語法規範、詞典架構、堆疊慣例與 VM 行為準則。
   - 當 AI 需要撰寫複雜的 Forth 定義或 metaprogramming 時，會參考此 Skill。
2. **`ai-diagnostics-log-inspector`**：
   - 指引 AI 如何安全、唯讀地檢索本機與 WSL 上的 SQLite 診斷日誌（`ai-diagnostics.sqlite3`）。
   - 包含對話流程追蹤、工具調用延遲分析與錯誤重現指引。
3. **`herdr`**：
   - 當環境中具備 Herdr 多窗格終端管理工具時（`HERDR_ENV=1`），指引 AI 如何觀察鄰近窗格輸出、發送按鍵或協同排程。

---

## 第 5 章：Text-mode Computer Use、視覺辨識與周邊工具

peforth 具備多元的系統整合工具，可讓 AI 協助完成終端操作與硬體互動：

### 1. 系統命令與腳本執行
在安全核准機制把關下，AI 可透過 Forth 調用作業系統命令：
- **PowerShell 執行**：`/pwsh Get-Process`
- **WSL / Bash 執行**：`/bash ls -la /var/log`
- **實際操作範例**：[檢查 BIOS 與 EC 版本](../development/Tour%20Guides/01%20Checking-BIOS-and-EC-Versions.md)，以及[檢查 Windows Event Log](../development/Tour%20Guides/02%20Reviewing-Windows-Event-Logs.md)。




### 2. 螢幕截圖與視覺辨識（Vision）
當使用的模型支援多模態（Vision）能力時，可直接要求 AI 判讀畫面或圖片：
- **擷取全螢幕並分析**：
  ```text
  chat> 看一下我目前的螢幕畫面，右下角跳出的錯誤視窗寫了什麼？
  ```
  底層對應指令：`ai-screen`
- **擷取指定區域**：`ai-screen-region`
- **本機圖片檔案判讀**：`ai-image-file`
- **線上圖片 URL 判讀**：`ai-image-url`

### 3. 系統剪貼簿整合
- **讀取剪貼簿內容**：
  ```forth
  chat> /clipboard@ . cr
  ```
- **寫入剪貼簿**：
  ```text
  chat> 請把剛才產出的 JSON 設定複製到我的剪貼簿
  ```
  底層對應指令：`clipboard!`

### 4. Windows 原生對話框（Windows-Message-Box）
在長時間任務或重要決策時，可彈出最上層視窗與使用者互動：
```forth
chat> /s" 備份作業已完成，是否立即重啟服務？" s" 系統通知" s" YesNo" Windows-Message-Box . cr
```
支援按鈕類型：`OK`, `OKCancel`, `YesNo`, `YesNoCancel`, `RetryCancel`。
若想看如何尋找並呼叫此 Word，請參閱[顯示 Windows Message Box](../development/Tour%20Guides/03%20Windows-Message-Box-Hello-World.md)的操作示範。

### 5. 完成提示音（Nokia Tune）
當 AI 任務執行超過 30 秒時，peforth 會自動播放經典的 Nokia 短樂句提醒您任務完成，避免切換視窗時乾等。您也可以隨時手動播放：
- `/nokia`（簡短）
- `/nokia2`（標準）
- `/nokia-full`（完整曲調）

### 6. 行動裝置推播（LINE Notify）
若您需要離開座位，可配置 LINE Messaging API，讓 peforth 在任務完成時發送推播到您的手機：
```text
chat> 跑完磁碟重組後，發送一則 LINE 通知告訴我執行結果
```
底層對應指令：`line-notify`（需於 `.env` 中設定 `LINE_CHANNEL_ACCESS_TOKEN` 與 `LINE_USER_ID`）。
若要參考安裝 LINE 桌面應用程式的流程（不同於 LINE 推播通知），請見[安裝 LINE Messenger](../development/Tour%20Guides/04%20Installing-LINE-Messenger.md)。

---

## 第 6 章：安全核准與任務控制（Security Guard & Task Controls）

peforth 具備以 Word 為核心的任務安全審核模型（Task-level Security Guard）。VM 在執行 AI 任務時，會即時檢查即將被調用的 Word 是否標記為 `safe=True`。

- **安全詞（`safe=True`）**：例如純堆疊算術、讀取詞典、查閱說明、截圖等，直接放行執行，無摩擦干擾。
- **非安全詞（未標記或 `safe=False`）**：例如執行 Shell 命令、修改檔案、網路請求等，系統會主動暫停 AI 任務，等待人工審核。

### 發生核准暫停時的畫面

當 AI 呼叫需要審核的 Word 時，系統會發出警示提示音，在終端列出提案細節，並將控制權交回給您：

```text
[AI Proposes Forth Code]
Purpose: 檢查系統磁碟剩餘空間
Source:
<py>
import shutil
total, used, free = shutil.disk_usage("C:")
print(f"Free: {free // (2**30)} GB")
</py>

[Security] Approval required — Word: <py>...</py>
Task paused for security review. Options:
  /resume                continue and execute this action
  /trust-task resume     trust this task for all remaining actions
  /cancel                stop this task
  /steer <instruction>   redirect AI with new instructions
chat>
```

### 四種處理方式

1. **單次放行：`/resume`**
   - 僅允許執行目前這一個具體動作。
   - 若任務後續仍有其他非安全動作，系統仍會再次暫停提示。適合審慎把關每一步驟。
2. **信任當前任務剩餘步驟：`/trust-task resume`**
   - 信任**目前這一次 AI 任務**的剩餘執行過程，後續動作不再暫停打擾。
   - **單次即焚**：該任務結束後信任立即失效，絕非永久授權。
3. **中止取消任務：`/cancel`**
   - 立即終止當前暫停的 AI 任務。已執行的操作不會自動 Rollback，但可防止未預期的後續變更。
4. **重新引導 AI 方向：`/steer <新指示>`**
   - 放棄目前做法，直接給予新限制或改採替代方案，無需重開對話：
     ```text
     chat> /steer 不要修改設定檔，改為先將建議內容輸出到終端機供我檢視。
     ```

### 審核期間的輔助查證手段
在等待審核時，您不需要盲目猜測：
- **詢問旁白（`aside:`）**：
  輸入 `aside: 請解釋這段程式碼會存取哪些路徑？`，AI 會在獨立隔離環境為您解答，且**不破壞待審核的暫停狀態**。
- **自由執行 Forth 檢查**：
  可隨時輸入 `/help <word>` 或 `/.s` 查看環境狀況。

### 資料堆疊防護（Data Stack Guard）
若您在送出 AI 請求時堆疊上留有先前運算的殘留資料，系統會主動暫停並提示：
- 可用 `/.s` 檢視內容。
- 輸入 `/dropall resume` 清空殘留資料並繼續對話。
- 若本來就打算將堆疊資料傳給 AI，可於提問時使用 `/with-dstack ai: <問題>`。

### 批次模式預先授權（`trust-next`）
在命令列無人值守腳本（`f -e`）中，若遇到審核暫停，程式會因無法互動而報錯中斷。若確認腳本安全無虞，可在指令前加上 `trust-next`：
```powershell
f -e trust-next ai: 執行例行性資料清理
```
`trust-next` 僅對緊隨其後啟動的那一次任務生效，執行完畢即刻清除。

---

# Part II：進階用途

> 本篇提供給需要管理多套執行環境、進行歷史對話管理、分析診斷日誌，或擴充底層 Python/Forth 原語的進階開發者。

---

## 第 7 章：Runtime、安裝與統一設定管理

### 開發倉庫（Repo）與執行環境（Runtime）分離
peforth 明確區分兩者：
- **開發倉庫（Source Repo）**：用於 Git 版本控制、撰寫原始碼與執行自動化測試（`python test_all.py`）。
- **執行環境（Runtime）**：日常工作執行的目錄（預設為 `~/.peforth` 或 `%USERPROFILE%\.peforth`），包含個人設定檔、對話記錄與診斷資料庫。

#### 推薦安裝步驟（使用 `uv`）：
```powershell
# Windows PowerShell
git clone https://github.com/hcchengithub/peforth.git "$HOME\.peforth"
Set-Location "$HOME\.peforth"
uv venv
uv pip install --python .venv -e .
& "$HOME\.peforth\.venv\Scripts\f.exe"
```

```bash
# Ubuntu / WSL（請放在原生 Linux 檔案系統 ~/.peforth，避免放於 /mnt/c）
git clone https://github.com/hcchengithub/peforth.git ~/.peforth
cd ~/.peforth
uv venv
uv pip install --python .venv -e .
~/.peforth/.venv/bin/f
```

### 統一設定目錄（`~/.peforth`）與三大設定檔
首次啟動時，系統的 `bootstrap` 機制會自動檢查並初始化設定檔（不覆蓋現有檔案）：
1. **`.env`（機密憑證）**：
   存放各 Provider 的 API Key 與驗證 Token。請勿將含有真實 Key 的 `.env` 提交至 Git。
2. **`providers.yaml`（模型設定檔）**：
   定義所有可用模型的 Endpoint、模型名稱、Reasoning 參數與別名。YAML 內僅引用環境變數名稱（如 `api_key_env: "OPENAI_API_KEY"`），不寫死明文金鑰。
3. **`config.yaml`（執行期環境配置）**：
   定義 `runtime` 路徑、預設 Shell（PowerShell/WSL）、日誌記錄層級與逾時秒數。

### 安全的系統資訊檢查
在 `chat>` 輸入：
```forth
chat> /system_info stringify . cr
```
可檢視當前作業系統、Python 版本、Shell 路徑與各項設定狀態。所有敏感金鑰皆會自動遮蔽，可安心於協同除錯時分享。

---

## 第 8 章：Session 管理與無損工作延續

peforth 支援完整的對話生命週期管理與本機鏡像（`sessions.sqlite3`）：

### 雙軌模式：Stateless 與 Stateful
- **Stateless（預設）**：基於標準 `/chat/completions` API，啟動迅速、成本低廉，所有歷史記錄保存在本機 SQLite 中。
- **Stateful**：連接遠端 OpenAI Agents API Session，支援雲端持久化對話。

### 常用 Session 操作指令

1. **檢視歷史對話清單**：
   ```forth
   chat> /ai-sessions
   ```
   列出本機與遠端最近的對話項目、標題、建立時間與回合數。
2. **檢視目前或特定對話詳情**：
   ```forth
   chat> /ai-status
   chat> /ai-status local_a1b2c3d4e5f67890
   ```
   顯示該對話的模型、Token 使用量、對話摘要與輪次。
3. **切換到歷史對話接續工作**：
   ```forth
   chat> /ai-use local_a1b2c3d4e5f67890
   ```
4. **從現有 Session 開分支做實驗（`ai-fork`）**：

   當目前的對話已整理出重要背景或結論，而您想測試另一種做法、修改程式或追查不同假設時，不必在原 Session 上繼續堆疊實驗內容。先從目前 Session 建立一個 fork：
   ```forth
   chat> /ai-fork
   ```
   也可以明確指定來源 Session：
   ```forth
   chat> /ai-fork local_a1b2c3d4e5f67890
   ```
   `ai-fork` 會以來源 Session 當下的對話內容建立獨立的本機分支，並將目前工作脈絡切換到新 fork。原始 Session 保持不變，可作為參照；您可以在 fork 裡多輪修改、除錯與試驗。建立時會回報 `FORK_ID=fork_...`，之後可用 `/ai-use fork_...` 再次載入該分支。

   **適合使用 fork 的情境：** 需要保留原本工作現場，又想在新的分支中連續試不同實作、修正或分析假設。Fork 是可延續的多輪分支，不是把每個實驗結果寫回來源 Session。

5. **批次任務使用唯讀上下文（`aside:`）**：

   若目的是把一個已討論清楚的 Session 當成規則／範本，對多個輸入重複執行，通常 `aside:` 比 fork 更適合。它借用來源 Session 的上下文回答單次問題，但不把批次輸入或回答追加到來源 Session，也不需要為每個輸入建立可延續的 fork：
   ```powershell
   $sessionId = "local_a1b2c3d4e5f67890"
   Get-ChildItem .\logs\*.log | ForEach-Object {
       f -e ai-use $sessionId aside: 依照母版規則分析檔案 $($_.FullName)，列出錯誤與重點
   }
   ```
   簡單區分：**要保留分支並在其中多輪開發、除錯或實驗，用 `ai-fork`；要重複借用固定上下文處理單次／批次輸入，用 `aside:`。**

6. **開啟全新的對話（Reset）**：
   ```forth
   chat> /ai-new
   ```
   清除當前記憶體中的對話關聯，下一個提問將展開全新的乾淨 Session。
7. **對話精煉與雲端晉升（`ai-promote`）**：
   在 Stateless 模式下聊到重要成果時，可輸入 `/ai-promote`。系統會過濾中間的除錯雜訊，將精簡有價值的對話內容晉升並保存為遠端持久 Session。
8. **需要時才重建舊 Session 的工具執行時間軸（`with-timeline`）**：

   一般在 **Stateless 對話進行中**，目前 VM 記憶體裡的 `ai_messages` 已包含本次對話的內容，通常不必加 `with-timeline`。Stateful Session 的 items 則由遠端 Session 鏡像同步取得。

   這個 prefix 主要用在一個較特殊的情況：您用 `ai-use` 召回一個**先前建立、目前不在記憶體中的本機 Stateless Session**。召回的對話脈絡不一定包含當時完整的 function call 與 tool result 往返細節；若只查看一般 context，可能看得到問題與回答，卻看不清 AI 中間實際查了哪些資料、呼叫了哪些工具，以及工具回傳了什麼。`with-timeline` 會依 Session ID 從 `ai-diagnostics.sqlite3` 重建這段記錄，補足檢視過程所需的細節。

   操作順序如下：
   ```forth
   chat> /ai-use local_a1b2c3d4e5f67890
   chat> /with-timeline ai-context stringify clipboard!
   ```
   第二行會把重建後的 context（包含可從診斷資料重建的工具呼叫與結果）序列化並複製到剪貼簿，方便檢視或交給其他工具分析。診斷資料庫中必須仍有該 Session 對應的記錄；這是事後檢視，不是重新執行或重播舊任務。

   指定 Session 時，也可用 `with-timeline ai-session-context <session-id>` 查詢，不必先將它選為目前 Session。一般正在進行的 Stateless 對話不需使用此 prefix。

---

## 第 9 章：診斷資料庫、即時監控（run-monitor）與 Watchdog

### `ai-diagnostics.sqlite3` 資料庫架構
每次執行 peforth，系統都會在 `~/.peforth/db/ai-diagnostics.sqlite3` 中詳實記錄所有可觀測事件：
- `runtimes`：進程啟動與退出資訊。
- `turns`：每一輪對話的輸入、輸出、模型與耗時。
- `timeline`：精確到毫秒的事件流水帳（HTTP 請求、串流區塊、工具呼叫、安全核准）。
- `contents`：各步驟的具體文字內容。

### 即時監控視窗（`run-monitor`）
當 AI 處理龐大任務而主畫面暫時沒有輸出時，最容易引起「是不是當機了」的焦慮。
**建議另開一個獨立終端機視窗**執行：
```powershell
f -e run-monitor
```
該監控程式以**唯讀模式**持續讀取診斷資料庫，透過豐富的 Emoji 即時呈現內部動態：
- 🚀 `runtime started` / 🏁 `runtime finished`
- 🌐 `HTTP request` / 📡 `SSE streaming` / 💓 `heartbeat`
- 🛠️ `tool call` / 🙋 `approval requested` / 👍 `approval received`
- ▶️ `Forth execution`

隨時按 `Ctrl+C` 即可退出監控，完全不影響正在執行的主工作。

### 內建進度看門狗（Watchdog）
若進行中的 AI 任務連續 **5 分鐘**沒有任何客觀進度（無新事件、無串流區塊），系統會主動彈出 Windows 警告視窗，提示您檢查網路連線或任務狀態。

### 資料庫線上備份
- **線上熱備份**：`/ai-backup`（安全將資料庫快照儲存至備份目錄）。

---

## 第 10 章：揭露底層 — Forth 與 Python 雙向互通

peforth 最大的威力在於打破了語言邊界。您可以在 Forth 中直接寫 Python，也可以將 Python 函式封裝為 Forth Words。

### 1. 行內 Python 區塊（`<py> ... </py>`）
在 Forth 程式碼中，開啟標籤 ` <py> `（後方需留空格）與結尾標籤 `</py>` 之間可以直接撰寫標準 Python 程式碼：

```forth
> <py>
import os
files = len(os.listdir('.'))
vm.push(files)
</py> . cr
```
透過 `vm.push(...)`，Python 計算結果能立即推入 Forth 資料堆疊。

### 2. 便捷的物件導航語法（`::` 與 `:>`）
- **`::`（設定屬性或呼叫方法）**：
  ```forth
  > ' my-word :: safe=True
  ```
- **`:>`（取得物件屬性推上堆疊）**：
  ```forth
  > ' my-word :> name . cr
  my-word
  ```

### 3. 原生 Python Word 定義（`code ... end-code`）
若要打造高效能或依賴 Python 套件的新 Word，可使用 `code` 語法：

```forth
code get-disk-free ( -- free-gb )
    import shutil
    total, used, free = shutil.disk_usage(".")
    vm.push(free // (1024**3))
    end-code
// ( -- free-gb ) 取得當前磁碟可用空間（GB）
' get-disk-free :: safe=True
```

---

## 附錄：peforth 常用指令速查總表

### 互動與模式切換
| 指令 | 適用模式 | 說明 |
| :--- | :--- | :--- |
| `/help` | `chat>` | 顯示入門指南 |
| `/help <pattern>` | `chat>` 或 `>` | 查詢符合關鍵字的 Word 說明 |
| `/see <word>` | `chat>` 或 `>` | 三階段反編譯檢視 Word 說明與源碼 |
| `/words [filter]` | `chat>` 或 `>` | 檢索詞典名稱清單 |
| `/forth` | `chat>` | 切換至原生 Forth 提示符 `>` |
| `chat` | `>` | 返回對話提示符 `chat>` |
| `/model [spec]` | `chat>` 或 `>` | 檢視可用模型清單或切換當前模型 |
| `/bye` 或 `bye` | 全模式 | 退出 peforth 環境 |

### 任務與安全控制
| 指令 | 適用時機 | 說明 |
| :--- | :--- | :--- |
| `/resume` | 審核暫停時 | 單次放行目前動作並繼續任務 |
| `/trust-task resume` | 審核暫停時 | 信任當前任務剩餘的所有步驟 |
| `/cancel` | 審核暫停時 | 立即終止當前 AI 任務 |
| `/steer <新指示>` | 審核暫停時 | 放棄當前動作，引導 AI 轉向新方向 |
| `aside: <問題>` | 隨時或審核時 | 隔離提問，不修改主 Session 脈絡 |
| `/with-dstack ai:` | 提問時 | 明確將目前資料堆疊傳遞給 AI |
| `trust-next` | 批次腳本中 | 預先信任緊隨其後的單次 AI 任務 |

### 常用工具與周邊
| 指令 | 說明 |
| :--- | :--- |
| `/system_info stringify . cr` | 輸出遮蔽金鑰後的系統狀態環境快照 |
| `/clipboard@ . cr` | 讀取剪貼簿文字至終端 |
| `/nokia` / `/nokia2` | 播放提示鈴聲 |
| `Windows-Message-Box` | 彈出最上層 Windows 確認或訊息視窗 |
| `f -e run-monitor` | 於獨立視窗啟動即時診斷事件串流監控 |
| `/ai-sessions` | 列出歷史對話記錄 |
| `/ai-new` | 重置目前對話，開始全新對話脈絡 |

---
