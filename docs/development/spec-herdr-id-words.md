# Specification: Herdr Building Block Words for Tabs and Panes

## 1. Intent & Background
- **Context**: When asked to append or modify tab or pane IDs (e.g. "給 all tabs 尾綴 tab ID"), previous agents struggled because `herdr.f` only offered coarse overwrite/reset words (`herdr-show-tab-id`, `herdr-clear-tab-id`). The agent ended up falling back to CLI `--help`, trial-and-error JSON inspection, and digging into Git history.
- **Goals**:
  1. Decouple tab & pane label workflows into 4 responsibilities:
     - **Query objects**: `herdr-tabs`, `herdr-panes`
     - **Pure naming calculation**: `herdr-tab-suffix-label`, `herdr-pane-suffix-label` (idempotent, pure string function)
     - **Single rename mutation**: `herdr-tab-rename`, `herdr-pane-rename`
     - **Batch daily entrypoint**: `herdr-suffix-tab-id`, `herdr-suffix-pane-id` (default to caller's workspace, skip unchanged items)
  2. Maintain idempotency: running twice results in 0 renames on the second run.
  3. Keep `skills/herdr/SKILL.md` untouched (managed by upstream Herdr). Use clear word names, stack effects, help strings (`//`), and rich guidance comments (`///`) in `herdr.f` so AI pair programmers self-discover them via dictionary search.

## 2. Scope Boundaries
- **In-Scope**:
  - Implement Tab primitives & batch words in `herdr.f`:
    - `herdr-tabs ( [ws-id] -- tabs )`
    - `herdr-tab-suffix-label ( label tab-id -- new-label )`
    - `herdr-tab-rename ( tab-id new-label -- result )`
    - `herdr-suffix-tab-id ( [ws-id] -- report )`
  - Implement Pane primitives & batch words in `herdr.f`:
    - `herdr-panes ( [ws-id] -- panes )`
    - `herdr-pane-suffix-label ( label pane-id -- new-label )`
    - `herdr-pane-rename ( pane-id new-label -- result )`
    - `herdr-suffix-pane-id ( [ws-id] -- report )`
  - Maintain compatibility for existing `herdr-show-tab-id`, `herdr-clear-tab-id`, `herdr-show-pane-id`, `herdr-clear-pane-id`.
  - Sync updated `herdr.f` to `~/.peforth/herdr.f`.
- **Out-of-Scope**:
  - Do NOT touch `skills/herdr/SKILL.md`.
  - No generalized framework across non-label domains (worktrees, sessions, agents).

## 3. Interface & Contract

### Workspace Words
- `herdr-suffix-all-ids ( -- )`: Idempotently append tab and pane IDs across ALL Herdr workspaces. Safe and leaves dstack clean.
- `herdr-workspaces ( -- workspaces )`: List all Herdr workspaces. Returns list of dicts with keys `workspace_id`, `label`, `number`, `focused`, `tab_count`, `pane_count`, `active_tab_id`.
- `herdr-workspace-rename ( ws-id new-label -- result )`: Rename a specific Herdr workspace by exact `workspace_id`.

### Tab Words
- `herdr-tabs ( [ws-id] -- tabs )`: List tabs in workspace (defaults to current if top of stack is not a string). Returns list of dicts with keys `tab_id`, `label`, `workspace_id`.
- `herdr-tab-suffix-label ( label tab-id -- new-label )`: Pure string function. Appends `' ' + tab_id` unless label already equals `tab_id` or ends with `tab_id`.
- `herdr-tab-rename ( tab-id new-label -- result )`: Renames specific tab by exact `tab_id`.
- `herdr-suffix-tab-id ( [ws-id] -- report )`: Idempotently suffix tab ID to all tabs in workspace. Returns report dict `{"workspace_id": ws, "renamed": [...], "skipped": [...], "failed": [...]}`.

### Pane Words
- `herdr-panes ( [ws-id] -- panes )`: List panes in workspace (defaults to current if top of stack is not a string). Returns list of dicts with keys `pane_id`, `label`, `workspace_id`, `tab_id`.
- `herdr-pane-suffix-label ( label pane-id -- new-label )`: Pure string function. Appends `' ' + pane_id` unless label already equals `pane_id` or ends with `pane_id`.
- `herdr-pane-rename ( pane-id new-label -- result )`: Renames specific pane by exact `pane_id`. Pass `""` or `"--clear"` to clear custom title.
- `herdr-suffix-pane-id ( [ws-id] -- report )`: Idempotently suffix pane ID to all panes in workspace. Returns report dict `{"workspace_id": ws, "renamed": [...], "skipped": [...], "failed": [...]}`.

## 4. Acceptance Criteria
- **AC1**: Pure suffix functions return correct new label and are idempotent for existing suffixes or when label == ID.
- **AC2**: `herdr-tabs` and `herdr-panes` return well-formed list of dicts.
- **AC3**: Batch words rename on first pass, and report 0 renames (all skipped) on immediate second pass.
- **AC4**: Zero stack drift (`dstack: []` after calls), all words marked `safe=True`.
- **AC5**: `skills/herdr/SKILL.md` is untouched.
