### 👤 User

> use spec-kit

---

### 🤖 Assistant

## 規格：記憶體中的 snip list 操作

### 目標

允許使用者把 AI 對話的尾端項目從目前的 `ai_messages` 移到一個暫存 list，並能依選擇的順序放回。之後 AI 一律使用修改後的 `ai_messages` 作為 context；使用者接受這可能造成脈絡不一致。

### 範圍

**包含**
- `snip<`：移除 `ai_messages` 尾端最近一個邏輯 chat，放到 snip list 尾端。
- `<snip`：從 snip list 前端取出最早 snip 的項目，放回 `ai_messages` 尾端（FIFO 恢復）。
- `snip>`：從 snip list 尾端取出最近 snip 的項目，放回 `ai_messages` 尾端（LIFO 恢復）。
- snip list 與 `ai_messages` 都只存在記憶體。
- snip list 空時，恢復操作不改變 `ai_messages`，並給出清楚提示。

**不包含**
- 不讀取、修改或刪除 diagnostics logging database。
- 不自動修正或驗證後續對話的脈絡一致性。
- 不新增持久化、跨 session 保存或資料庫重建功能。

### 介面草案

| Forth word | Stack effect | 行為 |
|---|---|---|
| `snip<` | `( -- )` | 將尾端一個邏輯 chat 從 `ai_messages` 移至 snip list。 |
| `<snip` | `( -- )` | 從 snip list 前端取出一個項目，附加至 `ai_messages` 尾端。 |
| `snip>` | `( -- )` | 從 snip list 尾端取出一個項目，附加至 `ai_messages` 尾端。 |

這裡的「一個邏輯 chat」沿用目前 `snip` 的分組規則：assistant 的 tool call 與 tool result 若屬於同一組，snip 時整組移動；恢復時也整組放回。**因此這個設計會保留並恢復 tool call/result，不是只恢復純文字。**若你仍希望只恢復純文字，需要另訂過濾規則。

snip list 暫定存於 `vm.host`，作為目前 Stateless context 的記憶體狀態；切換 session／fork 時是否清空或隔離，需在實作前確認。

所有 snip 家族指令（`snip<`、`<snip`、`snip>`、`snip`、`unsnip`）操作後都呼叫 `reprint`；資料庫不受影響。

### 驗收條件

- **AC1**：snip 一個尾端邏輯 chat 後，該組不在 `ai_messages`，且出現在 snip list。
- **AC2**：連續 snip 多組後，`<snip` 按 snip 先後順序逐組放回。
- **AC3**：連續 snip 多組後，`snip>` 按 snip 反向順序逐組放回。
- **AC4**：snip list 為空時，恢復操作不改動 messages。
- **AC5**：上述操作不碰 diagnostics database；後續 AI context 直接使用目前記憶體中的 `ai_messages`。
- **AC6**：Stateful 或唯讀掛載 context 的限制沿用現有 `snip` 保護規則。

### 實作計畫

- [ ] 檢查現有 snip 的邏輯分組與 session/context 保護規則。
- [ ] 確認 snip list 的生命週期：是否依 session 隔離，以及切換／fork 時如何處理。
- [ ] 實作 `snip<`、`<snip`、`snip>`，保持資料只在 memory。
- [ ] 測試一般訊息、assistant/tool-call/result 分組、空 list、Stateless/Stateful/唯讀情境。
- [ ] 更新 help 與相關文件，確認 stack 平衡及沒有資料庫副作用。

### 待確認的規格決策

1. **恢復整組還是只恢復文字？**目前草案採「整組原樣恢復」，包含 tool call/result，以免破壞訊息結構。 hc: 按照你的草案
2. **snip list 的生命週期？**建議跟目前的 local session 綁定；切換到不同 session 時不混用。    hc: 按照你的建議
3. 是否保留既有 snip 作為 snip< 的別名，避免破壞現有用法？ hc: 同意，而且 unsnip = <snip 也要

這是規格與計畫，尚未修改程式。請確認以上決策或指出要調整之處；確認後再進入實作。

---

### 👤 User

> 開始實作

---

### 🤖 Assistant

已完成，實作與測試都在設定的 source checkout 中，**尚未同步到目前已載入的 runtime**；若要在目前這個 peforth process 立即使用，需重啟或載入更新後的 `ai.f`，並重啟以載入 `ai.py` 變更。

新增／調整的指令：

- `snip<`：把尾端一個邏輯 chat 移到記憶體中的 snip list。tool call/result 會跟著完整保存。
- `<snip`：從 snip list 前端取回，依 snip 順序逐個恢復。
- `snip>`：從 snip list 尾端取回，恢復最近 snip 的項目。
- `snip`：保留為 `snip<` 的相容別名，並維持列印剩餘對話的行為。
- `unsnip`：保留為 `<snip` 的 FIFO 恢復別名。

snip list 是 memory-only，並以 local session ID 分開保存；切換 session 不會混用 buffer。診斷資料庫不會因這些操作而被修改。恢復時會把整組訊息加到目前 `ai_messages` 尾端，因此中間若改動或繼續對話，恢復後的順序可能不符合原始對話順序——這符合你接受的直接操作方式。

**驗證結果：** snip/answer 相關測試 11 項全數通過；`diff --check` 通過。完整測試套件 182 項中有 181 項通過，另 1 項是原有、與本功能無關的 Stateful provider guidance 測試失敗（預期包含 `subagent:`，但測試環境實際訊息沒有該文字）。未修改該無關測試。

