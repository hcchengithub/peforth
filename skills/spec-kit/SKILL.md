---
name: spec-kit
description: Spec-Driven Development (SDD) for AI engineering. Use when the user requests spec-kit / SDD mode or before non-trivial code changes to generate formal specifications, scope boundaries, acceptance criteria, and task plans before modifying code.
---

# Spec Kit (Spec-Driven Development)

Inspired by GitHub's `github/spec-kit` and the Spec-Driven Development (SDD) methodology, this skill guides AI pair programmers and agents through structured, specification-first software development.

## Core Tenets

1. **Spec Before Code**:
   Never jump directly into implementing or modifying source code for non-trivial features, refactorings, or bug fixes. Always produce and confirm the specification first.
2. **Prevent Scope Creep**:
   Explicitly declare what is **In-Scope** and what is **Out-of-Scope**. Resist the temptation to "helpfully" touch adjacent code, add unrequested features, or over-engineer.
3. **Quality Gate**:
   Present the Specification and Plan to the user for explicit sign-off (or confirmation) before executing modifications, unless the user explicitly requested end-to-end execution.
4. **Testable Acceptance Criteria**:
   Every requirement must have concrete, verifiable acceptance criteria (e.g., Given/When/Then, specific Forth stack effects, test inputs/outputs).
5. **Convergence & Self-Verification**:
   After implementation, run automated or manual verification tests to prove that every acceptance criterion has been met and that no regressions occurred.

---

## The 3-Phase SDD Workflow

```
[Phase 1: Spec] ──> [Phase 2: Plan & Tasks] ──> [Phase 3: Implement & Verify]
  • Goals & Boundaries • Architecture impact      • Step-by-step code
  • In/Out of scope    • Ordered Task Checklist   • Self-testing via VM
  • Interfaces (Stack) • Quality Gate (Sign-off)  • Convergence report
```

### Phase 1: Specification

When asked to implement a feature, refactor code, or fix a bug under `spec-kit` mode, formulate the specification with the following sections:

1. **Intent & Background**
   - What problem are we solving?
   - What is the expected outcome?

2. **Scope Boundaries**
   - **In-Scope**: Bullet points of what MUST be done.
   - **Out-of-Scope**: Explicit list of things that MUST NOT be touched, altered, or added in this iteration.

3. **Interface & Contract**
   - **Forth Words**: Word name, Stack Effect `( in -- out )`, help string, and behavior description.
   - **Python API**: Function/class signatures, type hints, docstrings, return values, exceptions.
   - **Files / Config**: Exact file paths created or modified.

4. **Acceptance Criteria (Given / When / Then)**
   - AC1: Given [initial condition/stack state], When [action/word executed], Then [expected result/stack state].
   - AC2: Negative or boundary conditions (e.g. invalid arguments, error handling).

5. **Constraints & Non-Functional Requirements**
   - **Stack Balance**: Forth words must preserve stack balance (`dstack: []` after tests).
   - **Side Effects**: No unintended dictionary pollution or global state leakage.
   - **Dependencies**: No external libraries added unless approved.

---

### Phase 2: Plan & Task Breakdown

Break the implementation into small, atomic, sequenced tasks:

- [ ] **Task 1**: [Setup / Base definition / Interface stub]
  - *Verify*: [How to verify this step]
- [ ] **Task 2**: [Core logic implementation]
  - *Verify*: [Unit test or Forth snippet]
- [ ] **Task 3**: [Integration & Edge case handling]
  - *Verify*: [End-to-end verification]
- [ ] **Task 4**: [Documentation & Self-test clean up]

*Quality Gate*: Stop and wait for user confirmation (Sign-off) before proceeding to Phase 3, unless pre-authorized.

---

### Phase 3: Implementation & Self-Verification

1. **Step-by-Step Execution**:
   - Execute each task in sequence.
   - Check off completed items in the task list.

2. **Run Verification**:
   - Use `peforth_run_forth` (or appropriate test runner) to execute verification code against each Acceptance Criterion.
   - Verify that the data stack has zero leftover items (`dstack: []`).

3. **Convergence Report**:
   - Provide a concise summary:
     - [PASS] AC1: Output verified
     - [PASS] AC2: Stack balanced
   - State what was changed and confirm zero out-of-scope modifications.

---

## Forth & Python Specific Guidelines

- **Stack Effect & Style Strictness**:
  Follow `style.f` conventions: document explicit stack effects with `// ( a b -- c ) help` (on the opening line for colon definitions, or indented after `end-code` and metadata for `code` words), add trailing `///` comments when AI usage guidance is needed, and never introduce stack drift.
- **Task Isolation**:
  If a complex sub-task requires isolated AI evaluation or code generation, use `(subagent)` without polluting the main conversation.
- **Reversibility**:
  Ensure changes to source files are clean and git-diff readable.
