\ herdr.f - Herdr multi-pane integration vocabulary
\ peforth 2.1.0

\ =====================================================================
\ 1. Pane Context & Identification
\ =====================================================================

code herdr-current-pane
    import json
    import os
    import shutil
    import subprocess

    if os.environ.get("HERDR_ENV") != "1":
        raise KernelError("Not running inside Herdr (HERDR_ENV != 1)")
    inherited = os.environ.get("HERDR_PANE_ID")
    if inherited:
        vm.push(inherited)
    else:
        herdr = shutil.which("herdr") or shutil.which("herdr.exe")
        if not herdr:
            raise KernelError("Could not find the Herdr CLI on PATH")
        completed = subprocess.run([herdr, "pane", "current", "--current"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if completed.returncode != 0:
            raise KernelError(f"Herdr error: {completed.stderr.strip() or completed.stdout.strip()}")
        data = json.loads(completed.stdout)
        vm.push(data["result"]["pane"]["pane_id"])
    end-code
    last :: safe=True
    // ( -- pane-id ) Resolve and verify this process's live Herdr pane context.

code herdr-set-pane-id
    import json
    import os
    import shutil
    import subprocess

    mode = vm.pop()
    if mode not in ("show", "clear"):
        raise KernelError("herdr-set-pane-id expects 'show' or 'clear'")
    if os.environ.get("HERDR_ENV") != "1":
        raise KernelError("Not running inside Herdr (HERDR_ENV != 1)")
    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    def herdr_json(arguments):
        completed = subprocess.run(
            [herdr, *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if completed.returncode != 0:
            raise KernelError(completed.stderr.strip() or completed.stdout.strip() or f"Herdr exited with status {completed.returncode}")
        try:
            return json.loads(completed.stdout)
        except Exception as exc:
            raise KernelError(f"Herdr returned invalid JSON: {completed.stdout!r}") from exc

    current = herdr_json(["pane", "current", "--current"])
    workspace_id = current["result"]["pane"]["workspace_id"]
    pane_rows = herdr_json(["pane", "list", "--workspace", workspace_id])["result"]["panes"]
    pane_ids = [row["pane_id"] for row in pane_rows]
    if not pane_ids:
        raise KernelError(f"No panes found in workspace {workspace_id}")
    for pane_id in pane_ids:
        if mode == "show":
            herdr_json(["pane", "rename", pane_id, pane_id])
        else:
            herdr_json(["pane", "rename", pane_id, "--clear"])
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
    import json
    import os
    import shutil
    import subprocess

    mode = vm.pop()
    if mode not in ("show", "clear"):
        raise KernelError("herdr-set-tab-id expects 'show' or 'clear'")
    if os.environ.get("HERDR_ENV") != "1":
        raise KernelError("Not running inside Herdr (HERDR_ENV != 1)")
    herdr = shutil.which("herdr") or shutil.which("herdr.exe")
    if not herdr:
        raise KernelError("Could not find the Herdr CLI on PATH")

    def herdr_json(arguments):
        completed = subprocess.run(
            [herdr, *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if completed.returncode != 0:
            raise KernelError(completed.stderr.strip() or completed.stdout.strip() or f"Herdr exited with status {completed.returncode}")
        try:
            return json.loads(completed.stdout)
        except Exception as exc:
            raise KernelError(f"Herdr returned invalid JSON: {completed.stdout!r}") from exc

    current = herdr_json(["pane", "current", "--current"])
    workspace_id = current["result"]["pane"]["workspace_id"]
    tab_rows = herdr_json(["tab", "list", "--workspace", workspace_id])["result"]["tabs"]
    if not tab_rows:
        raise KernelError(f"No tabs found in workspace {workspace_id}")
    tab_ids = []
    for tab in tab_rows:
        tid = tab["tab_id"]
        tab_ids.append(tid)
        if mode == "show":
            herdr_json(["tab", "rename", tid, tid])
        else:
            default_label = str(tab.get("number", tid))
            herdr_json(["tab", "rename", tid, default_label])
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

\ =====================================================================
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
