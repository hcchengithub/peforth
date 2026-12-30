\ ai.f - AI Extension Vocabulary for Project K
\ Project K 2.1.0

\ =====================================================================
\ 1. Install AI Security Guard
\ =====================================================================

    <py>
        import ai
        ai.install_security_guard(vm)
    </py>

\ =====================================================================
\ 2. Task Approval & Management Words
\ =====================================================================

code trust-task
    import ai
    tasks = vm.host.get('paused_tasks', [])
    task = ai.get_paused_ai_task(vm) or (tasks[-1] if tasks else None)
    if task is None:
        raise KernelError('No pending AI task to trust')
    trusted = vm.host.setdefault('trusted_ai_tasks', set())
    trusted.add(task)
    print(f"[Security] Task {id(task):x} is now trusted for this execution.")
    end-code immediate
    last :: safe=True
    // ( -- ) Trust the pending AI task for its remaining lifetime.
    /// Whitelist the task so all subsequent words execute without security review pauses.

code trust-next
    import ai
    tasks = vm.host.get('paused_tasks', [])
    pending = ai.get_paused_ai_task(vm) or (tasks[-1] if tasks else None)
    if pending is not None:
        raise KernelError(
            "Security: A task is currently paused for security review. "
            "Use 'trust-task' to trust it or 'cancel' to stop it. 'trust-next' is forbidden while a task is pending."
        )
    vm.host['pre_trust_next_ai_task'] = True
    print("[Security] Next AI task will be pre-trusted for this execution.")
    end-code immediate
    last :: safe=True
    // ( -- ) Pre-trust the next AI task for batch or headless execution.
    /// Raises KernelError if a task is already pending review. One-shot: automatically cleared after next AI task starts.

code (cancel)
    import ai
    tasks = vm.host.get('paused_tasks', [])
    task = ai.get_paused_ai_task(vm) or (tasks.pop() if tasks else None)
    if task:
        if task in tasks:
            tasks.remove(task)
        if vm.host.get('pending_ai_task') is task:
            vm.host['pending_ai_task'] = None
            vm.host.pop('pending_ai_pause', None)
        trusted = vm.host.get('trusted_ai_tasks')
        if trusted and task in trusted:
            trusted.remove(task)
        task.cancel()
        print(f"[AI] Task {id(task):x} stopped.")
    else:
        pass
    end-code
    last :: safe=True
    // ( -- ) Stop the pending or active AI task.

code cancel
    import ai
    tasks = vm.host.get('paused_tasks', [])
    task = ai.get_paused_ai_task(vm) or (tasks.pop() if tasks else None)
    if task:
        if task in tasks:
            tasks.remove(task)
        if vm.host.get('pending_ai_task') is task:
            vm.host['pending_ai_task'] = None
            vm.host.pop('pending_ai_pause', None)
        trusted = vm.host.get('trusted_ai_tasks')
        if trusted and task in trusted:
            trusted.remove(task)
        task.cancel()
        print(f"[AI] Task {id(task):x} stopped.")
    else:
        print("No active AI task to stop.")
    end-code immediate
    last :: safe=True
    // ( -- ) Cancel the pending or active AI task immediately.
    /// Abort the task and remove it from active, paused, and trusted task tracking.




\ =====================================================================
\ 3. REPL Mode Switching (chat / forth)
\ =====================================================================

code chat
    import os, ai
    ai.load_dotenv()
    if not ai.has_valid_api_key(vm):
        try:
            prof = ai.get_active_stateless_profile(vm)
            req_env = prof.get("api_key_env", "OPENAI_API_KEY")
            print(f"[AI] API key '{req_env}' is not set. Please configure {req_env} to use chat mode.")
        except ai.ProvidersConfigError as e:
            print(e)
        return
    vm.host["repl_mode"] = "chat"
    print("Switched to chat mode (chat>). Type '/forth' to return to Forth mode.")
    end-code
    last :: safe=True
    // ( -- ) Switch REPL to chat mode (chat>).

code forth
    vm.host["repl_mode"] = "forth"
    print("Switched to Forth mode (>). Type 'chat' to return to chat mode.")
    end-code
    last :: safe=True
    // ( -- ) Switch REPL to Forth mode (>).

code model
    line = vm.input.read(until="\n") if "\n" in vm.input.remaining else vm.input.rest()
    spec = line.strip()
    import ai
    if not spec:
        try:
            info = ai.get_active_provider_info(vm)
            reasoning_str = f" | {info['reasoning']}" if info.get("reasoning") and str(info["reasoning"]).lower() != "none" else ""
            print(f"Active Model: {info['provider']} | {info['model']}{reasoning_str}")
            print("Available models:\n" + ai.format_available_models_table(vm))
        except ai.ProvidersConfigError as e:
            print(e)
        return
    ok, msg = ai.apply_stateless_provider(vm, spec)
    print(msg)
    end-code
    last :: safe=True
    // ( [<spec>] -- ) Switch active Stateless model/provider or inspect available profiles.
    /// Usage: model Gemini 3.8 Flash, Medium
    /// Usage: model  (lists active and available models)

    <py>
        import os, ai
        ai.load_dotenv()
        if ai.has_valid_api_key(vm):
            vm.host.setdefault("repl_mode", "chat")
        else:
            vm.host["repl_mode"] = "forth"
    </py>

code list-skills
    import ai
    names, _ = ai.load_skills_manifest(ai.get_skills_dir(vm))
    vm.push(" ".join(names))
    end-code
    last :: safe=True
    // ( -- names-string ) Return a space-separated list of sorted skill names.


\ =====================================================================
\ 3.5 System Info & Shell Execution Primitives
\ =====================================================================

code (ai-tool-error)
    message = vm.pop()
    vm.push({"exit_code": None, "stdout": "", "stderr": "", "timed_out": False,
             "truncated": False, "error": str(message)})
    end-code
    last :: safe=True
    // ( message -- result ) Build a normalized local tool error result.

code system_info
    import ai
    info = vm.host.get("system_info")
    if not info:
        info = ai.detect_system_info(vm)
        vm.host["system_info"] = info
    vm.push(info)
    end-code
    last :: safe=True
    // ( -- info ) Return host environment snapshot including OS, paths, Python/venv, shells, and peforth config env vars.
    /// Includes cwd, source_path (PEFORTH_SOURCE_PATH repo checkout), runtime_path, runtime_latest, runtime_loaded, runtime_stale, python, venv, shells, wsl, and config (PEFORTH_*, OPENAI_*, HERDR_*).


\ =====================================================================
\ 3.4 Local Source -> Runtime Update
\ =====================================================================

code update
    import os
    import re
    from pathlib import Path
    import ai

    raw_args = vm.input.rest().strip()
    args = raw_args.split()
    if args:
        raise KernelError("Usage: update  (updates runtime from local runtime.source_path; remote Git operations are never implicit)")

    config = ai.load_app_config(vm)
    runtime_cfg = config.get("runtime", {}) if isinstance(config, dict) else {}
    configured = str(runtime_cfg.get("source_path") or "").strip()
    if not configured:
        raise KernelError("update: runtime.source_path is not configured in config.yaml.")
    expanded = os.path.expanduser(os.path.expandvars(configured))
    expanded = re.sub(r"%([^%]+)%", lambda m: os.environ.get(m.group(1), m.group(0)), expanded)
    source_path = Path(expanded).resolve(strict=True)
    runtime_dir = Path(vm.host.get("__file__dir__") or Path(ai.__file__).resolve().parent).resolve()

    print("=" * 72)
    print(" Update peforth from local source repository")
    print("=" * 72)
    print(f" Source Repo : {source_path}")
    print(f" Runtime Dir : {runtime_dir}")
    print(" Remote Git  : not contacted")
    print("-" * 72)

    sync = ai.sync_runtime_from_source(source_path, runtime_dir)
    if sync["errors"]:
        for error in sync["errors"]:
            print(f" [!] Copy failed: {error}")
        raise KernelError("update stopped: one or more files could not be synchronized; see errors above.")

    if sync["updated"]:
        print(f" Synchronized {len(sync['updated'])} tracked file(s):")
        for item in sync["updated"][:30]:
            print(f"   [UPDATED] {item}")
        if len(sync["updated"]) > 30:
            print(f"   ... and {len(sync['updated']) - 30} more")
    else:
        print(" Tracked source files are already synchronized.")
    if sync["preserved"]:
        print(" Preserved user-owned runtime files: " + ", ".join(sync["preserved"]))
    orphan_items = sync.get("orphan_summary") or sync["orphan_candidates"]
    if orphan_items:
        print(" Runtime-only / removed-from-source items were left untouched:")
        for item in orphan_items[:20]:
            print(f"   [KEPT] {item}")
        if len(orphan_items) > 20:
            print(f"   ... and {len(orphan_items) - 20} more")

    reload_result = ai.reload_runtime_extensions(vm, runtime_dir, sync["updated"])
    if reload_result["restart_required"] and reload_result["python_changed"]:
        print(" Python module change detected; skipped hot reload to avoid a mixed runtime.")
    if reload_result["loaded"]:
        print(" Hot-reloaded Forth extensions into this VM:")
        for item in reload_result["loaded"]:
            print(f"   [LOADED] {item}")
    if reload_result["errors"]:
        for error in reload_result["errors"]:
            print(f" [!] Hot reload failed: {error}")
    if reload_result["restart_required"]:
        print(" [!] Restart required for these changes to fully take effect:")
        for item in reload_result["restart_files"][:20]:
            print(f"   [RESTART] {item}")
        if reload_result["errors"]:
            print("     A hot-reload error also requires restart/recovery; see above.")
    else:
        print(" [OK] This VM has loaded all changed supported Forth extensions.")
    print(" Remote updates are intentionally separate; update never fetches or pulls GitHub.")
    print("=" * 72)
    end-code
    last :: safe=False
    // ( -- ) Synchronize the local Git-tracked source repository into this runtime, then hot-reload supported Forth extensions.
    /// Includes uncommitted edits to tracked files. Never fetches/pulls, deletes runtime-only files, or overwrites runtime settings and user data.
    /// Python changes and non-whitelisted startup/core files are reported as requiring restart.
    /// Hot-reload whitelist: auxiliary.f, ai.f, herdr.f, office.f, repl.f.


code run_pwsh
    import ai
    script = vm.pop()
    if not isinstance(script, str):
        vm.push("run_pwsh expects a script string.")
        yield from vm.call(vm.tick("(ai-tool-error)"))
        return
    yield from vm.call(vm.tick("system_info"))
    pwsh = vm.pop()["shells"]["pwsh"]
    if not pwsh.get("available") or not pwsh.get("path"):
        vm.push("PowerShell (pwsh or powershell) is not available in this environment.")
        yield from vm.call(vm.tick("(ai-tool-error)"))
        return
    vm.push(ai._run_process(
        [pwsh["path"], "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "-"],
        input_text=script))
    end-code
    last :: safe=False
    // ( script-string -- result ) Run a PowerShell script without profiles.

code run_bash
    import ai
    script = vm.pop()
    if not isinstance(script, str):
        vm.push("run_bash expects a script string.")
        yield from vm.call(vm.tick("(ai-tool-error)"))
        return
    yield from vm.call(vm.tick("system_info"))
    info = vm.pop()
    if info.get("os") == "Windows":
        wsl = info.get("wsl", {})
        if not wsl.get("available") or not wsl.get("path"):
            vm.push("WSL with an Ubuntu/Linux distribution is not available.")
            yield from vm.call(vm.tick("(ai-tool-error)"))
            return
        distro_args = ["-d", wsl["distro"]] if wsl.get("distro") else []
        argv = [wsl["path"], *distro_args, "--exec", "bash", "--noprofile", "--norc", "-s"]
    else:
        bash = info.get("shells", {}).get("bash", {})
        if not bash.get("available") or not bash.get("path"):
            vm.push("Bash is not available in this environment.")
            yield from vm.call(vm.tick("(ai-tool-error)"))
            return
        argv = [bash["path"], "--noprofile", "--norc", "-s"]
    vm.push(ai._run_process(argv, input_text=script))
    end-code
    last :: safe=False
    // ( script-string -- result ) Run a Bash script.

code run_curl
    import ai
    arguments = vm.pop()
    if not isinstance(arguments, (list, tuple)) or not all(isinstance(item, str) for item in arguments):
        vm.push("run_curl expects a list of curl argument strings, including the URL.")
        yield from vm.call(vm.tick("(ai-tool-error)"))
        return
    yield from vm.call(vm.tick("system_info"))
    curl = vm.pop()["shells"]["curl"]
    if not curl.get("available") or not curl.get("path"):
        vm.push("curl is not available in this environment.")
        yield from vm.call(vm.tick("(ai-tool-error)"))
        return
    vm.push(ai._run_process([curl["path"], *arguments]))
    end-code
    last :: safe=False
    // ( argument-list -- result ) Run curl with arguments passed directly.

code run_http
    import ai
    import urllib.parse

    request = vm.pop()
    if not isinstance(request, dict):
        vm.push({"error": "run_http expects a request mapping with a url field."})
        return
    url = request.get("url")
    if not isinstance(url, str):
        vm.push({"error": "run_http request url must be a string."})
        return
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError as exc:
        vm.push({"error": str(exc)})
        return
    if parsed.scheme.casefold() not in ("http", "https") or not parsed.netloc:
        vm.push({"error": "run_http only supports absolute http:// or https:// URLs."})
        return
    method = request.get("method", "GET")
    headers = request.get("headers", {})
    body = request.get("body")
    if not isinstance(method, str) or not method:
        vm.push({"error": "run_http method must be a nonempty string."})
        return
    vm.push(ai._http_request(url, method=method, headers=headers, body=body))
    end-code
    last :: safe=False
    // ( request-mapping -- response ) Send an HTTP/HTTPS request using urllib.


\ =====================================================================
\ 4. Core AI Words: (ai), ai:, AI:
\ =====================================================================

code (ai-monotonic-time)
    import time
    vm.push(time.monotonic())
    end-code
    last :: safe=True
    // ( -- timestamp ) Push monotonic clock in fractional seconds.
    /// Used for turn elapsed time measurement and nokia2 threshold notification.

code (ai)
    import ai
    stream_response = vm.pop()
    prompt = vm.pop()
    if not isinstance(prompt, str):
        raise KernelError("(ai) expects a prompt string on stack")
    if not isinstance(stream_response, bool):
        raise KernelError("(ai) expects a boolean stream flag on stack")
    yield from ai.ai_turn(vm, prompt, stream_response)
    end-code
    last :: safe=True
    // ( prompt stream? -- [response] ) Core AI turn generator.
    /// Send prompt to AI assistant. If stream? is True, stream reply to stdout.
    /// If stream? is False, push the full reply string onto the data stack.

code answer
    import ai
    import time
    if vm.host.get("in_ai_task"):
        raise KernelError("answer is a top-level conversation command and cannot run inside an AI tool task.")
    ai.assert_no_pending_ai_task(vm, "answer")
    if vm.host.get("ai_active_session_id"):
        raise KernelError("answer: remote Stateful sessions are append-only here; create a local fork before re-answering.")
    if vm.host.get("ai_mounted_session_source"):
        raise KernelError("answer: this context is mounted read-only; create a local fork before re-answering.")
    prompt_index, prompt = ai._last_unanswered_user_message(vm)
    opts = vm.host.setdefault("ai_pending_turn_options", {})
    opts["reuse_last_user_message"] = True
    t0 = time.monotonic()
    vm.push(prompt)
    vm.push(True)
    yield from vm.call(vm.tick("(ai)"))
    elapsed = time.monotonic() - t0
    answer_word = vm.tick("answer")
    if elapsed > getattr(answer_word, "nokia2_after_seconds", 30):
        yield from vm.call(vm.tick("nokia2"))
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Ask AI to answer the last unanswered user item already in local Stateless context.
    /// Does not append an 'answer' or duplicate user message; a new assistant response and normal diagnostic turn are still recorded.
    /// Requires the local history to end in a readable user item. Stateful and mounted read-only sessions must first be forked.
    /// [session_mutator=True] Mutates mainstream AI session state; individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.



: ai: // ( <prompt> -- ) Stream prompt to AI; play nokia2 if duration exceeds nokia2_after_seconds.
    "" word
    (ai-monotonic-time) >t
    true (ai)
    (ai-monotonic-time) t> -
    [ last literal ] :> nokia2_after_seconds
    > if nokia2 then
    ; immediate
    last :: safe=True
    last :: nokia2_after_seconds=30

: AI: // ( <prompt> -- ) Stream prompt to AI and always play nokia2 chime upon completion.
    "" word true (ai) nokia2
    ; immediate
    last :: safe=True

: steer // ( <prompt> -- ) Stop pending AI task and redirect AI with new instructions.
    (cancel)
    "" word true (ai)
    ; immediate
    last :: safe=True


code (with-model)
    model = vm.pop()
    if not isinstance(model, str) or not model.strip():
        raise KernelError("(with-model) expects a non-empty model/profile string on TOS")
    vm.host.setdefault("ai_pending_turn_options", {})["model"] = model.strip()
    end-code
    last :: safe=True
    // ( model-str -- ) Set the model/profile for the next AI task using only TOS.
    /// Stack-level one-shot modifier for model factories and Forth programs; consumed by (ai) or (subagent). Does not change the active provider.

: with-model // ( <model-token> -- ) Read the next TIB token and set the model for the next AI task.
    BL word (with-model) ;
    last :: safe=True
    /// User-facing parser: with-model openai-gpt-6.1-terra ai: Review the issue. For stack values use (with-model), not this word.

code with-reasoning
    import ai
    ai.set_pending_turn_option(vm, "reasoning")
    end-code
    last :: safe=True
    // ( [effort-str] | <effort> -- ) Temporarily set reasoning effort (none/low/medium/high) for the next ai: or subagent: turn.
    /// Automatically resets after the turn completes.

code with-instruction
    import ai
    ai.set_pending_turn_option(vm, "instruction")
    end-code
    last :: safe=True
    // ( [instruction-str] | <instruction> -- ) Temporarily set custom system instructions for the next ai: or subagent: turn.
    /// Automatically resets after the turn completes.

code with-tools
    import ai
    ai.set_pending_turn_option(vm, "tools")
    end-code
    last :: safe=True
    // ( [tools-spec] | <tools-spec> -- ) Temporarily set tool availability (e.g. 'none', 'all', or tool list) for the next ai: or subagent: turn.
    /// Automatically resets after the turn completes.

code with-timeline
    vm.host["ai_with_timeline"] = True
    end-code
    last :: safe=True
    // ( -- ) One-shot modifier: causes next ai-context to reconstruct the complete timeline (including function calls and tool results) from diagnostics DB onto TOS without altering in-memory ai_messages.

code with-dstack
    opts = vm.host.setdefault("ai_pending_turn_options", {})
    opts["with_dstack"] = True
    end-code
    last :: safe=True
    // ( -- ) One-shot modifier: allow a non-empty data stack for the next ai: turn without the suspend check.
    /// Without it, a non-empty data stack suspends the AI turn; use .s to inspect, then resume or cancel.

code with-aside
    opts = vm.host.setdefault("ai_pending_turn_options", {})
    opts["aside"] = True
    end-code
    last :: safe=True
    // ( -- ) One-shot modifier: run the next ai: turn as a read-only aside using a copy of current context without modifying the session.
    /// Automatically resets after the turn completes.

: aside: // ( <prompt> -- ) Ask an off-the-record aside question using current context without modifying the session; supports with-* prefixes.
    with-aside
    "" word
    (ai-monotonic-time) >t
    true (ai)
    (ai-monotonic-time) t> -
    [ last literal ] :> nokia2_after_seconds
    > if nokia2 then
    ; immediate
    last :: safe=True
    last :: nokia2_after_seconds=30
    /// Borrows a read-only copy of the current session context without appending to or altering session history.
    /// Primarily used to reuse an existing session as a fixed context/template for running batch programs
    /// (e.g., `f -e s" <session_id>" (ai-use) aside: <prompt>`).

code (subagent)
    import ai
    stream_response = vm.pop()
    prompt = vm.pop()
    options = vm.pop()
    if not isinstance(prompt, str):
        raise KernelError("(subagent) expects a prompt string on stack")
    if not isinstance(stream_response, bool):
        raise KernelError("(subagent) expects a boolean stream flag on stack")
    if options is not None and not isinstance(options, dict):
        raise KernelError("(subagent) expects options dict or None on stack")
    yield from ai.ai_subagent_turn(vm, prompt, stream_response, options=options)
    end-code
    last :: safe=True
    // ( options prompt stream? -- [response] ) Isolated one-shot Sub-agent turn generator.
    /// Runs an ephemeral task with isolated context, leaving main session history untouched.
    /// Options dict (or None) may specify: model, instruction, tools, reasoning.

: subagent: // ( <prompt> -- ) Stream prompt to an isolated one-shot Sub-agent; supports with-* prefixes.
    none "" word
    (ai-monotonic-time) >t
    true (subagent)
    (ai-monotonic-time) t> -
    [ last literal ] :> nokia2_after_seconds
    > if nokia2 then
    ; immediate
    last :: safe=True
    last :: nokia2_after_seconds=30
    /// Runs in complete isolation: neither reads prior conversation history nor modifies the current session context.
    /// Primarily used to execute standalone AI tasks inside Forth words (use `(subagent)` to capture the reply on the stack).

\ =====================================================================
\ 6. Vision & Desktop Capture Words
\ =====================================================================

code desktop-capture
    import ai
    import json
    meta = ai.capture_desktop(vm=vm)
    print(json.dumps(meta, ensure_ascii=False))
    vm.push(meta["path"])
    end-code
    last :: safe=True
    // ( -- path-string ) Capture a DPI-aware live Windows desktop screenshot sized for AI inspection.
    /// Saves a unique JPEG in TEMP, prints capture metadata JSON, and pushes the file path.

code desktop-capture-region
    import ai
    import json
    height = vm.pop()
    width = vm.pop()
    y = vm.pop()
    x = vm.pop()
    meta = ai.capture_desktop(region=(x, y, width, height), vm=vm)
    print(json.dumps(meta, ensure_ascii=False))
    vm.push(meta["path"])
    end-code
    last :: safe=True
    // ( x y width height -- path-string ) Capture a pixel or normalized (0.0..1.0) region of the live Windows desktop.
    /// Saves a unique JPEG in TEMP, prints capture metadata JSON, and pushes the file path.

code ai-image-url
    from urllib.parse import urlsplit
    stream_response = vm.pop()
    image_url = vm.pop()
    prompt = vm.pop()
    if not isinstance(prompt, str):
        raise KernelError("ai-image-url expects prompt text.")
    if not isinstance(image_url, str) or not image_url.strip():
        raise KernelError("ai-image-url expects a non-empty HTTPS URL.")
    image_url = image_url.strip()
    parsed = urlsplit(image_url)
    if parsed.scheme.casefold() != "https" or not parsed.netloc:
        raise KernelError("ai-image-url only accepts absolute HTTPS URLs.")
    if type(stream_response) is not bool:
        raise KernelError("ai-image-url expects a Boolean output mode.")
    vm.host["ai_image_url_once"] = image_url
    vm.host["ai_isolated_session_once"] = True
    vm.push(prompt)
    vm.push(stream_response)
    try:
        yield from vm.call(vm.tick("(ai)"))
    finally:
        vm.host.pop("ai_image_url_once", None)
        vm.host.pop("ai_isolated_session_once", None)
    end-code
    last :: safe=True
    // ( prompt-string image-url-string stream? -- [response-string] ) Send a remote image URL to AI.

code ai-image-file
    import ai
    stream_response = vm.pop()
    file_path = vm.pop()
    prompt = vm.pop()
    if not isinstance(prompt, str):
        raise KernelError("ai-image-file expects prompt text.")
    if not isinstance(file_path, str) or not file_path.strip():
        raise KernelError("ai-image-file expects a valid file path.")
    if type(stream_response) is not bool:
        raise KernelError("ai-image-file expects a Boolean output mode.")
    data_uri = ai.encode_image_file_data_uri(file_path, vm=vm)
    vm.host["ai_image_url_once"] = data_uri
    vm.host["ai_isolated_session_once"] = True
    vm.push(prompt)
    vm.push(stream_response)
    try:
        yield from vm.call(vm.tick("(ai)"))
    finally:
        vm.host.pop("ai_image_url_once", None)
        vm.host.pop("ai_isolated_session_once", None)
    end-code
    last :: safe=True
    // ( prompt-string file-path-string stream? -- [response-string] ) Send a local image file as a Data URI to AI.

code ai-screen
    import ai
    import json
    top = vm.pop()
    if type(top) is bool:
        stream_response = top
        prompt = vm.pop()
    else:
        prompt = top
        stream_response = not bool(vm.host.get("in_ai_task"))
    if not isinstance(prompt, str):
        raise KernelError("ai-screen expects prompt text.")
    meta = ai.capture_desktop(vm=vm)
    print(json.dumps(meta, ensure_ascii=False))
    vm.push(prompt)
    vm.push(meta["path"])
    vm.push(stream_response)
    yield from vm.call(vm.tick("ai-image-file"))
    end-code
    last :: safe=True
    // ( prompt-string [stream?] -- [response-string] ) Capture the live Windows desktop and inspect it with ai-image-file in one step.
    /// Captures full DPI-aware virtual desktop as TEMP JPEG, prints metadata JSON, and passes to vision model.

code ai-screen-region
    import ai
    import json
    top = vm.pop()
    if type(top) is bool:
        stream_response = top
        height = vm.pop()
    else:
        height = top
        stream_response = not bool(vm.host.get("in_ai_task"))
    width = vm.pop()
    y = vm.pop()
    x = vm.pop()
    prompt = vm.pop()
    if not isinstance(prompt, str):
        raise KernelError("ai-screen-region expects prompt text.")
    meta = ai.capture_desktop(region=(x, y, width, height), vm=vm)
    print(json.dumps(meta, ensure_ascii=False))
    vm.push(prompt)
    vm.push(meta["path"])
    vm.push(stream_response)
    yield from vm.call(vm.tick("ai-image-file"))
    end-code
    last :: safe=True
    // ( prompt-string x y width height [stream?] -- [response-string] ) Capture a live desktop region and inspect it with ai-image-file in one step.
    /// Coordinates (x y width height) accept pixel integers or normalized floats (0.0..1.0).
    /// Captures DPI-aware region as TEMP JPEG, prints metadata JSON, and passes to vision model.

\ =====================================================================
\ 7. Session Store & Local SQLite Mirror Words
\ =====================================================================

code (ai-sessions)
    import ai
    remote_rows = ai.list_local_sessions(vm)
    local_rows = ai.list_local_diagnostic_sessions(vm)
    vm.push({
        "remote": remote_rows,
        "local": local_rows,
    })
    end-code
    last :: safe=True
    // ( -- dict ) Return remote (local SQLite mirror) and local diagnostic sessions as {"remote": [...], "local": [...]}.

code ai-sessions
    import ai

    yield from vm.call(vm.tick("BL"))
    yield from vm.call(vm.tick("word"))
    raw_count = vm.pop()
    raw_count = raw_count.strip() if isinstance(raw_count, str) else ""
    if not raw_count:
        count = 15
    elif raw_count.isdigit():
        n = int(raw_count)
        count = None if n == 0 else n
    else:
        raise RuntimeError(f"ai-sessions expects a non-negative integer count (0 = all), got {raw_count!r}.")

    yield from vm.call(vm.tick("(ai-sessions)"))
    data = vm.pop()
    all_remote = data.get("remote") or []
    all_local = data.get("local") or []
    if not all_remote and not all_local:
        print("No AI sessions found.")
        return

    remote_rows = all_remote[:count] if count is not None else all_remote
    local_rows = all_local[:count] if count is not None else all_local
    vm.host["ai_session_rows"] = remote_rows
    vm.host["ai_local_session_rows"] = local_rows

    active_remote = ai._saved_session(vm)
    active_local = vm.host.get("ai_local_session_id") if not active_remote else None
    idx = 0

    if all_remote:
        if len(remote_rows) < len(all_remote):
            print(f"Remote sessions: showing {len(remote_rows)} of {len(all_remote)} (newest first)")
        else:
            print(f"Remote sessions: {len(remote_rows)} (newest first)")
        for row in remote_rows:
            idx += 1
            session_id = row.get("id") or row.get("session_id") or ""
            title = (
                row.get("description")
                or ai._session_title(session_id)
                or "(untitled)"
            )
            marker = " *" if session_id == active_remote else ""
            model = row.get("model") or (row.get("agent") or {}).get("model") or "unknown"
            print(f"{idx:>3}. {title}{marker}")
            print(f"     {ai._format_time(row.get('created_at'))} ~ {ai._format_time(row.get('last_active_at'))}")
            print(f"     {row.get('status') or 'unknown'}  {model}\t{session_id}\n")
    else:
        print("Remote sessions: 0 (run ai-sync to sync from cloud)\n")

    if all_local:
        if len(local_rows) < len(all_local):
            print(f"Local sessions: showing {len(local_rows)} of {len(all_local)} (newest first)")
        else:
            print(f"Local sessions: {len(local_rows)} (newest first)")
        for row in local_rows:
            idx += 1
            sid = row.get("session_id", "")
            description = row.get("description") or "(untitled)"
            marker = " *" if sid == active_local else ""
            turns = row.get("turn_count", 0)
            print(f"{idx:>3}. {description}{marker}")
            print(f"     {ai._format_time(row.get('created_at'))} ~ {ai._format_time(row.get('last_active_at'))}")
            print(f"     Turns: {turns}\t{sid}\n")
    end-code
    last :: safe=True
    // ( [<count>] -- ) List remote (local mirror) and local AI sessions (default 15 each; 0 = all).

code ai-sync
    import ai
    stats = ai.sync_sessions(vm)
    print(
        f"Synced AI sessions: {stats['synced']} updated, "
        f"{stats['skipped']} unchanged, "
        f"{stats['deleted']} marked remote-deleted "
        f"({stats['total']} remote)."
    )
    end-code
    last :: safe=True
    // ( -- ) Incrementally synchronize remote AI sessions into the local SQLite mirror.
    /// Fetches remote session metadata, downloads items only for new or updated sessions, and prints a brief sync summary.

code (ai-status)
    import ai
    import urllib.parse

    def _print_remote_details(index_label, session_id):
        detail = ai._api_get(f"/sessions/{urllib.parse.quote(session_id, safe='')}")
        agent = detail.get("agent") or {}
        usage = detail.get("usage") or {}
        resolved_id = detail.get("id") or session_id
        title = ai._session_title(resolved_id) or "(untitled)"
        print(f"Session {index_label}: {title} [{resolved_id}]")
        print(f"Time: {ai._format_time(detail.get('created_at'))} ~ {ai._format_time(detail.get('last_active_at'))}")
        print(f"Status: {detail.get('status', 'unknown')}")
        print(f"Model: {agent.get('model', 'unknown')}")
        print(f"Usage: input={usage.get('input_tokens', 0)} output={usage.get('output_tokens', 0)} "
              f"total={usage.get('total_tokens', 0)} tokens")
        if detail.get("error"):
            print(f"Error: {detail['error']}")

    def _print_local_details(sel, label_override=None):
        info = ai.get_local_session_details(sel, vm=vm)
        title = (info.get("description") or "").strip() or "(untitled)"
        label = label_override if label_override is not None else info["label"]
        print(f"Session: {label} [{info['session_id']}]")
        if info.get("forked_from"):
            print(f"Forked from: {info['forked_from']}")
        print(f"Title: {title}")
        print(f"Time: {ai._format_time(info.get('created_at'))} ~ {ai._format_time(info.get('last_active_at'))}")
        print(f"Turns: {info.get('turn_count', 0)}")
        print(f"Status: {info.get('status') or 'unknown'}")
        if info.get("error"):
            print(f"Error: {info['error']}")

    selector = vm.pop()
    if isinstance(selector, str):
        selector = selector.strip()

    if not selector:
        active_id = vm.host.get("ai_active_session_id")
        if active_id:
            print("Mode: Stateful (remote Agents API session)")
            _print_remote_details("current", active_id)
            messages = vm.host.get("ai_messages") or []
            user_turns = [m for m in messages if isinstance(m, dict) and m.get("role") == "user"]
            if user_turns:
                print(f"Local turns: {len(user_turns)} user turn(s) active in memory ({len(messages)} messages)")
        else:
            ctx = ai.get_ai_context(vm)
            messages = ctx.get("items") or []
            user_turns = [m for m in messages if isinstance(m, dict) and m.get("role") == "user"]
            if user_turns:
                first_content = user_turns[0].get("content")
                first_text = ""
                if isinstance(first_content, str):
                    first_text = first_content
                elif isinstance(first_content, list):
                    for part in first_content:
                        if isinstance(part, dict) and part.get("type") == "text":
                            first_text = part.get("text", "")
                            break
                first_sentence = ai.extract_first_sentence(first_text, max_chars=80)
                info = ai.get_active_provider_info(vm)
                provider = info.get("provider", "OpenAI")
                model = info.get("model", "gpt-6-luna")
                reasoning = info.get("reasoning", "none")
                reasoning_str = f" (Reasoning: {reasoning})" if reasoning and str(reasoning).lower() != "none" else ""
                runtime_id = vm.host.get("diagnostic_runtime_id")
                local_id = ctx.get("session_id") or vm.host.get("ai_local_session_id") or ai._ensure_local_session_id(vm)
                kind_label = "fork" if str(local_id).startswith("fork_") else "local"
                topic_display = None
                try:
                    s_details = ai.get_local_session_details(str(local_id), vm=vm)
                    if s_details and s_details.get("description"):
                        topic_display = s_details["description"].strip()
                except Exception:
                    pass
                if not topic_display:
                    topic_display = first_sentence
                if topic_display:
                    print(f"Topic: {topic_display}")
                print(f"Active AI session: {kind_label} (in-memory) [{local_id}]")
                if vm.host.get("ai_forked_from"):
                    print(f"Forked from: {vm.host['ai_forked_from']}")
                print("Mode: Stateless (/chat/completions; use 'ai-promote' to promote to a remote session)")
                print(f"Model: {provider} | {model}{reasoning_str}")
                print(f"Turns: {len(user_turns)} user turn(s) ({len(messages)} messages in context)")
                if runtime_id:
                    print(f"Runtime: {runtime_id}")
            else:
                print("Active AI session: none (next request starts a fresh local conversation)")
        return

    if isinstance(selector, str) and selector.isdigit():
        selector = int(selector)

    remote_rows = vm.host.get("ai_session_rows") or []
    local_rows = vm.host.get("ai_local_session_rows") or []

    if isinstance(selector, int) and not isinstance(selector, bool):
        if 1 <= selector <= len(remote_rows):
            row = remote_rows[selector - 1]
            _print_remote_details(selector, row.get("id") or row.get("session_id"))
            return
        if len(remote_rows) < selector <= len(remote_rows) + len(local_rows):
            _print_local_details(selector - len(remote_rows), label_override=str(selector))
            return
        if not remote_rows and not local_rows:
            local_rows = ai.list_local_diagnostic_sessions(vm)
            if 1 <= selector <= len(local_rows):
                _print_local_details(selector, label_override=str(selector))
                return
        rows = ai._list_remote_sessions()
        vm.host["ai_session_rows"] = rows
        index, row = ai._resolve_session_selector(rows, selector)
        _print_remote_details(index, row.get("id") or row.get("session_id"))
        return

    if isinstance(selector, str) and selector:
        if selector.startswith(("local_", "fork_")):
            _print_local_details(selector)
            return
        local_matches = [
            r for r in local_rows
            if r.get("session_id") == selector or ai._short_id(r.get("session_id")) == selector
        ]
        if len(local_matches) == 1:
            _print_local_details(local_matches[0]["session_id"])
            return
        rows = remote_rows
        if not rows or not any((row.get("id") or row.get("session_id")) == selector for row in rows):
            rows = ai._list_remote_sessions()
            vm.host["ai_session_rows"] = rows
        index, row = ai._resolve_session_selector(rows, selector)
        _print_remote_details(index, row.get("id") or row.get("session_id"))
        return

    raise RuntimeError("(ai-status) expects an empty selector, session number, or session ID.")
    end-code
    last :: safe=True
    // ( selector -- ) Show details for the current or specified remote/local AI session from stack.

: ai-status // ( [<id>] -- ) Show details for the current or specified remote/local AI session.
    BL word
    (ai-status)
    ; last :: safe=True

code ai-session-title
    import ai

    title = vm.input.rest().strip()
    if not title:
        raise KernelError("Usage: ai-session-title <title> (title must not be empty)")
    if vm.host.get("ai_active_session_id"):
        raise KernelError("ai-session-title only supports the active local session; remote Stateful session detected")
    if vm.host.get("ai_mounted_session_source"):
        raise KernelError("ai-session-title cannot rename a mounted read-only session")
    session_id = vm.host.get("ai_local_session_id")
    if not session_id:
        raise KernelError("ai-session-title: no active local session")
    if not isinstance(session_id, str) or not session_id.startswith("local_"):
        raise KernelError("ai-session-title only supports an active local_* session")
    try:
        saved = ai.set_local_session_description(session_id, title, vm=vm)
    except (RuntimeError, ValueError) as exc:
        raise KernelError(f"ai-session-title: {exc}") from exc
    print(f"Local session title updated: {saved}")
    end-code
    last :: safe=True
    // ( <title> -- ) Set the title of the active local Stateless session.


code (ai-use)
    import ai
    import urllib.parse

    choice = vm.pop()
    ai.assert_no_pending_ai_task(vm, "ai-use")
    if isinstance(choice, str) and choice.isdigit():
        choice = int(choice)

    def _activate_local(sel, label_text):
        sid, messages, summary = ai.recall_local_session_messages(sel, vm=vm)
        vm.host.pop("ai_active_session_id", None)
        vm.host.pop("ai_stateful_model", None)
        vm.host.pop("ai_stateful_reasoning", None)
        vm.host["ai_local_session_id"] = sid
        vm.host["ai_messages"] = messages
        if sid.startswith("fork_"):
            fmeta = ai.get_fork_metadata(sid, vm=vm) or {}
            if fmeta.get("forked_from"):
                vm.host["ai_forked_from"] = fmeta["forked_from"]
            else:
                vm.host.pop("ai_forked_from", None)
            if fmeta.get("forked_up_to_turn_id"):
                vm.host["ai_forked_up_to_turn_id"] = fmeta["forked_up_to_turn_id"]
            else:
                vm.host.pop("ai_forked_up_to_turn_id", None)
            if fmeta.get("forked_at"):
                vm.host["ai_forked_at"] = fmeta["forked_at"]
            else:
                vm.host.pop("ai_forked_at", None)
        else:
            vm.host.pop("ai_forked_from", None)
            vm.host.pop("ai_forked_up_to_turn_id", None)
            vm.host.pop("ai_forked_at", None)
        title = summary or "(untitled)"
        user_turns = sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "user")
        vm.host["ai_last_use_message"] = f"Using local session {label_text}: {title} [{sid}] ({user_turns} turn(s))"

    if isinstance(choice, int) and not isinstance(choice, bool):
        snapshot = vm.host.get("ai_session_rows") or []
        local_snapshot = vm.host.get("ai_local_session_rows") or []
        if 1 <= choice <= len(snapshot):
            row = snapshot[choice - 1]
            label = str(choice)
        elif len(snapshot) < choice <= len(snapshot) + len(local_snapshot):
            _activate_local(choice - len(snapshot), str(choice))
            return
        else:
            matches = [row for row in ai._list_remote_sessions()
                       if ai._short_id(row.get("id")) == str(choice)]
            if len(matches) != 1:
                if not matches:
                    raise RuntimeError(f"No session number or ID suffix matches {choice!r}.")
                raise RuntimeError(f"Session ID suffix {choice!r} is ambiguous; use the full ID.")
            row = matches[0]
            label = str(choice)
    elif isinstance(choice, str) and choice:
        if choice.startswith(("local_", "fork_")):
            _activate_local(choice, ai._short_id(choice))
            return
        matches = [row for row in ai._list_remote_sessions()
                   if row.get("id") == choice or ai._short_id(row.get("id")) == choice]
        if len(matches) == 1:
            row = matches[0]
            label = ai._short_id(row["id"])
        elif len(matches) > 1:
            raise RuntimeError(f"Session ID suffix {choice!r} is ambiguous; use the full ID.")
        else:
            _activate_local(choice, choice)
            return
    else:
        raise RuntimeError("(ai-use) expects a session number or session ID.")
    detail = ai._api_get(f"/sessions/{urllib.parse.quote(row['id'], safe='')}")
    agent = detail.get("agent") or {} if isinstance(detail, dict) else {}
    if agent.get("model"):
        vm.host["ai_stateful_model"] = str(agent["model"])
    else:
        vm.host.pop("ai_stateful_model", None)
    reasoning_cfg = agent.get("reasoning")
    if isinstance(reasoning_cfg, dict) and reasoning_cfg.get("effort"):
        vm.host["ai_stateful_reasoning"] = str(reasoning_cfg["effort"])
    else:
        vm.host.pop("ai_stateful_reasoning", None)
    vm.host["ai_active_session_id"] = row["id"]
    vm.host.pop("ai_local_session_id", None)
    vm.host.pop("ai_messages", None)
    vm.host.pop("ai_forked_from", None)
    vm.host.pop("ai_forked_up_to_turn_id", None)
    vm.host.pop("ai_forked_at", None)
    title = ai._session_title(row["id"]) or "(untitled)"
    vm.host["ai_last_use_message"] = f"Using session {label}: {title} [{row['id']}]"
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( session-number | session-ID -- ) Silently select a remote, local, or forked session from stack (for scripts/batch).
    /// [session_mutator=True] Mutates mainstream AI session state; individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code ai-use
    vm.push(vm.input.read() or "")
    yield from vm.call(vm.tick("(ai-use)"))
    msg = vm.host.get("ai_last_use_message")
    if msg:
        print(msg)
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( <id> -- ) Select a remote, local, or forked session by number or session ID from input stream, printing confirmation.
    /// [session_mutator=True] Mutates mainstream AI session state via (ai-use); guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code (ai-fork)
    import ai

    choice = vm.pop()
    if choice is None:
        choice = ""
    info = ai.fork_session(choice, vm=vm)
    vm.host["ai_last_fork_message"] = info["message"]
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( [selector] -- ) Silently fork the active or specified session into a new pointer-only fork_<16-hex> branch (for scripts/batch).
    /// [session_mutator=True] Mutates mainstream AI session state; individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code ai-fork
    saved_itib = vm.input.itib
    tok = vm.input.read()
    if tok and tok in vm.words:
        vm.input.itib = saved_itib
        tok = ""
    vm.push(tok or "")
    yield from vm.call(vm.tick("(ai-fork)"))
    msg = vm.host.get("ai_last_fork_message")
    if msg:
        print(msg)
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( [<id>] -- ) Fork the active or specified session into a new pointer-only fork_<16-hex> branch, printing confirmation.
    /// [session_mutator=True] Mutates mainstream AI session state via (ai-fork); guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code ai-new
    import ai
    ai.assert_no_pending_ai_task(vm, "ai-new")
    prev_id = vm.host.pop("ai_active_session_id", None) or vm.host.pop("ai_local_session_id", None)
    vm.host.pop("ai_local_session_id", None)
    vm.host.pop("ai_messages", None)
    vm.host.pop("ai_stateful_model", None)
    vm.host.pop("ai_stateful_reasoning", None)
    vm.host.pop("ai_forked_from", None)
    vm.host.pop("ai_forked_up_to_turn_id", None)
    vm.host.pop("ai_forked_at", None)
    if prev_id:
        ai._log_event(vm, "ai_session_reset", session_id=prev_id, payload={"previous_session_id": prev_id})
    print("A fresh AI session will be created for this Forth process on its next request.")
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Clear this Forth process's selected AI session and return to local Stateless mode.
    /// [session_mutator=True] Mutates mainstream AI session state; individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code ai-promote
    import ai
    yield from ai.promote_local_session(vm)
    end-code
    last :: safe=False
    last :: session_mutator=True
    // ( -- ) Distill current local conversation, ask for confirmation, and promote to a new remote Agents API session.
    /// Cleans lookup/error noise from vm.host['ai_messages'], previews the distilled context, and creates a remote session on approval.
    /// [session_mutator=True] Mutates mainstream AI session state; individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code (ai-cleanup)
    import ai
    import urllib.parse

    raw_target = vm.pop()
    ai.assert_no_pending_ai_task(vm, "ai-cleanup")
    items = list(raw_target) if isinstance(raw_target, (list, tuple, set)) else [raw_target]
    if not items:
        raise RuntimeError("(ai-cleanup) expects a session number, session ID, or non-empty list.")

    remote_rows = vm.host.get("ai_session_rows")
    if remote_rows is None:
        remote_rows = ai.list_local_sessions(vm)
    local_rows = vm.host.get("ai_local_session_rows")
    if local_rows is None:
        local_rows = ai.list_local_diagnostic_sessions(vm)

    resolved = []
    seen = set()
    for item in items:
        sel = item.strip() if isinstance(item, str) else item
        if isinstance(sel, str) and sel.isdigit():
            sel = int(sel)
        if isinstance(sel, int) and not isinstance(sel, bool):
            if 1 <= sel <= len(remote_rows):
                row = remote_rows[sel - 1]
                sid = row.get("id") or row.get("session_id")
                kind = "remote"
            elif len(remote_rows) < sel <= len(remote_rows) + len(local_rows):
                sid = local_rows[sel - len(remote_rows) - 1]["session_id"]
                kind = "local"
            else:
                raise RuntimeError(f"No session number matches {item!r}. Run ai-sessions first.")
        elif isinstance(sel, str) and sel:
            if sel.startswith("local_"):
                sid = sel
                kind = "local"
            else:
                local_matches = [
                    r for r in local_rows
                    if r.get("session_id") == sel or ai._short_id(r.get("session_id")) == sel
                ]
                if len(local_matches) == 1:
                    sid = local_matches[0]["session_id"]
                    kind = "local"
                else:
                    _, row = ai._resolve_session_selector(remote_rows, sel)
                    sid = row.get("id") or row.get("session_id")
                    kind = "remote"
        else:
            raise RuntimeError(f"Invalid session selector for (ai-cleanup): {item!r}")

        if sid not in seen:
            seen.add(sid)
            resolved.append((kind, sid))

    for kind, sid in resolved:
        if kind == "remote":
            print(f"Deleting remote session: {sid}")
            result = ai._api_delete(
                f"/sessions/{urllib.parse.quote(sid, safe='')}",
                vm=vm,
                operation=f"delete session {ai._short_id(sid)}",
            )
            if result.get("deleted") is not True:
                raise RuntimeError(f"Agents API did not confirm deletion for {sid}.")
            db_path = ai._session_db_path()
            if db_path.is_file():
                with ai._open_session_store() as store:
                    store.mark_remote_deleted(sid, True)
            if vm.host.get("ai_active_session_id") == sid:
                vm.host.pop("ai_active_session_id", None)
        else:
            stats = ai.delete_local_session(sid, vm=vm)
            print(
                f"Deleted local session: {sid} "
                f"(turns={stats['deleted_turns']}, timeline={stats['deleted_timeline']}, "
                f"orphan_contents={stats['deleted_contents']})"
            )

    vm.host.pop("ai_session_rows", None)
    vm.host.pop("ai_local_session_rows", None)
    end-code
    last :: safe=False
    last :: session_mutator=True
    // ( target -- ) Permanently delete one or more remote or local AI sessions by number, ID, or list.
    /// [session_mutator=True] Mutates mainstream AI session state (may delete the active session); individually guarded by ai.assert_no_pending_ai_task while an AI task is paused.

code (ai-cleanup-prompt)
    text = vm.pop()
    if not isinstance(text, str) or not text.strip():
        raise KernelError("ai-cleanup: expects a non-empty request string")
    vm.push(
        "Clean up AI sessions according to the user's request below.\n"
        "Use `peforth_eval` to inspect sessions with `(ai-sessions)` (which pushes "
        "`{\"remote\": [...], \"local\": [...]}` onto the data stack), filter the matching "
        "session IDs, and pass the list of matching session IDs (or a single ID) to `(ai-cleanup)`.\n"
        "Because `(ai-cleanup)` is `safe=False`, the user will be prompted to approve the deletion.\n"
        "If no sessions match, report that clearly without calling `(ai-cleanup)`.\n"
        "Summarize what was deleted or skipped.\n\n"
        f"Request:\n{text.strip()}"
    )
    end-code
    last :: safe=True
    // ( str -- prompt ) Build an isolated sub-agent prompt for an ai-cleanup: natural-language request.

: ai-cleanup: // ( <request> -- ) Clean up matching remote or local AI sessions via an isolated sub-agent using natural language.
    "" word (ai-cleanup-prompt)
    none swap
    (ai-monotonic-time) >t
    true (subagent)
    (ai-monotonic-time) t> -
    [ last literal ] :> nokia2_after_seconds
    > if nokia2 then
    ; immediate
    last :: safe=True
    last :: nokia2_after_seconds=30

code (ai-context)
    import ai
    vm.push(ai.get_ai_context(vm))
    end-code last :: safe=True
    // ( -- dict ) Push the current AI session context dict.
    /// Supports 'with-timeline' modifier to reconstruct the full tool execution timeline (function calls and results) from diagnostics DB onto TOS without altering in-memory ai_messages.
    /// In Stateful mode, checks freshness, syncs with remote if needed, and returns ordered raw items from local mirror.
    /// In Stateless mode, returns the active in-memory messages list (or full timeline if with-timeline was specified).

: ai-context // ( -- dict ) Push the current AI session context dict.
    (ai-context)
    ; last :: safe=True
    /// Supports 'with-timeline' modifier to reconstruct the full tool execution timeline (function calls and results) from diagnostics DB onto TOS without altering in-memory ai_messages.
    /// In Stateful mode, checks freshness, syncs with remote if needed, and returns ordered raw items from local mirror.
    /// In Stateless mode, returns the active in-memory messages list (or full timeline if with-timeline was specified).
    /// Example: ai-context ai-distill clipboard! \ Distill current AI conversation into clean transcript and copy to clipboard

code (ai-session-context)
    import ai
    selector = vm.pop()
    if isinstance(selector, str) and selector.isdigit():
        selector = int(selector)
    vm.push(ai.get_ai_session_context(vm, selector))
    end-code
    last :: safe=True
    // ( selector -- dict ) Push the AI session context dict for the specified session (number, ID, or prefix).
    /// Supports 'with-timeline' modifier to reconstruct full tool execution history from diagnostics DB without polluting in-memory messages.
    /// Example: with-timeline s" local_6481a9b2709a480b" (ai-session-context) stringify clipboard! \ Export full session JSON with tool timeline to clipboard

: ai-session-context // ( <id> -- dict ) Push the AI session context dict for the specified session ID or number from next word.
    BL word
    (ai-session-context)
    ;
    last :: safe=True
    /// Supports 'with-timeline' modifier to reconstruct full tool execution history from diagnostics DB without polluting in-memory messages.
    /// Example: with-timeline ai-session-context local_6481a9b2709a480b stringify clipboard! \ Export full session JSON with tool timeline to clipboard

code ai-distill
    import ai
    vm.push(ai.distill_context_to_text(vm.pop()))
    end-code
    last :: safe=True
    // ( context-dict | messages-list -- transcript-str ) Distill AI context into clean plain-text transcript (using ai-promote rules).

code (ai-backup)
    dest = vm.pop()
    if dest is not None and not isinstance(dest, str):
        from pathlib import Path
        if not isinstance(dest, Path):
            raise TypeError("(ai-backup) expects a string path or None on TOS.")
    import ai
    results = ai.backup_databases(dest, vm=vm, project_name="peforth")
    for r in results:
        print(f"Backup verified: {r['destination']} ({r['size']:,} bytes)")
    end-code
    last :: safe=True
    // ( dest-dir|None -- ) Safely back up SQLite databases using online backup API with integrity checks.
    /// Uses sqlite3.Connection.backup() to create snapshot copies of active SQLite databases
    /// (sessions.sqlite3, ai-diagnostics.sqlite3). Runs PRAGMA integrity_check on backups and
    /// refuses to overwrite existing files. If TOS is None or empty string, resolves default
    /// backup directory via user.f discovery priority (OneDrive Documents -> Documents -> backups).

code ai-backup
    import shlex
    raw = (vm.input.rest() if hasattr(vm.input, 'rest') else vm.input.read() or "").strip()
    dest = None
    if raw:
        args = shlex.split(raw, posix=False)
        args = [a.strip('"') for a in args]
        if len(args) != 1:
            raise RuntimeError("Usage: ai-backup [destination-directory]")
        dest = args[0]
    vm.push(dest)
    yield from vm.call(vm.tick("(ai-backup)"))
    end-code
    last :: safe=True
    // ( [destination-directory] -- ) Command-line wrapper for (ai-backup). Refuses to overwrite.
    /// Parses destination directory from TIB. When omitted, resolves default backup directory
    /// via user.f discovery priority (OneDrive Documents -> Documents -> backups).
    /// Example: ai-backup
    /// Example: ai-backup D:\Backups

code snip<
    import ai
    result = ai.snip_ai_context(vm, head=False)
    roles = ", ".join(result["removed_roles"])
    extra = "; incomplete tool exchange preserved as-is" if result.get("incomplete_tool_exchange") else ""
    print(f"[snip<] Moved {result['removed_item_count']} message(s) to this session's snip list tail ({roles}); buffer={result['snip_buffer_count']}{extra}. Diagnostics records were not changed.")
    vm.dictate("reprint")
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Move the last logical chat group from local Stateless memory onto this session's snip list tail (Push), then reprint.
    /// Stores the complete message group in memory, including any tool calls/results; diagnostics DB is not modified.
    /// Buffer is keyed by local session ID; changing sessions keeps each session's groups separate.
    /// Refuses Stateful and mounted read-only contexts, and is guarded while an AI task is paused.
    /// [session_mutator=True] Mutates mainstream AI session state; guarded while an AI task is paused.

code >snip
    import ai
    result = ai.snip_ai_context(vm, head=True)
    roles = ", ".join(result["removed_roles"])
    extra = "; incomplete tool exchange preserved as-is" if result.get("incomplete_tool_exchange") else ""
    print(f"[>snip] Moved {result['removed_item_count']} message(s) to this session's snip list head ({roles}); buffer={result['snip_buffer_count']}{extra}. Diagnostics records were not changed.")
    vm.dictate("reprint")
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Move the last logical chat group from local Stateless memory onto this session's snip list head (Unshift), then reprint.
    /// Stores the complete message group in memory, including any tool calls/results; diagnostics DB is not modified.
    /// Buffer is keyed by local session ID; changing sessions keeps each session's groups separate.
    /// Refuses Stateful and mounted read-only contexts, and is guarded while an AI task is paused.
    /// [session_mutator=True] Mutates mainstream AI session state; guarded while an AI task is paused.

code <snip
    import ai
    result = ai.unsnip_ai_context(vm, fifo=True)
    if result["restored_item_count"]:
        print(f"[<snip] Restored {result['restored_item_count']} message(s) ({', '.join(result['restored_roles'])}); buffer={result['remaining_snip_count']}.")
    else:
        print("[<snip] Snip list is empty; nothing restored.")
    vm.dictate("reprint")
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Restore the earliest snipped logical chat group from the snip list head (FIFO / Shift), then reprint.
    /// Restores full messages, including tool calls/results; diagnostics DB is not modified.
    /// [session_mutator=True] Mutates mainstream AI session state; guarded while an AI task is paused.

code snip>
    import ai
    result = ai.unsnip_ai_context(vm, fifo=False)
    if result["restored_item_count"]:
        print(f"[snip>] Restored {result['restored_item_count']} message(s) ({', '.join(result['restored_roles'])}); buffer={result['remaining_snip_count']}.")
    else:
        print("[snip>] Snip list is empty; nothing restored.")
    vm.dictate("reprint")
    end-code
    last :: safe=True
    last :: session_mutator=True
    // ( -- ) Restore the most recently snipped logical chat group from the snip list tail (LIFO / Pop), then reprint.
    /// [session_mutator=True] Mutates mainstream AI session state; guarded while an AI task is paused.

: snip // ( -- ) Alias for snip<; then print the remaining conversation.
    snip< ;
    last :: safe=True
    last :: session_mutator=True
    /// Compatibility alias for snip<; reprints after mutating local Stateless memory.
    /// [session_mutator=True] Guarded while an AI task is paused.

: unsnip // ( -- ) Alias for snip>; restore the most recently snipped group (LIFO) and reprint.
    snip> ;
    last :: safe=True
    last :: session_mutator=True
    /// LIFO restore alias (alias for snip>); reprints the updated context after restoring from the in-memory snip list.
    /// [session_mutator=True] Guarded while an AI task is paused.

: reprint // ( -- ) Clear the visible terminal area and reprint the distilled current AI context.
    80 for cr next ai-context ai-distill . cr ;
    last :: safe=True
    /// This only prints a distilled view; it does not clear, modify, or compact the AI context.

\ (model) is the stack-level model word; model: is the user-facing timed facade.
: (define-model-core) // ( profile-key <core-name> -- ) CREATE...DOES> a stack-level model word.
    create ,
    does> ( prompt stream? -- [response] )
    @ (with-model) (ai)
    ;
    last :: safe=True
    /// Child stores one profile key. Runtime reuses (with-model) then (ai); no separate provider-setting or prompt-injection implementation.

: (define-model-facade) // ( core-xt <name:> -- ) CREATE...DOES> a timed user-facing model facade.
    create ,
    does> ( <prompt> -- )
    @ >r
    "" word
    (ai-monotonic-time) >t
    true r> execute
    (ai-monotonic-time) t> -
    [ ' ai: :> nokia2_after_seconds ] literal
    > if nokia2 then
    ;
    last :: safe=True

\ Register single-turn model alias words from providers.yaml at load time without leaving a one-shot word in the dictionary.
    <py>
    import ai
    registered = set()
    for word_name, profile_key in ai.get_first_single_token_alias_profiles(vm):
        core_name = f"({word_name[:-1]})"
        if core_name not in vm.words:
            vm.push(profile_key)
            vm.dictate(f"(define-model-core) {core_name}")
        core = vm.words[core_name]
        core.safe = True
        core.help = "( prompt stream? -- [response] ) Use this profile for one AI task via (with-model) and (ai)."
        core.comment = f"Stack-level model word for profile '{profile_key}'. Uses current conversation; no chime."
        if word_name not in vm.words:
            vm.push(core)
            vm.dictate(f"(define-model-facade) {word_name}")
        w = vm.words[word_name]
        w.immediate = True
        w.safe = True
        w.help = "( <prompt> -- ) Answer one task with this model, then return to the prior active model."
        w.comment = (
            f"User-facing timed facade for {core_name}, profile '{profile_key}'. "
            "Reads the rest of the TIB, streams in the current conversation through its stack word, "
            "and plays nokia2 only when elapsed time exceeds 30 seconds. "
            "Not a subagent; provider is not changed persistently."
        )
        registered.add(word_name)
    vm.host["ai_alias_words"] = registered
    </py>
