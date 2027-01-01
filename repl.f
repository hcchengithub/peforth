\ repl.f - Interactive Multiline REPL for Project K (v2.1.0)

	<py>
		try:
			from prompt_toolkit.completion import Completer, Completion
			class ForthWordCompleter(Completer):
				def __init__(self, vm_ref):
					self.vm = vm_ref

				def get_completions(self, document, complete_event=None):
					text = document.text_before_cursor
					if not text or text[-1].isspace():
						return
					prefix = text.rsplit(None, 1)[-1]
					has_slash = prefix.startswith("/") and len(prefix) > 1
					search = prefix[1:] if has_slash else prefix
					folded = search.casefold()
					for name in self.vm.words:
						if isinstance(name, str) and name.casefold().startswith(folded):
							yield Completion(
								name,
								start_position=-len(search) if has_slash else -len(prefix),
								display_meta="← ↑ ↓ → move | Space selects | Esc cancels",
							)
			vm.host["ForthWordCompleter"] = ForthWordCompleter
		except ImportError:
			vm.host["ForthWordCompleter"] = None

		def _print_exit_session_id(vm_ref, stream=None):
			import sys
			if stream is None:
				stream = sys.stderr
			last_sid = vm_ref.host.get('ai_last_turn_session_id')
			if not last_sid or last_sid.startswith('subagent_'):
				last_sid = vm_ref.host.get('ai_local_session_id')

			if last_sid:
				if last_sid.startswith('aside_'):
					aside_from = vm_ref.host.get('ai_last_aside_from')
					if aside_from:
						print(f'ASIDE_FROM={aside_from}', file=stream)
					print(f'ASIDE_ID={last_sid}', file=stream)
				elif last_sid.startswith('fork_'):
					fork_from = vm_ref.host.get('ai_last_fork_from')
					if fork_from:
						print(f'FORK_FROM={fork_from}', file=stream)
					print(f'FORK_ID={last_sid}', file=stream)
				elif not last_sid.startswith('subagent_'):
					print(f'SESSION_ID={last_sid}', file=stream)
			elif vm_ref.host.get('ai_last_fork_created'):
				fork_from = vm_ref.host.get('ai_last_fork_from')
				if fork_from:
					print(f'FORK_FROM={fork_from}', file=stream)
				print(f'FORK_ID={vm_ref.host["ai_last_fork_created"]}', file=stream)

		vm.host['print_exit_session_id'] = _print_exit_session_id
	</py>

code repl
    import re
    import sys
    import os
    import ai

    vm.host.pop("exit_requested", None)
    suppress_greeting = bool(vm.host.pop("repl_suppress_greeting", False))
    exit_when_unpaused = bool(vm.host.pop("repl_exit_when_unpaused", False))
    paused_tasks = vm.host.setdefault('paused_tasks', [])
    code_buffer = []

    ai.load_dotenv()
    has_api_key, fallback_profile = ai.select_startup_stateless_profile(vm)
    vm.host["ai_available"] = has_api_key
    vm.host["ai_fallback_profile"] = fallback_profile
    if fallback_profile:
        active = ai.get_active_stateless_profile(vm)
        vm.host["ai_fallback_notice"] = f"[AI] Active provider key is unavailable; using {active.get('provider')} | {active.get('model')} (profile: {fallback_profile})."
    else:
        vm.host.pop("ai_fallback_notice", None)

    if not has_api_key:
        vm.host["repl_mode"] = "forth"
        try:
            active_prof = ai.get_active_stateless_profile(vm)
            vm.host["ai_required_key_env"] = active_prof.get("api_key_env", "OPENAI_API_KEY")
            vm.host.pop("ai_provider_config_error", None)
        except ai.ProvidersConfigError as e:
            vm.host["ai_provider_config_error"] = str(e)
    else:
        vm.host.setdefault("repl_mode", "chat")
        vm.host.pop("ai_provider_config_error", None)

    # The greeting word is the single source for all greeting output.
    if not suppress_greeting:
        vm.dictate("greeting")

    # Try prompt_toolkit for modern CLI multiline & tab completion support if connected to a real OS TTY
    def _has_real_tty_stdin():
        if sys.stdin is None or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
            return False
        try:
            fd = sys.stdin.fileno()
        except Exception:
            return False
        return isinstance(fd, int) and not isinstance(fd, bool) and fd >= 0

    pt_session = None
    if _has_real_tty_stdin():
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.filters import has_completions
            from prompt_toolkit.input.ansi_escape_sequences import ANSI_SEQUENCES
            from prompt_toolkit.key_binding import KeyBindings
            from prompt_toolkit.keys import Keys
            from prompt_toolkit.layout.menus import MultiColumnCompletionMenuControl
            from prompt_toolkit.shortcuts import CompleteStyle
            from prompt_toolkit.styles import Style

            completer_cls = vm.host.get("ForthWordCompleter")
            completer = completer_cls(vm) if completer_cls else None

            repl_style = Style.from_dict({
                "completion-menu.completion.current": "bold fg:#006400 bg:#ffffff noreverse",
                "completion-menu.multi-column-meta": "fg:default bg:default noreverse",
            })

            bindings = KeyBindings()

            @bindings.add("c-m")
            def _submit(event):
                buf = event.current_buffer
                if buf.complete_state is not None:
                    buf.cancel_completion()
                buf.validate_and_handle()

            @bindings.add("c-j")
            def _newline(event):
                buf = event.current_buffer
                if buf.complete_state is not None:
                    buf.cancel_completion()
                buf.insert_text("\n")

            @bindings.add("escape", "c-m")
            def _newline_alt_enter(event):
                buf = event.current_buffer
                if buf.complete_state is not None:
                    buf.cancel_completion()
                buf.insert_text("\n")

            # Map Shift+Enter / Ctrl+Enter terminal sequences to ControlJ
            for seq in ("\x1b[27;2;13~", "\x1b[13;2u"):
                ANSI_SEQUENCES[seq] = Keys.ControlJ

            # --- Tab Completion Controls (Unified for all modes) ---

            @bindings.add("c-i", eager=True)
            def _tab_complete(event):
                buf = event.current_buffer
                # When an AI action is awaiting security review, Tab cycles through review options
                if vm.host.get("pending_security_review"):
                    options = ["/trust-task resume", "/resume", "/steer ", "/cancel"]
                    stripped = buf.text.strip()
                    normalized = "/steer " if stripped == "/steer" else stripped
                    if not stripped or normalized in options:
                        try:
                            cur_idx = options.index(normalized)
                            next_idx = (cur_idx + 1) % len(options)
                        except ValueError:
                            next_idx = 0
                        buf.text = options[next_idx]
                        buf.cursor_position = len(buf.text)
                        return

                # When data stack is not empty, Tab cycles through recovery options
                pause = vm.host.get("pending_ai_pause") or {}
                if pause.get("reason") == "data_stack_guard":
                    options = ["/.s", "/dropall resume", "/resume", "/cancel"]
                    stripped = buf.text.strip()
                    if not stripped or stripped in options:
                        try:
                            cur_idx = options.index(stripped)
                            next_idx = (cur_idx + 1) % len(options)
                        except ValueError:
                            next_idx = 0
                        buf.text = options[next_idx]
                        buf.cursor_position = len(buf.text)
                        return

                if buf.complete_state is None:
                    buf.start_completion(select_first=True)

            def _move_vertical(event, step):
                buf = event.current_buffer
                state = buf.complete_state
                if state is None or state.complete_index is None:
                    return
                rows = 1
                for window in event.app.layout.visible_windows:
                    if isinstance(window.content, MultiColumnCompletionMenuControl):
                        rows = max(1, getattr(window.content, "_rendered_rows", 1))
                        break
                current_idx = state.complete_index
                next_idx = current_idx + step
                if 0 <= next_idx < len(state.completions) and (next_idx // rows == current_idx // rows):
                    buf.go_to_completion(next_idx)

            @bindings.add(Keys.Up, filter=has_completions, eager=True)
            def _prev_completion(event):
                _move_vertical(event, -1)

            @bindings.add(Keys.Down, filter=has_completions, eager=True)
            def _next_completion(event):
                _move_vertical(event, 1)

            @bindings.add(" ", filter=has_completions, eager=True)
            def _accept_completion_with_space(event):
                buf = event.current_buffer
                state = buf.complete_state
                completion = state.current_completion if state is not None else None
                if completion is not None:
                    buf.apply_completion(completion)
                buf.cancel_completion()
                buf.insert_text(" ")

            @bindings.add("escape", filter=has_completions, eager=True)
            def _cancel_completion_esc(event):
                event.current_buffer.cancel_completion()

            @bindings.add("escape", filter=~has_completions)
            def _cancel_input_esc(event):
                buf = event.current_buffer
                if buf.text or code_buffer or vm.compiling:
                    event.app.exit(exception=KeyboardInterrupt)

            @bindings.add("c-g", eager=True)
            def _edit_input_in_external_editor(event):
                """Edit the current draft externally and return it to the prompt buffer."""
                import os
                import shlex
                import shutil
                import subprocess
                from pathlib import Path
                from datetime import datetime

                buf = event.current_buffer
                original_text = buf.text
                try:
                    import ai
                    tmp_dir = ai._runtime_config_path(vm) / "tmp"
                except Exception as exc:
                    print(f"\n[editor] Cannot locate peforth tmp directory: {exc}")
                    return

                editor_spec = (os.environ.get("PEFORTH_EDITOR") or os.environ.get("VISUAL") or os.environ.get("EDITOR") or "").strip()
                editor_args = None
                if editor_spec:
                    try:
                        editor_args = shlex.split(editor_spec, posix=(os.name != "nt"))
                        if not editor_args:
                            raise ValueError("editor command is empty")
                        executable = editor_args[0]
                        resolved = shutil.which(executable)
                        if resolved:
                            editor_args[0] = resolved
                        elif not Path(os.path.expandvars(os.path.expanduser(executable))).is_file():
                            raise FileNotFoundError(f"editor executable not found: {executable}")
                        else:
                            editor_args[0] = os.path.expandvars(os.path.expanduser(executable))
                    except Exception as exc:
                        print(f"\n[editor] Invalid editor setting: {exc}")
                        return
                elif os.name != "nt":
                    print("\n[editor] No editor configured. Set PEFORTH_EDITOR (or VISUAL/EDITOR), then press Ctrl+G again.")
                    return

                try:
                    tmp_dir.mkdir(parents=True, exist_ok=True)
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                    draft_path = tmp_dir / f"editor-input-{stamp}.txt"
                    # Exclusive creation protects against timestamp collisions.
                    with draft_path.open("x", encoding="utf-8", newline="") as draft:
                        draft.write(original_text)
                    if editor_args is None:
                        # Use the Windows .txt association and wait on the launched process handle.
                        import ctypes
                        from ctypes import wintypes

                        class SHELLEXECUTEINFOW(ctypes.Structure):
                            _fields_ = [
                                ("cbSize", wintypes.DWORD),
                                ("fMask", ctypes.c_ulong),
                                ("hwnd", wintypes.HWND),
                                ("lpVerb", wintypes.LPCWSTR),
                                ("lpFile", wintypes.LPCWSTR),
                                ("lpParameters", wintypes.LPCWSTR),
                                ("lpDirectory", wintypes.LPCWSTR),
                                ("nShow", ctypes.c_int),
                                ("hInstApp", wintypes.HINSTANCE),
                                ("lpIDList", ctypes.c_void_p),
                                ("lpClass", wintypes.LPCWSTR),
                                ("hkeyClass", wintypes.HKEY),
                                ("dwHotKey", wintypes.DWORD),
                                ("hIconOrMonitor", wintypes.HANDLE),
                                ("hProcess", wintypes.HANDLE),
                            ]

                        SEE_MASK_NOCLOSEPROCESS = 0x00000040
                        SW_SHOWNORMAL = 1
                        info = SHELLEXECUTEINFOW()
                        info.cbSize = ctypes.sizeof(info)
                        info.fMask = SEE_MASK_NOCLOSEPROCESS
                        info.lpVerb = "open"
                        info.lpFile = str(draft_path)
                        info.nShow = SW_SHOWNORMAL
                        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
                        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
                        shell32.ShellExecuteExW.restype = wintypes.BOOL
                        if not shell32.ShellExecuteExW(ctypes.byref(info)):
                            raise ctypes.WinError(ctypes.get_last_error())
                        if info.hProcess:
                            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                            try:
                                wait_result = kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
                                # If the shell handed the file to an already-running editor via DDE,
                                # the returned shell/launcher handle may finish before the editor does.
                                # In that case, wait until this exact draft file is saved before reading it.
                                if wait_result != 0:
                                    raise ctypes.WinError(ctypes.get_last_error())
                            finally:
                                kernel32.CloseHandle(info.hProcess)
                        # ShellExecuteEx can return after forwarding the file to an existing GUI editor.
                        # Wait for a stable file snapshot so Notepad++ DDE/reuse does not race read-back.
                        import time
                        previous = None
                        stable_checks = 0
                        while stable_checks < 3:
                            stat = draft_path.stat()
                            current = (stat.st_size, stat.st_mtime_ns)
                            if current == previous:
                                stable_checks += 1
                            else:
                                previous = current
                                stable_checks = 0
                            time.sleep(0.5)
                        result = subprocess.CompletedProcess(["ShellExecuteExW", str(draft_path)], 0)
                    else:
                        editor_args.append(str(draft_path))
                        with event.app.patch_stdout():
                            result = subprocess.run(editor_args, check=False)
                    if result.returncode != 0:
                        print(f"\n[editor] Editor exited with status {result.returncode}; input was left unchanged.")
                        return
                    edited_text = draft_path.read_text(encoding="utf-8")
                    # Do not submit: replace the active draft and put the cursor at its end.
                    buf.text = edited_text
                    buf.cursor_position = len(edited_text)
                except FileExistsError:
                    print("\n[editor] Timestamp filename collision; input was left unchanged. Try Ctrl+G again.")
                except KeyboardInterrupt:
                    print("\n[editor] Editing cancelled; input was left unchanged.")
                except Exception as exc:
                    print(f"\n[editor] Could not edit/read the draft: {exc}")

            @bindings.add("backspace", filter=has_completions, eager=True)
            def _backspace_completion(event):
                buf = event.current_buffer
                buf.cancel_completion()
                buf.delete_before_cursor()

            @bindings.add(Keys.Delete, filter=has_completions, eager=True)
            def _delete_without_completion(event):
                buf = event.current_buffer
                buf.cancel_completion()
                buf.delete()

            @bindings.add(Keys.Any, filter=has_completions)
            def _type_without_completion(event):
                if event.data == " ":
                    _accept_completion_with_space(event)
                    return
                buf = event.current_buffer
                buf.cancel_completion()
                if event.data and event.data.isprintable():
                    buf.insert_text(event.data)

            pt_session = PromptSession(
                multiline=True,
                key_bindings=bindings,
                completer=completer,
                complete_while_typing=False,
                complete_style=CompleteStyle.MULTI_COLUMN,
                style=repl_style,
                prompt_continuation=lambda width, line_number, is_soft_wrap: (
                    "  " if vm.host.get("repl_mode", "chat") == "chat" else "... "
                ),
            )


        except Exception:
            pt_session = None


    CHAT_COLON_FACADES = frozenset({
        "ai:", "AI:", "aside:", "subagent:",
        "herdr:", "outlook:",
    })

    try:
        while True:
            is_continuing = bool(code_buffer) or vm.compiling
            if not is_continuing:
                vm.host.pop("pre_trust_next_ai_task", None)
            mode = vm.host.get("repl_mode", "chat")
            if is_continuing:
                prompt_str = "... "
            elif mode == "chat":
                prompt_str = "chat> "
            else:
                prompt_str = "> "

            try:
                if pt_session:
                    text = pt_session.prompt(prompt_str)
                else:
                    text = input(prompt_str if sys.stdin.isatty() else "")
            except EOFError:
                break
            except KeyboardInterrupt:
                print("\n<interrupted>")
                code_buffer.clear()
                if vm.compiling:
                    vm._discard()
                continue

            clean_text = text.replace("\r\n", "\n").replace("\r", "\n").rstrip()
            if not clean_text and not is_continuing:
                continue

            # Check if we are accumulating a host code block
            if code_buffer:
                code_buffer.append(clean_text)
                combined = "\n".join(code_buffer)
                if vm.host_boundary(combined) is not None:
                    code_buffer.clear()
                    clean_text = combined
                else:
                    continue
            elif re.match(r"^\s*code\b", clean_text):
                if vm.host_boundary(clean_text) is None:
                    code_buffer.append(clean_text)
                    continue

            try:
                import ai
                monitor_ctx = ai.TaskInterruptMonitor(vm)
            except Exception:
                import contextlib
                monitor_ctx = contextlib.nullcontext()

            try:
                with monitor_ctx:
                    if mode == "chat" and not is_continuing:
                        if clean_text in ("chat", "/chat"):
                            task = vm.dictate("chat")
                        elif clean_text.startswith("/"):
                            task = vm.dictate(clean_text[1:])
                        else:
                            first_token = clean_text.split(None, 1)[0]
                            colon_facades = CHAT_COLON_FACADES | set(vm.host.get("ai_alias_words") or ())
                            if first_token in colon_facades and first_token in vm.words:
                                task = vm.dictate(clean_text)
                            else:
                                switch_match = re.match(r"^\s*(?:(?:你?把\s*AI\s*)?(?:切換(?:到|至)?|換成|改成)|switch\s+to|change\s+to)\s+(.+)$", clean_text, re.I)
                                if switch_match:
                                    target_spec = switch_match.group(1).strip()
                                    task = vm.dictate(f"model {target_spec}")
                                else:
                                    task = vm.dictate(f"ai: {clean_text}")
                    else:
                        task = vm.dictate(clean_text)
                if vm.host.get("exit_requested"):
                    break
                if task.status == "paused":
                    if task not in paused_tasks:
                        paused_tasks.append(task)
                    if not vm.host.get("pending_ai_task"):
                        print("Task paused. Type 'resume' to continue.")
            except KeyboardInterrupt:
                print("\n<interrupted>")
                code_buffer.clear()
                if vm.compiling:
                    vm._discard()
                continue
            except Exception as error:
                print(f"{type(error).__name__}: {error}")
                code_buffer.clear()
                if vm.compiling:
                    vm._discard()
            if (
                exit_when_unpaused
                and not code_buffer
                and not vm.compiling
                and not paused_tasks
                and not vm.host.get("pending_ai_task")
            ):
                break
    except KeyboardInterrupt:
        print()
    finally:
        for t in list(paused_tasks):
            if t.status in ("ready", "paused"):
                t.cancel()
        _print_exit = vm.host.get("print_exit_session_id")
        if callable(_print_exit):
            _print_exit(vm)
    end-code
    last :: safe=True
    // ( -- ) Start interactive peforth REPL loop.
    /// Run interactive prompt loop in chat mode (chat>) or Forth mode (>) until bye or EOF.

code ?cli
    import os
    import sys

    if vm.host.get("headless", False):
        return

    args = list(vm.host.get("argv", []))

    def _print_cli_help(file=None):
        print("""Usage: f [-h] [-i] [-l, --load <path>]... [-e <Forth tokens...>]

Run peforth Forth source or start the interactive REPL.

Options:
  -h, --help         Show this help message and exit
  -i, --interactive  Enter the REPL after executing source
  -l, --load <path>  Include a Forth source file (may be repeated; before -e)
  -e <tokens...>     Execute all remaining command-line tokens as one TIB,
                     joined with one space between tokens
                     Examples:
                       f -e run-monitor
                       f -e ai: Tell me a joke.
                       f -e ai-use local_... aside: Why is that funny?

When -e runs an AI turn, stderr prints SESSION_ID=<id> for mainstream turns
(local_<id> or remote sess_<id>), ASIDE_FROM=<id> and ASIDE_ID=aside_<id>
for aside turns, or FORK_FROM=<id> and FORK_ID=fork_<id> for forked branches.

With no source argument, the REPL starts. Loaded files run in order before -e.
Put -i before -e when you want to continue interactively; all tokens after -e
belong to that Forth input.""", file=file)

    if not args:
        yield from vm.call(vm.tick("repl"))
        return

    interactive = False
    source = None
    load_files = []
    index = 0

    while index < len(args):
        arg = args[index]
        if arg in ("-h", "--help"):
            _print_cli_help()
            return
        if arg in ("-i", "--interactive"):
            interactive = True
            index += 1
            continue
        if arg in ("-l", "--load"):
            if index + 1 >= len(args) or not args[index + 1] or args[index + 1].startswith("-"):
                print(f"Error: {arg} requires a source file path.", file=sys.stderr)
                _print_cli_help(sys.stderr)
                sys.exit(2)
            load_files.append(args[index + 1])
            index += 2
            continue
        if arg in ("-e", "--execute"):
            source = " ".join(args[index + 1:])
            if not source:
                print("Error: -e requires Forth input.", file=sys.stderr)
                _print_cli_help(sys.stderr)
                sys.exit(2)
            index = len(args)
            break
        if arg.startswith("-"):
            print(f"Unknown option: {arg}", file=sys.stderr)
            _print_cli_help(sys.stderr)
            sys.exit(2)
        print(f"Unexpected argument: {arg}", file=sys.stderr)
        _print_cli_help(sys.stderr)
        sys.exit(2)

    vm.host.pop("ai_last_turn_session_id", None)
    vm.host.pop("ai_last_aside_from", None)
    vm.host.pop("ai_last_fork_from", None)
    vm.host.pop("ai_last_fork_created", None)

    def _is_interactive_stdin():
        if sys.stdin is None or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
            return False
        if os.name == "nt":
            try:
                fd = sys.stdin.fileno()
            except Exception:
                return True
            try:
                import ctypes
                import msvcrt
                handle = msvcrt.get_osfhandle(fd)
                mode = ctypes.c_uint32()
                return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
            except Exception:
                return False
        return True

    def _cancel_paused_task(task):
        paused_tasks = vm.host.get("paused_tasks")
        if isinstance(paused_tasks, list) and task in paused_tasks:
            paused_tasks.remove(task)
        if vm.host.get("pending_ai_task") is task:
            vm.host["pending_ai_task"] = None
            vm.host.pop("pending_ai_pause", None)
        trusted = vm.host.get("trusted_ai_tasks")
        if trusted and task in trusted:
            trusted.discard(task)
        if task.status in ("ready", "paused"):
            task.cancel()

    entered_repl = False

    def _run_cli_source(code_text, *, label=None):
        nonlocal entered_repl
        try:
            import ai
            monitor_ctx = ai.TaskInterruptMonitor(vm)
        except Exception:
            import contextlib
            monitor_ctx = contextlib.nullcontext()
        try:
            with monitor_ctx:
                task = vm.dictate(code_text)
        except KeyboardInterrupt:
            print("\n<interrupted>", file=sys.stderr)
            sys.exit(130)
        except Exception as err:
            if label:
                print(f"Error loading {label}: {err}", file=sys.stderr)
            else:
                print(f"Error: {err}", file=sys.stderr)
            sys.exit(1)

        if task.status == "paused":
            paused_tasks = vm.host.setdefault("paused_tasks", [])
            if task not in paused_tasks:
                paused_tasks.append(task)
            if _is_interactive_stdin():
                if not vm.host.get("pending_ai_task"):
                    print("Task paused. Type 'resume' to continue.")
                vm.host["repl_suppress_greeting"] = True
                vm.host["repl_exit_when_unpaused"] = not interactive
                if interactive:
                    entered_repl = True
                yield from vm.call(vm.tick("repl"))
            else:
                _cancel_paused_task(task)
                print(
                    "Error: Task paused for interactive approval or review in non-interactive -e mode. "
                    "Run in an interactive terminal to approve.",
                    file=sys.stderr,
                )
                sys.exit(1)

    for path in load_files:
        if not os.path.isfile(path):
            print(f"Forth source file not found: {path}", file=sys.stderr)
            sys.exit(2)
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as err:
            print(f"Error loading {path}: {err}", file=sys.stderr)
            sys.exit(1)
        yield from _run_cli_source(content, label=path)

    if source is not None:
        yield from _run_cli_source(source)
        if not interactive or vm.host.get("exit_requested"):
            _print_exit = vm.host.get("print_exit_session_id")
            if callable(_print_exit):
                _print_exit(vm)
        if interactive and not entered_repl and not vm.host.get("exit_requested"):
            yield from vm.call(vm.tick("repl"))
        return

    if (interactive or not load_files) and not entered_repl and not vm.host.get("exit_requested"):
        yield from vm.call(vm.tick("repl"))
    end-code
    last :: safe=True
    // ( -- ) Dispatch command-line arguments or start interactive REPL.
    /// Parses vm.host['argv'] for -h, -i, -l, -e, and starts REPL if requested.

