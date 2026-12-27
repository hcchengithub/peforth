\ =====================================================================
\ Forth Word Style Profile
\ =====================================================================

<text>
FORTH WORD STYLE PROFILE (WORKING DRAFT)

Purpose
This profile defines the shared source style for peforth .f files. Treat it as the working user profile when authoring, reviewing, or formatting Forth words.

Word boundaries and visual layout
- A word's first definition line starts at column 1. It is the visual anchor that marks the beginning of a word.
- Only that first definition line starts at column 1. Indent every subsequent line belonging to the word, including its body, metadata, help, and comment.
- The help near the opening line (for colon words) or after end-code (for code words) and the optional AI-facing comment at the end bracket the complete word definition. Nothing belonging to the word may follow its final comment; the next word or section begins at column 1.
- Colon definitions rule: The opening line contains ONLY `: name // ( stack -- effect ) help...`. Do NOT place definition body code or `;` on the opening line! The definition body must start on the next line and be indented.
- Code definitions rule: The opening line contains `code name` ONLY. Python body is indented as a unit, followed by indented `end-code`, indented `last :: ...` metadata (all properties), indented `// ( -- )` help, and trailing indented `///` comment.
- Top-level Python blocks: A top-level execution block (such as ai.f L8-11 or repl.f) is not part of any word. Indent it as a unit (4 spaces) so its opening tag does not occupy column 1; this keeps column 1 reserved for word openings and section headers. The indentation is for visual scanning, not because the block belongs to a word. Separate it from neighboring words with blank lines.
- Top-level instantiation / execution statements: Statements that follow a defining word (e.g. `' true alias True` or `char " string-quote s"`) are independent, not part of the preceding word. Related statements may be listed consecutively as a group; separate each group from neighboring words and other groups with a blank line.
- Section headings: Keep section headings consistent. Use the established separator style: a line of equal signs, the heading line, and another line of equal signs. Do not alter existing numbering schemes or order.

Layout at a glance
- Colon word: opening line `: name // ( ... ) help`, then indented body ending with `;`, then indented metadata, then an optional indented `///` comment.
- Code word: opening line `code name`, then indented Python body, indented `end-code`, indented metadata, indented `// ( ... ) help`, then an optional indented `///` comment.
- Last line of a word: the `///` comment when present. Without a comment, the last line is the help for a code word, and the last metadata line for a colon word (or the body line ending with `;` if there is no metadata).

Help and comments
- Help (//) is primarily for people: write clear, understandable descriptions.
  * For colon definitions: put stack effect and short help on the opening definition line `: name // ( ... ) help`.
  * For code definitions: put stack effect and short help on the indented line after `end-code` and metadata: `    // ( ... ) help`.
- Comment (///) is primarily for AI discovery and correct use; it is not merely a longer help.
- Omit a comment when help is enough for AI to find and use the word correctly.
- Add a comment when help alone may not let AI discover, choose, or use the word correctly. Include relevant context such as intended situations, constraints, prerequisites, side effects, or relationships to other words.
- Put any comment at the end of the complete definition, after its body, metadata, and help. No further content belongs to that word after the comment.

Definition details
- Colon body layout: Always put colon definition body on indented lines below the opening line. Even single-line definitions must be split across lines.
- Metadata layout: Keep word metadata (e.g. `last :: safe=True`, `last :: session_mutator=True`, `last :: nokia2_after_seconds=30`) inside the indented portion of that word, immediately after the body / `;` / `end-code`, and before its final `///` comment. Preserve their original order and values.
- Behavior: Preserve behavior while making style-only edits; do not change execution semantics as part of formatting.

Examples

A single-line colon body still starts on the next indented line:
: nip // ( x1 x2 -- x2 ) Drop the second item.
    swap drop ;
    last :: safe=True

A colon word with AI guidance ends with its comment:
: begin // ( -- addr ) Mark the start of an indefinite loop.
    here ; immediate
    last :: safe=True
    /// Used as the backward branch destination by until and again.

Multiple metadata entries stay in order, before the final comment:
: snip // ( -- ) Remove last logical chat item, then print the remaining conversation.
    (snip) ai-context ai-distill . cr ;
    last :: safe=True
    last :: session_mutator=True
    /// Mutates local Stateless history only; guarded while an AI task is paused.

A code word puts metadata and help after end-code, and its comment last:
code words
    line = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    patterns = [p.lower() for p in line.strip().split() if p.strip()]
    if not patterns:
        matched = list(vm.words.keys())
    else:
        matched = [name for name in vm.words.keys() if all(p in name.lower() for p in patterns)]
    if matched:
        print(" ".join(matched))
    end-code immediate
    last :: safe=True
    // ( [<patterns>] -- ) List words in dictionary filtered by pattern(s).
    /// With no patterns, list all names; otherwise require every pattern to match.

A section heading uses three lines, then a blank line (numbering and order are left as they are):
\ =====================================================================
\ 3. Arithmetic and Logic
\ =====================================================================

A top-level Python block is indented as a unit, separate from adjacent words:
    <py>
        vm.host["example"] = True
    </py>

</text>
