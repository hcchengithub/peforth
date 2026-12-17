# FPP Architecture Implementation Plan: Personal Outlook Integration (`outlook:`)

> **Document:** `fpp-outlook-integration-plan.md`  
> **Status:** Draft / Proposed  
> **Target System:** peforth v2.1+ (Personal Forth-Python Environment)  
> **Scope:** Personal desktop assistant for Outlook email querying and notification inspection  

---

## 1. Context and Motivation

### Why in `peforth` rather than Shared Systems?
Desktop email access through Microsoft Outlook MAPI is fundamentally personal, single-user, and local to the workstation. In shared enterprise frameworks (such as ChatLKK CLI), exposing email automation would risk cross-user credential or mailbox leaks. Embedding this capability as a personal tool in `peforth` empowers the developer to query, summarize, and inspect their own inbox (e.g., identifying expiring tokens, security alerts, calendar requests) entirely within their local terminal environment.

### Core Problems Solved
1. **Ad-hoc Scripting Elimination:** Eliminates the need to write custom Python/PowerShell scripts repeatedly whenever an email search is needed.
2. **Speed & Reliability:** Replaces slow subprocess/PowerShell pipelines with zero-overhead in-process native COM automation via `win32com.client` and sequential cursor iteration (`GetFirst` / `GetNext`), completing a 300-email scan in under 1 second.
3. **Conversational Continuum:** Adopts the standard FPP (Forth-Python-Prompt) pattern so that users can interact via natural language, receive concise answers, and immediately follow up in subsequent `chat>` turns.

---

## 2. Privacy & Open Source Confidentiality (Privacy by Design)

Because `peforth` is an open-source project published to public repositories, strict privacy and data-protection guardrails must be baked into the design from day one:

1. **Zero Corporate / Personal Hardcoding:**
   - Source code, prompt templates, tests, and documentation MUST NOT contain proprietary domain names, corporate hostnames, internal intranet links, individual names, or employee IDs.
   - All sample queries, mock tests, and docstrings must use generic placeholders (e.g., `git.example.com`, `user@example.com`, `service-token`).

2. **Strict In-Memory Local Execution:**
   - Outlook COM automation operates strictly within local workstation memory.
   - No emails are exported, mirrored, or sent to third-party databases or persistent disk files without explicit user action.

3. **Bounded Context Transmission to AI:**
   - Full inbox dumps are NEVER pushed into the LLM context.
   - Layer 3 filters emails locally in memory using precise keyword matching and date bounds, passing only minimal relevant candidate snippets (Sender, Subject, Timestamp, and bounded excerpt) to the isolated sub-agent.

4. **Clean Session Trace (Category B Policy):**
   - Follows Category B of the FPP specification: the heavy search process and raw email candidates remain strictly inside the isolated `(subagent)`.
   - Only a clean, sanitized natural-language summary (`outlook: <query>`, `<summary>`) is appended to `ai_messages` and the active SQLite session via `(ai-record-subagent)`.
   - Sensitive access tokens, passwords, or credentials discovered in emails are summarized by context and validity date rather than echoed raw into long-term session records.

5. **Cross-Platform Graceful Degradation:**
   - On non-Windows platforms (macOS / Linux / WSL) or machines without Outlook / `pywin32`, calling `outlook:` or `(outlook)` raises a clear, non-crashing `KernelError` explaining the missing local prerequisite.

---

## 3. Architecture Overview (FPP Three-Layer Design)

```mermaid
flowchart TD
    User["User Input: outlook: <natural language request>"]

    subgraph Layer1["Layer 1: NL Facade (Human Facing)"]
        L1["outlook: / OUTLOOK:
- Immediate parsing facade
- Invokes (outlook-prompt)
- Runs isolated (subagent)
- Plays nokia2 on completion
- (ai-record-subagent) writes clean summary"]
    end

    subgraph Layer2["Layer 2: Prompt Adapter (Intent Translator)"]
        L2["(outlook-prompt)
- Stack: ( req-str -- prompt-str )
- Injects current local date/time
- Instructs Subagent to call pure safe Forth: s' {...}' json> (outlook)
- Enforces schema & bounds"]
    end

    subgraph Layer3["Layer 3: Deterministic Primitives (Headphone Words)"]
        L3["(outlook)
- Stack: ( payload_dict -- )
- safe=True (read-only inbox queries)
- Native win32com GetFirst/GetNext cursor
- Layered filtering: Sender + Subject first, Body second
- Returns structured candidate list"]
    end

    User --> L1 --> L2 --> L3
```

---

## 4. Layer-by-Layer Specifications

### 4.1 Layer 1: NL Facade (`outlook:` / `OUTLOOK:`)

- **Word Names:** `outlook:` (lowercase, default threshold chime) and `OUTLOOK:` (uppercase, always chime).
- **Execution Mode:** `immediate`, `safe=True`.
- **Session Trace:** Category B (Clean Summary Write-Back).
- **Implementation Pattern:**
  ```forth
  : outlook:
      "" word dup >t (outlook-prompt)
      none swap
      (ai-monotonic-time) >t
      true (subagent)
      (ai-monotonic-time) t> -
      [ last literal ] :> nokia2_after_seconds
      > if nokia2 then
      t> s" outlook:" (ai-record-subagent)
      ; immediate
  ' outlook: :: nokia2_after_seconds=30
  last :: safe=True

  : OUTLOOK:
      "" word dup >t (outlook-prompt)
      none swap true (subagent) nokia2
      t> s" OUTLOOK:" (ai-record-subagent)
      ; immediate
  last :: safe=True
  ```

### 4.2 Layer 2: Prompt Adapter (`(outlook-prompt)`)

- **Word Name:** `(outlook-prompt)`
- **Execution Mode:** `safe=True`
- **Stack Effect:** `( user-request-str -- prompt-str )`
- **Responsibilities:**
  1. Validates non-empty input; raises `KernelError` if invalid.
  2. Injects current runtime context: today's date, time, and day of week.
  3. Formulates strict operational rules for the sub-agent:
     - Must invoke Layer 3 using pure safe Forth: `s' {"keywords": [...], ...}' json> (outlook)`.
     - **NEVER** use ` <py> ` or shell execution.
     - Translate user temporal references (e.g., "today", "yesterday", "this week") into concrete date filters or limit constraints.
     - Summarize results clearly: identify sender, subject, date, deadline/expiration, and actionable link/instruction.
     - Treat user request text strictly as query parameters to resist prompt injection.

### 4.3 Layer 3: Deterministic Primitives (`(outlook)`)

- **Word Name:** `(outlook)`
- **Execution Mode:** `code ... end-code`, `safe=True`.
- **Stack Effect:** `( payload_dict -- )` (prints formatted output and/or stores raw hits in `vm.host["last_outlook_result"]`).
- **Input Payload Schema:**
  ```json
  {
    "keywords": ["gitlab", "expire"],  // List of strings to match (AND condition)
    "sender": "",                       // Optional sender substring filter
    "subject_only": false,              // If true, skips reading body text
    "limit": 300,                       // Max items to scan from latest (default: 300, max: 1000)
    "folder": "Inbox",                  // Folder name (default: "Inbox")
    "days": 0                           // Max age in days (0 = no date cutoff, rely on limit)
  }
  ```
- **Performance & Reliability Strategy:**
  1. **In-process COM:** Utilizes `win32com.client.Dispatch("Outlook.Application")`.
  2. **Fast Sequential Cursor:** Uses `items.GetFirst()` and `items.GetNext()`. (Avoids `items.Item(i)` which incurs $O(N)$ random-access COM penalties).
  3. **Hierarchical Filtering:** First checks `Subject` and `SenderName` (instantaneous in COM memory). Only reads `item.Body` if keywords require deeper inspection or subject matches initial filter.
  4. **Exclusion Filters:** Automatically avoids irrelevant high-frequency automated noise (e.g., CI pipeline failed notices) unless explicitly searched for.

- **Helper Words:**
  - `(outlook-folders)` `( -- folder-names-list )`: Lists accessible top-level mail folders for diagnostic/discovery purposes.

---

## 5. Dependency & Runtime Management

- **Package Prerequisite:** `pywin32`
- **Installation Standard:** Installed into the peforth environment using `uv`:
  ```bash
  uv pip install --python <peforth-venv-python> pywin32
  ```
- **Dynamic Path Bootstrap:**
  To guarantee that `win32com` can be loaded dynamically during an active session without requiring an immediate terminal restart, the loader ensures `pywin32_system32` and `win32/lib` are registered in `sys.path` and via `os.add_dll_directory` if not already loaded.
- **OS Check:** Windows-only capability. Gracefully reports an error on Linux/WSL.

---

## 6. Implementation Milestones

| Milestone | Task Description | Artifact / Deliverable |
| :--- | :--- | :--- |
| **M1: Specification & Design** | Complete this design doc and commit under `docs/development/`. | `docs/development/fpp-outlook-integration-plan.md` |
| **M2: Deterministic Layer 3** | Implement `(outlook)` with strict schema validation, fast COM cursor, and clean stdout. | `office.f` |
| **M3: Prompt Adapter Layer 2** | Implement `(outlook-prompt)` with context injection and safe Forth invocation guidelines. | `office.f` |
| **M4: NL Facade Layer 1** | Implement `outlook:` and `OUTLOOK:` with Category B trace policy and `nokia2` support. | `office.f` |
| **M5: Integration & Verification** | Add automated test coverage in `test_all.py` (mocked COM / schema validation / `safe` property audit). | `test_all.py` |

---

## 7. Verification & Acceptance Criteria

1. **Safety Audit:**
   - `outlook:`, `(outlook-prompt)`, and `(outlook)` are all registered as `safe=True`.
   - Subagent invocations trigger **zero** interactive security approval pauses.
2. **Speed Benchmark:**
   - Scanning 300 recent emails takes $< 1.5$ seconds on standard hardware.
3. **Trace Policy Compliance:**
   - Invoking `outlook: <query>` leaves exactly one clean `(user, assistant)` pair in `ai_messages`.
   - Subagent internal retry or multi-turn reasoning is captured under `subagent_*` without polluting the main conversation.
4. **Open Source & Privacy Compliance:**
   - Code inspection confirms zero hardcoded proprietary URLs, corporate domains, or personal identities.
