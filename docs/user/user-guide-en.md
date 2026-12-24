# peforth 2.1.4 User Guide

**Applicable Version:** `peforth v2.1.4`
> **"Forth drives Forth; Python provides host primitives."**  
> **"You describe what you want. AI writes the Forth."**

- **Table of Contents:**
  - [Part I: Daily Usage](#part-i-daily-usage) (Chapters 1–6: Introduction, Quick Start & Model Switching, Forth Essentials & On-the-go Development, Skills, Computer Use & Utilities, Security Guard & Task Controls)
  - [Part II: Advanced Topics](#part-ii-advanced-topics) (Chapters 7–10: Runtime & Configuration, Session Continuity, Diagnostics & Live Monitor, Forth & Python Interoperability)
  - [Appendix: Command & Shortcut Quick Reference](#appendix-peforth-command-quick-reference)
- **Traditional Chinese Edition:** [繁體中文使用指南](user-guide-tw.md).
- **Architecture & Internals:** See [peforth Architecture and Developer Guide](../development/peforth-developer-guide-en.md).
- **Why AI Can Use Forth Words as Functions:** See [Architectural Analysis](why-ai-can-use-forth-words-as-functions-en.md).
- **Installation & Setup:** See the repository [README.md](../../README.md).

---

# Part I: Daily Usage

> This manual assumes no prior mastery of Forth or compiler engineering. **Part I** focuses on routine engineering work in terminal command lines and the interactive `chat>` interface, combining natural language with deterministic Forth tools.

---

## Chapter 1: Introduction to peforth

### What is peforth?
**peforth** is an AI-first Forth programming environment hosted by Python. It unites the minimal, stack-based virtual machine and incremental compilation of Forth with Python's rich standard library and ecosystem.

### Explore the peforth Repository with AI

For explanations grounded in the implementation, open the peforth repository in a repository-aware coding assistant such as GitHub Copilot or the Gemini sidebar in Chrome. Give the assistant access to the repository and relevant files, then ask it to trace a feature through the source, explain a design decision, or compare the documentation with the implementation. This is especially useful when the user guide does not cover a detail; treat the guide as the operational reference and use repository exploration for deeper implementation questions.

In traditional software, Forth often runs in an isolated, flat-memory sandbox. In peforth:
- **Forth orchestrates logic and interaction**: controlling the interactive loop, compiling new words, and structuring execution pipelines.
- **Python supplies host primitives and system facilities**: providing direct access to the filesystem, OS APIs, networking, and SQLite databases.

### peforth vs. Typical AI CLI Tools

| Dimension | Typical AI CLI Tools | peforth Environment |
| :--- | :--- | :--- |
| **Tool Extensibility** | Fixed tool menu; new capabilities require modifying host code and authoring JSON Schemas | **Meta-Tool Architecture**: Any word present in the dictionary is immediately callable by AI |
| **Determinism** | Heavily reliant on LLM generating verbose code each time; prone to hallucination and hard to reproduce | **Bi-directional Bridge**: Natural language and verified Forth words convert seamlessly; execution is deterministic and fast |
| **Development & Debugging**| Requires switching between text editor, terminal, and service restarts | **On-the-go Interactive Debugging**: Define, single-step on the stack, test, and redefine live in the running environment |
| **System Transparency** | Tools operate as black boxes; LLMs only inspect brief description strings | **Full Introspection**: AI and users inspect word documentation, stack effects, and underlying source code live |

### Words and Skills: Execution and Guidance

AI capabilities in peforth rest upon two complementary pillars:
1. **Words (Deterministic Execution Tools)**:
   - Suited for clear, stable, repeatable operations (data conversion, file filtering, arithmetic).
   - Attributes: Precise, fast, compact, and composable.
2. **Skills (Contextual Guidance and SOPs)**:
   - Suited for multi-step diagnosis, specialized workflows, or domain-specific guidelines.
   - Attributes: Markdown-based manuals providing operational context, background, and examples.

In short: **Skills guide AI judgment; Words carry out precise execution**.

For a deeper explanation of how Forth words and skills work together, see the tutorial [Forth Words as Agent Capabilities](../tutor/words%20and%20skills/forth-words-as-agent-capabilities.md).
For a practical comparison of how Forth words and Agentic AI skills capture, invoke, and improve a successful workflow, see [Deterministic Forth Words: The Missing Piece in Agentic AI](peforth-words-determinism-agentic-ai-en.md) / [繁體中文版](peforth-words-determinism-agentic-ai-tw.md).

---

## Chapter 2: Quick Start, Basic Operations, and Model Switching

### Launching peforth

In your terminal (PowerShell or Bash), run:

```text
f
```

If a valid AI provider key is configured, peforth launches directly into conversational **`chat>` mode**:

```text
p e f o r t h   v 2
2.1.4

Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth.
Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.

[Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt
chat>
```

> **Note:** If no API key is detected, peforth gracefully falls back to native Forth mode (`>` prompt). All core Forth operations remain fully functional.

### Usage Mode 1: Command-Line One-shot Execution

When you need a quick answer or want to execute a batch task without entering the persistent chat loop, use `f -e`:

1. **Ask a one-off AI question:**
   ```powershell
   f -e ai: Check disk space usage on this machine and summarize in GB
   ```
2. **Run with a specific model for a single turn:**
   ```powershell
   f -e gemini: Summarize current git status differences in 3 bullet points
   ```
3. **Continue a previous conversation:**
   After an AI turn run with `f -e`, peforth prints its session identifier to `stderr`, for example `SESSION_ID=local_...`. Use `ai-use <session-id>` to select that session, followed by `ai:` and the next prompt:
   ```powershell
   f -e ai-use local_a1b2c3d4e5f67890 ai: Based on the information gathered, draft a checklist
   ```
4. **Batch analysis using a read-only source session (`aside:`):**
   If a session already contains analysis rules, use `ai-use <session-id> aside:` to borrow it as read-only context for each file. The prompts are not appended to the source session:
   ```powershell
   $sessionId = "local_a1b2c3d4e5f67890"
   Get-ChildItem .\logs\*.log | ForEach-Object {
       f -e ai-use $sessionId aside: Analyze file $($_.FullName) according to the template; list errors and key points
   }
   ```
   Each CLI invocation is a separate run. Use `ai-use <session-id> ai: <prompt>` when you want to continue a conversation and append new turns to that session.

#### Command-Line Options Reference

| Option | Description | Example |
| :--- | :--- | :--- |
| `-h`, `--help` | Show CLI help message and exit | `f -h` |
| `-l <path>` | Pre-load a Forth source file (repeatable, executes before `-e`) | `f -l my-tools.f -e run-job` |
| `-i`, `--interactive` | Stay in interactive mode after executing files or `-e` | `f -i -e ai: Check system health` |
| `-e <tokens...>` | Execute the remaining string as Forth input | `f -e 1 2 + . cr` |

---

### Usage Mode 2: Interactive `chat>` Interface

In `chat>` mode, converse naturally with the AI to investigate issues and let it generate and run Forth code:

```text
chat> Find files in current directory larger than 50MB
chat> Format that list as a Markdown table and copy it to my clipboard
```

#### Key Conventions:
- **Submit**: Type text and press **Enter**.
- **Multiline Input**: Press **Ctrl+J** (or **Esc** then **Enter**) to add a newline.
- **Interrupt**: Press **Esc** or **Ctrl+C** to cancel pending input or interrupt active streaming.
- **Token Usage Footer**: At the end of each streaming turn, the footer displays SSE Token Usage statistics.

#### Leading Slash `/`: Direct Forth Execution
Any input line beginning with `/` as its first character (no leading spaces) is evaluated directly by the peforth VM rather than sent to the AI:

```forth
chat> /10 20 + . cr
30
chat> /: double dup + ;
chat> /25 double . cr
50
chat> /words
```

#### Switching Modes: `chat>` and `>`
- Type `/forth` in `chat>` to switch to the native Forth `>` prompt.
- Type `chat` at the `>` prompt to return to `chat>` mode.

---

### Model Switching

peforth supports flexible model switching:

1. **Persistent Model Switching**:
   - Inspect active and available models: `/model`
   - Switch to a profile: `/model <name-or-alias>` (e.g. `/model Gemini 3.8 Flash`)
   - Natural language: Tell the AI "switch to Gemini" or "switch to o3-mini"
2. **One-shot Model Alias**:
   Prefix your prompt with `<alias>:` (e.g., `gemini:`, `luna:`) to invoke that model for a single turn, automatically returning to the default model afterwards:
   ```text
   chat> gemini: Quickly translate this text to Japanese
   chat> luna: Analyze time complexity of this algorithm
   ```

---

## Chapter 3: Forth Essentials and On-the-go Development & Debugging

### The Data Stack and Postfix Notation

Forth uses Reverse Polish Notation (RPN); data flows through the **Data Stack**:

```forth
> 12 34 + . cr
46
```
- `12`, `34`: Pushed onto data stack.
- `+`: Pops top two values, pushes their sum.
- `.`: Pops and prints the top of stack.
- `cr`: Emits a newline.

#### Common Stack Operations:
- `dup`: Duplicate top of stack `( x -- x x )`
- `drop`: Discard top of stack `( x -- )`
- `swap`: Swap top two items `( x1 x2 -- x2 x1 )`
- `over`: Copy second item to top `( x1 x2 -- x1 x2 x1 )`
- `rot`: Rotate third item to top `( x1 x2 x3 -- x2 x3 x1 )`
- `.s`: Non-destructively inspect stack contents (vital for debugging)
- `dropall`: Clear the data stack

---

### Defining Words Live (On-the-go Development)

Define a new word using colon `:` and finish with semicolon `;`:

```forth
> : celsius>fahrenheit ( c -- f )
    9 * 5 / 32 + ;
> 100 celsius>fahrenheit . cr
212
```

#### Interactive Debugging
Because Forth words are granular with data passed explicitly on the stack, debugging requires no heavy mocks:
1. Push test data onto the stack.
2. Call word steps individually.
3. Check intermediate values with `.s`.
4. If flawed, redefine the word immediately; the new definition takes effect instantly.

---

### Dictionary Introspection

Inspect any word live from the terminal:

- **`help <pattern>`**: Search help text matching keywords.
  ```forth
  chat> /help square
  ```
- **`words <pattern>`**: List dictionary words filtered by name.
  ```forth
  chat> /words file
  ```
- **`see <word>`**: Three-stage decompiler showing documentation, metadata dictionary, and implementation source code.
  ```forth
  chat> /see celsius>fahrenheit
  ```

---

### Collaborating with AI to Create and Refine Words

You do not need to memorize every Forth primitive. State your goal and parameter expectations in plain language:

```text
chat> Please write a Forth word named count-files that takes a directory path string and pushes the total file count. Include stack effect comments.
```

Test the word immediately. If edge cases appear, describe the symptom to the AI; it will inspect the code, modify the definition, and re-test live in the VM.

---

## Chapter 4: Skills — Domain Knowledge and SOPs for AI

### What is a Skill?
A Skill is a structured documentation package inside `skills/` (centered around a `SKILL.md` with companion references and scripts). When a task requires specialized domain knowledge or structured multi-step protocols, the AI reads it on demand using `peforth_read_skill`.

### Built-in Skills:
1. **`peforth-forth`**:
   - Covers peforth v2 Forth syntax, dictionary mechanics, stack conventions, and VM rules.
2. **`ai-diagnostics-log-inspector`**:
   - Guides the AI on querying SQLite diagnostic logs (`ai-diagnostics.sqlite3`) across Windows and WSL safely in read-only mode.
3. **`herdr`**:
   - Guides the AI when running inside a Herdr workspace (`HERDR_ENV=1`) to observe neighboring terminal panes, type keys, or coordinate workflows.

---

## Chapter 5: Text-mode Computer Use, Vision, and Utilities

peforth provides built-in system tools for AI automation:

### 1. Shell Command Execution
Under security approval, the AI can invoke host commands:
- **PowerShell**: `/pwsh Get-Process`
- **WSL / Bash**: `/bash ls -la /var/log`
- **Worked examples**: [Checking BIOS and EC versions](../development/Tour%20Guides/01%20Checking-BIOS-and-EC-Versions.md) and [reviewing Windows Event Logs](../development/Tour%20Guides/02%20Reviewing-Windows-Event-Logs.md).




### 2. Screen Perception & Vision
When using a vision-capable model:
- **Capture Desktop**: `chat> Look at my screen; what does the dialog in the bottom-right say?` (uses `ai-screen`)
- **Capture Region**: `ai-screen-region`
- **Inspect Local Image File**: `ai-image-file`
- **Inspect Online Image URL**: `ai-image-url`

### 3. System Clipboard Integration
- **Read Clipboard**:
  ```forth
  chat> /clipboard@ . cr
  ```
- **Write to Clipboard**:
  ```text
  chat> Copy the generated JSON configuration to my clipboard
  ```
  (uses `clipboard!`)

### 4. Top-Most Windows Message Box
Prompt users or confirm critical actions:
```forth
chat> /s" Backup completed. Restart service now?" s" Notice" s" YesNo" Windows-Message-Box . cr
```
Supported button sets: `OK`, `OKCancel`, `YesNo`, `YesNoCancel`, `RetryCancel`.
For a walkthrough of discovering and using this word, see [Showing a Windows message box](../development/Tour%20Guides/03%20Windows-Message-Box-Hello-World.md).

### 5. Completion Chimes (Nokia Tune)
When an AI turn takes longer than 30 seconds, peforth plays a gentle Nokia phrase to signal completion:
- `/nokia` (short)
- `/nokia2` (standard)
- `/nokia-full` (complete melody)

### 6. Mobile Push Notifications (LINE Notify)
Configure LINE Messaging API in `.env` to receive phone notifications upon job completion:
```text
chat> Run the disk defragmentation, then send me a LINE notification with the summary
```
(uses `line-notify`; requires `LINE_CHANNEL_ACCESS_TOKEN` and `LINE_USER_ID`).
For a separate walkthrough of installing the LINE desktop app (not push notifications), see [Installing LINE Messenger](../development/Tour%20Guides/04%20Installing-LINE-Messenger.md).

---

## Chapter 6: Security Guard & Task Controls

peforth implements a word-oriented security model (Task-level Security Guard). When executing AI tasks, the VM inspects whether each invoked word is annotated with `safe=True`:

- **Safe Words (`safe=True`)**: Stack math, dictionary inspection, help text, screenshots, etc., execute automatically without prompts.
- **Non-safe Words (unannotated or `safe=False`)**: Running shell scripts, modifying files, or making network requests will cooperatively pause the AI task and request human review.

### What the Review Prompt Displays

When an unsafe word is called, peforth plays an alert tone, prints proposal details, and returns interactive control:

```text
[AI Proposes Forth Code]
Purpose: Check remaining disk space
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

### Four Review Options

1. **Allow Once: `/resume`**
   - Authorizes only the current single action. Subsequent unsafe words will pause again.
2. **Trust Task for Remaining Lifetime: `/trust-task resume`**
   - Whitelists the active AI task for the remainder of its run. Trust expires when the task completes.
3. **Cancel Task: `/cancel`**
   - Immediately terminates the paused AI task.
4. **Redirect AI: `/steer <new instruction>`**
   - Aborts current proposal and redirects the AI with new constraints without restarting the conversation:
     ```text
     chat> /steer Do not modify any config files; print proposed changes to terminal instead.
     ```

### Inspecting Safety During Review
- **Ask an Aside (`aside:`)**: Ask `aside: What paths does this code touch?` to get clarification in an isolated context without disturbing the paused task.
- **Inspect Live Forth State**: Run `/.s` or `/help <word>` freely while paused.

### Data Stack Guard
If stack items linger before starting an AI turn, peforth suspends to prevent accidental input leakage:
- Inspect with `/.s`.
- Clear and proceed: `/dropall resume`.
- Or pass stack intentionally: `/with-dstack ai: <prompt>`.

### Pre-trust for Headless Batch Jobs (`trust-next`)
In automated CLI scripts (`f -e`), interactive prompts cannot pause for input. To pre-approve trusted jobs:
```powershell
f -e trust-next ai: Perform daily log cleanup
```

---

# Part II: Advanced Topics

---

## Chapter 7: Runtime, Installation, and Unified Configuration

### Repository vs. Runtime Separation
- **Source Repository**: Dedicated to Git version control and automated testing (`python test_all.py`).
- **Runtime Directory**: Defaulting to `~/.peforth` (or `%USERPROFILE%\.peforth`), holding user configuration, session databases, and diagnostic logs.

#### Recommended Installation (using `uv`):
```powershell
# Windows PowerShell
git clone https://github.com/hcchengithub/peforth.git "$HOME\.peforth"
Set-Location "$HOME\.peforth"
uv venv
uv pip install --python .venv -e .
& "$HOME\.peforth\.venv\Scripts\f.exe"
```

```bash
# Ubuntu / WSL (place in native Linux filesystem ~/.peforth, not /mnt/c)
git clone https://github.com/hcchengithub/peforth.git ~/.peforth
cd ~/.peforth
uv venv
uv pip install --python .venv -e .
~/.peforth/.venv/bin/f
```

### Unified Configuration in `~/.peforth`
Upon first run, `bootstrap` initializes missing config templates:
1. **`.env`**: Secrets and API keys. Never commit real keys to Git.
2. **`providers.yaml`**: Model endpoints, reasoning levels, and profile aliases. References environment variable names rather than plaintext keys.
3. **`config.yaml`**: Non-secret runtime paths, default shell, timeouts, and logging levels.

### Safe System Environment Inspection
Run in `chat>`:
```forth
chat> /system_info stringify . cr
```
Inspects OS, Python version, paths, and environment variables with sensitive keys masked.

---

## Chapter 8: Session Management and Workflow Continuity

peforth provides full session lifecycle tracking mirrored in SQLite (`sessions.sqlite3`):

### Dual-Track Modes: Stateless vs. Stateful
- **Stateless (Default)**: Lightweight `/chat/completions` API; fast startup, conversations mirrored locally.
- **Stateful**: Backed by OpenAI Agents API sessions for persistent remote memory.

### Common Session Commands
1. **List Sessions**: `/ai-sessions`
2. **Session Details & Token Usage**: `/ai-status` or `/ai-status local_<id>`
3. **Resume a previous conversation**: `/ai-use local_<id>`
4. **Create a branch for experiments (`ai-fork`)**:

   When a conversation contains useful findings that you want to preserve, but you need to try a different implementation, debug a change, or test another hypothesis, fork it instead of adding experimental turns to the original session:
   ```forth
   chat> /ai-fork
   ```
   Or specify the source session explicitly:
   ```forth
   chat> /ai-fork local_a1b2c3d4e5f67890
   ```
   `ai-fork` creates a separate local branch from the source conversation and makes that fork the active context. The source session remains unchanged as a reference. Continue with multiple turns of development, debugging, or experiments in the fork. The command reports a `FORK_ID=fork_...`; use `/ai-use fork_...` to select that branch later.

   **Use a fork when** you want to preserve the current working context and conduct multi-turn experiments in a separate, resumable branch.

5. **Reuse a session as read-only context for batch work (`aside:`)**:

   If you have already worked out instructions or evaluation criteria and want to apply them repeatedly to separate inputs, `aside:` is usually a better fit than `ai-fork`. It borrows the source session's context for each request without appending the batch prompts or answers to the source session, and does not create a resumable fork for every input:
   ```powershell
   $sessionId = "local_a1b2c3d4e5f67890"
   Get-ChildItem .\logs\*.log | ForEach-Object {
       f -e ai-use $sessionId aside: Analyze $($_.FullName) using the template's rules; report errors and key points
   }
   ```
   In short: **use `ai-fork` for a persistent branch with multi-turn development or debugging; use `aside:` to repeatedly borrow fixed context for one-off or batch inputs.**

6. **Reset Context**: `/ai-new` (starts a fresh local conversation on the next turn)
7. **Promote to a remote session**: `/ai-promote` (distills local context and requests promotion to an Agents API session)
8. **Reconstruct an older session's tool timeline when needed (`with-timeline`)**:

   During an ordinary, active **Stateless conversation**, the current VM's `ai_messages` already contains the conversation context, so `with-timeline` is usually unnecessary. Stateful session items are obtained from the synchronized remote-session mirror.

   The prefix is mainly useful in a more specific case: you use `ai-use` to recall a **previously created local Stateless session that is no longer in memory**. The recalled context may not contain the original function-call and tool-result exchanges in full. Looking at the ordinary context may show the user prompt and final answer, but not which data the AI inspected, which tools it called, or what those tools returned. `with-timeline` reconstructs these records from `ai-diagnostics.sqlite3` for inspection.

   For example:
   ```forth
   chat> /ai-use local_a1b2c3d4e5f67890
   chat> /with-timeline ai-context stringify clipboard!
   ```
   The second line serializes the reconstructed context—including tool calls and results available in diagnostics—and copies it to the clipboard for inspection or analysis elsewhere. The corresponding records must still exist in the diagnostics database. This is retrospective inspection, not a replay of the old task.

   To inspect a specific session without first selecting it as the active session, use `with-timeline ai-session-context <session-id>`. For an ordinary, currently active Stateless conversation, this prefix is not normally needed.

---

## Chapter 9: Diagnostic Database, Live Monitoring, and Watchdog

### `ai-diagnostics.sqlite3` Architecture
Every run records full observability:
- `runtimes`: Process lifecycles.
- `turns`: Turn inputs, outputs, models, and latency.
- `timeline`: Millisecond-level event timeline (HTTP calls, SSE streams, tool executions, approvals).
- `contents`: Payload text content.

### Live Monitor Terminal (`run-monitor`)
To eliminate waiting anxiety during long tasks, open a separate terminal and run:
```powershell
f -e run-monitor
```
Displays live emoji events (🚀 runtime, 🌐 HTTP, 📡 SSE, 💓 heartbeat, 🛠️ tool, 🙋 approval, ▶️ Forth). Press `Ctrl+C` anytime to exit without affecting main tasks.

### Watchdog Progress Supervisor
If an active AI turn makes zero objective progress for 5 minutes, a top-most Windows dialog alerts you to inspect connectivity.

### Online Hot Backup
- **Online Backup**: `/ai-backup` (safely snapshots SQLite databases with integrity checks).

---

## Chapter 10: Under the Hood — Forth and Python Interoperability

### 1. Inline Python Blocks (`<py> ... </py>`)
Execute Python directly inside Forth code:

```forth
> <py>
import os
files = len(os.listdir('.'))
vm.push(files)
</py> . cr
```
`vm.push(...)` returns values to the Forth data stack.

### 2. Object Attribute Navigation (`::` and `:>`)
- **`::` (Set attribute or invoke method)**: `' my-word :: safe=True`
- **`:>` (Get property onto stack)**: `' my-word :> name . cr`

### 3. Native Python Word Definitions (`code ... end-code`)
Define performant host words:

```forth
code get-disk-free ( -- free-gb )
    import shutil
    total, used, free = shutil.disk_usage(".")
    vm.push(free // (1024**3))
    end-code
// ( -- free-gb ) Get current free disk space in GB
' get-disk-free :: safe=True
```

---

## Appendix: peforth Command Quick Reference

### Interaction and Modes
| Command | Mode | Description |
| :--- | :--- | :--- |
| `/help` | `chat>` | Display getting-started guide |
| `/help <pattern>` | `chat>` or `>` | Search matching word documentation |
| `/see <word>` | `chat>` or `>` | Decompile word documentation, metadata, and source |
| `/words [filter]` | `chat>` or `>` | Search dictionary word names |
| `/forth` | `chat>` | Switch to Forth `>` prompt |
| `chat` | `>` | Return to `chat>` prompt |
| `/model [spec]` | `chat>` or `>` | Inspect or switch active model/profile |
| `/bye` or `bye` | Any | Exit peforth |

### Task & Security Controls
| Command | Context | Description |
| :--- | :--- | :--- |
| `/resume` | Paused review | Allow current action once and continue |
| `/trust-task resume` | Paused review | Trust remaining steps of this task |
| `/cancel` | Paused review | Cancel active AI task |
| `/steer <instruction>` | Paused review | Abort action and redirect AI with new guidance |
| `aside: <prompt>` | Any / Review | Isolated query without modifying session context |
| `/with-dstack ai:` | Prompting | Pass data stack to AI intentionally |
| `trust-next` | Batch scripts | Pre-trust subsequent single AI task |

### Tools and Utilities
| Command | Description |
| :--- | :--- |
| `/system_info stringify . cr` | Display masked environment snapshot |
| `/clipboard@ . cr` | Read system clipboard to terminal |
| `/nokia` / `/nokia2` | Play completion chime |
| `Windows-Message-Box` | Display top-most Windows dialog box |
| `f -e run-monitor` | Launch live diagnostic monitor in separate window |
| `/ai-sessions` | List session history |
| `/ai-new` | Reset in-memory session |

---
