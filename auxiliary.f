\ auxiliary.f - Auxiliary words and system utilities for peforth
\ peforth 2.1.0


\ =====================================================================
\ 1. Terminal Utilities
\ =====================================================================

code cls
    print('\033[2J\033[3J\033[H')
    end-code
    last :: safe=True
    // ( -- ) Clear terminal screen, scrollback buffer, and move cursor to top-left.

code stringify
    import json
    val = vm.pop()
    try:
        vm.push(json.dumps(val, indent=2, ensure_ascii=False))
    except Exception:
        vm.push(str(val))
    end-code
    last :: safe=True
    // ( object -- pretty-string ) Convert a Python or JSON object to indented string.

code json>
    import json
    raw = vm.pop()
    if not isinstance(raw, str):
        raise KernelError("json> expects a JSON string on TOS.")
    try:
        vm.push(json.loads(raw))
    except Exception as exc:
        raise KernelError(f"json>: invalid JSON string: {exc}") from exc
    end-code
    last :: safe=True
    // ( json-str -- obj ) Parse a JSON string into a Python dict/list/value on TOS.

code clipboard!
    import os
    import time
    import shutil
    import subprocess

    val = vm.pop()
    text = val if isinstance(val, str) else str(val)
    vm.host["__clipboard_buffer__"] = text

    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.EmptyClipboard.argtypes = []
        user32.EmptyClipboard.restype = wintypes.BOOL
        user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        user32.SetClipboardData.restype = wintypes.HANDLE
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = wintypes.BOOL

        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = wintypes.LPVOID
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.restype = wintypes.BOOL

        opened = False
        for _ in range(10):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.02)
        if not opened:
            raise KernelError("clipboard! failed: clipboard is locked by another process.")

        try:
            user32.EmptyClipboard()
            encoded = text.encode("utf-16le") + b"\x00\x00"
            h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(encoded))
            if not h_mem:
                raise KernelError("clipboard! failed: GlobalAlloc error.")
            ptr = kernel32.GlobalLock(h_mem)
            if not ptr:
                raise KernelError("clipboard! failed: GlobalLock error.")
            ctypes.memmove(ptr, encoded, len(encoded))
            kernel32.GlobalUnlock(h_mem)
            if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
                raise KernelError("clipboard! failed: SetClipboardData error.")
        finally:
            user32.CloseClipboard()
    elif shutil.which("clip.exe"):
        try:
            subprocess.run([shutil.which("clip.exe")], input=text.encode("utf-16le"), check=True)
        except Exception:
            pass
    elif shutil.which("pbcopy"):
        try:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        except Exception:
            pass
    elif shutil.which("wl-copy"):
        try:
            subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=True)
        except Exception:
            pass
    elif shutil.which("xclip"):
        try:
            subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=True)
        except Exception:
            pass
    end-code
    last :: safe=True
    // ( object|string -- ) Store TOS into system clipboard with full Unicode/Emoji support.
    /// Converts non-string objects to str automatically. Preserves full UTF-16 / Unicode without CP950 limits.
    /// Example: s" Hello world" clipboard!

code clipboard@
    import os
    import time
    import shutil
    import subprocess

    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        CF_UNICODETEXT = 13
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = wintypes.BOOL

        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = wintypes.LPVOID
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.restype = wintypes.BOOL

        opened = False
        for _ in range(10):
            if user32.OpenClipboard(None):
                opened = True
                break
            time.sleep(0.02)
        if not opened:
            vm.push(vm.host.get("__clipboard_buffer__", ""))
            return

        try:
            h_mem = user32.GetClipboardData(CF_UNICODETEXT)
            if not h_mem:
                vm.push(vm.host.get("__clipboard_buffer__", ""))
                return
            ptr = kernel32.GlobalLock(h_mem)
            if not ptr:
                vm.push(vm.host.get("__clipboard_buffer__", ""))
                return
            try:
                vm.push(ctypes.wstring_at(ptr))
            finally:
                kernel32.GlobalUnlock(h_mem)
        finally:
            user32.CloseClipboard()
    elif shutil.which("pbpaste"):
        try:
            vm.push(subprocess.check_output(["pbpaste"]).decode("utf-8", errors="replace"))
        except Exception:
            vm.push(vm.host.get("__clipboard_buffer__", ""))
    elif shutil.which("wl-paste"):
        try:
            vm.push(subprocess.check_output(["wl-paste"]).decode("utf-8", errors="replace"))
        except Exception:
            vm.push(vm.host.get("__clipboard_buffer__", ""))
    elif shutil.which("xclip"):
        try:
            vm.push(subprocess.check_output(["xclip", "-selection", "clipboard", "-o"]).decode("utf-8", errors="replace"))
        except Exception:
            vm.push(vm.host.get("__clipboard_buffer__", ""))
    else:
        vm.push(vm.host.get("__clipboard_buffer__", ""))
    end-code
    last :: safe=True
    // ( -- string ) Fetch text from system clipboard onto data stack.
    /// Returns clipboard text with full Unicode support, or empty string if clipboard is empty.
    /// Example: clipboard@ . cr

\ =====================================================================
\ 2. Audio Chimes & Notifications
\ =====================================================================

code (play-notes)
    import subprocess
    import shutil
    import os
    notes = vm.pop()
    if not isinstance(notes, list):
        raise KernelError("(play-notes) expects a list of [freq, duration_ms] pairs")
    ps = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh.exe") or shutil.which("pwsh")
    if ps:
        script = "; ".join([f"[Console]::Beep({f}, {d}); Start-Sleep -Milliseconds 25" for f, d in notes])
        try:
            kwargs = {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if os.name == "nt":
                kwargs["creationflags"] = 0x08000000 # CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True   # Detach from controlling terminal in POSIX/WSL
            subprocess.Popen([ps, "-NoProfile", "-NonInteractive", "-Command", script], **kwargs)
        except Exception:
            pass
    end-code
    last :: safe=True
    // ( notes-list -- ) Asynchronously play notes via PowerShell Console::Beep.

: nokia ( -- )
    py> [[659,120],[587,120],[370,240],[415,240]] (play-notes)
    ;
    last :: safe=True
    // ( -- ) Play the gentle first Nokia Tune phrase (4 notes) asynchronously.

: nokia2 ( -- )
    py> [[494,120],[440,120],[277,240],[330,240],[440,880]] (play-notes)
    ;
    last :: safe=True
    // ( -- ) Play the gentle final Nokia Tune phrase (5 notes, long finish) asynchronously.

: nokia-full ( -- )
    py> [[659,120],[587,120],[370,240],[415,240],[554,120],[494,120],[294,240],[330,240],[494,120],[440,120],[277,240],[330,240],[440,880]] (play-notes)
    ;
    last :: safe=True
    // ( -- ) Play the complete gentle Nokia Tune (13 notes) asynchronously.

code remind
    import base64
    import os
    import shutil
    import subprocess

    message = vm.input.rest().strip()
    seconds = vm.pop()
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TypeError("remind expects seconds on the data stack")
    seconds = max(0, int(seconds))

    try:
        powershell = (
            shutil.which("powershell.exe")
            or shutil.which("powershell")
            or shutil.which("pwsh.exe")
            or shutil.which("pwsh")
        )
        if powershell and message:
            message_b64 = base64.b64encode(message.encode("utf-8")).decode("ascii")
            sound_script = (
                "$notes=@(@(659,120),@(587,120),@(370,240),@(415,240),@(554,120),@(494,120),@(294,240),@(330,240),@(494,120),@(440,120),@(277,240),@(330,240),@(440,880)); "
                "foreach($n in $notes){[Console]::Beep([int]$n[0],[int]$n[1]); Start-Sleep -Milliseconds 25}"
            )
            sound_encoded = base64.b64encode(sound_script.encode("utf-16le")).decode("ascii")
            ps_script = (
                f"Start-Sleep -Seconds {seconds}; "
                "$exe=(Get-Process -Id $PID).Path; "
                f"$sound='{sound_encoded}'; "
                "Start-Process -FilePath $exe -ArgumentList @('-NoLogo','-NoProfile','-NonInteractive','-WindowStyle','Hidden','-EncodedCommand',$sound) -WindowStyle Hidden; "
                f"$m=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{message_b64}')); "
                "Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class ReminderNative { [DllImport(\"user32.dll\", CharSet=CharSet.Unicode)] public static extern int MessageBoxW(IntPtr hWnd, string text, string caption, uint type); }'; "
                "[void][ReminderNative]::MessageBoxW([IntPtr]::Zero, $m, '提醒', [uint32](0x00040000 -bor 0x00010000 -bor 0x00000040))"
            )
            encoded_command = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            kwargs = {
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "close_fds": True,
            }
            if os.name == "nt":
                kwargs["creationflags"] = 0x08000000 # CREATE_NO_WINDOW
            else:
                kwargs["start_new_session"] = True
            subprocess.Popen(
                [powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-STA", "-WindowStyle", "Hidden", "-EncodedCommand", encoded_command],
                **kwargs,
            )
    except Exception:
        pass
    end-code
    last :: safe=True
    // ( seconds <message> -- ) Fire-and-forget timer that rings Nokia Tune and pops up a topmost MessageBox.
    /// Non-blocking countdown timer. Launches a detached background PowerShell process
    /// that sleeps for the specified seconds, then concurrently triggers a Win32 TopMost
    /// MessageBox and plays the complete Nokia Tune.

\ =====================================================================
\ 3. Diagnostics & System Tools
\ =====================================================================

code run-monitor
    import os
    import subprocess
    import sys
    from pathlib import Path

    base = Path(vm.host.get("__file__dir__", "."))
    monitor = base / "tools" / "peforth_logging_monitor.py"
    if not monitor.is_file():
        monitor = Path(sys.prefix).parent / "tools" / "peforth_logging_monitor.py"
    if not monitor.is_file():
        raise RuntimeError(f"Monitor script not found: {monitor}")

    env = os.environ.copy()
    subprocess.run([sys.executable, str(monitor)], env=env, check=False)
    end-code
    last :: safe=True
    // ( -- ) Run the peforth diagnostic logging monitor in the foreground.
    /// Uses the current Python VENV and configured SQLite diagnostics database.
    /// Press Ctrl-C to stop the monitor and return to Forth.

\ =====================================================================
\ 4. Python Object Inspection & Key Utilities
\ =====================================================================

code dir
    obj = vm.pop()
    vm.push([name for name in dir(obj) if not name.startswith("_") and not name.endswith("_")])
    end-code
    last :: safe=True
    // ( object -- names ) List public member names.
    /// Filters names beginning or ending with an underscore.

code _dir_
    vm.push(dir(vm.pop()))
    end-code
    last :: safe=True
    // ( object -- names ) Return Python's complete dir() result.
    /// Includes private and special names.

code dict>keys
    vm.push(list(vm.pop().keys()))
    end-code
    last :: safe=True
    // ( dict -- keys ) Return dictionary keys as a list.
    /// The result is a list, not a dict_keys view.

code keys
    obj = vm.pop()
    if isinstance(obj, dict):
        vm.push(list(obj.keys()))
    else:
        vm.push([name for name in dir(obj) if not name.startswith("_") and not name.endswith("_")])
    end-code
    last :: safe=True
    // ( object -- keys ) Return dict keys or public members as a list.
    /// Both input cases return a list.

\ =====================================================================
\ 5. Multi-line Text, Comments & Command Line Echo
\ =====================================================================

code <text>
    import re
    chunks = []
    depth = 1
    boundary = re.compile(r"</text>|<text>")
    while depth:
        remaining = vm.input.remaining
        match = boundary.search(remaining)
        if match is None:
            raise KernelError("Unclosed <text>")
        chunk = vm.input.read(until=boundary)
        tag = remaining[len(chunk):match.end()]
        chunks.append(chunk)
        if tag == "<text>":
            depth += 1
            chunks.append(tag)
        else:
            depth -= 1
            if depth:
                chunks.append(tag)
    text = "".join(chunks)
    if text.startswith(" "):
        text = text[1:]
    if vm.compiling:
        vm.literal(text)
    else:
        vm.push(text)
    end-code immediate
    last :: safe=True
    // ( <text> -- string ) Read a possibly nested text block.
    /// Inner <text> tags are retained.

code </text>
    end-code immediate
    last :: safe=True
    // ( -- ) Closing delimiter consumed by <text>.

code <comment>
    import re
    depth = 1
    boundary = re.compile(r"<comment>|</comment>")
    while depth:
        remaining = vm.input.remaining
        match = boundary.search(remaining)
        if match is None:
            raise KernelError("Unclosed <comment>")
        vm.input.read(until=boundary)
        tag = remaining[match.start():match.end()]
        if tag == "<comment>":
            depth += 1
        else:
            depth -= 1
    end-code immediate
    last :: safe=True
    // ( <comment> -- ) Skip a possibly nested comment block.

code </comment>
    end-code immediate
    last :: safe=True
    // ( -- ) Closing delimiter consumed by <comment>.

code -->
    value = vm.pop()
    source = vm.input.tib
    line_start = source.rfind("\n", 0, vm.input.itib) + 1
    command = source[line_start:vm.input.itib].strip()
    print(f"{command} {value} ({type(value)})")
    end-code
    last :: safe=True
    // ( result -- ) Print command line, and result.
    /// Includes the Python type.

code ==>
    value = vm.pop()
    source = vm.input.tib
    line_start = source.rfind("\n", 0, vm.input.itib) + 1
    command = source[line_start:vm.input.itib].strip()
    print(f"\n{command} {value} ({type(value)})")
    end-code
    last :: safe=True
    // ( result -- ) Print a blank line, command line, and result.
    /// Includes the Python type.

\ =====================================================================
\ 6. Debugging & Small Primitives
\ =====================================================================

code (space)
    vm.push(" ")
    end-code
    last :: safe=True
    // ( -- string ) Push one space.

code (')
    name = vm.pop()
    word = vm.tick(name) if isinstance(name, str) else None
    if word is None:
        raise KernelError(f"Unknown word: {name}")
    vm.push(word)
    end-code
    last :: safe=True
    // ( name -- word ) Look up the word named by the string on TOS.
    /// Unlike tick, it takes the name from the stack.

code sleep
    import time
    milliseconds = vm.pop()
    if isinstance(milliseconds, bool) or not isinstance(milliseconds, int):
        raise KernelError("sleep expects an integer number of milliseconds")
    if milliseconds < 0:
        raise KernelError("sleep milliseconds must be non-negative")
    time.sleep(milliseconds / 1000)
    end-code
    last :: safe=True
    // ( milliseconds -- ) Suspend the current Forth task for the given number of milliseconds.

code *debug*
    breakpoint()
    end-code
    last :: safe=False
    // ( -- ) Enter Python interactive breakpoint debugger.
    /// Call Python's built-in breakpoint() to inspect VM state.

\ =====================================================================
\ 7. Interpretation-Time Flow Control
\ =====================================================================

code (itib@)
    vm.push(vm.input.itib)
    end-code
    last :: safe=True
    // ( -- offset ) Return current TIB reading offset.

code (itib!)
    offset = vm.pop()
    if not isinstance(offset, int) or isinstance(offset, bool) or not 0 <= offset <= len(vm.input.tib):
        raise KernelError("Invalid TIB input offset")
    vm.input.itib = offset
    end-code
    last :: safe=True
    // ( offset -- ) Set current TIB reading offset.

code (interpret-only)
    if vm.compiling:
        raise KernelError("This flow-control word can only be used while interpreting")
    end-code
    last :: safe=True
    // ( -- ) Raise KernelError if currently compiling.

code (skip-conditional)
    stop_at_else = bool(vm.pop())
    vm.tstack.append(1)
    try:
        while True:
            token = vm.input.read()
            if token is None:
                end = "[else] or [then]" if stop_at_else else "[then]"
                raise KernelError(f"Unmatched conditional; expected {end}")
            if token in ('s"', "s'", "s`", "s|", "s^", "s/", '."', ".'", ".`", ".|", ".^", "./"):
                quoted = vm.tick(token)
                delim = quoted.body[0] if hasattr(quoted, "body") and quoted.body else token[1]
                remaining = vm.input.remaining
                idx = 0
                while idx < len(remaining):
                    ch = remaining[idx]
                    if ch == "\\" and idx + 1 < len(remaining) and remaining[idx + 1] in (delim, "\\"):
                        idx += 2
                        continue
                    if ch == delim:
                        vm.input.consume(idx + 1)
                        break
                    idx += 1
                else:
                    raise KernelError(f"Unmatched conditional string; expected {delim!r}")
                continue
            if token == "(":
                vm.input.read(until=")")
                continue
            if token in ("\\", "//", "///"):
                if "\n" in vm.input.remaining:
                    vm.input.read(until="\n")
                else:
                    vm.input.rest()
                continue
            if token == "[if]":
                vm.tstack[-1] += 1
            elif token == "[then]":
                vm.tstack[-1] -= 1
                if vm.tstack[-1] == 0:
                    return
            elif token == "[else]" and stop_at_else and vm.tstack[-1] == 1:
                return
    finally:
        vm.tstack.pop()
    end-code
    last :: safe=True
    // ( stop-at-else? -- ) Skip conditional branch until matching [else] or [then].

code [if]
    if not vm.pop():
        vm.push(True)
        yield from vm.call(vm.tick("(skip-conditional)"))
    end-code immediate
    last :: safe=True
    // ( flag -- ) Interpret the true arm; skip to matching [else] or [then] when false.

code [else]
    vm.push(False)
    yield from vm.call(vm.tick("(skip-conditional)"))
    end-code immediate
    last :: safe=True
    // ( -- ) Skip to matching [then].

: [then]
    ; immediate
    last :: safe=True
    // ( -- ) End a bracketed conditional group.

: [begin]
    (interpret-only) (itib@) >t
    ; immediate
    last :: safe=True
    // ( -- ) Save current TIB offset as start of an interpretation-time loop.

: [again]
    (interpret-only) t@ (itib!)
    ; immediate
    last :: safe=True
    // ( -- ) Repeat the current [begin] loop unconditionally.

: [until]
    (interpret-only)
    if t> drop else t@ (itib!) then
    ; immediate
    last :: safe=True
    // ( flag -- ) Repeat the current [begin] loop while flag is false.

: [for]
    (interpret-only) (itib@) >t >t
    ; immediate
    // ( count -- ) Start an interpretation-time counted loop; [next] checks after each pass.
    last :: safe=True

: [next]
    (interpret-only)
    t> 1- dup >t 0 >
    if
    t> t> dup (itib!) >t >t
    else
    t> t> drop drop
    then
    ; immediate
    last :: safe=True
    // ( -- ) Decrement loop counter; rewind to [for] body if > 0.

\ =====================================================================
\ 8. Interactive Shell & Sudo Commands
\ =====================================================================

code (pwsh)
    import os
    import shutil

    command_line = vm.pop()
    if not isinstance(command_line, str):
        vm.push({
            "exit_code": None,
            "output": "",
            "truncated": False,
            "error": "(pwsh) expects a command line string.",
        })
        return

    if not command_line.strip():
        vm.push({
            "exit_code": 2,
            "output": "",
            "truncated": False,
            "error": "empty command line",
        })
        return

    pwsh_path = shutil.which("pwsh") or shutil.which("pwsh.exe") or shutil.which("powershell.exe") or "powershell"

    # Force redirected PowerShell/native output to UTF-8. Base64-encode command
    # as UTF-16LE so non-ASCII text survives Windows argv handling.
    import base64
    encoded_command = base64.b64encode(command_line.encode("utf-16le")).decode("ascii")
    utf8_prefix = "$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
    utf8_prefix += "[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false); "
    if os.name == "nt":
        utf8_prefix += "chcp 65001 > $null; "
    wrapped_command = utf8_prefix + "& ([ScriptBlock]::Create([Text.Encoding]::Unicode.GetString([Convert]::FromBase64String('" + encoded_command + "'))))"

    captured = bytearray()

    try:
        import pty
        has_pty = True
    except ImportError:
        has_pty = False

    if has_pty:
        def read_master(fd):
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                return b""

            if chunk:
                captured.extend(chunk)

            return chunk

        status = pty.spawn(
            [pwsh_path, "-NoLogo", "-Command", wrapped_command],
            master_read=read_master,
        )
        exit_code = os.waitstatus_to_exitcode(status)
    else:
        import codecs
        import subprocess
        import sys

        proc = subprocess.Popen(
            [pwsh_path, "-NoLogo", "-Command", wrapped_command],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            chunk = proc.stdout.read(1024)
            if not chunk:
                break
            text = decoder.decode(chunk)
            if text:
                sys.stdout.write(text)
                sys.stdout.flush()
            captured.extend(chunk)
        tail = decoder.decode(b"", final=True)
        if tail:
            sys.stdout.write(tail)
            sys.stdout.flush()
        proc.wait()
        exit_code = proc.returncode

    vm.push({
        "exit_code": exit_code,
        "output": captured.decode("utf-8", errors="replace"),
        "truncated": False,
    })
    end-code
    last :: safe=False
    // ( command-line -- result-dict ) Execute a command script in PowerShell.

: pwsh
    "" word (pwsh)
    ;
    last :: safe=False
    // ( <command> -- result-dict ) Run remaining TIB text in PowerShell.

code (bash)
    import os
    import shutil

    command_line = vm.pop()
    if not isinstance(command_line, str):
        vm.push({
            "exit_code": None,
            "output": "",
            "truncated": False,
            "error": "(bash) expects a command line string.",
        })
        return

    if not command_line.strip():
        vm.push({
            "exit_code": 2,
            "output": "",
            "truncated": False,
            "error": "empty command line",
        })
        return

    captured = bytearray()

    try:
        import pty
        has_pty = True
    except ImportError:
        has_pty = False

    if has_pty:
        def read_master(fd):
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                return b""

            if chunk:
                captured.extend(chunk)

            return chunk

        status = pty.spawn(
            ["bash", "-i", "-c", command_line],
            master_read=read_master,
        )
        exit_code = os.waitstatus_to_exitcode(status)
    else:
        import codecs
        import subprocess
        import sys

        bash_cmd = ["bash", "-c", command_line]
        if os.name == "nt" and not shutil.which("bash") and shutil.which("wsl"):
            bash_cmd = ["wsl", "--exec", "bash", "-c", command_line]

        proc = subprocess.Popen(
            bash_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            chunk = proc.stdout.read(1024)
            if not chunk:
                break
            text = decoder.decode(chunk)
            if text:
                sys.stdout.write(text)
                sys.stdout.flush()
            captured.extend(chunk)
        tail = decoder.decode(b"", final=True)
        if tail:
            sys.stdout.write(tail)
            sys.stdout.flush()
        proc.wait()
        exit_code = proc.returncode

    vm.push({
        "exit_code": exit_code,
        "output": captured.decode("utf-8", errors="replace"),
        "truncated": False,
    })
    end-code
    last :: safe=False
    // ( command-line -- result-dict ) Execute a command script in Bash.

: bash
    "" word (bash)
    ;
    last :: safe=False
    // ( <command> -- result-dict ) Run remaining TIB text in Bash.

code (sudo)
    import os
    import shutil

    command_line = vm.pop()
    if not isinstance(command_line, str):
        vm.push({
            "exit_code": None,
            "output": "",
            "truncated": False,
            "error": "(sudo) expects a command line string.",
        })
        return

    if not command_line.strip():
        vm.push({
            "exit_code": 2,
            "output": "",
            "truncated": False,
            "error": "empty command line",
        })
        return

    print("[sudo] Enter your password in this terminal if prompted.", flush=True)

    captured = bytearray()

    try:
        import pty
        has_pty = True
    except ImportError:
        has_pty = False

    if has_pty:
        def read_master(fd):
            try:
                chunk = os.read(fd, 1024)
            except OSError:
                return b""

            if chunk:
                captured.extend(chunk)

            return chunk

        status = pty.spawn(
            ["sudo", "--", "bash", "-c", command_line],
            master_read=read_master,
        )
        exit_code = os.waitstatus_to_exitcode(status)
    else:
        import codecs
        import subprocess
        import sys

        sudo_cmd = ["sudo", "bash", "-c", command_line]
        if os.name == "nt" and shutil.which("wsl"):
            sudo_cmd = ["wsl", "--exec", "sudo", "bash", "-c", command_line]

        proc = subprocess.Popen(
            sudo_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        while True:
            chunk = proc.stdout.read(1024)
            if not chunk:
                break
            text = decoder.decode(chunk)
            if text:
                sys.stdout.write(text)
                sys.stdout.flush()
            captured.extend(chunk)
        tail = decoder.decode(b"", final=True)
        if tail:
            sys.stdout.write(tail)
            sys.stdout.flush()
        proc.wait()
        exit_code = proc.returncode

    vm.push({
        "exit_code": exit_code,
        "output": captured.decode("utf-8", errors="replace"),
        "truncated": False,
    })
    end-code
    last :: safe=False
    // ( command-line -- result-dict ) Execute a command script with sudo in Bash.

: sudo
    "" word (sudo)
    ;
    last :: safe=False
    // ( <command> -- result-dict ) Run remaining TIB text with sudo.

\ =====================================================================
\ 9. Windows Dialogs
\ =====================================================================

code Windows-Message-Box
    import subprocess
    import json
    import shutil
    import os

    buttons = vm.pop()
    title = vm.pop()
    msg = vm.pop()
    if not all(isinstance(x, str) for x in (msg, title, buttons)):
        raise TypeError("Windows-Message-Box expects message, title, and buttons strings")
    allowed = {"OK", "OKCancel", "YesNo", "YesNoCancel", "RetryCancel", "AbortRetryIgnore"}
    if buttons not in allowed:
        raise ValueError(f"buttons must be one of: {', '.join(sorted(allowed))}")

    ps = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }; "
        f"$r = [System.Windows.Forms.MessageBox]::Show($f, {json.dumps(msg, ensure_ascii=False)}, "
        f"{json.dumps(title, ensure_ascii=False)}, "
        f"[System.Windows.Forms.MessageBoxButtons]::{buttons}, "
        "[System.Windows.Forms.MessageBoxIcon]::Question); "
        "$f.Dispose(); "
        "[Console]::Out.Write($r.ToString())"
    )
    ps_path = (
        shutil.which("pwsh.exe")
        or shutil.which("pwsh")
        or shutil.which("powershell.exe")
        or shutil.which("powershell")
    )
    if not ps_path:
        raise RuntimeError("PowerShell was not found")
    kwargs = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    r = subprocess.run([ps_path, "-NoProfile", "-NonInteractive", "-Command", ps], **kwargs)
    vm.push({"exit_code": r.returncode, "stdout": r.stdout.strip(), "stderr": r.stderr.strip()})
    end-code
    last :: safe=True
    // ( message-string title-string buttons-string -- result-dict ) Display a top-most Windows dialog with a selectable button set; stdout is the clicked button name.
    /// Buttons string options: "OK", "OKCancel", "YesNo", "YesNoCancel", "RetryCancel", "AbortRetryIgnore" (case-sensitive).
    /// Example: s" Continue?" s" Confirm" s" YesNo" Windows-Message-Box .  ( result dict; stdout is "Yes" or "No" )

\ =====================================================================
\ 10. External Notifications (LINE)
\ =====================================================================

code line-notify
    import os
    import json
    import urllib.request
    import urllib.error

    msg = vm.pop()
    if not isinstance(msg, str):
        raise TypeError("line-notify expects a message string on TOS")

    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    user_id = os.environ.get("LINE_USER_ID", "").strip()
    endpoint = "https://api.line.me/v2/bot/message/push"
    disabled = False
    try:
        import ai
        if not token or not user_id:
            ai.load_dotenv()
            token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
            user_id = os.environ.get("LINE_USER_ID", "").strip()
        cfg = ai.load_app_config(vm).get("integrations", {})
        if isinstance(cfg, dict):
            ep = str(cfg.get("line_endpoint") or "").strip()
            if ep:
                endpoint = ep
            disabled = bool(cfg.get("line_disabled"))
    except Exception:
        pass

    if not token or not user_id:
        vm.push({
            "status_code": None,
            "error": "LINE_CHANNEL_ACCESS_TOKEN and LINE_USER_ID must be set in environment or .env.",
            "response": None,
        })
        return

    payload = {
        "to": user_id,
        "messages": [{"type": "text", "text": msg}],
    }
    payload_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    if disabled:
        vm.push({
            "status_code": 200,
            "disabled": True,
            "payload": payload,
            "error": None,
            "response": "integrations.line_disabled=true: message prepared but not sent.",
        })
        return

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    req = urllib.request.Request(endpoint, data=payload_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            status = resp.status
            body_text = resp.read().decode("utf-8", errors="replace")
            try:
                resp_data = json.loads(body_text) if body_text.strip() else {}
            except Exception:
                resp_data = body_text
            vm.push({"status_code": status, "error": None, "response": resp_data})
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(err_body)
        except Exception:
            err_json = err_body
        vm.push({"status_code": e.code, "error": f"HTTPError {e.code}: {e.reason}", "response": err_json})
    except Exception as e:
        vm.push({"status_code": None, "error": f"{type(e).__name__}: {e}", "response": None})
    end-code
    last :: safe=False
    // ( message-string -- result-dict ) Push a text message to user's LINE account via LINE Messaging API.
    /// Reads LINE_CHANNEL_ACCESS_TOKEN and LINE_USER_ID from environment (.env), and integrations.line_endpoint / integrations.line_disabled from config.yaml.
    /// If integrations.line_disabled is true, prepares payload without sending (status_code=200, disabled=True).
    /// Example: s" Build completed successfully!" line-notify .

code (md)
    import os
    import sys
    import html
    import json
    import webbrowser
    from pathlib import Path

    text = vm.pop()
    if not isinstance(text, str) or not text.strip():
        print("[md] 沒有可渲染的內容。")
        return

    try:
        import ai
        tmp_dir = ai._runtime_config_path(vm) / "tmp"
    except Exception:
        fallback_name = ".chatlkk" if "chatlkk" in sys.argv[0].lower() else ".peforth"
        tmp_dir = Path.home() / fallback_name / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    md_path = tmp_dir / "rendered-output.md"
    md_path.write_text(text, encoding="utf-8")

    html_path = tmp_dir / "rendered-output.html"
    escaped_pre = html.escape(text)
    json_raw = json.dumps(text, ensure_ascii=True).replace("</", "<\\/")
    page_title = "ChatLKK Rendered Output" if "chatlkk" in sys.argv[0].lower() else "peforth Rendered Output"

    html_content = f"""<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(page_title)}</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/github-markdown-css/5.8.1/github-markdown.min.css">
<style>
  body {{ box-sizing: border-box; min-width: 200px; max-width: 980px; margin: 0 auto; padding: 45px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif; }}
  @media (prefers-color-scheme: dark) {{ body {{ background-color: #0d1117; color: #c9d1d9; }} }}
  @media (max-width: 767px) {{ body {{ padding: 15px; }} }}
  .mermaid {{ display: flex; justify-content: center; background: transparent; margin: 20px 0; }}
  .md-toolbar {{ display: flex; justify-content: flex-end; gap: 8px; margin-bottom: 12px; }}
  .md-btn {{ font-size: 12px; padding: 4px 10px; border-radius: 6px;
    border: 1px solid rgba(128, 128, 128, 0.35); background: transparent; color: inherit; cursor: pointer; opacity: 0.75; }}
  .md-btn:hover {{ opacity: 1; }}
  @media print {{ .md-toolbar {{ display: none; }} }}
</style>
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
</head>
<body class="markdown-body">
<div class="md-toolbar"><button class="md-btn" id="copy-md-btn" type="button">Copy Markdown</button></div>
<div id="content"><pre style="white-space: pre-wrap;">{escaped_pre}</pre></div>
<script>
  const RAW_MARKDOWN = {json_raw};
  document.getElementById('copy-md-btn').addEventListener('click', async function() {{
    const btn = this;
    try {{
      if (navigator.clipboard && window.isSecureContext) {{
        await navigator.clipboard.writeText(RAW_MARKDOWN);
      }} else {{
        const area = document.createElement('textarea');
        area.value = RAW_MARKDOWN; area.setAttribute('readonly', '');
        area.style.position = 'fixed'; area.style.opacity = '0';
        document.body.appendChild(area); area.select();
        const ok = document.execCommand('copy'); area.remove();
        if (!ok) throw new Error('Copy command failed');
      }}
      btn.textContent = 'Copied!';
      setTimeout(function() {{ btn.textContent = 'Copy Markdown'; }}, 1500);
    }} catch (err) {{
      btn.textContent = 'Copy failed';
      setTimeout(function() {{ btn.textContent = 'Copy Markdown'; }}, 2000);
      console.error('Markdown copy failed:', err);
    }}
  }});
  if (typeof marked !== 'undefined') {{
    document.getElementById('content').innerHTML = marked.parse(RAW_MARKDOWN);
    document.querySelectorAll('pre code.language-mermaid').forEach(function(codeBlock) {{
      var pre = codeBlock.parentNode; var div = document.createElement('div');
      div.className = 'mermaid'; div.textContent = codeBlock.textContent;
      pre.parentNode.replaceChild(div, pre);
    }});
    if (typeof mermaid !== 'undefined') {{
      var isDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      mermaid.initialize({{ startOnLoad: false, theme: isDark ? 'dark' : 'default', securityLevel: 'loose' }});
      mermaid.run();
    }}
  }}
</script>
</body>
</html>"""

    html_path.write_text(html_content, encoding="utf-8")
    try:
        if os.name == "nt":
            os.startfile(str(html_path))
        else:
            webbrowser.open(html_path.as_uri())
        print(f"[md] 已輸出 Markdown 並以預設瀏覽器開啟 HTML 預覽: {html_path}")
    except Exception as e:
        print(f"[md] 開啟瀏覽器預覽失敗: {e}")
    end-code
    last :: safe=True
    // ( text -- ) Render Markdown text string from TOS as styled HTML with Mermaid diagram support in default browser.

code md
    raw = vm.input.rest().strip()
    if raw:
        text = raw
    else:
        text = ""
        msgs = vm.host.get("ai_messages", [])
        asst_idx = None
        asst_msg = None
        asst_text = ""
        for idx in range(len(msgs) - 1, -1, -1):
            m = msgs[idx]
            if isinstance(m, dict) and m.get("role") == "assistant" and m.get("content"):
                content = m.get("content")
                if isinstance(content, str):
                    asst_text = content
                    asst_idx = idx
                    asst_msg = m
                    break
                elif isinstance(content, list):
                    parts = [p.get("text", "") for p in content if isinstance(p, dict)]
                    asst_text = "".join(parts)
                    if asst_text:
                        asst_idx = idx
                        asst_msg = m
                        break

        if asst_text and asst_idx is not None:
            user_text = ""
            user_msg = None
            for idx in range(asst_idx - 1, -1, -1):
                m = msgs[idx]
                if isinstance(m, dict) and m.get("role") == "user" and m.get("content"):
                    content = m.get("content")
                    if isinstance(content, str):
                        user_text = content
                        user_msg = m
                        break
                    elif isinstance(content, list):
                        parts = [p.get("text", "") for p in content if isinstance(p, dict)]
                        user_text = "".join(parts)
                        if user_text:
                            user_msg = m
                            break

            # Format User header with timestamp if available
            user_time = (user_msg or {}).get("timestamp")
            user_header = f"### 👋 User · {user_time}" if user_time else "### 👋 User"

            # Format Assistant header with timestamp if available
            asst_time = (asst_msg or {}).get("timestamp")
            asst_header = f"### 🪄 Assistant · {asst_time}" if asst_time else "### 🪄 Assistant"

            # Format Assistant metadata footer (Provider / Model and Token Usage)
            provider = (asst_msg or {}).get("provider")
            model = (asst_msg or {}).get("model")
            usage = (asst_msg or {}).get("usage")

            footer_lines = []
            if provider and model:
                footer_lines.append(f"- **Provider / Model:** `{provider} / {model}`")
            elif model:
                footer_lines.append(f"- **Provider / Model:** `{model}`")
            elif provider:
                footer_lines.append(f"- **Provider / Model:** `{provider}`")

            if isinstance(usage, dict):
                in_tok = usage.get("prompt_tokens", usage.get("input_tokens"))
                out_tok = usage.get("completion_tokens", usage.get("output_tokens"))
                tot_tok = usage.get("total_tokens")
                if in_tok is not None and out_tok is not None:
                    if tot_tok is None:
                        tot_tok = in_tok + out_tok
                    footer_lines.append(
                        f"- **流量:** `輸入 {int(in_tok):,} tokens · 輸出 {int(out_tok):,} tokens · 總量 {int(tot_tok):,} tokens`"
                    )
                elif tot_tok is not None:
                    footer_lines.append(f"- **流量:** `總量 {int(tot_tok):,} tokens`")

            asst_body = asst_text.strip()
            if footer_lines:
                asst_body = f"{asst_body}\n\n" + "\n".join(footer_lines)

            if user_text.strip():
                quoted_user = "\n".join(f"> {line}" for line in user_text.strip().splitlines())
                text = f"{user_header}\n\n{quoted_user}\n\n---\n\n{asst_header}\n\n{asst_body}"
            else:
                text = f"{asst_header}\n\n{asst_body}"

    if not text.strip():
        print("[md] 沒有可渲染的內容（TIB 為空且尚無 AI 回應記錄）。")
        return

    vm.push(text)
    yield from vm.call(vm.tick("(md)"))
    end-code
    last :: safe=True
    // ( <text> -- ) Read remaining TIB text (or last Q&A turn if TIB is empty) and render via (md).
