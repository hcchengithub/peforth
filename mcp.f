\ mcp.f - Model Context Protocol (MCP) client extension for peforth
\ Powered by Apify mcpc CLI (@apify/mcpc)
\ 
\ File path: peforth\mcp.f
\ Usage:
\   include mcp.f
\   mcp-version . cr

code (mcpc-run)
    import json
    import shutil
    import subprocess

    args = vm.pop()
    if not isinstance(args, list):
        raise KernelError("(mcpc-run) expects a list of string arguments")

    mcpc_bin = shutil.which("mcpc") or shutil.which("mcpc.cmd") or shutil.which("mcpc.ps1")
    if not mcpc_bin:
        raise KernelError("mcpc CLI not found on PATH. Install via: npm install -g @apify/mcpc")

    cmd = [mcpc_bin] + [str(a) for a in args]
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
    // ( args-list -- result ) Low-level helper to execute mcpc CLI safely.
    /// args-list is a Python list of command-line arguments.
    /// Output is automatically JSON-deserialized if valid JSON, or returned as string.

: mcp-version // ( -- version-str ) Return the installed mcpc CLI version.
    <py> vm.push(["--version"]) </py> (mcpc-run) ;
    last :: safe=True

: mcp-status // ( -- dict ) Query active MCP runtime sessions and saved OAuth profiles.
    <py> vm.push(["--json"]) </py> (mcpc-run) ;
    last :: safe=True

: mcp-sessions // ( -- list ) Return a list of all active MCP sessions.
    mcp-status :> get('sessions',[]) ;
    last :: safe=True

: mcp-profiles // ( -- list ) Return a list of all saved MCP OAuth profiles.
    mcp-status :> get('profiles',[]) ;
    last :: safe=True

: mcp-tools-list // ( session-str -- tools-list ) List all available tools for the specified session (e.g. s" @notion")
    <py>
    session = vm.pop()
    vm.push([session, "tools-list", "--json"])
    </py>
    (mcpc-run) ;
    last :: safe=True

: mcp-tool-info // ( session-str tool-str -- tool-dict ) Retrieve full details and Input Schema for the tool.
    <py>
    tool = vm.pop()
    session = vm.pop()
    vm.push([session, "tools-get", tool, "--json"])
    </py>
    (mcpc-run) ;
    last :: safe=True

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
