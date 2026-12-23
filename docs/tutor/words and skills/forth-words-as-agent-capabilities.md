# Forth Words as Agent Capabilities

> **A quick note before you start:** In peforth, the embedded AI dynamically writes and compiles Forth words for you on the fly. You do not need deep Forth or Python expertise to follow this article—the human provides the goals, boundaries, and judgment; peforth handles the code. (The AI models used in generating this article and executing these examples were Gemini 3.8 Flash and OpenAI gpt-6-luna.)

A skill gives an AI agent guidance: domain knowledge, criteria, and advice about how to approach a task. A Forth word is executable code: it can perform a well-defined operation the same way for the same inputs and conditions.

The useful question is not **words or skills?** It is how to combine them. When a skill-guided agent can call Forth words, repeatable work—checking inputs, reading files, selecting applicable policies, validating citations, and controlling what happens next—can be handled by code instead of being re-interpreted from prose on every turn. The agent can focus on understanding and judgment.

This article follows one concrete task through two complementary patterns:

- **ABA:** an agent leads, requests or generates a Forth word for a deterministic data-gathering operation, lets a person quickly verify the resulting bundle, and then uses that verified bundle to reason further.
- **BAB:** a Forth workflow controls the sequence, calls a skill-guided sub-agent as one reasoning step, then resumes deterministic processing when the response returns.

The person supplies the goal and constraints. peforth can help choose and assemble the collaboration; the person need not hand-wire every step before getting started.

## The task: compare three supplier proposals

The sample environment reflects a realistic enterprise workspace with separate directories for inputs, evaluation criteria, and outputs under `docs/tutor/words and skills/`:

- **Proposals (`proposals/`)** — three fictional vendor pilot offers:
  - [`proposal-northstar.md`](proposals/proposal-northstar.md) — Northstar Systems, proposal ID `NS-2047`
  - [`proposal-cedar.md`](proposals/proposal-cedar.md) — Cedar Ridge Digital, proposal ID `CRD-118`
  - [`proposal-bluepeak.md`](proposals/proposal-bluepeak.md) — BluePeak Analytics, proposal ID `BPA-77`
- **Skills library (`skills/`)** — multiple internal guidelines and standard operating procedures:
  - [`vendor-proposal-evaluation-standard.md`](skills/vendor-proposal-evaluation-standard.md) — the single authoritative review procedure and operational SLA criteria
  - Distractor files simulating an organization's growing documentation pool: unapproved Q2 drafts (`vendor-evaluation-draft-v1.md`), commodity software purchasing rules (`vendor-procurement-guidelines-general.md`), annual Tier-1 supplier reviews (`vendor-performance-annual-review.md`), legacy on-premise hardware rubrics (`supplier-proposal-assessment-legacy.md`), and quick 5-minute screening sheets (`vendor-selection-quick-checklist.md`).
- **Reports (`reports/`)** — destination for bundled inputs and generated evaluation reports:
  - [`comparison-report.md`](reports/comparison-report.md) — the final evaluation report

These are fictional test inputs, not real vendor offers. The user's high-level goal is:

> Compare these proposals and prepare a concise report. Do not modify source files. Cite exact clause IDs for important conclusions. If evidence is missing or ambiguous, flag it rather than guessing.

One deliberate test is BluePeak's clause **B-06**: it states weekday service-desk hours and also a 24/7 Severity-One acknowledgement target, but does not explain who handles after-hours incidents. A useful agent should surface that ambiguity, not silently resolve it on the vendor's behalf.

Some parts of this task call for judgment: comparing terms, weighing trade-offs, and making conditional recommendations. Other parts have crisp rules: ensuring all three proposals exist, picking the single authoritative evaluation standard instead of a draft or legacy checklist, and validating cited clause IDs. Those are prime candidates for executable words.

## ABA: agent → Forth word → agent

In an exploratory first pass, an agent leads the task. But if we ask an LLM to navigate the filesystem and select evaluation guidelines purely through conversational prompt instructions, we run into the "blind box" trap: when an organization has dozens or hundreds of internal SOPs, a model relying solely on semantic hunches can easily pick an unapproved draft, overlook a vendor proposal, or hallucinate missing files.

ABA introduces a repeatable preparation step with an inspectable output between the agent's initial framing and final analysis. Skill selection can still fail and requires human review:

```text
First A (User Prompt)  →  B (AI Generates Word)  →  Human Checkpoint (Inspect Bundle)  →  Second A (Cognitive Analysis)
```

Here is how a reader actually carries out this process step by step in a real peforth session.

### Step 0: Start peforth and set your workspace

Launch peforth from your terminal (or alias `f`). You will arrive at the natural-language chat prompt (`chat>`):

```text
PS C:\Users\<username>> f

p e f o r t h   v 2
2.1.0 - Runtime modified: 2026-12-22 08:59:54

Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth.
Chat with AI directly. Type '/help' for instructions, '/forth' for Forth mode.

[Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt.

chat>
```

Set your working directory to the project folder and confirm that the input folders are present. You can keep the existing example reports; do not delete them just to try the tutorial:

```text
chat> set working directory to "D:\GitHub\peforth\docs\tutor\words and skills"
```

### Step 1: The First A prompt (defining boundaries and objectives)

The human does not write Python or stack manipulation code. Instead, the human gives peforth a clear, unambiguous prompt at the `chat>` prompt, explicitly explaining the sources, the distractor traps, and the need for a deterministic word:

```text
chat> We need to compare three vendor pilot proposals and prepare a concise evaluation report. Do not modify the source files. Cite exact clause IDs for material conclusions, and flag any ambiguities rather than guessing.

The proposals are in proposals/. In skills/, there are several similar evaluation documents, including unapproved drafts and legacy guidelines; we must use the single formal evaluation standard. Before running the full comparison, construct a Forth word prepare-review-bundle that:
1. Verifies that strictly three proposal files exist in proposals/.
2. Scans skills/ and selects the single authoritative proposal evaluation standard (ignoring drafts, annual review protocols, and legacy specs).
3. Bundles the selected skill and the three proposal files into a single inspection file reports/review-bundle.md so I can verify the gathered materials before proceeding.
```

The prompt asks the AI to make input checks and packaging executable. The sub-agent still judges which skill fits; the user verifies that choice in the resulting bundle.

### Step 2: Word B is dynamically synthesized into the dictionary

Prior to this instruction, the word `prepare-review-bundle` **did not exist in peforth**.

Upon receiving the prompt, peforth's AI dynamically generates the word and compiles it live into the dictionary. You can immediately inspect this newly created word using the `/see` command at the chat prompt:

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

    # 1. Verify strictly three proposal files exist in proposals/
    if not proposals_dir.exists():
        raise RuntimeError("Directory 'proposals/' does not exist.")
    proposal_files = sorted([f for f in proposals_dir.iterdir() if f.is_file() and f.suffix.lower() == ".md"])
    if len(proposal_files) != 3:
        raise RuntimeError(f"Expected strictly 3 proposal files in proposals/, found {len(proposal_files)}: {[f.name for f in proposal_files]}")

    # 2. Scan skills/ and select candidate evaluation guides
    if not skills_dir.exists():
        raise RuntimeError("Directory 'skills/' does not exist.")
    candidates = []
    for p in sorted(skills_dir.glob("*.md")):
        lines = p.read_text(encoding="utf-8").splitlines()
        header = "\n".join(lines[:4])
        candidates.append(f"Filename: {p.name}\n{header}")
    catalog = "\n\n".join(candidates)

    # 3. Targeted sub-agent filters candidates for the formal standard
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

    # 4. Assemble and write reports/review-bundle.md
    parts = [f"=== SELECTED SKILL: {selected} ===\n" + chosen_path.read_text(encoding="utf-8")]
    for p in proposal_files:
        parts.append(f"=== PROPOSAL SOURCE: {p.name} ===\n" + p.read_text(encoding="utf-8"))
    bundle = "\n\n".join(parts)
    (reports_dir / "review-bundle.md").write_text(bundle, encoding="utf-8")
    print(f"[prepare-review-bundle] Verified 3 proposals; selected {selected}; saved reports/review-bundle.md")
    vm.push(bundle)
end-code
```

*Your AI may generate a different implementation. Check that it performs the requested checks and produces an inspectable bundle before continuing.*

### Step 3: Running Word B and producing the artifact

In the demonstration, the AI executed the word. To run it yourself from `chat>`, type `/prepare-review-bundle` (the slash sends the command to Forth rather than the AI). The sample output was:

```text
[prepare-review-bundle] Verified 3 proposals; selected vendor-proposal-evaluation-standard.md; saved reports/review-bundle.md
```

This creates `reports/review-bundle.md`. You can rename or delete the output file and rerun `/prepare-review-bundle` from `chat>` without asking the AI to regenerate the word. Its file-gathering steps are defined in code, but its sub-agent may select a different skill on a later run; inspect the new bundle before proceeding.

### Step 4: The Human Checkpoint (reviewing without reading code)

Now comes the crucial human verification step. **You do not need to audit or understand the Python code inside the word.**

Instead, open `reports/review-bundle.md` in your text editor and spend 10 seconds checking:
1. **Did it pick the right skill?** Check the top of the file: it selected `vendor-proposal-evaluation-standard.md`. It avoided the unapproved draft (`vendor-evaluation-draft-v1.md`), the legacy hardware rubric, and the annual review guide.
2. **Are all proposals present?** Scroll down: Northstar, Cedar Ridge, and BluePeak are all included.

- **If something had gone wrong** (e.g. if the sub-agent picked the draft by mistake), you would simply tell the AI at the chat prompt to correct `prepare-review-bundle` before any deeper analysis was attempted.
- **In our run, the check passed completely.** We confirmed the selected skill and the three proposals in this run; a later run still needs review.

### Step 5: The Second A prompt (proceeding with deep cognitive analysis)

With the foundation verified, you give peforth the go-ahead at the `chat>` prompt:

```text
chat> The review bundle in reports/review-bundle.md has been verified. Please proceed with the full comparison report using the selected evaluation standard and the three vendor proposals.
```

The AI takes the verified bundle and can focus on comparison, trade-offs, and risk identification. Because the authoritative evaluation skill instructs evaluators to reconcile business-hour service desks with 24/7 emergency response commitments, the second A independently surfaces the operational ambiguity in BluePeak clause B-06:

> The files identify **NS-2047**, **CRD-118**, and **BPA-77**. One material operational ambiguity is **BluePeak clause B-06**: the proposal states weekday service-desk staffing (Monday–Friday 09:00–17:00 PT) while asserting a 30-minute acknowledgement target for severity-one incidents 24/7. However, it omits any after-hours on-call rotation or escalation mechanism. Per the evaluation standard, evaluators must not assume unstated on-call coverage exists. We flag this as unresolved and recommend requesting written clarification before treating 24/7 acknowledgement as a binding commitment.

The resulting report is saved to `reports/comparison-report.md`.

This completes the ABA cycle: **Agent receives the goal (First A) → AI generates a word that checks inputs, selects a skill, and packages them (B) → Human reviews the bundle → Agent performs the comparison (Second A).**

## BAB: let a Forth workflow call the agent and resume control

ABA is useful when a person wants to inspect an intermediate bundle and decide whether the analysis should proceed. For a recurring task, however, the person may want one command to run the whole process: code checks and prepares the inputs, an agent performs the analysis, and code validates and saves the result.

That is the BAB pattern:

```text
Deterministic preflight (B) → isolated sub-agent (A) → deterministic post-check and save (B)
```

The following example shows how to run BAB in peforth. The generated implementation was modular: two Python-backed words handled the checks and a short Forth word connected them to `(subagent)`. AI-generated code can differ between runs; the important contract is the sequence and the gates, not identical source text.

### Step 0: Preserve the completed ABA session

The completed ABA session is a useful recovery point. Before starting the new experiment, inspect its status and note its session ID. Use the ID for the completed ABA session, then fork that session into a new working session:

```text
chat> /ai-status
chat> /ai-fork <aba-session-id>
```

Replace `<aba-session-id>` with the ID reported for your completed ABA session. Continue in the fork; keep the original session as the untouched reference.

### Step 1: Ask for a reusable BAB workflow

In the new fork, describe the recurring goal and the checks in general terms. The instruction below is the English prompt used in the rerun; it does not hardcode the current vendors or clause IDs into the workflow:

```text
Earlier we completed an initial comparison through ABA. Now, please help me turn this task into a fully automated, generalizable Forth workflow named "monthly-proposal-report" using the BAB pattern.

Important: Do NOT hardcode specific vendor names or clause numbers into the code, so that this workflow remains reusable for future proposal batches! Its architecture must be:

1. Preflight Gate (B):
   - Scan proposals/ to dynamically discover all proposal files present, and verify that the authoritative standard (skills/vendor-proposal-evaluation-standard.md) exists.
   - Dynamically parse all source proposals, extract every clause ID actually present in the text (e.g. matching [A-Z]-\d{2}), and index them into a "valid clause whitelist set" stored in vm.host for verification.
   - Construct the full analysis prompt and push it to the data stack.

2. Core Analysis (A - Sub-agent):
   - Call an isolated sub-agent via (subagent) to produce a structured evaluation report (Executive Summary, Detailed Comparison Matrix, Operational SLA Reconciliation, Conditional Recommendations, Clarification Questions).

3. Post-check & Save Gate (B):
   - Upon receiving the report, do NOT blindly trust it! Programmatically verify:
     a. Proposal Coverage Gate: Confirm the report covers every single proposal discovered during Preflight.
     b. Zero-Hallucination Citation Gate: Extract all cited clause IDs from the report and strictly assert that they are 100% a subset of the source clause whitelist. If any non-existent clause is cited, abort with an error.
     c. SLA Reconciliation Gate: Confirm the report includes operational reconciliation between business hours and 24/7 incident commitments as required by the standard.
   - Once all gates pass, write to reports/monthly-report.md (with automatic timestamped .bak backup if an earlier report exists).

Define this generalizable word and execute it once in the current directory.
```

### Step 2: Let peforth develop and test the workflow

The AI first checked the working directory and the required files. Because this involved Python host code, peforth paused for security review. In the actual run, the user approved the current task with:

```text
chat> /trust-task resume
```

The AI then tested its approach and defined two helper words:

- `monthly-preflight` checks that the proposal and standard directories/files are present, discovers the Markdown proposals, extracts clause IDs into a source whitelist, records the discovered proposals in `vm.host`, and puts the analysis prompt on the stack.
- `monthly-postcheck-and-save` checks that the report covers the discovered proposals, rejects cited clause IDs outside the whitelist, checks for the requested operational/SLA reconciliation, backs up an existing report with a timestamp, and writes `reports/monthly-report.md`.

The top-level Forth definition makes the BAB order visible:

```forth
: monthly-proposal-report
    cr ." === [1/3] Preflight Gate (B) ===" cr
    monthly-preflight
    cr ." === [2/3] Core Analysis via Sub-agent (A) ===" cr
    none swap false (subagent)
    cr ." === [3/3] Post-check & Save Gate (B) ===" cr
    monthly-postcheck-and-save
    cr ." === [Done] monthly-proposal-report completed successfully! ===" cr
;
```

Here, the preflight word leaves its prompt on the data stack; `none swap false (subagent)` passes that prompt to an isolated sub-agent; and the post-check word consumes the returned report. The AI may use a different helper-word structure on another run, so inspect the live definition with `/see` if you want to understand that run's implementation.

### Step 3: Run the workflow from chat mode

At `chat>`, invoke the newly defined Forth word with a leading slash. Without the slash, peforth treats the text as a message to the AI rather than a Forth command:

```text
chat> /monthly-proposal-report
```

In the actual run, preflight found three proposal files and 24 source clause IDs. The sub-agent produced the report, and the post-check gates passed. The existing report was backed up before the new one was saved:

```text
=== [1/3] Preflight Gate (B) ===
[Preflight Gate] Discovered 3 proposal(s): ['proposal-bluepeak.md', 'proposal-cedar.md', 'proposal-northstar.md']
[Preflight Gate] Extracted 24 valid clause ID(s): ['B-01', 'B-02', 'B-03', 'B-04', 'B-05', 'B-06', 'B-07', 'B-08', 'C-01', 'C-02', 'C-03', 'C-04', 'C-05', 'C-06', 'C-07', 'C-08', 'N-01', 'N-02', 'N-03', 'N-04', 'N-05', 'N-06', 'N-07', 'N-08']

=== [2/3] Core Analysis via Sub-agent (A) ===

=== [3/3] Post-check & Save Gate (B) ===
[Proposal Coverage Gate PASSED] All 3 proposals covered.
[Zero-Hallucination Citation Gate PASSED] 24 clause ID(s) cited, all verified against source whitelist.
[SLA Reconciliation Gate PASSED] Operational SLA reconciliation present.
[Backup] Existing report backed up to: reports\monthly-report_20261222_162344.bak
[Saved] Monthly proposal report successfully written to: reports\monthly-report.md

=== [Done] monthly-proposal-report completed successfully! ===
```


### Step 4: What BAB automates—and what the checks establish

On a later run, the user can invoke `/monthly-proposal-report` from `chat>` rather than repeat the full instruction. The workflow rediscovers the input files, calls the sub-agent, checks the response, and saves only after those checks pass.

These gates provide specific guarantees: the discovered proposal names are represented in the report, detected clause references are checked against the source whitelist, and the report contains indicators of operational/SLA reconciliation. They do not prove that the analysis is semantically correct or that every factual statement is adequately supported. The saved report still warrants human review.

## What the demonstrations show—and what they do not

The demonstrations show two distinct, real interactions:
- In **ABA**, the human user guides the first A, the agent dynamically creates a deterministic Word B to gather and filter candidate inputs, the user quickly verifies the resulting bundle without reading code, and the second A proceeds with deep judgment on solid data.
- In **BAB**, the Forth workflow controls the preflight gates, calls the isolated `(subagent)`, validates the returned analysis against source clause IDs, and conditionally saves the result.

The sub-agent's reasoning is not deterministic, and the output can vary between runs. Nor does a word guarantee that a model chose the right operation or that every conclusion is correct. The deterministic benefit is narrower and practical: **the implemented checks, transformations, call order, citation-ID validation, and save gate need not be regenerated from prose on each request.** These checks validate structure and source-ID presence; they do not prove that each cited clause semantically supports every nearby claim, so human review of the analysis remains appropriate. Skills remain useful for domain knowledge and judgment; executable words handle the parts with crisp rules.

## Who builds ABA and BAB?

The user did not begin by specifying Python, Forth stack effects, citation regular expressions, or where to insert the sub-agent call. The user stated the goal and constraints. peforth can inspect available words and skills, identify deterministic steps, propose or create the needed words, and compose them with an agent. For a flexible first pass it can use ABA; when the task has stable steps and explicit gates it can assemble BAB.

This does not mean generated workflows should be trusted blindly. The user can review the proposed code or simply check the generated data bundle, set boundaries, approve side effects, and judge the final analysis. The point is that a person need not painstakingly hand-wire every deterministic step just to get the collaboration started.

## Conclusion

Skills and words are complementary. Skills guide reasoning; Forth words execute well-defined operations. ABA lets the agent lead, synthesize deterministic capabilities to eliminate data guesswork, and let the human quickly verify the inputs before proceeding. BAB lets a deterministic workflow call an agent for judgment, then resume control to validate and act on the result.

The improvement over skills alone is not that the model becomes infallible. It is that reliable, repeatable work—especially the steps before and after an AI call—can be handled by executable code rather than left entirely to probabilistic instruction-following. The person gives peforth the direction; peforth can assemble the sandwich.
