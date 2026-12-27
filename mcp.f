\ mcp.f - Model Context Protocol (MCP) client extension for peforth
\ Powered by Apify mcpc CLI (@apify/mcpc)
\
\ Usage:
\   include mcp.f
\   mcp-version . cr
\   mcp-selftest

\ =====================================================================
\ 1. Low-Level Read-Only CLI Runner
\ =====================================================================

code (mcp-run-readonly)
    import json
    import shutil
    import subprocess

    args = vm.pop()
    if not isinstance(args, list) or not args:
        raise KernelError("(mcp-run-readonly) expects a non-empty list of string arguments")

    str_args = [str(a) for a in args]
    allowed_readonly_subcommands = {
        "tools-list", "tools-get", "resources-list", "prompts-list",
    }
    is_allowed = (
        str_args == ["--version"]
        or str_args == ["--json"]
        or (len(str_args) >= 2 and str_args[1] in allowed_readonly_subcommands)
    )
    if not is_allowed:
        raise KernelError(f"(mcp-run-readonly) refused non-read-only mcpc args: {str_args!r}")

    mcpc_bin = shutil.which("mcpc") or shutil.which("mcpc.cmd") or shutil.which("mcpc.ps1")
    if not mcpc_bin:
        raise KernelError("mcpc CLI not found on PATH. Install via: npm install -g @apify/mcpc")

    cmd = [mcpc_bin] + str_args
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise KernelError("mcpc command timed out after 60s")
    except Exception as exc:
        raise KernelError(f"mcpc execution failed: {exc}")

    if proc.returncode != 0:
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise KernelError(f"mcpc error ({proc.returncode}): {err_msg}")

    out = proc.stdout.strip()
    try:
        vm.push(json.loads(out))
    except Exception:
        vm.push(out)
    end-code
    last :: safe=True
    // ( args-list -- result ) Execute a strictly read-only mcpc CLI query.
    /// Allows only --version, --json, and read-only discovery commands (tools-list, tools-get, resources-list, prompts-list).

\ =====================================================================
\ 2. Read-Only MCP Discovery Words
\ =====================================================================

: mcp-version // ( -- version-str ) Return the installed mcpc CLI version.
    <py> vm.push(["--version"]) </py> (mcp-run-readonly) ;
    last :: safe=True

: mcp-status // ( -- dict ) Query active MCP runtime sessions and saved OAuth profiles.
    <py> vm.push(["--json"]) </py> (mcp-run-readonly) ;
    last :: safe=True

: mcp-sessions // ( -- list ) Return a list of all active MCP sessions.
    mcp-status :> get('sessions',[]) ;
    last :: safe=True

: mcp-profiles // ( -- list ) Return a list of all saved MCP OAuth profiles.
    mcp-status :> get('profiles',[]) ;
    last :: safe=True

: mcp-tools-list // ( session-str -- tools-list ) List all available tools for the specified session (e.g. s" @notion").
    <py>
        session = vm.pop()
        vm.push([session, "tools-list", "--json"])
    </py>
    (mcp-run-readonly) ;
    last :: safe=True

: mcp-tool-info // ( session-str tool-str -- tool-dict ) Retrieve full details and Input Schema for an MCP tool.
    <py>
        tool = vm.pop()
        session = vm.pop()
        vm.push([session, "tools-get", tool, "--json"])
    </py>
    (mcp-run-readonly) ;
    last :: safe=True

\ =====================================================================
\ 3. MCP Tool Execution (Approval-Guarded)
\ =====================================================================

code mcp-tools-call
    import json
    import shutil
    import subprocess

    raw_args = vm.pop()
    tool_name = str(vm.pop())
    session_name = str(vm.pop())

    if isinstance(raw_args, dict):
        args_json = json.dumps(raw_args, ensure_ascii=False)
    elif isinstance(raw_args, str):
        args_json = raw_args
    else:
        raise KernelError("mcp-tools-call expects a dict or JSON string for arguments")

    mcpc_bin = shutil.which("mcpc") or shutil.which("mcpc.cmd") or shutil.which("mcpc.ps1")
    if not mcpc_bin:
        raise KernelError("mcpc CLI not found on PATH. Install via: npm install -g @apify/mcpc")

    cmd = [mcpc_bin, "--json", session_name, "tools-call", tool_name, args_json]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        raise KernelError(f"mcpc tools-call {tool_name} timed out after 120s")
    except Exception as exc:
        raise KernelError(f"mcpc tools-call failed: {exc}")

    if proc.returncode != 0:
        err_msg = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise KernelError(f"MCP tool {tool_name} failed ({proc.returncode}): {err_msg}")

    out = proc.stdout.strip()
    try:
        vm.push(json.loads(out))
    except Exception:
        vm.push(out)
    end-code
    // ( session-str tool-str args-dict|args-json-str -- result-dict | str ) Call an MCP tool with JSON arguments.
    /// Intentionally NOT marked safe=True because external MCP tools may have side effects.

\ =====================================================================
\ 4. Manual Self-Test (Run Explicitly via `mcp-selftest`)
\ =====================================================================

: (mcp-assert) // ( flag msg -- ) Assert flag is truthy, otherwise print msg and abort.
    swap if
        drop
    else
        cr ." [FAIL] MCP assertion failed: " . cr
        abort
    then ;
    last :: safe=True

: mcp-selftest // ( -- ) Verify local mcpc CLI and read-only MCP status/session/profile words.
    \ 1. mcp-version returns a non-empty string
    mcp-version count 0 > s" mcp-version returns non-empty string" (mcp-assert) drop

    \ 2. mcp-status returns a dict containing 'sessions' and 'profiles'
    mcp-status
    dup py> isinstance(vm.pop(),dict) s" mcp-status returns dict" (mcp-assert)
    dup <py> vm.push("sessions" in vm.pop()) </py> s" mcp-status has 'sessions'" (mcp-assert)
    <py> vm.push("profiles" in vm.pop()) </py> s" mcp-status has 'profiles'" (mcp-assert)

    \ 3. mcp-sessions and mcp-profiles return lists
    mcp-sessions py> isinstance(vm.pop(),list) s" mcp-sessions returns list" (mcp-assert)
    mcp-profiles py> isinstance(vm.pop(),list) s" mcp-profiles returns list" (mcp-assert)

    ." [mcp.f] Self-test passed." cr ;
    last :: safe=True
    /// Run manually after `include mcp.f` to verify the local mcpc CLI works end-to-end.
