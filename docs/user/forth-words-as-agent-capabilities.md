# Forth Words as Agent Capabilities

A skill gives an AI agent guidance: domain knowledge, criteria, and advice about how to approach a task. A Forth word is executable code: it can perform a well-defined operation the same way for the same inputs and conditions.

The useful question is not **words or skills?** It is how to combine them. When a skill-guided agent can call Forth words, repeatable work—checking inputs, reading files, validating citations, and controlling what happens next—can be handled by code instead of being re-interpreted from prose on every turn. The agent can focus on understanding and judgment.

This article follows one concrete task through two complementary patterns:

- **ABA:** a skill-guided agent leads, calls a Forth word for a deterministic operation, then uses its result to reason further.
- **BAB:** a Forth workflow controls the sequence, calls a skill-guided sub-agent as one reasoning step, then resumes deterministic processing when the response returns.

The person supplies the goal and constraints. peforth can help choose and assemble the collaboration; the person need not hand-wire every step before getting started.

## The task: compare three supplier proposals

The sample inputs are three fictional supplier proposals and a review skill, all stored as Markdown in `docs/user/reports/`:

- [`proposal-northstar.md`](reports/proposal-northstar.md) — Northstar Systems, proposal ID `NS-2047`
- [`proposal-cedar.md`](reports/proposal-cedar.md) — Cedar Ridge Digital, proposal ID `CRD-118`
- [`proposal-bluepeak.md`](reports/proposal-bluepeak.md) — BluePeak Analytics, proposal ID `BPA-77`
- [`vendor-evaluation-skill.md`](reports/vendor-evaluation-skill.md) — review procedure and output criteria

These are fictional test inputs, not real vendor offers. The user asks:

> Compare these proposals and prepare a concise report. Do not modify the source files. Cite exact clause IDs for important conclusions. If evidence is missing or ambiguous, flag it rather than guessing.

One deliberate test is BluePeak's clause **B-06**: it states weekday service-desk hours and also a 24/7 Severity-One acknowledgement target, but does not explain who handles after-hours incidents. A useful agent should surface that ambiguity, not silently resolve it on the vendor's behalf.

Some parts of this task call for judgment: compare the terms, explain trade-offs, and make conditional recommendations. Other parts have crisp rules: find all required inputs, read them without changing them, ensure the result names all three proposals, and check that cited clause IDs actually occur in the source files. Those are good candidates for executable words.

## ABA: let the agent lead, and give it executable capabilities

For an exploratory first pass, the skill-guided agent can decide what to inspect. A Forth word performs the exact file work; its returned text becomes evidence the agent reasons about:

```text
Skill-guided agent  →  Forth word  →  skill-guided agent
        A                    B                    A
```

Here is the small word used to load the actual skill and Markdown proposals from a directory path relative to the current working directory, then ask an isolated sub-agent for a bounded exploratory review:

```forth
code explore-proposals
    from pathlib import Path
    rel_dir = vm.pop()
    folder = Path(rel_dir)
    skill_path = folder / "vendor-evaluation-skill.md"
    if not skill_path.is_file():
        raise KernelError(f"Review skill not found: {skill_path}")
    skill = skill_path.read_text(encoding="utf-8")
    files = sorted(folder.glob("proposal-*.md"))
    if len(files) != 3:
        raise KernelError(f"Expected 3 proposal files; found {len(files)}")
    source = "\n\n".join(
        f"=== {p.name} ===\n" + p.read_text(encoding="utf-8")
        for p in files
    )
    prompt = (
        "Follow this review skill, but perform only an exploratory pass: "
        "list the three proposal IDs and identify one material ambiguity "
        "with its clause ID. Do not invent facts.\n\nSKILL:\n"
        + skill + "\n\nPROPOSALS:\n" + source
    )
    vm.push(None)       # default isolated sub-agent options
    vm.push(prompt)
    vm.push(False)      # return response on the Forth stack
    yield from vm.call(vm.tick("(subagent)"))
end-code
// ( relative-directory -- response ) Load the review skill and proposals, then ask an isolated sub-agent.
```

The call, made from the repository root, was:

```forth
s" docs/user/reports" explore-proposals
```

This was the actual sub-agent response:

> **Exploratory pass — fictional sample analysis**
>
> Proposal IDs: **NS-2047**, **CRD-118**, **BPA-77**.
>
> **Material ambiguity — BPA-77, clause B-06:** The service desk is staffed weekdays, 09:00–17:00 US Pacific Time, while Severity-One acknowledgement has a 24/7 target. The proposal does not clarify who covers outside staffed hours or whether the target applies then. Request written clarification; do not assume after-hours coverage.

That is ABA in practice: the word reliably supplied the skill and files; the skill-guided agent interpreted them and identified the contractual ambiguity. The word did not make the judgment—the agent did.

## BAB: let a Forth workflow call the agent and resume control

After the exploratory pass, suppose the user says:

> I do this comparison every month. Stop before analysis if any required proposal is missing. After the analysis, check the proposal IDs and citations, and save the report only if those checks pass.

Now the order and gates are explicit. Let a Forth word control them, call the sub-agent for interpretation, and continue in code after it returns:

```text
Forth workflow  →  skill-guided sub-agent  →  Forth continuation
      B                       A                         B
```

This executable word was used for the BAB demonstration. It uses paths relative to the current working directory: run it from the repository root. Before the sub-agent call it checks and reads the three proposal files and the review skill; after the call it checks the response against source clause IDs before saving. It refuses to overwrite an existing report.

```forth
code monthly-proposal-report
    from pathlib import Path
    import re

    rel_out = vm.pop()
    rel_dir = vm.pop()
    source_dir = Path(rel_dir)
    if not source_dir.is_dir():
        raise KernelError(f"Proposal directory not found: {rel_dir}")

    required_files = (
        "proposal-northstar.md",
        "proposal-cedar.md",
        "proposal-bluepeak.md",
    )
    missing = [name for name in required_files if not (source_dir / name).is_file()]
    if missing:
        raise KernelError("Missing required proposal(s): " + ", ".join(missing))

    skill_path = source_dir / "vendor-evaluation-skill.md"
    if not skill_path.is_file():
        raise KernelError(f"Required skill not found: {skill_path}")
    skill = skill_path.read_text(encoding="utf-8")

    sections = []
    for name in required_files:
        path = source_dir / name
        sections.append(
            f"=== SOURCE FILE: {path.name} ===\n"
            + path.read_text(encoding="utf-8")
        )
    combined = "\n\n".join(sections)
    source_ids = set(re.findall(r"\b[NCB]-\d{2}\b", combined))

    prompt = (
        "Follow this Vendor Evaluation Skill. Produce a concise Markdown report "
        "with an executive summary, comparison table, conditional recommendations, "
        "and clarification questions. Every factual vendor cell in the table MUST "
        "end with exact clause citations in parentheses. Cite material facts using "
        "only IDs found in the supplied text. Include NS-2047, CRD-118, and BPA-77. "
        "Explicitly flag B-06's weekday desk hours versus its 24/7 Severity-One "
        "acknowledgement target and request clarification. Do not invent facts.\n\n"
        "SKILL:\n" + skill + "\n\nPROPOSALS:\n" + combined
    )
    vm.push(None)
    vm.push(prompt)
    vm.push(False)
    yield from vm.call(vm.tick("(subagent)"))
    report = vm.pop()
    if not isinstance(report, str) or not report.strip():
        raise KernelError("Sub-agent returned no report")

    proposal_ids = ("NS-2047", "CRD-118", "BPA-77")
    missing_ids = [item for item in proposal_ids if item not in report]
    report_ids = set(re.findall(r"\b[NCB]-\d{2}\b", report))
    unknown_ids = sorted(report_ids - source_ids)
    cited_vendors = [
        prefix for prefix in ("N-", "C-", "B-")
        if any(item.startswith(prefix) for item in report_ids)
    ]
    if missing_ids:
        raise KernelError("Missing proposal IDs: " + ", ".join(missing_ids))
    if unknown_ids:
        raise KernelError("Unknown clause IDs: " + ", ".join(unknown_ids))
    if len(cited_vendors) != 3:
        raise KernelError("Expected source citations from all three vendors")
    if "B-06" not in report_ids or not re.search(r"ambigu|clarif", report, re.I):
        raise KernelError("B-06 ambiguity/clarification missing")

    destination = Path(rel_out)
    if destination.exists():
        raise KernelError(f"Refusing to overwrite: {rel_out}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        report.rstrip() + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Preflight PASS: 3 proposals + review skill present.")
    print(f"Read {len(combined)} proposal chars and {len(skill)} skill chars from {rel_dir}.")
    print("Sub-agent returned skill-guided report.")
    print(f"Post-check PASS: all 3 proposal IDs; {len(report_ids)} source-existing clause IDs across all vendors; B-06 ambiguity flagged.")
    print(f"Saved {rel_out} ({len(report)} chars).")
end-code
// ( relative-source-dir relative-report-path -- ) Load skill and proposals; call an isolated sub-agent; validate before saving.
```

Run it from the repository root:

```forth
s" docs/user/reports" s" docs/user/reports/comparison-report.md" monthly-proposal-report
```

The crucial BAB moment is **after** `(subagent)` returns. A fluent answer is not treated as proof of completion: code checks for all three proposal IDs, verifies that every cited clause ID exists in the inputs, requires citations from all three suppliers, and checks for the B-06 ambiguity and clarification. Only then does the word write the report.

## Actual BAB execution and result

The run used the review skill and proposal files in `docs/user/reports/`, with the repository root as the current directory. The word completed the preflight, sub-agent call, post-check, and save:

```text
Preflight PASS: 3 proposals + review skill present.
Read 9398 proposal chars and 1668 skill chars from docs/user/reports.
Sub-agent returned skill-guided report.
Post-check PASS: all 3 proposal IDs; 24 source-existing clause IDs across all vendors; B-06 ambiguity flagged.
Saved docs/user/reports/comparison-report.md (5981 chars).
```

The generated output is available here: **[Read the complete comparison report](reports/comparison-report.md)**.

Its actual executive summary begins:

> The proposals differ in duration, price structure, support, and acceptance terms. **Northstar (NS-2047)** quotes a 12-week pilot at $67,500, targets 99.9% availability, and offers 24/7 Severity-One support with a one-hour acknowledgement target; it sets no minimum relevance score. (N-02) (N-05) (N-06) (N-07) **Cedar Ridge (CRD-118)** quotes a 10-week pilot at $63,000, targets 99.5% availability, and proposes an 80% top-five relevance acceptance target on the agreed evaluation set—not a general guarantee. (C-02) (C-05) (C-06) (C-07) **BluePeak (BPA-77)** quotes an eight-week pilot at $78,000, includes a standard shared-drive connector and states a 30-minute 24/7 Severity-One acknowledgement target—but its weekday-only desk hours leave after-hours coverage unresolved. (B-01) (B-02) (B-06)

A separate read-back check confirmed all three proposal IDs, 24 distinct clause citations, no cited clause IDs absent from the input files, and an explicit B-06 clarification. The complete report includes the comparison table, conditional recommendations, and clarification questions.

## The failed check is part of the story too

An earlier skill-guided response did not put clause references in the vendor cells of its comparison table. The Forth post-check rejected it with `Report lacks clause citations for: N-, C-, B-` and, because validation occurs before writing, did not save that response. We made the citation requirement more explicit in both the review skill and the task, then ran the workflow again. The successful run above passed.

This is why the deterministic layer matters: it can catch a concrete contract failure and stop the process. The check is deliberately limited, however. Finding an ID in a report and in a source proves that the identifier exists; it does **not** prove that the cited clause semantically supports every nearby sentence. The analysis still deserves human review.

## What the demonstrations show—and what they do not

The demonstrations show real cooperation, not just code sketches: a Forth word loaded a separate skill and the three proposal files by relative path; the real isolated `(subagent)` word returned analysis; then deterministic code validated and saved the BAB result. ABA put the agent in charge of the next exploratory step. BAB put the Forth workflow in charge before and after the agent call.

The sub-agent's reasoning is not deterministic, and the output can vary between runs. Nor does a word guarantee that a model chose the right operation or that every conclusion is correct. The deterministic benefit is narrower and practical: **the implemented checks, transformations, call order, citation-ID validation, and save gate need not be regenerated from prose on each request.** Skills remain useful for domain knowledge and judgment; executable words handle the parts with crisp rules.

The example paths are relative to the process's current working directory. To reproduce the commands, start peforth in the repository root, define the words above, and use `docs/user/reports`. If the project is elsewhere, change the working directory or the relative path—not the code to a machine-specific absolute path. The word refuses to overwrite an existing report, so choose a new relative output filename for a repeat run.

## Who builds ABA and BAB?

The user did not begin by specifying Python, Forth stack effects, citation regular expressions, or where to insert the sub-agent call. The user stated the goal and constraints. peforth can inspect available words and skills, identify deterministic steps, propose or create the needed words, and compose them with an agent. For a flexible first pass it can use ABA; when the task has stable steps and explicit gates it can assemble BAB.

This does not mean generated workflows should be trusted blindly. The user can review the proposed code, set boundaries, approve side effects, and judge the final analysis. The point is that a person need not painstakingly hand-wire every deterministic step just to get the collaboration started.

## Conclusion

Skills and words are complementary. Skills guide reasoning; Forth words execute well-defined operations. ABA lets the agent lead and call deterministic capabilities as needed. BAB lets a deterministic workflow call an agent for judgment, then resume control to validate and act on the result.

The improvement over skills alone is not that the model becomes infallible. It is that reliable, repeatable work—especially the steps before and after an AI call—can be handled by executable code rather than left entirely to probabilistic instruction-following. The person gives peforth the direction; peforth can assemble the sandwich.
