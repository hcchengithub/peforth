### 👤 User

> use spec-kit

---

### 🤖 Assistant

## 規格：記憶體中的 snip list 操作（雙端佇列四象限）

### 目標

允許使用者把 AI 對話的尾端項目從目前的 `ai_messages` 移到一個暫存 list（snip buffer），並能依選擇的順序放回。之後 AI 一律使用修改後的 `ai_messages` 作為 context；使用者接受這可能造成脈絡不一致。

### 範圍

**包含**
- `snip<`：移除 `ai_messages` 尾端最近一個邏輯 chat，放到 snip list **尾端**（Push / append）。
- `>snip`：移除 `ai_messages` 尾端最近一個邏輯 chat，放到 snip list **前端**（Unshift / insert 0）。
- `snip>`：從 snip list **尾端**取出最近 snip 的項目，放回 `ai_messages` 尾端（LIFO 恢復 / Pop）。別名：`unsnip`。
- `<snip`：從 snip list **前端**取出最早 snip 的項目，放回 `ai_messages` 尾端（FIFO 恢復 / Shift）。
- snip list 與 `ai_messages` 都只存在記憶體。
- snip list 空時，恢復操作不改變 `ai_messages`，並給出清楚提示。
- 所有指令操作後皆呼叫 `reprint` 即時重繪畫面。

**不包含**
- 不讀取、修改或刪除 diagnostics logging database。
- 不自動修正或驗證後續對話的脈絡一致性。
- 不新增持久化、跨 session 保存或資料庫重建功能。

### 雙端佇列對稱模型與介面

以 `snip` (Buffer) 為核心，箭頭方向即資料流向：

```text
               【存入 Buffer】 (箭頭指向 snip)
       >snip                           snip<
   (塞入 Buffer 前端)              (塞入 Buffer 尾端)
   [insert 0 / Unshift]             [append / Push]
            │                              │
            ▼                              ▼
    ┌──────────────────────────────────────────────┐
    │          S n i p   B u f f e r               │
    │  [0] (Head)                     [-1] (Tail)  │
    └──────────────────────────────────────────────┘
            │                              │
            ▼                              ▼
          <snip                          snip>
   (從 Buffer 前端取出)           (從 Buffer 尾端取出)
     [pop(0) / Shift]              [pop() / Pop]
               【取出放回對話】 (箭頭背對 snip)
```

| Forth word | Stack effect | 佇列操作 | 行為 | 常用別名 |
|---|---|---|---|---|
| `snip<` | `( -- )` | Push / append | 將尾端一個邏輯 chat 從 `ai_messages` 移至 snip list 尾端。 | `snip` |
| `>snip` | `( -- )` | Unshift / insert 0 | 將尾端一個邏輯 chat 從 `ai_messages` 移至 snip list 前端。 | |
| `snip>` | `( -- )` | Pop / pop() | 從 snip list 尾端取出一個項目，附加至 `ai_messages` 尾端（LIFO 還原）。 | `unsnip` |
| `<snip` | `( -- )` | Shift / pop(0) | 從 snip list 前端取出一個項目，附加至 `ai_messages` 尾端（FIFO 還原）。 | |

> **特別說明 `unsnip` 的別名修正**：
> 復原（Undo）在操作直覺上屬於 Stack 操作（LIFO）。連續剪下兩輪交談（A、B）後，若要如實還原原狀，必須先取出最後被剪下的 B，再取出 A。因此 `unsnip` 正式定義為 `snip>`（從 Buffer 尾端 Pop），而非 `<snip`。

這裡的「一個邏輯 chat」沿用目前 `snip` 的分組規則：assistant 的 tool call 與 tool result 若屬於同一組，snip 時整組移動；恢復時也整組放回。保留並恢復 tool call/result，不破壞訊息結構。

snip list 存於 `vm.host["ai_snip_buffers"]`，以當前 `ai_local_session_id` 隔離；切換 session 不混用。

### 驗收條件

- **AC1**：`snip<` 將尾端邏輯 chat 移至 snip list 尾端；`>snip` 將尾端邏輯 chat 移至 snip list 前端（索引 0）。
- **AC2**：`snip>`（及 `unsnip`）按 LIFO 順序從 snip list 尾端取回並放回對話尾端，完美復原連續 snip 的對話順序。
- **AC3**：`<snip` 按 FIFO 順序從 snip list 前端取回並放回對話尾端。
- **AC4**：snip list 為空時，恢復操作不改動 messages，並印出清空提示。
- **AC5**：上述操作不碰 diagnostics database；後續 AI context 直接使用目前記憶體中的 `ai_messages`。
- **AC6**：所有指令操作後皆即時呼叫 `reprint`。
- **AC7**：Stateful 或唯讀掛載 context 的限制沿用現有 `snip` 保護規則。
