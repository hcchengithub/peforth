# 以 Forth Word 作為 Agent 的能力

> **閱讀前簡短說明：** 在 peforth 環境中，內嵌的 AI 能夠根據任務需求隨時動態編寫並編譯 Forth word。讀者完全不需要精通 Forth 語法或 Python 程式設計——人類只需負責提出目標、邊界與審查判斷，程式碼交由 peforth 自動生成。（產生本文與實際執行範例所使用的 AI 模型為 Gemini 3.8 Flash 與 OpenAI gpt-6-luna。）

Skill（技能）賦予 AI agent 指引：領域知識、評判標準，以及處理任務的方法建議。Forth word 則是可執行的程式碼：在相同的輸入與條件下，它每一次都能以完全相同的方式執行定義明確的操作。

真正有價值的問題不是**「該選 word 還是 skill？」**，而是如何將兩者結合。當一個由 skill 指引的 agent 能夠呼叫 Forth word 時，那些具重複性、可明確規定的工作——檢查輸入、讀取檔案、篩選適用規章、驗證引用條款以及控制流程接續——都可以交由程式碼處理，而不必在每次對話中全憑文字提示讓模型重新猜測與遵循。如此一來，agent 便能將全部算力聚焦在語意理解與商業判斷上。

本文將透過一項具體任務，貫穿展示兩種互補的協作模式：

- **ABA：** 由 agent 居中主導，向系統請求動態產生一個 Forth word 來執行確定性的資料蒐集，讓使用者輕鬆驗證打包成果，確認無誤後再由同一 agent 深入推理。
- **BAB：** 由 Forth 工作流程控制執行順序，將由 skill 指引的 sub-agent 作為其中一步推理環節呼叫，待結果回傳後，再由程式碼重掌控制權進行確定性的驗證與存檔。

人類使用者負責提供目標與約束條件。peforth 能協助挑選並組裝協作流程；使用者在著手之前，不必手工鑽進細節去親自編排每一步。

## 任務：比對三份供應商提案

範例環境模擬了真實企業中的工作區劃分，在 `docs/tutor/words and skills/` 目錄下分別維護輸入資料、評判標準與產出報告：

- **提案目錄（`proposals/`）** — 三份虛構的廠商專案提案：
  - [`proposal-northstar.md`](proposals/proposal-northstar.md) — Northstar Systems，提案編號 `NS-2047`
  - [`proposal-cedar.md`](proposals/proposal-cedar.md) — Cedar Ridge Digital，提案編號 `CRD-118`
  - [`proposal-bluepeak.md`](proposals/proposal-bluepeak.md) — BluePeak Analytics，提案編號 `BPA-77`
- **技能庫目錄（`skills/`）** — 存放企業內部各式規章與標準作業程序：
  - [`vendor-proposal-evaluation-standard.md`](skills/vendor-proposal-evaluation-standard.md) — 唯一正式且權威的提案評審標準與維運 SLA 覆核準則
  - 多個干擾檔案（模擬企業內部日益龐雜的文件庫）：未經核可的 Q2 草稿（`vendor-evaluation-draft-v1.md`）、套裝軟體通用採購指引（`vendor-procurement-guidelines-general.md`）、既有 Tier-1 廠商年度考評協議（`vendor-performance-annual-review.md`）、2021 老舊地端硬體評估框架（`supplier-proposal-assessment-legacy.md`），以及 5 分鐘快速篩選檢核表（`vendor-selection-quick-checklist.md`）。
- **報告目錄（`reports/`）** — 存放中間打包產物與最終評估報告：
  - [`comparison-report.md`](reports/comparison-report.md) — 最終比對成果報告

這些均為虛構的測試輸入，而非真實的廠商報價。使用者的核心需求如下：

> 請比對這幾份提案，做一份簡明的比較報告。不要改動原始檔案。重要結論必須引用精確的條款編號。如果證據不足或有歧義，請直接標示出來，切勿自行猜測。

其中一處刻意設計的測試點是 BluePeak 的條款 **B-06**：它寫明了平日客服上班時間，同時又承諾了「24/7 全天候第一級重大事件（Severity-One）應答目標」，卻完全未說明非上班時間究竟由誰值班處理。一個優秀且具批判思維的 agent 應主動挑出這項矛盾，而非自作主張替廠商腦補。

這項任務的某些部分需要主觀判斷：比較條款優劣、權衡利弊得失，並提出有前提條件的建議。另一部分則有涇渭分明的剛性規則：確保剛好備齊三份提案、在多份干擾規章中精準挑出唯一正式的評審標準，並檢驗所有引用的條款編號是否真實存在。這些剛性部分，正是交由可執行 word 接管的最佳候選者。

## ABA：agent → Forth word → agent

在探索性的第一回合中，由 agent 主導任務。但如果我們直接要求 LLM 在交談中自行翻閱檔案系統並挑選指引，便極易掉入「開盲盒」的陷阱：當企業內部堆積了成百上千份 SOP 時，僅憑模型的語意直覺碰運氣，很容易抓到過時的草稿、漏掉某份提案，或是憑空捏造不存在的檔案。

ABA 模式在初期構想與最終分析之間，插入可重跑、可檢查產物的準備步驟；其中選 skill 仍可能出錯，需要人工把關：

```text
第一個 A（使用者提出需求） → B（AI 動態生成 Word） → 人工檢查點（檢驗成果文字檔） → 第二個 A（認知推理與分析）
```

以下是讀者在真實 peforth 終端機中一步步實際操作的完整過程。

### 步驟 0：啟動 peforth 並設定工作區

從終端機啟動 peforth（或指令別名 `f`），進入自然語言交談提示符號（`chat>`）：

```text
PS C:\Users\<username>> f

p e f o r t h   v 2
2.1.0 - Runtime modified: 2026-12-22 08:59:54

Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth.
Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.

[Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt.

chat>
```

將工作目錄切換至專案目錄，確認工作目錄正確；`reports/` 中的既有成果可以保留，請勿為了練習刪除範例報告：

```text
chat> set working directory to "D:\GitHub\peforth\docs\tutor\words and skills"
```

### 步驟 1：下達第一個 A 指令（界定來源、邊界與目的）

使用者完全不需要親自寫 Python 程式碼或操作 Forth 堆疊。相反地，使用者直接在 `chat>` 提示符號下，用清晰明確的自然語言說明資料來源、干擾項陷阱，並指示 AI 建立一個確定性的資料準備 word：

```text
chat> 我們需要比對三家廠商的專案提案，並產出一份精準的比對報告。請勿改動原始檔案；重要結論必須引用明確的條款編號；若發現證據不足或有歧義，請直接標示出來，切勿自行猜測。

來源提案存放在 proposals/ 目錄下；而在 skills/ 目錄下有多份容易混淆的評估指引（包含未經核可的草稿與老舊規章），我們必須使用唯一的正式評審標準。在展開全面比對之前，請先幫我建立一個名為 prepare-review-bundle 的 Forth word，負責執行以下檢查與打包：
1. 嚴格驗證 proposals/ 目錄下不多不少、剛好存在三份提案檔案。
2. 掃描 skills/ 目錄，精準挑選出唯一的正式提案評審標準（排除草稿、年度考評協議與過時規格）。
3. 將選定的標準與三份提案原始內容打包整合至 reports/review-bundle.md，以便我在進行後續分析前快速確認。
```

這個指令要求 AI 把資料檢查與打包寫成可執行的 word；選 skill 的判斷仍交給 sub-agent，產物須由人驗收。

### 步驟 2：Word B 在字典中動態誕生

在下達上述指令之前，peforth 的字典裡**根本不存在 `prepare-review-bundle` 這個 word**。

收到指令後，peforth 的 AI 動態編寫了這段程式碼，並將它直接編譯進 live dictionary 中。你可以立刻在 chat 提示符號下使用 `/see` 指令來檢視這個剛出爐的新 word：

```text
chat> /see prepare-review-bundle
{
    'name': 'prepare-review-bundle',
    'category': 'code',
    'immediate': False,
    'action': <callable 'prepare-review-bundle'>,
    'body': None,
    'help': '',
    'comment': '',
    'source': '...'
}

code prepare-review-bundle
    from pathlib import Path

    proposals_dir = Path("proposals")
    skills_dir = Path("skills")
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. 嚴格檢查 proposals/ 必須剛好存在 3 份提案
    if not proposals_dir.exists():
        raise RuntimeError("Directory 'proposals/' does not exist.")
    proposal_files = sorted([f for f in proposals_dir.iterdir() if f.is_file() and f.suffix.lower() == ".md"])
    if len(proposal_files) != 3:
        raise RuntimeError(f"Expected strictly 3 proposal files in proposals/, found {len(proposal_files)}: {[f.name for f in proposal_files]}")

    # 2. 掃描 skills/ 目錄中的候選準則
    if not skills_dir.exists():
        raise RuntimeError("Directory 'skills/' does not exist.")
    candidates = []
    for p in sorted(skills_dir.glob("*.md")):
        lines = p.read_text(encoding="utf-8").splitlines()
        header = "\n".join(lines[:4])
        candidates.append(f"Filename: {p.name}\n{header}")
    catalog = "\n\n".join(candidates)

    # 3. 透過精準的 sub-agent 從候選名單中篩出唯一的正式標準
    prompt = (
        "Select the single authoritative evaluation standard for comparing vendor proposals.\n"
        f"{catalog}\n\nReply with ONLY the exact filename."
    )
    vm.push(None)
    vm.push(prompt)
    vm.push(False)
    yield from vm.call(vm.tick("(subagent)"))
    selected = str(vm.pop()).strip().strip("`").strip('"').strip("'")
    chosen_path = skills_dir / selected
    if not chosen_path.is_file():
        raise RuntimeError(f"Selected skill file does not exist: {selected}")

    # 4. 打包彙整並寫入 reports/review-bundle.md
    parts = [f"=== SELECTED SKILL: {selected} ===\n" + chosen_path.read_text(encoding="utf-8")]
    for p in proposal_files:
        parts.append(f"=== PROPOSAL SOURCE: {p.name} ===\n" + p.read_text(encoding="utf-8"))
    bundle = "\n\n".join(parts)
    (reports_dir / "review-bundle.md").write_text(bundle, encoding="utf-8")
    print(f"[prepare-review-bundle] Verified 3 proposals; selected {selected}; saved reports/review-bundle.md")
    vm.push(bundle)
end-code
```

*讀者實際操作時，AI 可能寫出不同版本；請確認它會執行要求的檢查，並產生可供檢視的 bundle，再繼續下一步。*

### 步驟 3：執行 Word B 並產出檢查產物

AI 在示範中主動執行了此 word；如需在 `chat>` 自行重跑，請輸入 `/prepare-review-bundle`（前導斜線代表執行 Forth 指令，而非向 AI 發話）。示範輸出：

```text
[prepare-review-bundle] Verified 3 proposals; selected vendor-proposal-evaluation-standard.md; saved reports/review-bundle.md
```

此步驟產出了 `reports/review-bundle.md`。由於這是一個確定性的 Forth word，使用者隨時可以將產出的文字檔刪除或改名，然後在提示符號再次鍵入 `/prepare-review-bundle`，重新產生該檔案；選擇 skill 的 sub-agent 可能在不同執行中給出不同答案，因此每次仍須檢查產物，不必重新向 AI 發號施令。

### 步驟 4：人工檢查點（免看程式碼，花 10 秒檢視文字檔）

這正是 ABA 模式最迷人的地方：**人類使用者完全不需要去審閱或讀懂 word 裡面的 Python 程式碼**。

使用者只需用文字編輯器打開剛生成的 `reports/review-bundle.md`，花 10 秒鐘快速確認兩件事：
1. **它選對 Skill 了嗎？** 檢視檔頭：它挑選的是正式標準 `vendor-proposal-evaluation-standard.md`，成功避開了未經核可的 Q2 草稿、老舊硬體評估規章與年度考評協議。
2. **提案齊全嗎？** 往下捲動：Northstar、Cedar Ridge 與 BluePeak 三家廠商提案皆完好被打包在內。

- **如果發生錯誤**（例如在數百個規章中，sub-agent 誤挑了草稿版本），使用者只需在提示符號通知 AI 修正 `prepare-review-bundle`，在第一關就能即時熔斷。
- **在我們的實際運行中，這項檢查全數通過。** 這次產物通過人工檢查；後續重跑仍應確認挑選結果及檔案內容。

### 步驟 5：第二個 A 指令（在確定性地基上展開深度認知分析）

地基經過人工確認穩固無誤後，使用者在 `chat>` 提示符號下達接續指令：

```text
chat> reports/review-bundle.md 已經確認無誤。請依據選定的評審標準與三份廠商提案，繼續完成完整的比對分析報告。
```

此時，AI 拿著這份經過人工背書的 Bundle，專注於比較分析、權衡評估與風險識別。由於權威標準指引評審員嚴格比對日常客服工時與 24/7 緊急回應承諾，第二個 A 自主揪出了 BluePeak B-06 條款中的維運矛盾：

> 檔案標示出 **NS-2047**、**CRD-118** 與 **BPA-77**。其中一項重大維運歧義落在 **BluePeak 的 B-06 條款**：該提案載明客服中心值班時間為平日上班時間（週一至週五 09:00–17:00 PT），同時卻承諾對第一級重大事件提供 24/7、30 分鐘內的應答目標。然而，文中未提及任何非上班時間的 On-call 輪值機制或升級管道。依評審標準指引，評審員不得擅自假設廠商存在未說明的留守人力。我們將此列為未釐清項目，並建議在確認此承諾具拘束力之前，向廠商索取正式的書面澄清說明。

最終的比對報告妥善存檔於 `reports/comparison-report.md`。

這便完成了 ABA 循環：**人向 Agent 說明目標（第一個 A） → Agent 產生 Word 來檢查檔案、選擇 skill 並打包（B） → 人工檢驗產物 → Agent 進行分析（第二個 A）。**

## BAB：讓 Forth 工作流程呼叫 agent 並重掌控制權

在 ABA 模式中，人類扮演了兩階段 AI 之間的協調把關員：先給出第一個指令、等待 Word B 打包、手動開檔檢查中間產物，最後再給予通行燈號展開深度分析。

對於偶爾為之的探索性任務，這種手動把關體驗非常舒適。但假設使用者說：

> 「這項供應商比對工作我每個月都要定期執行一次。我不想每個月都坐在終端機前人肉監工、分兩階段手動下 prompt 與看檔。我想把它固化成一個一鍵直達的自動化指令。」

然而，我們又不敢完全放手讓未受約束的 LLM 自行奔跑——它可能某天漏讀了一份提案、在表格中憑空捏造不存在的條款編號，或是產出一份遺漏關鍵歧義分析的報告。

這正是 **BAB** 的用武之地：由確定性的 Forth 工作流程自始至終掌控節奏，將受 skill 指引的子代理人（Sub-agent）作為中間的一道認知推理工序呼叫，並在觸碰檔案系統存檔前，嚴格執行具備**高度泛化能力（Generalizable）**的程式碼品管把關：

```text
確定性前置守門 Preflight (B)  →  受 Skill 指引的子代理人 (A)  →  確定性後置品管與存檔 Post-check & Save (B)
```

### 步驟 0：Fork 已完成的 ABA session，再開始 BAB

ABA session 裡已經累積了任務脈絡、動態產生的準備 word，以及你確認過的 bundle。開始 BAB 前，先保護這些成果；若新流程還需要調整，仍可回到已完成的 ABA 現場。

使用 `/ai-status` 查看目前 ABA session 的資訊，記下它的 session ID：

```text
chat> /ai-status
```

接著依照 session ID fork 該 session，將 `<aba-session-id>` 換成 `/ai-status` 顯示的 ID：

```text
chat> /ai-fork <aba-session-id>
```

Fork 會建立獨立的 BAB 工作 session，原本完成的 ABA session 則保持不變。接下來請在新的 fork session 中繼續操作。

### 步驟 1：下達具備泛化能力的 BAB 指令（拒絕洩題小抄）

在設計自動化驗證時，常見的壞習慣是「把答案寫死在程式碼裡」——例如把特定廠商名稱或特定條款編號寫在檢核條件中。這種寫法脆弱無比，下個月若換成四家新廠商，程式就直接報廢。

真正成熟的自動化管線，應該是**定義架構關卡（Architectural Gates）**而非寫死答案。使用者在 `chat>` 下達這段具備泛化能力的指令：

```text
chat> 剛才我們透過 ABA 完成了初步比對。現在請幫我將這套工作固化為一個全自動、具備泛化把關能力（Generalizable Verification Gates）的 Forth word，名為「monthly-proposal-report」（採用 BAB 架構）。

請特別注意：不要把特定廠商名字或條款編號寫死在程式碼裡，讓這個 workflow 下個月面對不同提案時依然通用！其架構如下：

1. 前置把關（B - Preflight）：
   - 檢查 proposals/ 目錄，動態取得所有待審提案檔案，並確認正式評估標準（skills/vendor-proposal-evaluation-standard.md）存在。
   - 動態掃描所有提案原文，將文中實際出現的所有條款 ID（例如依 [A-Z]-\d{2} 等格式）建立為「合法來源條款白名單集合（valid clause set）」，並暫存在 vm.host 中供後續驗證。
   - 自動組裝完整 Prompt 送上堆疊，交代子代理人產出包含執行摘要、詳細比較矩陣、SLA 維運衝突覆核與澄清問題的正式報告。

2. 核心分析（A - Sub-agent）：
   - 以 (subagent) 呼叫隔離的子代理人進行深度比對。

3. 後置品管與安全存檔（B - Post-check & Save）：
   - 收到報告後絕不盲信！以程式碼動態檢驗：
     a. 提案覆蓋檢驗：確認報告內容完整涵蓋了 Preflight 所發現的所有提案，無任何遺漏。
     b. 零幻覺條款檢驗：自報告中提取所有被引用的條款編號，嚴格斷言它們必須 100% 屬於 Preflight 索引的來源條款白名單；凡出現任何來源不存在的編號即報警中止。
     c. SLA 衝突覆核檢驗：確認報告中是否依評估標準，落實了對上班工時與 24/7 緊急回應承諾不符之處的標註或澄清。
   - 通過所有檢驗後，安全寫入 reports/monthly-report.md（若已存在舊報告，先自動以時間戳記備份為 .bak）。

請定義出這個可泛化的 word，並在目前目錄實際執行一次驗收成果。
```

### 步驟 2：peforth 如何編排可泛化的 BAB 管線

收到指令後，peforth 的 AI 將整個流程拆解為三個高度模組化且具備通用性的 Forth word：
1. `report-preflight`（B）— 動態發現所有提案檔案，將來源條款白名單索引至 `vm.host["valid_clause_set"]`，並將組裝好的 Prompt 推上堆疊。
2. `report-postcheck`（B）— 彈出報告文字，逐一檢核 Gate A（提案動態全覆蓋）、Gate B（零幻覺條款集合差集檢驗）、Gate C（SLA 維運衝突覆核），並在自動備份舊報告後安全寫入硬碟。
3. `monthly-proposal-report` — 以極簡的 Forth 冒號定義串聯 B → A → B：

```forth
: monthly-proposal-report
    report-preflight
    none swap false (subagent)
    report-postcheck ;
```

這段定義非常乾淨：
- `report-preflight` 完成動態前置發現與堆疊準備。
- `none swap false (subagent)` 呼叫隔離的子代理人（給予 `instruction=None`、`prompt=TOS`、`is_file=False`）。
- `report-postcheck` 接手完成全自動品管與落盤。

### 步驟 3：現場執行驗收成果

執行 `monthly-proposal-report` 後，以下是當次終端機印出的把關結果。當次所稱的「27 個條款 ID」實際包含 24 個條款編號及 3 個提案 ID；這是當時產生的 word 對識別碼的統計口徑，不代表 27 個獨立條款：

```text
[Preflight] 動態發現 3 份提案檔案。
[Preflight] 索引來源合法條款白名單完成，共 27 個條款 ID。
[Post-check] Gate A (提案覆蓋) 通過：完整涵蓋全數 3 份提案。
[Post-check] Gate B (零幻覺條款) 通過：共精確引用 27 個條款編號，合規率 100%。
[Post-check] Gate C (SLA 衝突覆核) 通過：已依標準完成工時與 24/7 回應衝突覆核。
[Post-check] 既有報告已自動備份為: monthly-report_20261222_155137.bak
[Post-check] 安全存檔完成：最新月度報告已寫入 'reports\monthly-report.md' (6701 字元)。
```

本次執行將報告寫入 `reports/monthly-report.md`。連結所示檔案是後續重跑後保留的版本，內容不一定與上方那次終端輸出相同：**[檢視目前的月度報告](reports/monthly-report.md)**。

### 步驟 4：BAB 的長期價值

BAB 的威力，體現在 `(subagent)` 回傳**之後**由程式接管的那一瞬間。一段天花亂墜的回答絕不被當作成功的保證。

接續的程式碼會檢查提案是否出現在報告裡，排除符合辨識格式卻不在來源中的條款編號，並以關鍵字尋找維運覆核的跡象；通過後才備份舊報告並儲存新檔。這些檢查不能驗證引用在語意上是否支持主張，仍需人工覆核。

下個月新提案送達時，使用者根本不必重新下 prompt，也不用分段盯梢。只需鍵入：

```text
chat> /monthly-proposal-report
```

只需這一個單字，前置守門、AI 推理、後置品管與存檔備份一氣呵成——這就是將探索性對話轉化為企業級自動化管線的真正實踐。

## 這些示範展示了什麼——以及沒有展示什麼

這兩項示範呈現了兩種截然不同、真實可行的協作互動：
- 在 **ABA** 中，人類使用者以高層需求引導第一個 A，agent 動態產出一個確定性的 Word B 來蒐集並篩選候選資料，使用者免讀程式碼即可輕鬆檢驗產物文字檔，隨後第二個 A 在經過確認的資料基礎上展開深度的專業評斷。
- 在 **BAB** 中，Forth 工作流程全程掌控前置把關，呼叫隔離的 `(subagent)`，接著嚴密比對回傳分析中的條款 ID，並在通過條件時落地存檔。

Sub-agent 的推理過程本質上是非確定性的，多次運行的文字輸出可能有所變化。同樣地，Forth word 也無法保證模型每次都選對操作，或每個結論都絕對真確。確定性程式碼帶來的優勢是精確且務實的：**已經寫好的檢查邏輯、資料轉換、呼叫次序、引用 ID 檢核以及存檔防線，不必在每一次對話中全憑提示詞碰運氣。** 這些檢查驗證了結構完整性與來源 ID 的真實存在；它們並非證明每一條引用在語意上完全支持鄰近的主張，因此人類的最終覆核依然必不可少。Skill 負責傳承領域知識與評判智慧；可執行的 word 則接管那些具有清晰剛性規則的環節。

## 誰來構建 ABA 與 BAB？

使用者一開始並沒有指定 Python 語法、Forth 堆疊效應、條款比對正規表示式，或是應該在哪個位置插入 sub-agent 呼叫。使用者只闡明了目標與約束。peforth 能夠自行盤點可用的 words 與 skills、識別哪些步驟應當確定化、提議或建立所需的 words，並將它們與 agent 編排在一起。在充滿探索性的初期階段，它能採用 ABA；當流程穩定且關卡具備明確標準時，它能組裝出 BAB。

這並不代表生成的流程可以被盲目信任。使用者隨時能審視生成的程式碼或檢查產出的資料包、設定邊界、核准具有副作用的操作，並評判最終的分析品質。核心價值在於：人類不必為了促成這項協作，親手把每一個確定性步驟手工接線。

## 結論

Skills 與 words 是互補共生的。Skills 指引推理方向；Forth words 執行定義嚴謹的操作。ABA 讓 agent 主導全局，動態打造確定性的能力消除資料盲盒風險，並讓人類在推進下一步前輕鬆把關；BAB 則讓確定性的工作流程呼叫 agent 提供判斷，隨後重掌控制權以驗證並落實成果。

相較於單純依賴 skills，這項模式的躍進並不是讓模型變成全知全能，而是將可靠、可重複的工作——特別是 AI 呼叫前與呼叫後的關鍵環節——交還給可執行的程式碼，不再完全放手給機率性的文字遵循。人類為 peforth 提供方向；peforth 自行把這份協作三明治組裝成型。
