# 為什麼 AI 能夠把系統的 Forth Words 當作自己的 Functions？

這背後的架構設計主要建立在兩個核心觀念：**「以 Forth 互動環境作為介面」** 與 **「Forth 詞典的統一性與內省性」**。

要理解這套機制的運作方式，可以先觀察傳統 OpenAI Agent 的做法，再對照 peforth 的設計路徑。

---

## 一、常見 AI Agent 的做法：靜態的 JSON Schema 宣告

在標準的 OpenAI Function Calling / Agent 開發模式中，若希望模型調用特定功能，通常需要為每個功能撰寫對應的 JSON Schema，並在呼叫 API 時傳入 `tools` 參數清單。

### 傳統 Python 範例：
```python
from openai import OpenAI

client = OpenAI()

# 傳統做法：為每個欲開放的功能定義獨立的 JSON Schema
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "取得指定城市的目前天氣",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "城市名稱，例如 台北"}
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "讀取指定路徑的檔案內容",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "檔案的完整絕對路徑"}
                },
                "required": ["path"],
            },
        },
    },
    # 限制：若系統具備數十甚至上百個函式，
    # 每個函式都需要在此處追加獨立的 JSON Schema 宣告。
]

# 呼叫模型時，一併傳入 tools 列表
response = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "請幫我查看 c:/temp/log.txt 的內容"}],
    tools=tools,
)
```

### 這種架構的設計考量與限制：
1. **Prompt 隨功能量遞增**：當工具數量增加時，每次請求必須包含全部的 JSON Schema 定義，Context 長度與 Token 消耗會同步增加。
2. **靜態宣告**：工具是在程式碼中預先定義好的。若在程式執行過程中動態定義了新函式，AI 無法直接感知或使用，除非更新宣告並重啟服務。
3. **維護成本**：每個功能都需要獨立維護參數型別、必填欄位與說明文字。

---

## 二、peforth 的做法：以「元工具（Meta-Tool）」為核心

peforth 採取了另一種設計思維。在底層提供給 LLM 的工具清單中，並未包含個別業務功能（如讀檔、網路請求等），而是提供少量基礎工具，核心是作為執行入口的 **`peforth_run_forth`**：

```python
# 取自 peforth/ai.py
TOOLS_DEFINITION = [
    # 1. 內省工具：查詢 Forth 詞典、說明與原始碼
    {
        "type": "function",
        "function": {
            "name": "peforth_search_words",
            "description": "Search the current Forth dictionary (words, category, help, comments, source). Pure read-only.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keyword to search in word names, help strings, or comments."
                    }
                },
                "required": ["query"],
            },
        },
    },
    # 2. 記憶檢索：查詢歷史對話記錄
    {
        "type": "function",
        "function": {
            "name": "peforth_search_sessions",
            "description": "Search or read past AI conversations in the local SQLite session mirror (sessions.sqlite3).",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search terms to match against session descriptions."},
                    "session_id": {"type": "string", "description": "Optional session ID to read conversation messages."},
                    "limit": {"type": "integer", "default": 20},
                },
            },
        },
    },
    # 3. 知識檢索：按需閱讀 Skill SOP 或手冊文件
    {
        "type": "function",
        "function": {
            "name": "peforth_read_skill",
            "description": "Read full documentation or companion files for an available skill.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {"type": "string", "description": "The logical name of the skill."},
                    "file_path": {"type": "string", "description": "Optional relative path inside skill directory."},
                },
                "required": ["skill_name"],
            },
        },
    },
    # 4. 元工具（Meta-Tool）：通往 VM 的執行入口
    {
        "type": "function",
        "function": {
            "name": "peforth_run_forth",
            "description": (
                "Execute Forth source code in the user's local VM. "
                "ONLY use this tool when you genuinely need to run Forth/Python code, "
                "define words, inspect Forth state, or perform computations in Forth."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "description": "Forth source code to evaluate in the VM."},
                    "purpose": {"type": "string", "description": "Clear explanation of why this Forth code is being executed."},
                    "keep_stack": {"type": "boolean", "description": "Whether to keep changes made to Forth dstack."},
                },
                "required": ["source", "purpose"],
            },
        },
    },
    # 5. 模型切換：依使用者需求切換 Provider 或 Model
    {
        "type": "function",
        "function": {
            "name": "switch_provider",
            "description": "Switch the active AI provider, model, and reasoning effort when requested by the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "provider_or_model": {"type": "string", "description": "Target provider or model name."},
                    "reasoning": {"type": "string", "enum": ["none", "low", "medium", "high"]},
                },
                "required": ["provider_or_model"],
            },
        },
    },
]
```

工具清單中並沒有列出任何如 `read_file` 的具體功能，但 AI 卻能直接調用系統中所有的 Forth words。這主要是依賴以下四個機制互相配合。

---

## 三、核心架構機制

### 1. 「元工具（Meta-Tool）」機制：`peforth_run_forth`
* `peforth_run_forth` 的底層直接呼叫外部解譯器（Outer Interpreter，即 `dictate`）。
* AI 只需要將 Forth 程式碼字串傳入 `source`，解譯器便會在 VM 內解析並執行。
* 只要 Forth 詞典中已存在該 word，AI 即可直接寫入程式碼字串中執行，不需為每個 word 額外編寫 JSON Schema。
* 例如讀取檔案，AI 傳送：
  ```forth
  s" c:/temp/log.txt" read-file . cr
  ```
  即可完成執行並取得標準輸出。

---

### 2. Forth 詞典的統一性（Dictionary-centric Design）
Forth 的核心結構為**詞典（Dictionary）**。
* 在 Forth 中，無論是核心原語、系統模組、或是使用者剛剛定義的新詞，結構皆一致，皆為詞典中的一個項目（包含名稱、欄位、執行代碼）。
* Forth 沒有複雜的型別簽章與語法封裝，呼叫方式統一：將參數推入堆疊，接著呼叫 word 名稱。
* 這種「堆疊傳參、詞典執行」的極簡模型，適合 LLM 直接生成文字序列來操作。

---

### 3. 即時內省能力（Introspection & Reflection）
AI 之所以能正確調用既有的 words，在於環境提供了查詢詞典的途徑：
* **按需查詢**：AI 可先透過 `peforth_search_words(query="...")` 查詢相關詞彙。
* **說明與原始碼可見**：peforth 詞典記錄了每個 word 的 `help`、堆疊效應（如 `( n1 n2 -- n3 )`）、延伸說明與原始碼。
* 在呼叫前，AI 能先掌握該 word 的輸入輸出要求與副作用，進而產出正確的 Forth 程式碼。

---

### 4. Python 宿主環境的延伸性
peforth 以 Python 為宿主語言：
* Forth word 內部若包含 `<py> ... </py>` 區塊，其本質即為一段 Python 程式碼。
* 這使 Forth words 可以直接利用 Python 生態系的各類模組（檔案處理、資料庫操作、網路連線等）。
* 當詞典中尚無現成的專用 word 時，AI 亦可透過 Forth 執行一段 Python 程式碼來完成特定任務。

---

## 四、兩種架構的特點對照

| 維度 | 傳統宣告式 Agent | peforth 架構 |
| :--- | :--- | :--- |
| **功能擴充** | 撰寫函式後，需新增 JSON Schema 並重啟或重新配置 | 在環境中以 `:` 定義新 word，詞典即時更新，隨後即可調用 |
| **Prompt 開銷** | 隨著工具數量增加，傳入的 Schema 體積隨之增長 | 僅傳入固定的基礎工具定義，開銷相對穩定 |
| **資訊透明度** | 依賴 Description 文字說明 | 可透過 `peforth_search_words` 查看說明、堆疊效果與原始碼 |
| **使用方式** | 由 LLM 決定呼叫特定工具名稱與結構化參數 | LLM 產出 Forth 程式碼片段，經由元工具解譯執行 |
| **開發與修改循環** | 需切換回原始碼編輯、修改設定檔，通常需重啟程序 | 隨時在 Forth 中定義與覆寫 word，即寫即用（On-the-go） |
| **除錯便利性（Debug）** | 需依賴日誌追蹤或設定斷點，跨層追查 API Handler 與 Schema | Forth word 粒度小且依賴堆疊，可隨時在終端單獨測試與驗證結果 |
| **AI 自主除錯閉環** | 工具邏輯出錯通常需人工介入修改程式碼 | 使用者只需描述症狀，AI 能在 VM 內查源碼、重現、修正並自行驗證 |

---

## 五、開發、除錯與 AI 的自主閉環

兩種架構在實務工作流上的落差，在開發與除錯環節尤為明顯：

### 1. 即時開發與覆寫（On-the-go Development）
傳統模式下，為 Agent 增加或修正一個工具，需要走過「修改 Python 程式碼 -> 調整 JSON Schema 宣告 -> 重啟 Agent 服務」的靜態流程。

在 peforth 中，開發是在執行中即時進行的。無論是人類使用者或 AI，若發現既有的 word 需要調整，或需要一個新的組合工具，只需直接在 VM 中下達冒號定義：
```forth
: process-today-log ( -- )
    get-today-date make-log-path read-file parse-summary . cr ;
```
定義一完成，詞典便即刻載入，下一行指令就能直接調用。開發與驗證在同一進程內連續完成，無需跳出環境。

### 2. 指尖上的直覺除錯（Interactive Debugging）
Forth 的設計哲學是將任務拆解為小巧、單一職責的 words，所有資料流均顯式地透過堆疊傳遞。這帶來了極高的可觀測性：
* 當某個流程輸出不如預期時，無需架設複雜的 Mock 或追蹤深層的呼叫堆疊（Call Stack）。
* 開發者或 AI 隨時可以把測試資料推入堆疊，單獨執行其中某個 word，檢視堆疊上的中間結果。
* 透過 `see <word>` 檢視實作，透過 `help <word>` 查看說明，問題通常能在幾步堆疊操作內精準定位。

### 3. AI 的自主修復閉環（Self-Correction Loop）
最顯著的差異在於維護的主體：
* **在傳統環境中**：工具執行失敗拋錯，AI 通常只能向使用者回報錯誤訊息，等待工程師修改後端程式碼。
* **在 peforth 環境中**：使用者只需用自然語言提出目標，或描述碰到的「異常症狀」。
* AI 具備「搜尋詞典 -> 檢視原始碼 -> 在 VM 中實施修正 -> 呼叫執行以驗證」的完整能力。AI 會自己查看該 word 的底層邏輯，嘗試定義新的修正版本或修正參數，在同一個對話回合內自行除錯並確認結果正確。

這使得協作模式產生轉變：使用者專注於提出目標與驗收結果，系統細節的定義、調整與除錯則交由 AI 在 peforth 環境中自行閉環處理。

---

## 總結

傳統架構是「為每個功能定義一個 API Schema」；peforth 的設計則是「將 AI 接上一個具備即時互動與內省能力的 Forth 環境」。

AI 透過 `peforth_search_words` 查閱詞典，並透過 `peforth_run_forth` 執行與修正指令。在此架構下，系統內所有的 Forth words 與底層 Python 設施，皆能作為 AI 完成任務時可運用的基礎元件，形成高度自主的互動開發工作流。
