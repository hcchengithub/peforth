\ herdr.f - Herdr multi-pane integration vocabulary
\ peforth 2.1.0

\ =====================================================================
\ 1. Context, Tabs & Panes Building Blocks
\ =====================================================================

 <py> 
import json
import os
import shutil
import subprocess

def _herdr_cli():
    if os.environ.get("HERDR_ENV") != "1":
        raise KernelError("Not running inside Herdr (HERDR_ENV != 1)")
    cli = shutil.which("herdr") or shutil.which("herdr.exe")
    if not cli:
        raise KernelError("Could not find the Herdr CLI on PATH")
    return cli

def _herdr_json(arguments):
    cli = _herdr_cli()
    completed = subprocess.run(
        [cli, *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if completed.returncode != 0:
        err = completed.stderr.strip() or completed.stdout.strip() or f"Herdr exited with status {completed.returncode}"
        raise KernelError(err)
    try:
        return json.loads(completed.stdout)
    except Exception as exc:
        raise KernelError(f"Herdr returned invalid JSON: {completed.stdout!r}") from exc

def _get_current_workspace_id():
    current = _herdr_json(["pane", "current", "--current"])
    return current["result"]["pane"]["workspace_id"]

def _suffix_label(label, identifier):
    label = str(label or "").strip()
    identifier = str(identifier).strip()
    if not label:
        return identifier
    if label == identifier:
        return label
    if label.endswith(f" {identifier}") or label.endswith(f"[{identifier}]"):
        return label
    tokens = label.split()
    if tokens and tokens[-1] == identifier:
        return label
    return f"{label} {identifier}"

vm.host["_herdr_cli"] = _herdr_cli
vm.host["_herdr_json"] = _herdr_json
vm.host["_get_current_workspace_id"] = _get_current_workspace_id
vm.host["_suffix_label"] = _suffix_label
</py>

code herdr-current-pane
    inherited = os.environ.get("HERDR_PANE_ID")
    if inherited:
        vm.push(inherited)
    else:
        data = _herdr_json(["pane", "current", "--current"])
        vm.push(data["result"]["pane"]["pane_id"])
    end-code
    last :: safe=True
    // ( -- pane-id ) Resolve and verify this process's live Herdr pane context.

code herdr-workspaces
    data = _herdr_json(["workspace", "list"])
    workspaces = []
    for w in data.get("result", {}).get("workspaces", []):
        workspaces.append({
            "workspace_id": w["workspace_id"],
            "label": w.get("label", ""),
            "number": w.get("number"),
            "focused": w.get("focused", False),
            "tab_count": w.get("tab_count", 0),
            "pane_count": w.get("pane_count", 0),
            "active_tab_id": w.get("active_tab_id", ""),
        })
    vm.push(workspaces)
    end-code
    last :: safe=True
    // ( -- workspaces ) List all Herdr workspaces.
    /// Returns a list of dicts with keys: workspace_id, label, number, focused, tab_count, pane_count, active_tab_id.
    /// Safe and read-only.

code herdr-tabs
    ws_id = None
    if vm.dstack and isinstance(vm.dstack[-1], str):
        candidate = vm.dstack[-1].strip()
        if candidate == "" or (candidate.startswith("w") and ":" not in candidate):
            ws_id = vm.pop().strip() or None
    if not ws_id:
        ws_id = _get_current_workspace_id()
    data = _herdr_json(["tab", "list", "--workspace", ws_id])
    tabs = []
    for t in data.get("result", {}).get("tabs", []):
        tabs.append({
            "tab_id": t["tab_id"],
            "label": t.get("label", ""),
            "workspace_id": t.get("workspace_id", ws_id),
            "number": t.get("number"),
        })
    vm.push(tabs)
    end-code
    last :: safe=True
    // ( [ws-id] -- tabs ) List tabs in specified or current Herdr workspace.
    /// Returns a list of dicts with keys: tab_id, label, workspace_id, number.
    /// If ws-id is omitted or empty, defaults to caller's current workspace.

code herdr-panes
    ws_id = None
    if vm.dstack and isinstance(vm.dstack[-1], str):
        candidate = vm.dstack[-1].strip()
        if candidate == "" or (candidate.startswith("w") and ":" not in candidate):
            ws_id = vm.pop().strip() or None
    if not ws_id:
        ws_id = _get_current_workspace_id()
    data = _herdr_json(["pane", "list", "--workspace", ws_id])
    panes = []
    for p in data.get("result", {}).get("panes", []):
        panes.append({
            "pane_id": p["pane_id"],
            "label": p.get("label", ""),
            "workspace_id": p.get("workspace_id", ws_id),
            "tab_id": p.get("tab_id", ""),
        })
    vm.push(panes)
    end-code
    last :: safe=True
    // ( [ws-id] -- panes ) List panes in specified or current Herdr workspace.
    /// Returns a list of dicts with keys: pane_id, label, workspace_id, tab_id.
    /// If ws-id is omitted or empty, defaults to caller's current workspace.

code herdr-tab-suffix-label
    tid = str(vm.pop())
    lbl = str(vm.pop()) if vm.dstack else ""
    vm.push(_suffix_label(lbl, tid))
    end-code
    last :: safe=True
    // ( label tab-id -- new-label ) Pure function: compute idempotent suffixed tab label.
    /// Appends ' <tab-id>' to label unless label already equals or ends with tab-id.

code herdr-pane-suffix-label
    pid = str(vm.pop())
    lbl = str(vm.pop()) if vm.dstack else ""
    vm.push(_suffix_label(lbl, pid))
    end-code
    last :: safe=True
    // ( label pane-id -- new-label ) Pure function: compute idempotent suffixed pane label.
    /// Appends ' <pane-id>' to label unless label already equals or ends with pane-id.

code herdr-workspace-rename
    new_label = str(vm.pop())
    ws_id = str(vm.pop())
    _herdr_json(["workspace", "rename", ws_id, new_label])
    vm.push({"workspace_id": ws_id, "label": new_label, "success": True})
    end-code
    last :: safe=True
    // ( ws-id new-label -- result ) Rename a specific Herdr workspace by exact workspace_id.

code herdr-tab-rename
    new_label = str(vm.pop())
    tab_id = str(vm.pop())
    _herdr_json(["tab", "rename", tab_id, new_label])
    vm.push({"tab_id": tab_id, "label": new_label, "success": True})
    end-code
    last :: safe=True
    // ( tab-id new-label -- result ) Rename a single Herdr tab by exact tab_id.

code herdr-pane-rename
    new_label = str(vm.pop())
    pane_id = str(vm.pop())
    if new_label in ("", "--clear"):
        _herdr_json(["pane", "rename", pane_id, "--clear"])
    else:
        _herdr_json(["pane", "rename", pane_id, new_label])
    vm.push({"pane_id": pane_id, "label": new_label, "success": True})
    end-code
    last :: safe=True
    // ( pane-id new-label -- result ) Rename a single Herdr pane by exact pane_id (pass '' to clear).

code herdr-suffix-tab-id
    ws_id = None
    if vm.dstack and isinstance(vm.dstack[-1], str):
        candidate = vm.dstack[-1].strip()
        if candidate == "" or (candidate.startswith("w") and ":" not in candidate):
            ws_id = vm.pop().strip() or None
    if not ws_id:
        ws_id = _get_current_workspace_id()
    data = _herdr_json(["tab", "list", "--workspace", ws_id])
    tabs = data.get("result", {}).get("tabs", [])
    renamed, skipped, failed = [], [], []
    for t in tabs:
        tid = t["tab_id"]
        cur = t.get("label", "")
        tgt = _suffix_label(cur, tid)
        if tgt == cur:
            skipped.append({"tab_id": tid, "label": cur, "reason": "already_suffixed"})
        else:
            try:
                _herdr_json(["tab", "rename", tid, tgt])
                renamed.append({"tab_id": tid, "from": cur, "to": tgt})
            except Exception as exc:
                failed.append({"tab_id": tid, "from": cur, "error": str(exc)})
    vm.push({"workspace_id": ws_id, "renamed": renamed, "skipped": skipped, "failed": failed})
    end-code
    last :: safe=True
    // ( [ws-id] -- report ) Idempotently append tab ID to all tabs in workspace (defaults to current).
    /// Standard entrypoint when asked to "給 all tabs 尾綴 tab ID" or "suffix tab IDs".
    /// Automatically detects current workspace. Skips already-suffixed tabs without calling rename.
    /// Safe and idempotent (second run performs 0 renames).

code herdr-suffix-pane-id
    ws_id = None
    if vm.dstack and isinstance(vm.dstack[-1], str):
        candidate = vm.dstack[-1].strip()
        if candidate == "" or (candidate.startswith("w") and ":" not in candidate):
            ws_id = vm.pop().strip() or None
    if not ws_id:
        ws_id = _get_current_workspace_id()
    data = _herdr_json(["pane", "list", "--workspace", ws_id])
    panes = data.get("result", {}).get("panes", [])
    renamed, skipped, failed = [], [], []
    for p in panes:
        pid = p["pane_id"]
        cur = p.get("label", "")
        tgt = _suffix_label(cur, pid)
        if tgt == cur:
            skipped.append({"pane_id": pid, "label": cur, "reason": "already_suffixed"})
        else:
            try:
                _herdr_json(["pane", "rename", pid, tgt])
                renamed.append({"pane_id": pid, "from": cur, "to": tgt})
            except Exception as exc:
                failed.append({"pane_id": pid, "from": cur, "error": str(exc)})
    vm.push({"workspace_id": ws_id, "renamed": renamed, "skipped": skipped, "failed": failed})
    end-code
    last :: safe=True
    // ( [ws-id] -- report ) Idempotently append pane ID to all panes in workspace (defaults to current).
    /// Standard entrypoint when asked to "給 all panes 尾綴 pane ID" or "suffix pane IDs".
    /// Automatically detects current workspace. Skips already-suffixed panes without calling rename.
    /// Safe and idempotent (second run performs 0 renames).

code herdr-suffix-all-ids
    workspaces = _herdr_json(["workspace", "list"]).get("result", {}).get("workspaces", [])
    overall = []
    for w in workspaces:
        ws_id = w["workspace_id"]
        data_tabs = _herdr_json(["tab", "list", "--workspace", ws_id])
        tabs = data_tabs.get("result", {}).get("tabs", [])
        tab_renamed = 0
        for t in tabs:
            tid = t["tab_id"]
            cur = t.get("label", "")
            tgt = _suffix_label(cur, tid)
            if tgt != cur:
                try:
                    _herdr_json(["tab", "rename", tid, tgt])
                    tab_renamed += 1
                except Exception:
                    pass

        data_panes = _herdr_json(["pane", "list", "--workspace", ws_id])
        panes = data_panes.get("result", {}).get("panes", [])
        pane_renamed = 0
        for p in panes:
            pid = p["pane_id"]
            cur = p.get("label", "")
            tgt = _suffix_label(cur, pid)
            if tgt != cur:
                try:
                    _herdr_json(["pane", "rename", pid, tgt])
                    pane_renamed += 1
                except Exception:
                    pass

        overall.append(f"{ws_id} ({w.get('label', '')}): {len(tabs)} tabs ({tab_renamed} renamed), {len(panes)} panes ({pane_renamed} renamed)")

    print("Herdr Suffix All IDs Report:")
    for line in overall:
        print("  " + line)
    end-code
    last :: safe=True
    // ( -- ) Idempotently append tab and pane IDs across ALL Herdr workspaces.
    /// Iterates through every workspace, suffixing IDs to all tabs and all panes.
    /// Safe and fully idempotent. Leaves dstack clean.

code herdr-set-pane-id
    mode = str(vm.pop())
    if mode not in ("show", "clear"):
        raise KernelError("herdr-set-pane-id expects \'show\' or \'clear\'")
    workspace_id = _get_current_workspace_id()
    data = _herdr_json(["pane", "list", "--workspace", workspace_id])
    pane_rows = data["result"]["panes"]
    pane_ids = [row["pane_id"] for row in pane_rows]
    if not pane_ids:
        raise KernelError(f"No panes found in workspace {workspace_id}")
    for pane_id in pane_ids:
        if mode == "show":
            _herdr_json(["pane", "rename", pane_id, pane_id])
        else:
            _herdr_json(["pane", "rename", pane_id, "--clear"])
    vm.push({"action": mode, "workspace_id": workspace_id, "pane_ids": pane_ids})
    end-code
    last :: safe=True
    // ( mode -- result ) Set or clear pane names in current Herdr workspace.

: herdr-show-pane-id // ( -- ) Set each pane name in current Herdr workspace to its pane ID.
    s" show" herdr-set-pane-id stringify . cr ;
    last :: safe=True

: herdr-clear-pane-id // ( -- ) Clear custom names from all panes in current Herdr workspace.
    s" clear" herdr-set-pane-id stringify . cr ;
    last :: safe=True

code herdr-set-tab-id
    mode = str(vm.pop())
    if mode not in ("show", "clear"):
        raise KernelError("herdr-set-tab-id expects \'show\' or \'clear\'")
    workspace_id = _get_current_workspace_id()
    data = _herdr_json(["tab", "list", "--workspace", workspace_id])
    tab_rows = data["result"]["tabs"]
    if not tab_rows:
        raise KernelError(f"No tabs found in workspace {workspace_id}")
    tab_ids = []
    for tab in tab_rows:
        tid = tab["tab_id"]
        tab_ids.append(tid)
        if mode == "show":
            _herdr_json(["tab", "rename", tid, tid])
        else:
            default_label = str(tab.get("number", tid))
            _herdr_json(["tab", "rename", tid, default_label])
    vm.push({"action": mode, "workspace_id": workspace_id, "tab_ids": tab_ids})
    end-code
    last :: safe=True
    // ( mode -- result ) Set or clear tab names in current Herdr workspace.

: herdr-show-tab-id // ( -- ) Set each tab name in current Herdr workspace to its tab ID.
    s" show" herdr-set-tab-id stringify . cr ;
    last :: safe=True

: herdr-clear-tab-id // ( -- ) Clear custom names from all tabs in current Herdr workspace.
    s" clear" herdr-set-tab-id stringify . cr ;
    last :: safe=True

\ 2. Read-Only Screen Inspection
\ =====================================================================

code herdr-screen-read
    import json
    import os
    import shutil
    import subprocess

    line_count = 80
    if vm.dstack and isinstance(vm.dstack[-1], int) and not isinstance(vm.dstack[-1], bool):
        line_count = vm.pop()
    pane_id = str(vm.pop())

    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    completed = subprocess.run(
        [herdr, "pane", "read", pane_id, "--source", "visible", "--lines", str(line_count)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if completed.returncode != 0:
        raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
    vm.push(completed.stdout)
    end-code
    last :: safe=True
    // ( pane-id [line-count] -- snapshot ) Read visible text; line-count defaults to 80.

code herdr-screen-tail
    import json
    import os
    import shutil
    import subprocess

    line_count = 80
    if vm.dstack and isinstance(vm.dstack[-1], int) and not isinstance(vm.dstack[-1], bool):
        line_count = vm.pop()
    pane_id = str(vm.pop())

    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    completed = subprocess.run(
        [herdr, "pane", "read", pane_id, "--source", "recent-unwrapped", "--lines", str(line_count)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if completed.returncode != 0:
        raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
    vm.push(completed.stdout)
    end-code
    last :: safe=True
    // ( pane-id [line-count] -- snapshot ) Read recent unwrapped output; line-count defaults to 80.

\ =====================================================================
\ 3. Mutating Screen Operations (Unsafe: triggers security approval under untrusted AI task)
\ =====================================================================

code herdr-screen-send-text
    import json
    import os
    import shutil
    import subprocess

    text = str(vm.pop())
    pane_id = str(vm.pop())

    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    completed = subprocess.run(
        [herdr, "pane", "send-text", pane_id, text],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if completed.returncode != 0:
        raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
    vm.push({"pane_id": pane_id, "operation": "send_text", "text": text, "success": True})
    end-code
    last :: safe=False
    // ( pane-id text -- result ) Send text to the selected pane.

code herdr-screen-send-keys
    import json
    import os
    import shutil
    import subprocess

    raw_keys = vm.pop()
    if isinstance(raw_keys, str):
        keys = [raw_keys]
    elif isinstance(raw_keys, list):
        keys = [str(k) for k in raw_keys]
    else:
        raise KernelError("herdr-screen-send-keys expects key string or list of key strings")
    pane_id = str(vm.pop())

    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    completed = subprocess.run(
        [herdr, "pane", "send-keys", pane_id, *keys],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if completed.returncode != 0:
        raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
    vm.push({"pane_id": pane_id, "operation": "send_keys", "keys": keys, "success": True})
    end-code
    last :: safe=False
    // ( pane-id keys -- result ) Send key names to the selected pane.

code herdr-screen-run
    import json
    import os
    import shutil
    import subprocess

    command = str(vm.pop())
    pane_id = str(vm.pop())

    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    completed = subprocess.run(
        [herdr, "pane", "run", pane_id, command],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    if completed.returncode != 0:
        raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
    vm.push({"pane_id": pane_id, "operation": "run", "command": command, "success": True})
    end-code
    last :: safe=False
    // ( pane-id command -- result ) Run a command in the selected pane.

\ =====================================================================
\ 4. Human-facing Herdr Natural Language Macros
\ =====================================================================

code (herdr-prompt)
    text = vm.pop()
    if not isinstance(text, str) or not text.strip():
        raise KernelError("(herdr) expects a non-empty request string")
    vm.push(
        "Read and follow the `herdr` skill to handle the Herdr pane/workspace/agent request below.\n"
        "Prefer the native `herdr.f` Forth words when inspecting or controlling panes inside peforth, "
        "and summarize the observed state or result.\n\n"
        f"Request:\n{text.strip()}"
    )
    end-code
    last :: safe=True
    // ( str -- prompt ) Build an isolated sub-agent prompt for a Herdr natural-language request.
    /// The prompt asks an isolated sub-agent to follow the herdr skill; it is not itself a pane-control primitive.

: (herdr) // ( str -- response ) Execute a Herdr natural-language request via an isolated sub-agent and return its response.
    (herdr-prompt) none swap false (subagent) ;
    last :: safe=True

: herdr: // ( <request> -- ) Stream a natural-language Herdr request via an isolated sub-agent using herdr.f words.
    "" word (herdr-prompt)
    none swap
    (ai-monotonic-time) >t
    true (subagent)
    (ai-monotonic-time) t> -
    [ last literal ] :> nokia2_after_seconds
    > if nokia2 then
    ; immediate
    last :: safe=True
    last :: nokia2_after_seconds=30
    /// AI discovery: routes natural-language requests through an isolated sub-agent; use direct herdr-* words when exact pane or workspace operations are specified.
