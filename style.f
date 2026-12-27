
\ =====================================================================
\ Forth Word Style Profile (Working Draft)
\ =====================================================================

: forth-word-style-profile // ( -- str ) Return the working style profile for peforth Forth word definitions.
    <text>
FORTH WORD STYLE PROFILE (WORKING DRAFT)

Purpose
This profile defines the shared source style for peforth .f files. Treat it as the working user profile when authoring, reviewing, or formatting Forth words.

Word boundaries and visual layout
- A word's first definition line starts at column 1. It is the visual anchor that marks the beginning of a word.
- Only that first definition line starts at column 1. Indent every subsequent line belonging to the word, including its body, metadata, help, and comment.
- The help near the opening line and the optional AI-facing comment at the end bracket the complete word definition. Nothing belonging to the word may follow its final comment; the next word or section begins at column 1.
- Colon definitions rule: The opening line contains ONLY `: name // ( stack -- effect ) help...`. Do NOT place definition body code or `;` on the opening line! The definition body must start on the next line and be indented.
- Code definitions rule: The opening line contains `code name`. Python body is indented as a unit, followed by indented `end-code`, indented `last :: ...`, indented `// ( -- )` help, and trailing indented `///` comment.
- Section headings: Keep section headings consistent and numbered. In base.f, use the established separator style: a line of equal signs, the numbered heading, and another line of equal signs.

Help and comments
- Help (//) is primarily for people: write clear, understandable descriptions. For colon definitions, put the stack effect and short help on the opening definition line.
- Comment (///) is primarily for AI discovery and correct use; it is not merely a longer help.
- Omit a comment when help is enough for AI to find and use the word correctly.
- Add a comment when help alone may not let AI discover, choose, or use the word correctly. Include relevant context such as intended situations, constraints, prerequisites, side effects, or relationships to other words.
- Put any comment at the end of the complete definition, after its body and metadata. No further content belongs to that word after the comment.

Definition details
- Colon body layout: Always put colon definition body on indented lines below the opening line. Even single-line definitions must be split across lines.
- Metadata layout: Keep word metadata such as `last :: safe=True` inside the indented portion of that word, immediately after the body / `;`, and before its final `///` comment.
- Behavior: Preserve behavior while making style-only edits; do not change execution semantics as part of formatting.

Examples
: begin // ( -- addr ) Mark the start of an indefinite loop.
    here ; immediate
    last :: safe=True
    /// Push current compilation address (here) as backward branch destination.

: greeting // ( -- ) Display the complete REPL greeting and input hints.
    (greeting-banner)
    cr
    ." Talk with our GitHub repo using Copilot for help, code samples, and the whys behind peforth." cr
    (greeting-guide) cr
    ." [Enter] submits / [Ctrl+J] adds a line / [Esc] interrupt." cr
    cr ;
    last :: safe=True
    /// AI discovery: public startup greeting, composed from (greeting-banner) and (greeting-guide).

: snip // ( -- ) Remove last logical chat item, then print the remaining conversation.
    (snip) ai-context ai-distill . cr ;
    last :: safe=True
    last :: session_mutator=True
    /// [session_mutator=True] Mutates local Stateless history only; guarded while an AI task is paused.

    </text> ;
    last :: safe=True
    /// Working draft for collaborative refinement; not yet the final style specification.

