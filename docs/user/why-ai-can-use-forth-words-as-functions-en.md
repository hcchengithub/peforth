# Why AI Can Use Forth Words as Its Functions

This architectural design is primarily built upon two foundational concepts: **"Using the Forth Interactive Environment as an Interface"** and **"The Uniformity and Introspection of the Forth Dictionary"**.

To understand how this mechanism operates, we can contrast standard OpenAI Agent implementations with the design path adopted by peforth.

---

## 1. The Standard AI Agent Approach: Declarative JSON Schemas

In standard OpenAI Function Calling and Agent development workflows, enabling a model to invoke specific capabilities typically requires authoring a dedicated JSON Schema for each function, which is then submitted in the `tools` parameter on every API call.

### Typical Python Example:
```python
from openai import OpenAI

client = OpenAI()

# Standard practice: Define an individual JSON Schema for each capability
tools = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get current weather for a given city",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name, e.g. Taipei"}
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read contents of a file at a given path",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute file path"}
                },
                "required": ["path"],
            },
        },
    },
    # Constraint: If the system supports dozens or hundreds of functions,
    # each one requires a separate JSON Schema declaration here.
]

# Send the tools array with every API request
response = client.chat.completions.create(
    model="gpt-4o",
    messages=[{"role": "user", "content": "Please check the contents of c:/temp/log.txt"}],
    tools=tools,
)
```

### Design Considerations and Constraints:
1. **Prompt Growth with Capability Scale**: As tool count increases, every request must carry the entire array of schemas. Context length and token consumption scale linearly with the number of tools.
2. **Static Declarations**: Tools are declared ahead of time in code. If a new function is defined dynamically during runtime, the AI cannot perceive or invoke it without updating schemas and restarting the service.
3. **Maintenance Overhead**: Each function requires independent authoring and maintenance of parameter types, required fields, and descriptive documentation.

---

## 2. The peforth Approach: A Meta-Tool at the Core

peforth takes a different architectural route. Instead of registering individual application functions (such as file I/O or HTTP requests), the system exposes a minimal set of foundational tools, centered around **`peforth_run_forth`** as the primary execution gateway:

```python
# Extracted from peforth/ai.py
TOOLS_DEFINITION = [
    # 1. Introspection tool: Query the Forth dictionary, documentation, and source code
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
    # 2. Memory inspection: Query conversation history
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
    # 3. Knowledge retrieval: Read Skill SOPs and manuals on demand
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
    # 4. Meta-Tool: The single execution gateway into the VM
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
    # 5. Model switcher: Switch AI provider, model, or reasoning effort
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

Notice that the tool list does not contain specific domain functions like `read_file`. Yet, the AI can call upon any Forth word in the system. This capability relies on the interplay of four core mechanisms.

---

## 3. Core Architectural Mechanisms

### 1. The Meta-Tool: `peforth_run_forth`
* Under the hood, `peforth_run_forth` invokes the outer interpreter (`dictate`).
* The AI simply submits Forth code as a string via the `source` parameter, which the VM parses and executes immediately.
* As long as a word exists in the Forth dictionary, the AI can include it directly in the source string. No per-function JSON Schema is needed.
* For example, to read a file, the AI passes:
  ```forth
  s" c:/temp/log.txt" read-file . cr
  ```
  The VM executes this immediately and returns the standard output.

---

### 2. Dictionary-Centric Uniformity
The core data structure in Forth is the **Dictionary**.
* In Forth, primitives, system utilities, and user-defined words all share the same status: each is an entry in the dictionary with a name, metadata, and an execution token (`xt`).
* Forth eschews complex type signatures and encapsulation layers; invocation is uniform across the language: arguments are pushed onto the data stack, followed by the word name.
* This stack-based, uniform model aligns naturally with an LLM's capacity to generate concise textual command sequences.

---

### 3. Real-Time Introspection
The AI can reliably use existing words because the environment provides built-in dictionary inspection:
* **Query on Demand**: The AI can call `peforth_search_words(query="...")` to look up relevant words.
* **Visibility into Source and Signatures**: The dictionary stores each word's `help` string, stack effects (e.g., `( n1 n2 -- n3 )`), extended comments, and original implementation source.
* Before generating code, the AI can verify the required stack inputs, outputs, and side effects.

---

### 4. Extensibility via the Python Host
peforth is hosted in Python:
* Any Forth word containing a `<py> ... </py>` block is backed directly by Python code.
* This allows Forth words to interface directly with the broader Python ecosystem (file handling, databases, networking, etc.).
* When a specialized word does not yet exist in the dictionary, the AI can execute Python code inline to accomplish the objective.

---

## 4. Architectural Comparison

| Dimension | Declarative Agent Architecture | peforth Architecture |
| :--- | :--- | :--- |
| **Adding Capabilities** | Implement function, write JSON Schema, and restart or reconfigure | Define word in Forth with `:`, dictionary updates immediately (on-the-go) |
| **Prompt Overhead** | Schema payload grows linearly with tool count | Constant payload with fixed foundational meta-tools |
| **Transparency** | Relies on brief description strings | Inspect help strings, stack effects, comments, and full source code via `peforth_search_words` |
| **Invocation Model** | Model selects tool name and structured arguments | Model produces Forth code strings evaluated by the meta-tool |
| **Development Cycle** | Switch to source editor, modify configs, restart service | Define, test, and redefine words directly in Forth; immediately executable |
| **Debugging Ease** | Trace logs, set breakpoints, debug through serialization layers | Forth words are granular; inspect stack intermediate states directly in terminal |
| **AI Self-Correction** | Errors require human intervention in application code | User describes symptoms; AI inspects source, reproduces, updates definition, and verifies |

---

## 5. Development, Debugging, and the Autonomous AI Loop

The divergence between these two architectures is especially apparent during everyday development and debugging:

### 1. On-the-go Development
In traditional frameworks, adding or adjusting an agent tool involves an edit-compile-configure-restart loop: modify Python code, update schema declarations, and restart the agent process.

In peforth, development occurs live in the running environment. If an existing word needs modification, or a composite tool is required, either the user or the AI can issue a colon definition directly in Forth:
```forth
: process-today-log ( -- )
    get-today-date make-log-path read-file parse-summary . cr ;
```
Once entered, the dictionary is updated immediately, and the word can be executed in the next line. Development and verification happen continuously within the same process.

### 2. Interactive Debugging
Forth promotes decomposing tasks into small, single-purpose words with data flowing explicitly through the stack. This yields clear observability:
* When an operation does not produce the expected result, there is no need to set up mocks or trace through deep call stacks.
* The developer or AI can push test inputs onto the stack and execute words individually, inspecting the stack state at each intermediate step.
* Using `see <word>` to inspect source code and `help <word>` for usage, issues can be isolated and verified in a few stack operations.

### 3. The Autonomous Self-Correction Loop
The most notable difference is in how maintenance is handled:
* **In traditional setups**: If a tool fails with an unhandled error, the agent typically returns the error message and waits for an engineer to patch the backend code.
* **In peforth**: A user can state the high-level goal in natural language, or simply describe the observed symptoms.
* The AI has the tools to inspect dictionary entries, read source code, modify definitions in the VM, and run tests to verify the fix. It can diagnose the issue, supply a corrected definition, and re-run within the same turn.

This shifts the collaboration model: the user focuses on articulating intent and evaluating results, while the implementation details, refinements, and debugging can be resolved autonomously by the AI within Forth.

---

## Summary

Where traditional frameworks declare an API schema for every function, peforth connects the AI to an interactive Forth environment with built-in introspection.

The AI inspects capabilities using `peforth_search_words` and executes actions through `peforth_run_forth`. In this structure, every Forth word and underlying Python capability serves as a composable building block for the AI to complete tasks and maintain its own tools.
