"""peforth - AI Extension Module (v2.1.0)

Implements:
- Security Guard Decorator for vm.call (Task-level approval scope)
- Tools: peforth_search_words, peforth_run_forth
- (ai) cooperative turn generator with OpenAI-compatible SSE streaming
"""

import _thread
import atexit
import contextlib
from datetime import datetime, timezone
import errno
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import platform
import queue
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from projectk import KernelError
def get_version() -> str:
    """Return the peforth version string from version.txt or package metadata."""
    version_file = Path(__file__).resolve().parent / "version.txt"
    try:
        version = version_file.read_text(encoding="utf-8").strip()
        if version:
            return version
    except OSError:
        pass
    try:
        from importlib.metadata import version as pkg_version
        return pkg_version("peforth")
    except Exception:
        return "unknown"

from session_store import (
    SCHEMA_VERSION,
    SessionStore,
    build_session_description,
    extract_first_sentence,
    extract_first_user_message_text,
    extract_item_text,
    format_description_time,
    is_complete_description,
)


_DEFAULT_MAX_TOOL_RESULT_BYTES = 65536
_DEFAULT_LOG_MAX_OUTPUT_BYTES = 65536

_ANSI_RESET = "\x1b[0m"
_ANSI_GREEN_BOLD = "\x1b[1;38;2;135;215;135m"
_ANSI_GREEN = "\x1b[38;2;135;215;135m"
_ANSI_DEEP_GREEN = "\x1b[38;2;0;100;0m"
_ANSI_DIM = "\x1b[2;37m"
_ANSI_YELLOW_BOLD = "\x1b[1;38;2;240;180;40m"
_ANSI_YELLOW = "\x1b[38;2;240;180;40m"


class TaskInterruptMonitor:
    """Monitor keyboard input during task execution so pressing standalone Esc interrupts the task."""

    def __init__(self, vm=None, *, interrupt_callback=None):
        self.vm = vm
        self._interrupt_callback = interrupt_callback or _thread.interrupt_main
        self._stop_event = threading.Event()
        self._thread = None

    def _trigger_interrupt(self):
        if self.vm is not None and hasattr(self.vm, "host"):
            self.vm.host["esc_interrupted"] = True
        self._interrupt_callback()

    def _in_interactive_prompt(self) -> bool:
        if self.vm is not None and hasattr(self.vm, "host"):
            return bool(self.vm.host.get("in_approval"))
        return False

    def process_key_stream(self, kbhit_fn, getch_fn, wait_fn=None) -> bool:
        """Inspect buffered console keys; return True and trigger interrupt if standalone Esc is pressed."""
        wait = wait_fn or self._stop_event.wait
        if not kbhit_fn():
            return False
        ch = getch_fn()
        if ch in ("\x00", "\xe0", b"\x00", b"\xe0"):
            if kbhit_fn():
                getch_fn()
            return False
        if ch in ("\x1b", b"\x1b"):
            wait(0.02)
            if kbhit_fn():
                while kbhit_fn():
                    getch_fn()
                return False
            self._trigger_interrupt()
            return True
        if ch in ("\x03", b"\x03"):
            self._trigger_interrupt()
            return True
        return False

    def _watch_windows(self):
        try:
            import msvcrt
        except ImportError:
            return
        while not self._stop_event.is_set():
            if self._in_interactive_prompt():
                self._stop_event.wait(0.025)
                continue
            try:
                if self.process_key_stream(msvcrt.kbhit, msvcrt.getwch):
                    break
            except Exception:
                break
            self._stop_event.wait(0.025)

    def _watch_posix(self):
        try:
            import select
            import termios
            import tty
            fd = sys.stdin.fileno()
            orig_attrs = termios.tcgetattr(fd)
        except Exception:
            return

        cbreak_active = False

        def _enable_cbreak():
            nonlocal cbreak_active
            if not cbreak_active:
                try:
                    tty.setcbreak(fd, termios.TCSANOW)
                    cbreak_active = True
                except Exception:
                    pass

        def _restore_attrs():
            nonlocal cbreak_active
            if cbreak_active:
                try:
                    termios.tcsetattr(fd, termios.TCSANOW, orig_attrs)
                except Exception:
                    pass
                cbreak_active = False

        def _kbhit():
            r, _, _ = select.select([fd], [], [], 0)
            return bool(r)

        def _getch():
            return os.read(fd, 1)

        try:
            _enable_cbreak()
            while not self._stop_event.is_set():
                if self._in_interactive_prompt():
                    _restore_attrs()
                    self._stop_event.wait(0.025)
                    continue
                _enable_cbreak()
                try:
                    if self.process_key_stream(_kbhit, _getch):
                        break
                except Exception:
                    break
                self._stop_event.wait(0.025)
        finally:
            _restore_attrs()

    def __enter__(self):
        if self.vm is not None and hasattr(self.vm, "host"):
            self.vm.host.pop("esc_interrupted", None)
        if sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
            target = self._watch_windows if os.name == "nt" else self._watch_posix
            self._thread = threading.Thread(target=target, name="peforth-esc-monitor", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=0.1)
        return False


def _urlopen_interruptible(req, timeout=60):
    """Open URL with 50ms main-thread signal checks on interactive TTY so Esc / Ctrl+C wake immediately."""
    if not (sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty()):
        return urllib.request.urlopen(req, timeout=timeout)
    result = []
    error = []
    done = threading.Event()

    def _worker():
        try:
            result.append(urllib.request.urlopen(req, timeout=timeout))
        except BaseException as exc:
            error.append(exc)
        finally:
            done.set()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    try:
        while not done.wait(timeout=0.05):
            pass
    except BaseException:
        if result:
            try:
                result[0].close()
            except Exception:
                pass
        raise
    if error:
        raise error[0]
    return result[0]


_TRANSIENT_HTTP_STATUS_CODES = frozenset({502, 503, 504})
_TRANSIENT_NETWORK_RETRY_DELAYS = (1.0, 2.0)
_TRANSIENT_WINERRORS = frozenset({10053, 10054, 10060})
_TRANSIENT_ERRNOS = frozenset(
    code
    for code in (
        getattr(errno, "ECONNRESET", None),
        getattr(errno, "ECONNABORTED", None),
        getattr(errno, "EPIPE", None),
        getattr(errno, "ETIMEDOUT", None),
    )
    if code is not None
)


def _is_transient_network_error(exc: BaseException) -> bool:
    """Return True for pre-stream transient transport or gateway errors safe to retry."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in _TRANSIENT_HTTP_STATUS_CODES
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, ConnectionRefusedError):
        return False
    if isinstance(
        reason,
        (
            ConnectionResetError,
            ConnectionAbortedError,
            BrokenPipeError,
            TimeoutError,
            http.client.RemoteDisconnected,
            ssl.SSLEOFError,
        ),
    ):
        return True
    if isinstance(reason, OSError):
        if getattr(reason, "winerror", None) in _TRANSIENT_WINERRORS:
            return True
        if getattr(reason, "errno", None) in _TRANSIENT_ERRNOS:
            return True
    return False


def _sleep_interruptible(seconds: float) -> None:
    """Sleep in 50ms slices so Esc / Ctrl+C interrupts promptly on Windows."""
    deadline = time.monotonic() + max(0.0, float(seconds))
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.05, remaining))


def _iter_response_lines(response):
    """Iterate over response lines while allowing KeyboardInterrupt / Esc to wake within 50ms on Windows."""
    if not (sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty()) or isinstance(response, (list, tuple)):
        for line in response:
            yield line
        return
    q = queue.Queue()
    _EOF = object()

    def _reader():
        try:
            for line in response:
                q.put((True, line))
        except BaseException as exc:
            q.put((False, exc))
        finally:
            q.put((True, _EOF))

    t = threading.Thread(target=_reader, daemon=True)
    t.start()
    try:
        while True:
            try:
                ok, item = q.get(timeout=0.05)
            except queue.Empty:
                continue
            if not ok:
                raise item
            if item is _EOF:
                break
            yield item
    finally:
        try:
            response.close()
        except Exception:
            pass


def _run_process(argv, input_text=None, timeout=60):
    try:
        if not (sys.stdin is not None and hasattr(sys.stdin, "isatty") and sys.stdin.isatty()):
            completed = subprocess.run(
                argv,
                input=input_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        else:
            proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            out_box = []
            err_box = []
            done = threading.Event()

            def _comm():
                try:
                    out_box.append(proc.communicate(input=input_text))
                except BaseException as e:
                    err_box.append(e)
                finally:
                    done.set()

            t = threading.Thread(target=_comm, daemon=True)
            t.start()
            deadline = time.monotonic() + timeout if timeout else None
            try:
                while not done.wait(timeout=0.05):
                    if deadline is not None and time.monotonic() >= deadline:
                        proc.kill()
                        done.wait(timeout=1.0)
                        stdout_raw, stderr_raw = out_box[0] if out_box else ("", "")
                        raise subprocess.TimeoutExpired(argv, timeout, output=stdout_raw, stderr=stderr_raw)
            except BaseException:
                try:
                    if proc.poll() is None:
                        proc.kill()
                except Exception:
                    pass
                raise
            if err_box:
                raise err_box[0]
            stdout_str, stderr_str = out_box[0]
            completed = subprocess.CompletedProcess(argv, proc.returncode, stdout_str, stderr_str)
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        return {
            "exit_code": None,
            "stdout": stdout,
            "stderr": stderr,
            "timed_out": True,
            "truncated": False,
            "error": f"Process exceeded the {timeout}-second time limit.",
        }
    except OSError as exc:
        return {
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "timed_out": False,
            "truncated": False,
            "error": str(exc),
        }

    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout or "",
        "stderr": completed.stderr or "",
        "timed_out": False,
        "truncated": False,
    }


def _http_result(status, headers, response_or_body):
    if hasattr(response_or_body, "read"):
        raw = response_or_body.read()
    else:
        raw = response_or_body or b""
    if isinstance(raw, str):
        body = raw
    else:
        body = raw.decode("utf-8", errors="replace")
    header_dict = dict(headers.items()) if hasattr(headers, "items") else dict(headers or {})
    return {
        "status_code": status,
        "headers": header_dict,
        "body": body,
        "truncated": False,
    }


def _http_request(url, method="GET", headers=None, body=None, timeout=30):
    data = body.encode("utf-8") if isinstance(body, str) else body
    req_headers = dict(headers or {})
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method.upper())
    try:
        with _urlopen_interruptible(req, timeout=timeout) as resp:
            return _http_result(resp.status, resp.headers, resp)
    except urllib.error.HTTPError as exc:
        try:
            return _http_result(exc.code, exc.headers, exc)
        finally:
            exc.close()
    except Exception as exc:
        return {"error": str(exc)}


_SCREENSHOT_MAX_BYTES = 750_000
_SCREENSHOT_MAX_DIMENSION = 1920
_IMAGE_DATA_URI_MAX_LEN = 1_048_576


def _powershell_executable(vm=None):
    if os.name == "nt":
        if vm is not None:
            info = vm.host.get("system_info")
            if isinstance(info, dict):
                pwsh = (info.get("shells") or {}).get("pwsh") or {}
                if pwsh.get("available") and pwsh.get("path"):
                    return str(pwsh["path"])
        for candidate in ("pwsh", "powershell", "pwsh.exe", "powershell.exe"):
            found = shutil.which(candidate)
            if found:
                return found
        raise RuntimeError("PowerShell is not available for Windows desktop capture.")
    else:
        wsl_fallback = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        if os.path.isfile(wsl_fallback):
            return wsl_fallback
        raise RuntimeError("Windows desktop capture is only supported on Windows or WSL.")


def _windows_to_local_path(win_path):
    if not isinstance(win_path, str) or not win_path:
        return win_path
    if os.name == "nt":
        return win_path
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", win_path)
    if match:
        drive = match.group(1).lower()
        rest = match.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{rest}"
    return win_path


def _local_to_windows_path(local_path):
    if not isinstance(local_path, str) or not local_path or os.name == "nt":
        return local_path
    match = re.match(r"^/mnt/([A-Za-z])/(.*)$", local_path)
    if match:
        drive = match.group(1).upper()
        rest = match.group(2).replace("/", "\\")
        return f"{drive}:\\{rest}"
    return local_path


def _run_powershell_encoded(script, vm=None, timeout=60):
    import base64

    executable = _powershell_executable(vm=vm)
    preamble = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        "$ErrorActionPreference = 'Stop'\n"
    )
    encoded = base64.b64encode((preamble + script).encode("utf-16le")).decode("ascii")
    result = _run_process(
        [
            executable,
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-OutputFormat",
            "Text",
            "-EncodedCommand",
            encoded,
        ],
        timeout=timeout,
    )
    if result.get("timed_out"):
        raise RuntimeError(result.get("error") or "PowerShell desktop capture timed out.")
    if result.get("error"):
        raise RuntimeError(f"Could not run PowerShell: {result['error']}")
    if result.get("exit_code") != 0:
        detail = result.get("stderr", "").strip() or result.get("stdout", "").strip()
        raise RuntimeError(f"PowerShell capture error ({result.get('exit_code')}): {detail}")
    return result


def capture_desktop(
    region=None,
    max_dimension=_SCREENSHOT_MAX_DIMENSION,
    quality=82,
    max_bytes=_SCREENSHOT_MAX_BYTES,
    vm=None,
):
    """Capture a DPI-aware live Windows desktop screenshot sized for AI inspection."""
    if isinstance(max_dimension, bool) or not isinstance(max_dimension, int) or max_dimension < 64:
        raise ValueError("max_dimension must be an integer >= 64.")
    if isinstance(quality, bool) or not isinstance(quality, int) or not (10 <= quality <= 100):
        raise ValueError("quality must be an integer between 10 and 100.")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 10_000:
        raise ValueError("max_bytes must be an integer >= 10000.")

    has_region = region is not None
    rx = ry = rw = rh = 0.0
    normalized_region = False
    if has_region:
        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ValueError("region must be a 4-item (x, y, width, height) sequence.")
        for item in region:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ValueError("region coordinates must be numbers.")
        rx, ry, rw, rh = (float(region[0]), float(region[1]), float(region[2]), float(region[3]))
        if rw <= 0 or rh <= 0:
            raise ValueError("region width and height must be positive.")
        if (
            0.0 <= rx <= 1.0
            and 0.0 <= ry <= 1.0
            and 0.0 < rw <= 1.0
            and 0.0 < rh <= 1.0
            and (any(isinstance(v, float) for v in region) or (rw <= 1.0 and rh <= 1.0))
        ):
            normalized_region = True

    tmp_dir_local = get_tmp_dir(vm)
    tmp_dir_win = _local_to_windows_path(str(tmp_dir_local)).replace("'", "''")

    script = f"""
Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public static class PeForthDpi {{ [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }}'
[void][PeForthDpi]::SetProcessDPIAware()
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$tmpDir = '{tmp_dir_win}'
if (-not (Test-Path -LiteralPath $tmpDir)) {{
    New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
}}
try {{
    Get-ChildItem -Path $env:TEMP -Filter 'desktop-live-*' -ErrorAction SilentlyContinue |
        Where-Object {{ $_.LastWriteTimeUtc -lt (Get-Date).ToUniversalTime().AddHours(-1) }} |
        Remove-Item -Force -ErrorAction SilentlyContinue
}} catch {{}}

$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$hasRegion = {'$true' if has_region else '$false'}
$normalized = {'$true' if normalized_region else '$false'}
if ($hasRegion) {{
    if ($normalized) {{
        $capX = $bounds.Left + [int][Math]::Round({rx!r} * $bounds.Width)
        $capY = $bounds.Top + [int][Math]::Round({ry!r} * $bounds.Height)
        $capW = [Math]::Max(1, [int][Math]::Round({rw!r} * $bounds.Width))
        $capH = [Math]::Max(1, [int][Math]::Round({rh!r} * $bounds.Height))
    }} else {{
        $capX = [int][Math]::Round({rx!r})
        $capY = [int][Math]::Round({ry!r})
        $capW = [Math]::Max(1, [int][Math]::Round({rw!r}))
        $capH = [Math]::Max(1, [int][Math]::Round({rh!r}))
    }}
    $right = [Math]::Min($bounds.Right, $capX + $capW)
    $bottom = [Math]::Min($bounds.Bottom, $capY + $capH)
    $capX = [Math]::Max($bounds.Left, [Math]::Min($capX, $bounds.Right - 1))
    $capY = [Math]::Max($bounds.Top, [Math]::Min($capY, $bounds.Bottom - 1))
    $capW = [Math]::Max(1, $right - $capX)
    $capH = [Math]::Max(1, $bottom - $capY)
}} else {{
    $capX = $bounds.Left
    $capY = $bounds.Top
    $capW = $bounds.Width
    $capH = $bounds.Height
}}

$origBmp = [System.Drawing.Bitmap]::new($capW, $capH)
$g = [System.Drawing.Graphics]::FromImage($origBmp)
try {{
    $sourcePt = [System.Drawing.Point]::new($capX, $capY)
    $g.CopyFromScreen($sourcePt, [System.Drawing.Point]::Empty, [System.Drawing.Size]::new($capW, $capH))

    $maxDim = {int(max_dimension)}
    $maxBytes = {int(max_bytes)}
    $qual = {int(quality)}
    $scale = 1.0
    if ($capW -gt $maxDim -or $capH -gt $maxDim) {{
        $scale = [Math]::Min($maxDim / $capW, $maxDim / $capH)
    }}

    $encoder = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() |
        Where-Object {{ $_.MimeType -eq 'image/jpeg' }} | Select-Object -First 1

    $jpegBytes = $null
    $tw = [Math]::Max(1, [int][Math]::Round($capW * $scale))
    $th = [Math]::Max(1, [int][Math]::Round($capH * $scale))

    for ($attempt = 0; $attempt -lt 6; $attempt++) {{
        $tw = [Math]::Max(1, [int][Math]::Round($capW * $scale))
        $th = [Math]::Max(1, [int][Math]::Round($capH * $scale))
        $targetBmp = [System.Drawing.Bitmap]::new($tw, $th)
        $tg = [System.Drawing.Graphics]::FromImage($targetBmp)
        $ms = [System.IO.MemoryStream]::new()
        try {{
            $tg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $tg.DrawImage($origBmp, 0, 0, $tw, $th)
            $encParams = [System.Drawing.Imaging.EncoderParameters]::new(1)
            $encParams.Param[0] = [System.Drawing.Imaging.EncoderParameter]::new(
                [System.Drawing.Imaging.Encoder]::Quality, [long]$qual
            )
            $targetBmp.Save($ms, $encoder, $encParams)
            $jpegBytes = $ms.ToArray()
        }} finally {{
            $ms.Dispose()
            $tg.Dispose()
            $targetBmp.Dispose()
        }}
        if ($jpegBytes.Length -le $maxBytes) {{
            break
        }}
        if ($qual -gt 55) {{
            $qual = [Math]::Max(50, $qual - 15)
        }} else {{
            $scale = $scale * 0.75
        }}
    }}

    $stamp = (Get-Date).ToString('yyyyMMdd_HHmmss_ffffff')
    $outPath = Join-Path $tmpDir ('desktop_' + $stamp + '.jpg')
    [System.IO.File]::WriteAllBytes($outPath, $jpegBytes)
    $info = Get-Item -LiteralPath $outPath
    [PSCustomObject]@{{
        path = $info.FullName
        size = $info.Length
        width = $tw
        height = $th
        orig_width = $capW
        orig_height = $capH
        screen_width = $bounds.Width
        screen_height = $bounds.Height
        region = [PSCustomObject]@{{ x = $capX; y = $capY; width = $capW; height = $capH }}
        captured_at = $info.LastWriteTimeUtc.ToString('o')
    }} | ConvertTo-Json -Compress
}} finally {{
    $g.Dispose()
    $origBmp.Dispose()
}}
"""
    try:
        result = _run_powershell_encoded(script, vm=vm)
    except RuntimeError as exc:
        msg = str(exc)
        if "CopyFromScreen" in msg and any(indicator in msg for indicator in ("代碼無效", "handle is invalid", "Win32Exception (6)")):
            raise RuntimeError(
                "Windows desktop capture failed: display handle is invalid. "
                "The screen may be locked, asleep, or running without an active rendered desktop session."
            ) from exc
        raise

    lines = [line.strip() for line in result["stdout"].splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("Desktop capture produced no metadata output.")
    try:
        meta = json.loads(lines[-1])
    except ValueError as exc:
        raise RuntimeError(f"Desktop capture returned invalid JSON: {lines[-1]!r}") from exc
    local_path = _windows_to_local_path(meta.get("path", ""))
    if not local_path or not os.path.isfile(local_path) or os.path.getsize(local_path) <= 0:
        raise RuntimeError(f"Captured screenshot file is missing or empty: {local_path!r}")
    meta["path"] = local_path
    if vm is not None and hasattr(vm, "host") and vm.host.get("diagnostic_log_mode") == "verbose":
        try:
            data = Path(local_path).read_bytes()
            sha256 = hashlib.sha256(data).hexdigest()
            _log_event(
                vm,
                "artifact_created",
                turn_id=vm.host.get("ai_current_turn_id"),
                call_id=vm.host.get("ai_current_call_id"),
                operation="capture_desktop",
                payload={
                    "file_path": local_path,
                    "size_bytes": len(data),
                    "sha256": sha256,
                    "width": meta.get("width"),
                    "height": meta.get("height"),
                },
            )
        except Exception:
            pass
    return meta


def _compress_image_file_for_ai(
    abs_path,
    max_dimension=_SCREENSHOT_MAX_DIMENSION,
    quality=82,
    max_bytes=_SCREENSHOT_MAX_BYTES,
    vm=None,
):
    """Downscale and JPEG-compress an existing image file so it fits inside max_bytes."""
    import base64

    win_path = _local_to_windows_path(abs_path)
    escaped_path = win_path.replace("'", "''")
    script = f"""
Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Image]::FromFile('{escaped_path}')
try {{
    $ow = $src.Width
    $oh = $src.Height
    $maxDim = {int(max_dimension)}
    $maxBytes = {int(max_bytes)}
    $qual = {int(quality)}
    $scale = 1.0
    if ($ow -gt $maxDim -or $oh -gt $maxDim) {{
        $scale = [Math]::Min($maxDim / $ow, $maxDim / $oh)
    }}
    $encoder = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() |
        Where-Object {{ $_.MimeType -eq 'image/jpeg' }} | Select-Object -First 1
    $jpegBytes = $null
    for ($attempt = 0; $attempt -lt 6; $attempt++) {{
        $tw = [Math]::Max(1, [int][Math]::Round($ow * $scale))
        $th = [Math]::Max(1, [int][Math]::Round($oh * $scale))
        $targetBmp = [System.Drawing.Bitmap]::new($tw, $th)
        $tg = [System.Drawing.Graphics]::FromImage($targetBmp)
        $ms = [System.IO.MemoryStream]::new()
        try {{
            $tg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $tg.DrawImage($src, 0, 0, $tw, $th)
            $encParams = [System.Drawing.Imaging.EncoderParameters]::new(1)
            $encParams.Param[0] = [System.Drawing.Imaging.EncoderParameter]::new(
                [System.Drawing.Imaging.Encoder]::Quality, [long]$qual
            )
            $targetBmp.Save($ms, $encoder, $encParams)
            $jpegBytes = $ms.ToArray()
        }} finally {{
            $ms.Dispose()
            $tg.Dispose()
            $targetBmp.Dispose()
        }}
        if ($jpegBytes.Length -le $maxBytes) {{
            break
        }}
        if ($qual -gt 55) {{
            $qual = [Math]::Max(50, $qual - 15)
        }} else {{
            $scale = $scale * 0.75
        }}
    }}
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMdd-HHmmss')
    $id = [guid]::NewGuid().ToString('N').Substring(0, 8)
    $outPath = Join-Path $env:TEMP ('desktop-scaled-' + $stamp + '-' + $id + '.jpg')
    [System.IO.File]::WriteAllBytes($outPath, $jpegBytes)
    Write-Output $outPath
}} finally {{
    $src.Dispose()
}}
"""
    result = _run_powershell_encoded(script, vm=vm)
    lines = [line.strip() for line in result["stdout"].splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("Image compression produced no output path.")
    temp_local_path = _windows_to_local_path(lines[-1])
    try:
        with open(temp_local_path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(temp_local_path)
        except OSError:
            pass
    return "image/jpeg", base64.b64encode(data).decode("ascii")


def encode_image_file_data_uri(file_path, max_data_uri_len=_IMAGE_DATA_URI_MAX_LEN, vm=None):
    """Read a local image file and return a data:image/...;base64,... URI."""
    import base64
    import mimetypes

    if not isinstance(file_path, str) or not file_path.strip():
        raise RuntimeError("ai-image-file expects a valid file path.")
    abs_path = os.path.abspath(os.path.expanduser(file_path.strip()))
    if not os.path.isfile(abs_path):
        raise RuntimeError(f"File not found: {abs_path}")
    mime_type, _ = mimetypes.guess_type(abs_path)
    if not mime_type or not mime_type.startswith("image/"):
        mime_type = "image/jpeg"
    file_size = os.path.getsize(abs_path)
    max_raw_bytes = min(_SCREENSHOT_MAX_BYTES, ((max_data_uri_len - 32) // 4) * 3)
    if file_size <= max_raw_bytes and mime_type in ("image/jpeg", "image/png", "image/gif", "image/webp"):
        with open(abs_path, "rb") as f:
            b64_str = base64.b64encode(f.read()).decode("ascii")
        data_uri = f"data:{mime_type};base64,{b64_str}"
        if len(data_uri) <= max_data_uri_len:
            return data_uri
    mime_type, b64_str = _compress_image_file_for_ai(abs_path, vm=vm)
    return f"data:{mime_type};base64,{b64_str}"


def _expand_env_vars(value: str) -> str:
    """Expand ~, $VAR, and %VAR% placeholders in path configuration strings."""
    if not value:
        return ""
    expanded = os.path.expanduser(os.path.expandvars(value.strip()))
    return re.sub(
        r"%([^%]+)%",
        lambda match: os.environ.get(match.group(1), match.group(0)),
        expanded,
    )


def _reported_source_path(runtime_path: Path, vm=None) -> str:
    """Return the source checkout path separately from the active runtime path."""
    cfg = load_app_config(vm).get("runtime", {})
    configured = str(cfg.get("source_path") or "").strip() if isinstance(cfg, dict) else ""
    if configured:
        return _expand_env_vars(configured)
    return str(runtime_path)


def _latest_runtime_file_info(runtime_path: Path) -> dict | None:
    """Return the newest runtime .f/.py file under the runtime directory (excluding tests and caches)."""
    try:
        root = Path(runtime_path).resolve()
    except OSError:
        return None
    excluded_dirs = {".venv", "venvs", "__pycache__", ".git", ".pytest_cache", "tmp", "db", "backups"}
    newest = None
    try:
        for candidate in root.rglob("*"):
            if candidate.suffix.casefold() not in {".f", ".py"}:
                continue
            rel_parts = {p.casefold() for p in candidate.relative_to(root).parts[:-1]}
            if rel_parts & excluded_dirs:
                continue
            name_cf = candidate.name.casefold()
            if name_cf.startswith("test_") or name_cf.endswith("_test.py"):
                continue
            try:
                if not candidate.is_file():
                    continue
                modified = candidate.stat().st_mtime
            except OSError:
                continue
            relative = candidate.relative_to(root).as_posix()
            if (newest is None or modified > newest[0]
                    or (modified == newest[0] and relative < newest[1])):
                newest = (modified, relative)
    except OSError:
        return None
    if newest is None:
        return None
    modified, relative = newest
    return {
        "file": relative,
        "modified": datetime.fromtimestamp(modified).strftime("%Y-%m-%d %H:%M:%S"),
        "mtime": modified,
    }


_AI_MODULE_DIR = Path(__file__).resolve().parent
_AI_MODULE_LOADED_AT = time.time()
_AI_MODULE_LOADED_RUNTIME = _latest_runtime_file_info(_AI_MODULE_DIR)


def get_runtime_freshness(vm=None) -> dict:
    """Compare the runtime files loaded when this VM started against current files on disk."""
    file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
    runtime_dir = Path(file_dir).resolve() if file_dir else Path(__file__).resolve().parent
    disk_latest = _latest_runtime_file_info(runtime_dir)

    loaded_latest = None
    loaded_at = None
    if vm is not None and hasattr(vm, "host"):
        if "runtime_loaded_latest" not in vm.host:
            if runtime_dir == _AI_MODULE_DIR and _AI_MODULE_LOADED_RUNTIME is not None:
                vm.host["runtime_loaded_latest"] = dict(_AI_MODULE_LOADED_RUNTIME)
                vm.host["runtime_loaded_at"] = _AI_MODULE_LOADED_AT
            else:
                vm.host["runtime_loaded_latest"] = dict(disk_latest) if disk_latest is not None else None
                vm.host["runtime_loaded_at"] = time.time()
        loaded_latest = vm.host.get("runtime_loaded_latest")
        loaded_at = vm.host.get("runtime_loaded_at")
    else:
        if runtime_dir == _AI_MODULE_DIR:
            loaded_latest = dict(_AI_MODULE_LOADED_RUNTIME) if _AI_MODULE_LOADED_RUNTIME is not None else None
            loaded_at = _AI_MODULE_LOADED_AT
        else:
            loaded_latest = dict(disk_latest) if disk_latest is not None else None
            loaded_at = time.time()

    stale = False
    if disk_latest is not None:
        disk_mtime = disk_latest.get("mtime")
        loaded_mtime = loaded_latest.get("mtime") if isinstance(loaded_latest, dict) else None
        if isinstance(disk_mtime, (int, float)) and isinstance(loaded_mtime, (int, float)):
            stale = disk_mtime > loaded_mtime + 1e-6
        elif isinstance(disk_mtime, (int, float)) and isinstance(loaded_at, (int, float)):
            stale = disk_mtime > loaded_at + 1e-6

    return {
        "loaded": loaded_latest,
        "disk": disk_latest,
        "loaded_at": datetime.fromtimestamp(loaded_at).strftime("%Y-%m-%d %H:%M:%S") if isinstance(loaded_at, (int, float)) else None,
        "stale": stale,
        "restart_required": stale,
    }



def _git_tracked_files(source_path: str | Path) -> list[str]:
    """Return repository-tracked files for deployment; never include untracked scratch files."""
    source = Path(source_path).resolve()
    result = subprocess.run(
        ["git", "-C", str(source), "ls-files", "-z"],
        capture_output=True, check=False, timeout=30,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or f"Not a usable Git checkout: {source}")
    return [item.decode("utf-8", errors="surrogateescape") for item in result.stdout.split(b"\0") if item]


_UPDATE_IGNORED_DIRS = {
    ".git", ".venv", "venv", "venvs", "__pycache__", ".pytest_cache",
    "dist", "build", "tmp", "db", "backups", "node_modules",
}
_UPDATE_USER_FILES = {".env", "config.yaml", "providers.yaml", "user.f"}
_UPDATE_RUNTIME_ONLY_DIRS = {"tmp", "db", "backups", "logs", "sessions", "output"}
_UPDATE_HOT_RELOAD_FORTH_FILES = {"auxiliary.f", "ai.f", "herdr.f", "office.f", "repl.f"}


def _update_relative_path_is_excluded(relative: Path) -> bool:
    parts = [part.casefold() for part in relative.parts]
    if any(part in _UPDATE_IGNORED_DIRS or part in _UPDATE_RUNTIME_ONLY_DIRS for part in parts[:-1]):
        return True
    name = relative.name.casefold()
    return (
        name in {item.casefold() for item in _UPDATE_USER_FILES}
        or name.endswith((".sqlite", ".sqlite3", ".db", ".bak", ".backup", ".log"))
        or name.startswith(("rendered-output", ".env."))
        or name.startswith("test_") or name.endswith("_test.py")
    )


def summarize_orphan_candidates(orphan_candidates: list[str], tracked_paths) -> list[str]:
    """Collapse files below the first untracked directory into one counted entry."""
    tracked_dirs = set()
    for raw in tracked_paths:
        parts = Path(raw).parts
        tracked_dirs.update(
            Path(*parts[:depth]).as_posix().casefold()
            for depth in range(1, len(parts))
        )

    dir_counts: dict[str, tuple[str, int]] = {}
    individual: list[str] = []
    for rel in sorted(orphan_candidates):
        parts = Path(rel).parts
        untracked_dir = next(
            (
                Path(*parts[:depth]).as_posix()
                for depth in range(1, len(parts))
                if Path(*parts[:depth]).as_posix().casefold() not in tracked_dirs
            ),
            None,
        )
        if untracked_dir is None:
            individual.append(rel)
            continue
        key = untracked_dir.casefold()
        display_name, count = dir_counts.get(key, (untracked_dir, 0))
        dir_counts[key] = (display_name, count + 1)

    summarized_dirs = [
        f"{display_name}/ ({count} {'file' if count == 1 else 'files'})"
        for _, (display_name, count) in sorted(dir_counts.items())
    ]
    return sorted(summarized_dirs + individual, key=str.casefold)


def sync_runtime_from_source(source_path: str | Path, runtime_dir: str | Path) -> dict:
    """Stage tracked source files, then deploy; preserve runtime data and never prune."""
    source = Path(source_path).expanduser().resolve(strict=True)
    runtime = Path(runtime_dir).expanduser().resolve()
    if not source.is_dir():
        raise RuntimeError(f"Source path is not a directory: {source}")
    if source == runtime:
        return {"updated": [], "unchanged": [], "preserved": [], "orphan_candidates": [], "orphan_summary": [], "errors": []}
    tracked = _git_tracked_files(source)
    user_files = {name.casefold() for name in _UPDATE_USER_FILES}
    candidates, preserved = [], []
    for raw in tracked:
        relative = Path(raw)
        if relative.is_absolute() or ".." in relative.parts:
            continue
        if relative.name.casefold() in user_files:
            if (runtime / relative).exists():
                preserved.append(relative.as_posix())
            continue
        if not _update_relative_path_is_excluded(relative):
            src = source / relative
            if src.is_file():
                candidates.append((relative, src))
    updated, unchanged, errors, staged = [], [], [], []
    tracked_relatives = {relative.as_posix() for relative, _ in candidates}
    runtime.mkdir(parents=True, exist_ok=True)
    try:
        for relative, src in candidates:
            dst = runtime / relative
            try:
                if dst.is_file() and src.read_bytes() == dst.read_bytes():
                    unchanged.append(relative.as_posix())
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                temp = dst.with_name(dst.name + f".update-tmp-{os.getpid()}")
                shutil.copy2(src, temp)
                if temp.read_bytes() != src.read_bytes():
                    raise OSError("staged copy verification failed")
                staged.append((relative, temp, dst))
            except Exception as exc:
                errors.append(f"{relative.as_posix()}: {type(exc).__name__}: {exc}")
        if errors:
            return {"updated": [], "unchanged": sorted(unchanged), "preserved": sorted(preserved), "orphan_candidates": [], "orphan_summary": [], "errors": errors}
        for relative, temp, dst in staged:
            try:
                os.replace(temp, dst)
                updated.append(relative.as_posix())
            except Exception as exc:
                errors.append(f"{relative.as_posix()}: {type(exc).__name__}: {exc}")
                break
    finally:
        for _, temp, _ in staged:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
    excluded_dirs = {
        d.casefold() for d in (_UPDATE_IGNORED_DIRS | _UPDATE_RUNTIME_ONLY_DIRS)
    }
    orphan_candidates = []
    if runtime.is_dir():
        for dirpath, dirnames, filenames in os.walk(runtime):
            dirnames[:] = [d for d in dirnames if d.casefold() not in excluded_dirs]
            dir_rel = Path(dirpath).relative_to(runtime)
            for filename in filenames:
                rel_path = dir_rel / filename if dir_rel != Path(".") else Path(filename)
                if _update_relative_path_is_excluded(rel_path):
                    continue
                relative_name = rel_path.as_posix()
                if relative_name not in tracked_relatives:
                    orphan_candidates.append(relative_name)
    orphan_candidates.sort()
    return {
        "updated": sorted(updated), "unchanged": sorted(unchanged),
        "preserved": sorted(preserved), "orphan_candidates": orphan_candidates,
        "orphan_summary": summarize_orphan_candidates(orphan_candidates, tracked_relatives),
        "errors": errors,
    }


def reload_runtime_extensions(vm, runtime_dir: str | Path, changed_paths: list[str]) -> dict:
    """Reload approved Forth extensions only; Python changes require a process restart."""
    runtime = Path(runtime_dir).resolve()
    changed = {Path(item).as_posix() for item in changed_paths}
    py_changed = sorted(item for item in changed if Path(item).suffix.casefold() == ".py")
    if py_changed:
        return {"loaded": [], "restart_required": True, "restart_files": sorted(changed), "python_changed": py_changed, "errors": []}
    reloadable = sorted(
        item for item in changed
        if Path(item).name.casefold() in {name.casefold() for name in _UPDATE_HOT_RELOAD_FORTH_FILES}
        and Path(item).suffix.casefold() == ".f"
    )
    restart_files = sorted(item for item in changed if item not in reloadable)
    loaded, errors = [], []
    for relative in reloadable:
        path = runtime / Path(relative)
        if not path.is_file():
            errors.append(f"{relative}: missing after sync")
            continue
        try:
            vm.dictate(path.read_text(encoding="utf-8"))
            loaded.append(relative)
        except Exception as exc:
            errors.append(f"{relative}: {type(exc).__name__}: {exc}")
    return {"loaded": loaded, "restart_required": bool(restart_files or errors), "restart_files": restart_files, "python_changed": py_changed, "errors": errors}


def _safe_home_dir() -> Path:
    try:
        return Path.home()
    except Exception:
        env_home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if env_home:
            return Path(env_home)
        return Path(tempfile.gettempdir())


def _default_app_config() -> dict:
    return {
        "runtime": {
            "config_dir": "~/.peforth",
            "tmp_dir": "~/.peforth/tmp",
            "skills_dir": "",
            "source_path": "",
            "stream_timeout_seconds": 300,
        },
        "shells": {
            "pwsh_path": "",
            "wsl_distro": "",
        },
        "integrations": {
            "line_endpoint": "",
            "line_disabled": False,
        },
        "ai": {
            "max_tool_result_bytes": _DEFAULT_MAX_TOOL_RESULT_BYTES,
        },
        "logging": {
            "level": "normal",
            "max_output_bytes": _DEFAULT_LOG_MAX_OUTPUT_BYTES,
        },
        "security": {},
    }


def _explicit_config_dir() -> Path | None:
    configured = os.environ.get("PEFORTH_CONFIG_DIR", "").strip()
    if not configured:
        return None
    p = Path(_expand_env_vars(configured)).expanduser()
    return p if p.is_absolute() else (Path.cwd() / p).resolve()


def _user_runtime_config_dir() -> Path:
    return _explicit_config_dir() or (_safe_home_dir() / ".peforth")


def get_config_yaml_path(vm=None) -> Path | None:
    """Resolve config.yaml path. Explicit PEFORTH_CONFIG_DIR or ~/.peforth takes precedence over runtime/repo default; never reads CWD."""
    candidates = []
    env_cfg_dir = _explicit_config_dir()
    if env_cfg_dir is not None:
        candidates.extend([env_cfg_dir / "config.yaml", env_cfg_dir / "config.yml"])
    home_cfg = _safe_home_dir() / ".peforth"
    candidates.extend([home_cfg / "config.yaml", home_cfg / "config.yml"])

    file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
    if file_dir:
        resolved_file_dir = Path(file_dir).resolve()
        candidates.extend([resolved_file_dir / "config.yaml", resolved_file_dir / "config.yml"])
    pkg_dir = Path(__file__).resolve().parent
    candidates.extend([pkg_dir / "config.yaml", pkg_dir / "config.yml"])
    for c in candidates:
        if c and c.is_file():
            return c
    return None


def load_app_config(vm=None) -> dict:
    """Load non-secret settings from config.yaml, merged onto defaults."""
    cfg = _default_app_config()
    path = get_config_yaml_path(vm)
    if path is None:
        return cfg
    try:
        parsed = _parse_simple_yaml(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return cfg
    if not isinstance(parsed, dict):
        return cfg
    for section, defaults in cfg.items():
        incoming = parsed.get(section)
        if isinstance(incoming, dict):
            merged = dict(defaults)
            merged.update(incoming)
            cfg[section] = merged
    return cfg


def get_tmp_dir(vm=None) -> Path:
    """Return the fixed temp workspace directory (~/.peforth/tmp or configured tmp_dir), creating it if needed."""
    env_cfg_dir = os.environ.get("PEFORTH_CONFIG_DIR", "").strip()
    if env_cfg_dir:
        base = Path(_expand_env_vars(env_cfg_dir)).expanduser()
        if not base.is_absolute():
            base = (Path.cwd() / base).resolve()
        tmp_dir = (base / "tmp").resolve()
    else:
        cfg = load_app_config(vm).get("runtime", {})
        raw = str(cfg.get("tmp_dir") or "").strip() if isinstance(cfg, dict) else ""
        if raw:
            p = Path(_expand_env_vars(raw)).expanduser()
            tmp_dir = p if p.is_absolute() else (Path.cwd() / p).resolve()
        else:
            tmp_dir = (_runtime_config_path(vm) / "tmp").resolve()
    tmp_dir.mkdir(parents=True, exist_ok=True)
    return tmp_dir


def detect_system_info(vm=None) -> dict:
    load_dotenv()
    app_cfg = load_app_config(vm)
    runtime_cfg = app_cfg.get("runtime", {})
    shells_cfg = app_cfg.get("shells", {})
    logging_cfg = app_cfg.get("logging", {})
    is_windows = os.name == "nt"
    is_wsl = bool(os.environ.get("WSL_DISTRO_NAME")) or "microsoft" in platform.release().casefold()
    environment = "wsl" if is_wsl else ("windows" if is_windows else "linux")
    os_name = "Windows" if is_windows else ("WSL" if is_wsl else "Linux")

    # Detect active shell
    if is_wsl:
        active_shell = "bash"
    elif is_windows:
        if "PSModulePath" in os.environ:
            active_shell = "pwsh"
        elif "PROMPT" in os.environ:
            active_shell = "cmd"
        else:
            active_shell = "pwsh"
    else:
        active_shell = os.path.basename(os.environ.get("SHELL", "bash"))

    default_shell = "pwsh" if is_windows else "bash"

    pwsh_candidates = ("pwsh", "powershell", "pwsh.exe", "powershell.exe") if is_windows else ("pwsh", "powershell")
    pwsh_path = str(shells_cfg.get("pwsh_path") or "").strip() if isinstance(shells_cfg, dict) else ""
    if pwsh_path:
        pwsh_path = _expand_env_vars(pwsh_path)
        if not os.path.isfile(pwsh_path):
            pwsh_path = shutil.which(pwsh_path)
    if not pwsh_path:
        for c in pwsh_candidates:
            pwsh_path = shutil.which(c)
            if pwsh_path:
                break

    curl_path = shutil.which("curl.exe" if is_windows else "curl")
    bash_path = shutil.which("bash.exe" if is_windows else "bash")

    wsl_info = {"active": is_wsl, "available": False, "path": None, "distro": None}
    if is_windows:
        wsl_bin = shutil.which("wsl") or shutil.which("wsl.exe")
        if wsl_bin:
            wsl_info["available"] = True
            wsl_info["path"] = wsl_bin
            configured_distro = str(shells_cfg.get("wsl_distro") or "").strip() if isinstance(shells_cfg, dict) else ""
            try:
                proc = subprocess.run([wsl_bin, "-l", "-q"], capture_output=True, timeout=5)
                raw = proc.stdout
                text = raw.decode("utf-16-le", errors="ignore") if b"\x00" in raw else raw.decode("utf-8", errors="ignore")
                distros = [line.strip() for line in text.splitlines() if line.strip()]
                wsl_info["distros"] = distros
                if configured_distro:
                    wsl_info["distro"] = configured_distro
                elif distros:
                    wsl_info["distro"] = distros[0]
            except Exception:
                wsl_info["distro"] = configured_distro or "Ubuntu"
    elif is_wsl:
        wsl_info["available"] = True
        cfg_distro = str(shells_cfg.get("wsl_distro") or "").strip() if isinstance(shells_cfg, dict) else ""
        wsl_info["distro"] = os.environ.get("WSL_DISTRO_NAME") or cfg_distro

    file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
    runtime_dir = Path(file_dir).resolve() if file_dir else Path(__file__).resolve().parent
    runtime_path = str(runtime_dir)
    source_path = _reported_source_path(runtime_dir, vm=vm)

    prefix = os.path.normcase(os.path.abspath(sys.prefix))
    base_prefix = os.path.normcase(os.path.abspath(sys.base_prefix))
    venv_active = prefix != base_prefix

    resolved_config_dir = str(_runtime_config_path(vm).resolve())
    skills_dir_raw = str(runtime_cfg.get("skills_dir") or "").strip() if isinstance(runtime_cfg, dict) else ""
    cfg_path = get_config_yaml_path(vm)

    config_snapshot = {
        "config_yaml_path": str(cfg_path) if cfg_path else "",
        "PEFORTH_CONFIG_DIR": resolved_config_dir,
        "runtime.config_dir": resolved_config_dir,
        "runtime.tmp_dir": str(get_tmp_dir(vm)),
        "runtime.skills_dir": skills_dir_raw or str(get_skills_dir(vm)),
        "runtime.source_path": str(runtime_cfg.get("source_path") or "") if isinstance(runtime_cfg, dict) else "",
        "shells.pwsh_path": str(shells_cfg.get("pwsh_path") or "") if isinstance(shells_cfg, dict) else "",
        "shells.wsl_distro": str(shells_cfg.get("wsl_distro") or "") if isinstance(shells_cfg, dict) else "",
        "ai.max_tool_result_bytes": get_max_tool_result_bytes(vm),
        "logging.level": str(logging_cfg.get("level") or "normal") if isinstance(logging_cfg, dict) else "normal",
        "logging.max_output_bytes": int(logging_cfg.get("max_output_bytes", _DEFAULT_LOG_MAX_OUTPUT_BYTES)) if isinstance(logging_cfg, dict) else _DEFAULT_LOG_MAX_OUTPUT_BYTES,
        "OPENAI_API_KEY_SET": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        "HERDR_ENV": os.environ.get("HERDR_ENV", ""),
        "HERDR_WORKSPACE_ID": os.environ.get("HERDR_WORKSPACE_ID", ""),
        "HERDR_TAB_ID": os.environ.get("HERDR_TAB_ID", ""),
        "HERDR_PANE_ID": os.environ.get("HERDR_PANE_ID", ""),
        "LINE_USER_ID_SET": bool(os.environ.get("LINE_USER_ID", "").strip()),
        "LINE_CHANNEL_ACCESS_TOKEN_SET": bool(os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()),
        "diagnostic_db_path": str(_diagnostic_db_path(vm)),
        "session_db_path": str(_session_db_path()),
    }

    freshness = get_runtime_freshness(vm)

    return {
        "os": os_name,
        "platform": sys.platform,
        "environment": environment,
        "active_shell": active_shell,
        "default_shell": default_shell,
        "cwd": os.getcwd(),
        "source_path": source_path,
        "runtime_path": runtime_path,
        "runtime_latest": freshness["disk"],
        "runtime_loaded": freshness["loaded"],
        "runtime_stale": freshness["stale"],
        "runtime_freshness": freshness,
        "python": {
            "version": sys.version.split()[0],
            "executable": sys.executable,
        },
        "venv": {
            "active": venv_active,
            "path": sys.prefix if venv_active else None,
        },
        "shells": {
            "pwsh": {"available": bool(pwsh_path), "path": pwsh_path},
            "curl": {"available": bool(curl_path), "path": curl_path},
            "bash": {"available": bool(bash_path), "path": bash_path},
        },
        "wsl": wsl_info,
        "config": config_snapshot,
    }


def load_dotenv(env_path=None):
    """Load environment variables from .env file using only standard library.

    Precedence: PEFORTH_CONFIG_DIR -> ~/.peforth -> package/runtime directory.
    Never reads an unrelated .env from Path.cwd().
    """
    if env_path is None:
        candidates = []
        env_cfg_dir = _explicit_config_dir()
        if env_cfg_dir is not None:
            candidates.append(env_cfg_dir / ".env")
        candidates.extend([
            _safe_home_dir() / ".peforth" / ".env",
            Path(__file__).resolve().parent / ".env",
        ])
        for c in candidates:
            if c.is_file():
                env_path = c
                break
    if env_path and os.path.isfile(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    os.environ.setdefault(key, val)


def initialize_portable_runtime(source_dir=None, runtime_dir=None, *, notify=print, sleep_fn=time.sleep):
    """Copy missing user settings from the portable bundle and report initialization."""
    runtime = Path(runtime_dir).expanduser() if runtime_dir is not None else _user_runtime_config_dir()
    names = (".env", "config.yaml", "providers.yaml")
    absent = [name for name in names if not (runtime / name).is_file()]
    if not absent:
        return {"runtime": runtime, "copied": [], "missing": []}
    runtime.mkdir(parents=True, exist_ok=True)
    source = Path(source_dir).resolve() if source_dir is not None else Path(os.environ.get("PEFORTH_PORTABLE_DIR") or Path.cwd()).resolve()
    copied, unresolved = [], []
    for name in absent:
        destination = runtime / name
        template = next((candidate for candidate in (source / name, source / (name + ".example")) if candidate.is_file()), None)
        if template is None:
            unresolved.append(name)
        else:
            shutil.copy2(template, destination)
            copied.append((name, template, destination))
    lines = ["[peforth setup] Required files were absent from your user-profile runtime.", f"Runtime: {runtime}"]
    lines.extend(f"  Created {dest.name} from {src.name} (source: {src.parent})" for name, src, dest in copied)
    lines.extend(f"  Could not create {name}: neither {name} nor {name}.example exists in {source}" for name in unresolved)
    lines.append("Existing runtime files were left unchanged.\n")
    notify("\n".join(lines))
    return {"runtime": runtime, "copied": copied, "missing": unresolved}


class ProvidersConfigError(RuntimeError):
    """Raised when required providers.yaml configuration is missing or invalid."""


def format_missing_providers_yaml_message(vm=None) -> str:
    file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
    env_cfg_dir = _explicit_config_dir()
    example_candidates = [
        env_cfg_dir / "providers.yaml.example" if env_cfg_dir is not None else None,
        _safe_home_dir() / ".peforth" / "providers.yaml.example",
        Path(file_dir).resolve() / "providers.yaml.example" if file_dir else None,
        Path(__file__).resolve().parent / "providers.yaml.example",
    ]
    example_path = next(
        (c for c in example_candidates if c and c.is_file()),
        Path(__file__).resolve().parent / "providers.yaml.example",
    )
    home_target = (env_cfg_dir or (_safe_home_dir() / ".peforth")) / "providers.yaml"
    target_path = (Path(file_dir).resolve() / "providers.yaml") if file_dir else (Path(__file__).resolve().parent / "providers.yaml")
    return (
        "[AI Config Error] Missing required 'providers.yaml' configuration file.\n"
        "No default provider fallback is used. Please create 'providers.yaml' from the example template:\n"
        f"  1. Copy '{example_path}' to '{home_target}' (or '{target_path}').\n"
        "  2. Edit 'providers.yaml' to configure your stateful/stateless providers, models, and api_key_env names.\n"
        "  3. Ensure the corresponding API key(s) are set in your environment or .env file."
    )


def get_providers_yaml_path(vm=None) -> Path | None:
    """Resolve providers.yaml path. Explicit PEFORTH_CONFIG_DIR or ~/.peforth takes precedence over runtime/repo default; never reads CWD."""
    candidates = []
    env_cfg_dir = _explicit_config_dir()
    if env_cfg_dir is not None:
        candidates.extend([env_cfg_dir / "providers.yaml", env_cfg_dir / "providers.yml"])
    home_cfg = _safe_home_dir() / ".peforth"
    candidates.extend([home_cfg / "providers.yaml", home_cfg / "providers.yml"])

    file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
    if file_dir:
        resolved_file_dir = Path(file_dir).resolve()
        candidates.extend([resolved_file_dir / "providers.yaml", resolved_file_dir / "providers.yml"])
    pkg_dir = Path(__file__).resolve().parent
    candidates.extend([pkg_dir / "providers.yaml", pkg_dir / "providers.yml"])
    for c in candidates:
        if c and c.is_file():
            return c
    return None


def _parse_simple_yaml(text: str) -> dict:
    """Parse a basic subset of YAML without external dependencies (supporting dicts, inline lists, block lists, strings)."""
    cleaned_lines = []
    for line in text.splitlines():
        s = line.rstrip()
        if not s.strip() or s.strip().startswith("#"):
            continue
        cleaned_lines.append(s)

    root = {}
    stack = [(-1, root)]

    list_item_re = re.compile(r"^(\s*)-\s*(.*)$")
    key_val_re = re.compile(r"^(\s*)([A-Za-z0-9_\-\.]+)\s*:\s*(.*)$")

    def parse_scalar(val: str):
        val = val.strip()
        if not val:
            return None
        if val.startswith("[") and val.endswith("]"):
            try:
                return json.loads(val)
            except Exception:
                inner = val[1:-1].strip()
                if not inner:
                    return []
                parts = [p.strip().strip("'\"") for p in inner.split(",")]
                return [p for p in parts if p]
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            return val[1:-1]
        if val.lower() == "true":
            return True
        if val.lower() == "false":
            return False
        if val.lower() in ("null", "none", "~"):
            return None
        try:
            if "." in val:
                return float(val)
            return int(val)
        except ValueError:
            return val

    for line in cleaned_lines:
        indent = len(line) - len(line.lstrip(" "))
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        current_parent = stack[-1][1]

        m_list = list_item_re.match(line)
        if m_list:
            item_val = parse_scalar(m_list.group(2))
            if isinstance(current_parent, list):
                current_parent.append(item_val)
            continue

        m_kv = key_val_re.match(line)
        if m_kv:
            key = m_kv.group(2).strip()
            rest = m_kv.group(3).strip()
            if " #" in rest:
                rest = rest.split(" #", 1)[0].strip()

            if not rest:
                new_dict = {}
                if isinstance(current_parent, dict):
                    current_parent[key] = new_dict
                stack.append((indent, new_dict))
            else:
                parsed_val = parse_scalar(rest)
                if isinstance(current_parent, dict):
                    current_parent[key] = parsed_val

    return root


def load_providers_config(vm=None) -> dict:
    load_dotenv()
    yaml_path = get_providers_yaml_path(vm)
    if not yaml_path or not yaml_path.exists():
        raise ProvidersConfigError(format_missing_providers_yaml_message(vm))

    loaded = None
    try:
        import yaml
        with open(yaml_path, "r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
    except Exception:
        pass
    if not isinstance(loaded, dict):
        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                loaded = _parse_simple_yaml(f.read())
        except Exception as e:
            raise ProvidersConfigError(
                f"[AI Config Error] Failed to read '{yaml_path}': {e}\n{format_missing_providers_yaml_message(vm)}"
            ) from e
    if not isinstance(loaded, dict) or not loaded:
        raise ProvidersConfigError(
            f"[AI Config Error] '{yaml_path}' did not parse into a valid configuration mapping.\n"
            f"{format_missing_providers_yaml_message(vm)}"
        )
    return loaded


def get_stateful_config(vm=None) -> dict:
    cfg = load_providers_config(vm)
    st = cfg.get("stateful")
    if not isinstance(st, dict) or not st:
        raise ProvidersConfigError(
            "[AI Config Error] 'stateful' section is missing or empty in providers.yaml."
        )
    return st



def format_available_models_table(vm=None) -> str:
    """Format configured provider profiles as an aligned, readable table with single-token alias facades."""
    cfg = load_providers_config(vm)
    profiles = cfg.get("profiles") or (cfg.get("stateless", {}).get("profiles", {}) if isinstance(cfg.get("stateless"), dict) else {})
    if not isinstance(profiles, dict) or not profiles:
        return "No models configured."

    try:
        active_info = get_active_provider_info(vm)
    except Exception:
        active_info = {}

    active_key = ""
    for k, v in profiles.items():
        if isinstance(v, dict):
            if k == active_info.get("name") or k == active_info.get("profile"):
                active_key = k
                break
            if v.get("provider") == active_info.get("provider") and v.get("model") == active_info.get("model"):
                active_key = k
                break

    max_k_len = max(len(k) for k in profiles.keys()) if profiles else 25
    max_m_len = max(len(str(v.get("model", ""))) for v in profiles.values()) if profiles else 20
    max_k_len = max(max_k_len, len("Profile Key"))
    max_m_len = max(max_m_len, len("Model"))

    header = f"  {'Profile Key':<{max_k_len}}  {'Model':<{max_m_len}}  Alias (Colon Facade)"
    sep = f"  {'-' * max_k_len}  {'-' * max_m_len}  {'-' * 22}"
    rows = []

    for k, v in profiles.items():
        if not isinstance(v, dict):
            continue
        model_name = str(v.get("model", ""))
        aliases = v.get("aliases", [])
        if isinstance(aliases, str):
            aliases = [aliases]

        single_tokens = [str(a).strip() for a in aliases if str(a).strip() and len(str(a).strip().split()) == 1]
        alias_display = ", ".join(f"{tok} ({tok}:)" for tok in single_tokens) if single_tokens else "-"

        marker = "* " if k == active_key else "  "
        rows.append(f"{marker}{k:<{max_k_len}}  {model_name:<{max_m_len}}  {alias_display}")

    return f"{header}\n{sep}\n" + "\n".join(rows)


def list_stateless_profiles(vm=None) -> list[str]:
    cfg = load_providers_config(vm)
    return list(cfg.get("stateless", {}).get("profiles", {}).keys())


def get_active_stateless_profile(vm=None) -> dict:
    if vm is not None and hasattr(vm, "host") and vm.host.get("ai_stateless_profile"):
        return dict(vm.host["ai_stateless_profile"])
    cfg = load_providers_config(vm)
    stateless = cfg.get("stateless", {})
    profiles = stateless.get("profiles", {})
    if not isinstance(profiles, dict) or not profiles:
        raise ProvidersConfigError(
            "[AI Config Error] 'stateless.profiles' section is missing or empty in providers.yaml."
        )
    default_name = stateless.get("default_profile")
    profile = profiles.get(default_name) if default_name else None
    if not profile:
        profile = next(iter(profiles.values()))
    profile_copy = dict(profile)
    env_model = os.environ.get("OPENAI_MODEL")
    if env_model:
        profile_copy["model"] = env_model
    if vm is not None and hasattr(vm, "host"):
        vm.host["ai_stateless_profile"] = profile_copy
    return profile_copy


def get_active_provider_info(vm=None) -> dict:
    if vm is not None and hasattr(vm, "host") and vm.host.get("ai_active_session_id"):
        st = get_stateful_config(vm)
        model = vm.host.get("ai_stateful_model") or st.get("model", "gpt-6-luna")
        reasoning = vm.host.get("ai_stateful_reasoning") or st.get("reasoning") or "none"
        return {
            "provider": st.get("provider", "OpenAI"),
            "model": str(model),
            "reasoning": str(reasoning),
        }
    prof = get_active_stateless_profile(vm)
    model = prof.get("model", "gpt-4o-mini")
    reasoning = prof.get("reasoning", os.environ.get("OPENAI_REASONING_EFFORT", "none"))
    return {
        "provider": prof.get("provider", "OpenAI"),
        "model": str(model),
        "reasoning": str(reasoning),
    }


def has_valid_api_key(vm=None) -> bool:
    load_dotenv()
    try:
        prof = get_active_stateless_profile(vm)
    except ProvidersConfigError:
        return False
    api_key_env = prof.get("api_key_env", "OPENAI_API_KEY")
    if api_key_env == "OLLAMA_API_KEY":
        return True
    return bool(os.environ.get(api_key_env, "").strip())


def select_startup_stateless_profile(vm=None) -> tuple[bool, str | None]:
    """Keep the active profile when usable; otherwise select first configured profile with credentials."""
    load_dotenv()
    if has_valid_api_key(vm):
        return True, None

    try:
        profiles = load_providers_config(vm).get("stateless", {}).get("profiles", {})
    except ProvidersConfigError:
        return False, None
    for name, profile in profiles.items():
        api_key_env = profile.get("api_key_env", "OPENAI_API_KEY")
        if api_key_env == "OLLAMA_API_KEY" or os.environ.get(api_key_env, "").strip():
            ok, _message = apply_stateless_provider(vm, name)
            if ok:
                return True, name
    return False, None


def _normalize_base_endpoint(url: str | None) -> str:
    return (url or "").strip().rstrip("/").lower()


def _is_stateful_compatible_profile(vm, profile: dict | None) -> bool:
    """Return True if profile's provider and endpoint match the configured Stateful endpoint."""
    if not isinstance(profile, dict):
        return False
    st_cfg = get_stateful_config(vm)
    st_provider = (st_cfg.get("provider") or "OpenAI").strip().lower()
    st_endpoint = _normalize_base_endpoint(st_cfg.get("endpoint") or "https://api.openai.com/v1")
    prof_provider = (profile.get("provider") or "").strip().lower()
    prof_endpoint = _normalize_base_endpoint(profile.get("endpoint") or "https://api.openai.com/v1")
    return prof_provider == st_provider and prof_endpoint == st_endpoint


def _update_stateful_session_model(vm, session_id: str, model: str, reasoning: str = None) -> tuple[bool, str]:
    """Update the active Stateful remote session's model/reasoning in-place via POST /sessions/{id}."""
    st_cfg = get_stateful_config(vm)
    st_provider = st_cfg.get("provider", "OpenAI")
    agent_patch = {"model": model}
    norm_reasoning = None
    if reasoning is not None and str(reasoning).strip():
        norm_reasoning = str(reasoning).strip().lower()
        agent_patch["reasoning"] = {"effort": norm_reasoning}

    encoded_id = urllib.parse.quote(session_id, safe="")
    try:
        with _api_request(
            "POST",
            f"/sessions/{encoded_id}",
            payload={"agent": agent_patch},
            timeout=30,
            vm=vm,
            operation="update stateful session model",
        ) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
            data = json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            err_body = str(e)
        err_msg = err_body
        try:
            err_json = json.loads(err_body)
            if isinstance(err_json, dict):
                err_obj = err_json.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    err_msg = err_obj["message"]
                elif err_json.get("message"):
                    err_msg = err_json["message"]
        except Exception:
            pass
        return False, (
            f"[Provider Refused] Failed to update Stateful session '{session_id}' to model '{model}' "
            f"(HTTP {e.code}): {err_msg}\n"
            f"Guidance:\n"
            f"  1. Active Stateful session '{session_id}' was kept intact.\n"
            f"  2. Choose a supported {st_provider} Agents API model (e.g. '/model {st_provider} gpt-6.1-terra').\n"
            f"  3. Or run '/ai-new' to exit Stateful mode before switching to a Stateless model."
        )
    except Exception as e:
        return False, f"[Provider Error] Failed to update Stateful session '{session_id}' to model '{model}': {e}"

    agent_resp = data.get("agent") if isinstance(data, dict) and isinstance(data.get("agent"), dict) else {}
    updated_model = str(agent_resp.get("model") or model)
    updated_reasoning = norm_reasoning
    if updated_reasoning is None and isinstance(agent_resp.get("reasoning"), dict):
        eff = agent_resp["reasoning"].get("effort")
        if eff:
            updated_reasoning = str(eff).strip().lower()

    if vm is not None and hasattr(vm, "host"):
        vm.host["ai_stateful_model"] = updated_model
        if updated_reasoning is not None:
            vm.host["ai_stateful_reasoning"] = updated_reasoning

    eff_disp = updated_reasoning or (vm.host.get("ai_stateful_reasoning") if vm is not None and hasattr(vm, "host") else None) or "none"
    reasoning_str = f" (Reasoning: {eff_disp})" if eff_disp and str(eff_disp).lower() != "none" else ""
    return True, f"[AI] Updated Stateful session '{session_id}' to {st_provider} | {updated_model}{reasoning_str}."


def apply_stateless_provider(vm, spec: str, reasoning: str = None) -> tuple[bool, str]:
    load_dotenv()
    spec = (spec or "").strip()
    if not spec:
        return False, "[Provider Error] Provider or model specification cannot be empty."

    if reasoning is None:
        parts = re.split(r"[,，]", spec, maxsplit=1)
        if len(parts) == 2:
            cand_target, cand_reasoning = parts[0].strip(), parts[1].strip()
            if cand_reasoning.lower() in ("none", "low", "medium", "high"):
                spec = cand_target
                reasoning = cand_reasoning.capitalize()
        else:
            m = re.search(r"\bwith\s+(low|medium|high|none)\s+(?:reasoning|effort)\b", spec, re.I)
            if m:
                reasoning = m.group(1).capitalize()
                spec = spec[:m.start()].strip()

    try:
        cfg = load_providers_config(vm)
    except ProvidersConfigError as e:
        return False, str(e)
    profiles = cfg.get("stateless", {}).get("profiles", {})
    spec_clean = spec.strip().lower()
    spec_tokens = set(re.findall(r"[a-z0-9]+", spec_clean))

    def _score_profile(k: str, p: dict) -> int:
        k_lower = k.lower()
        if k_lower == spec_clean:
            return 1000
        if p.get("model", "").lower() == spec_clean:
            return 500
        for a in p.get("aliases", []):
            if a.lower() == spec_clean:
                return 400
        if p.get("provider", "").lower() == spec_clean:
            return 300

        score = 0
        provider = p.get("provider", "").lower()
        model = p.get("model", "").lower()
        model_tokens = set(re.findall(r"[a-z0-9]+", model))
        key_tokens = set(re.findall(r"[a-z0-9]+", k_lower))

        if provider and provider in spec_tokens:
            score += 50
        elif provider and not (provider in spec_tokens):
            all_known_providers = {prof.get("provider", "").lower() for prof in profiles.values()} - {""}
            if any(kp in spec_tokens for kp in all_known_providers):
                score -= 100

        if model_tokens and model_tokens.issubset(spec_tokens):
            score += 40
        elif any(t in spec_tokens for t in model_tokens):
            score += 20

        for a in p.get("aliases", []):
            a_tokens = set(re.findall(r"[a-z0-9]+", a.lower()))
            if a_tokens and a_tokens.issubset(spec_tokens):
                score += 30
                break

        if key_tokens and key_tokens.issubset(spec_tokens):
            score += 30

        return score

    best_match = None
    best_key = None
    best_score = 0

    for k, p in profiles.items():
        s = _score_profile(k, p)
        if s > best_score:
            best_score = s
            best_key, best_match = k, p

    active_session_id = vm.host.get("ai_active_session_id") if (vm is not None and hasattr(vm, "host")) else None

    if active_session_id:
        st_cfg = get_stateful_config(vm)
        st_provider_lower = (st_cfg.get("provider") or "OpenAI").strip().lower()
        non_stateful_providers = {
            (p.get("provider") or "").strip().lower()
            for p in profiles.values()
            if not _is_stateful_compatible_profile(vm, p)
        } - {""}
        has_non_stateful_provider_token = any(np in spec_tokens for np in non_stateful_providers)

        if not best_match or (not _is_stateful_compatible_profile(vm, best_match) and best_score < 50 and not has_non_stateful_provider_token):
            if not has_non_stateful_provider_token:
                target_model = re.sub(rf"^{re.escape(st_provider_lower)}\s+", "", spec.strip(), flags=re.I).strip()
                if target_model and target_model.lower() != st_provider_lower:
                    return _update_stateful_session_model(vm, active_session_id, target_model, reasoning=reasoning)
            available = ", ".join(list_stateless_profiles(vm))
            return False, f"[Provider Error] Unknown provider or model '{spec}'. Available profiles: {available}"

    if not best_match:
        available = ", ".join(list_stateless_profiles(vm))
        return False, f"[Provider Error] Unknown provider or model '{spec}'. Available profiles: {available}"

    matched_key, matched_profile = best_key, best_match

    if active_session_id:
        st_cfg = get_stateful_config(vm)
        st_provider_lower = (st_cfg.get("provider") or "OpenAI").strip().lower()
        if not _is_stateful_compatible_profile(vm, matched_profile):
            cur_info = get_active_provider_info(vm)
            cur_provider = cur_info.get("provider", st_cfg.get("provider", "OpenAI"))
            cur_model = cur_info.get("model", st_cfg.get("model", "gpt-6-luna"))
            req_provider = matched_profile.get("provider", "Stateless")
            req_model = matched_profile.get("model", matched_key)
            refusal_msg = (
                f"[Provider Refused] Cannot switch to Stateless provider '{req_provider} | {req_model}' "
                f"while in Stateful mode (active remote session: {active_session_id}, provider: {cur_provider} | {cur_model}).\n"
                f"Guidance:\n"
                f"  1. To switch models within this Stateful session, choose an {cur_provider} Agents API compatible model (e.g. '/model {cur_provider} gpt-6.1-terra').\n"
                f"  2. For a one-shot task using '{req_provider} | {req_model}' without leaving Stateful mode, use:\n"
                f"     with-model {matched_key} subagent: <prompt>\n"
                f"  3. To exit Stateful mode and return to local Stateless mode first, run:\n"
                f"     /ai-new\n"
                f"     and then switch provider again."
            )
            return False, refusal_msg

        exact_aliases = [a.lower() for a in matched_profile.get("aliases", [])]
        is_exact = (
            matched_key.lower() == spec_clean
            or matched_profile.get("model", "").lower() == spec_clean
            or spec_clean in exact_aliases
        )
        if is_exact:
            target_model = matched_profile.get("model") or spec.strip()
        else:
            stripped = re.sub(rf"^{re.escape(st_provider_lower)}\s+", "", spec.strip(), flags=re.I).strip()
            target_model = stripped if (stripped and stripped.lower() != st_provider_lower) else (matched_profile.get("model") or spec.strip())
        target_reasoning = reasoning if reasoning is not None else (matched_profile.get("reasoning") if is_exact else None)
        return _update_stateful_session_model(vm, active_session_id, target_model, reasoning=target_reasoning)

    active = dict(matched_profile)
    api_key_env = active.get("api_key_env", "OPENAI_API_KEY")
    api_key = os.environ.get(api_key_env, "").strip()

    if not api_key and api_key_env != "OLLAMA_API_KEY":
        return False, f"[Provider Error] API key '{api_key_env}' is not set in environment or .env."

    if reasoning is not None:
        active["reasoning"] = reasoning.capitalize() if reasoning.lower() in ("low", "medium", "high") else reasoning

    if vm is not None and hasattr(vm, "host"):
        vm.host["ai_stateless_profile"] = active

    if active.get("reasoning"):
        os.environ["OPENAI_REASONING_EFFORT"] = active["reasoning"]

    reasoning_disp = active.get("reasoning", "")
    reasoning_str = f" (Reasoning: {reasoning_disp})" if reasoning_disp and reasoning_disp.lower() != "none" else ""
    return True, f"[AI] Switched Stateless provider to {active.get('provider')} | {active.get('model')}{reasoning_str}."


_RESERVED_AI_ALIAS_WORDS = frozenset({
    "ai:", "AI:", "aside:", "subagent:",
    "herdr:", "ai-cleanup:", "py:", "py::",
})


def get_first_single_token_alias_profiles(vm=None) -> list[tuple[str, str]]:
    """Return [(word_name, profile_key), ...] from each profile's first single-token alias."""
    yaml_path = get_providers_yaml_path(vm)
    if yaml_path is None:
        return []
    try:
        cfg = load_providers_config(vm)
    except Exception:
        return []
    profiles = None
    if isinstance(cfg, dict):
        stateless = cfg.get("stateless")
        if isinstance(stateless, dict) and isinstance(stateless.get("profiles"), dict):
            profiles = stateless["profiles"]
        elif isinstance(cfg.get("profiles"), dict):
            profiles = cfg["profiles"]
    if not isinstance(profiles, dict):
        return []

    seen: set[str] = set()
    results: list[tuple[str, str]] = []
    for profile_key, prof in profiles.items():
        if not isinstance(prof, dict):
            continue
        aliases = prof.get("aliases")
        if not isinstance(aliases, list) or not aliases:
            continue
        first = aliases[0]
        if not isinstance(first, str):
            continue
        alias_clean = first.strip()
        if not alias_clean or any(ch.isspace() for ch in alias_clean):
            continue
        word_name = alias_clean.lower()
        if not word_name.endswith(":"):
            word_name += ":"
        if word_name in _RESERVED_AI_ALIAS_WORDS or word_name in seen:
            continue
        seen.add(word_name)
        results.append((word_name, str(profile_key)))
    return results


class _TeeByteBuffer:
    """Mirror raw byte writes (e.g. sys.stdout.buffer.write) safely via incremental UTF-8 decoding."""
    def __init__(self, tee_output, target_buffer):
        import codecs
        self._tee = tee_output
        self._target_buffer = target_buffer
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    def write(self, data):
        if isinstance(data, memoryview):
            raw = data.tobytes()
        elif isinstance(data, (bytes, bytearray)):
            raw = bytes(data)
        else:
            return self._tee.write(str(data))
        text = self._decoder.decode(raw)
        if text:
            if self._target_buffer is not None:
                try:
                    self._target_buffer.write(text.encode("utf-8"))
                    self._target_buffer.flush()
                except Exception:
                    pass
                io.StringIO.write(self._tee, text)
            else:
                self._tee.write(text)
        return len(raw)

    def flush(self):
        if self._target_buffer is not None:
            try:
                self._target_buffer.flush()
            except Exception:
                pass
        else:
            try:
                self._tee.target.flush()
            except Exception:
                pass


class TeeOutput(io.StringIO):
    """Mirror stdout to both the original stream and an internal buffer."""
    def __init__(self, target, on_first_write=None):
        super().__init__()
        self.target = target
        self.buffer = _TeeByteBuffer(self, getattr(target, "buffer", None))
        self._on_first_write = on_first_write

    def write(self, s):
        if s and self._on_first_write is not None:
            cb = self._on_first_write
            self._on_first_write = None
            try:
                cb()
            except Exception:
                pass
        try:
            self.target.write(s)
            self.target.flush()
        except Exception:
            pass
        return super().write(s)


def init_diagnostics(vm, *, database_path=None, force=False):
    """Initialize SQLite-backed diagnostic logging for the peforth runtime."""
    if not force and getattr(vm, "_diagnostics_initialized", False):
        return vm.host.get("diagnostic_log")
    if force:
        old_logger = vm.host.pop("diagnostic_log", None)
        if old_logger is not None:
            try:
                old_logger.close()
            except Exception:
                pass
    vm._diagnostics_initialized = True

    load_dotenv()
    logging_cfg = load_app_config(vm).get("logging", {})
    log_mode = str(logging_cfg.get("level") or "normal").strip().lower()
    if log_mode not in ("disabled", "normal", "verbose"):
        log_mode = "normal"
    try:
        max_output_bytes = int(logging_cfg.get("max_output_bytes", _DEFAULT_LOG_MAX_OUTPUT_BYTES))
    except (TypeError, ValueError):
        max_output_bytes = _DEFAULT_LOG_MAX_OUTPUT_BYTES
    vm.host["diagnostic_log_mode"] = log_mode
    vm.host["diagnostic_max_output_bytes"] = max(0, max_output_bytes)
    if log_mode == "disabled":
        return None

    try:
        from diagnostic_log import DiagnosticLog
    except ImportError:
        try:
            from peforth.diagnostic_log import DiagnosticLog
        except ImportError:
            return None

    try:
        env = "windows" if os.name == "nt" else "wsl"
        if database_path is None:
            database_path = _diagnostic_db_path(None)

        logger = DiagnosticLog(database_path, environment=env)
        file_dir = vm.host.get("__file__dir__") if (vm is not None and hasattr(vm, "host")) else None
        runtime_dir = Path(file_dir).resolve() if file_dir else Path(__file__).resolve().parent
        metadata = {
            "argv": sys.argv,
            "version": get_version(),
        }
        runtime_id = logger.start_runtime(
            source_path=_reported_source_path(runtime_dir, vm=vm),
            runtime_path=str(runtime_dir),
            runtime_version=sys.version.split()[0],
            metadata=metadata,
        )
        vm.host["diagnostic_log"] = logger
        vm.host["diagnostic_runtime_id"] = runtime_id

        def _cleanup():
            try:
                logger.finish_runtime(runtime_id)
            except Exception:
                pass
            try:
                logger.close()
            except Exception:
                pass
        atexit.register(_cleanup)
        return logger
    except Exception:
        return None


def _ensure_local_session_id(vm) -> str:
    """Return or generate the current local Stateless session ID (local_<16-hex>)."""
    local_id = vm.host.get("ai_local_session_id")
    if not local_id:
        local_id = f"local_{uuid.uuid4().hex[:16]}"
        vm.host["ai_local_session_id"] = local_id
    return local_id


def _current_diagnostic_session_id(vm) -> str | None:
    """Return the active remote session ID (sess_...) or local Stateless session ID (local_...)."""
    return vm.host.get("ai_active_session_id") or vm.host.get("ai_local_session_id")


def _log_event(vm, event_type, turn_id=None, *, payload=None, call_id=None,
               operation=None, http_method=None, url=None, http_status=None,
               elapsed_ms=None, content_id=None, error=None, error_message=None,
               session_id=None):
    """Append a diagnostic event to the timeline table if logging is enabled."""
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    if logger is None or runtime_id is None:
        return None
    try:
        return logger.append_event(
            runtime_id, turn_id, event_type,
            session_id=session_id if session_id is not None else _current_diagnostic_session_id(vm),
            call_id=call_id,
            operation=operation,
            http_method=http_method,
            url=url,
            http_status=http_status,
            elapsed_ms=elapsed_ms,
            content_id=content_id,
            payload=payload,
            error_type=type(error).__name__ if error is not None else None,
            error_message=(
                error_message
                if error_message is not None
                else (str(error) if error is not None else None)
            ),
        )
    except Exception:
        return None


def _log_tool_result_submitted(vm, turn_id, call_id, operation, result_text):
    """Store a byte-bounded tool result in contents (deduplicated) and log tool_result_submitted."""
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    if logger is None or runtime_id is None:
        return None
    text = result_text if isinstance(result_text, str) else ("" if result_text is None else str(result_text))
    max_bytes = int(vm.host.get("diagnostic_max_output_bytes", _DEFAULT_LOG_MAX_OUTPUT_BYTES) or 0)
    stored_text, was_truncated, orig_bytes = _truncate_text_by_bytes(text, max_bytes)
    content_id = None
    try:
        content_id = logger.store_content("tool_result", stored_text)
    except Exception:
        content_id = None
    payload = None
    if was_truncated:
        payload = {
            "truncated": True,
            "original_bytes": orig_bytes,
            "stored_bytes": len(stored_text.encode("utf-8", errors="replace")),
        }
    return _log_event(
        vm, "tool_result_submitted",
        turn_id=turn_id,
        call_id=call_id,
        operation=operation,
        content_id=content_id,
        payload=payload,
    )


def get_max_tool_result_bytes(vm=None) -> int:
    """Resolve the LLM tool-result byte cap from VM override or config.yaml ai.max_tool_result_bytes."""
    if vm is not None and hasattr(vm, "host") and vm.host.get("ai_max_tool_result_bytes") is not None:
        try:
            return max(0, int(vm.host["ai_max_tool_result_bytes"]))
        except (TypeError, ValueError):
            pass
    ai_cfg = load_app_config(vm).get("ai", {})
    if isinstance(ai_cfg, dict):
        try:
            return max(0, int(ai_cfg.get("max_tool_result_bytes", _DEFAULT_MAX_TOOL_RESULT_BYTES)))
        except (TypeError, ValueError):
            pass
    return _DEFAULT_MAX_TOOL_RESULT_BYTES


def _truncate_head_tail_by_bytes(
    text: str,
    max_bytes: int,
    *,
    notice: str | None = None,
    head_ratio: float = 0.6,
) -> tuple[str, bool, int]:
    """Truncate text to at most max_bytes UTF-8 bytes preserving head (60%) and tail (40%)."""
    if not text:
        return "", False, 0
    raw = text.encode("utf-8", errors="replace")
    orig_len = len(raw)
    if max_bytes <= 0 or orig_len <= max_bytes:
        return text, False, orig_len
    marker = notice or f"\n\n... [TRUNCATED: original output was {orig_len} bytes; showing head and tail] ...\n\n"
    marker_bytes = len(marker.encode("utf-8", errors="replace"))
    body_budget = max_bytes - marker_bytes
    if body_budget < 32:
        # Budget is smaller than full notice; keep compact head+tail + short suffix
        short_marker = f"\n...[truncated {orig_len}B]...\n"
        short_len = len(short_marker.encode("utf-8"))
        avail = max(16, max_bytes - short_len)
        h = max(8, int(avail * head_ratio))
        t = max(0, avail - h)
        head_s = raw[:h].decode("utf-8", errors="ignore")
        tail_s = raw[-t:].decode("utf-8", errors="ignore") if t > 0 else ""
        return f"{head_s}{short_marker}{tail_s}", True, orig_len
    head_budget = int(body_budget * head_ratio)
    tail_budget = body_budget - head_budget
    head_s = raw[:head_budget].decode("utf-8", errors="ignore")
    tail_s = raw[-tail_budget:].decode("utf-8", errors="ignore") if tail_budget > 0 else ""
    return f"{head_s}{marker}{tail_s}", True, orig_len


def _save_tool_overflow_file(
    vm,
    full_text: str,
    *,
    call_id: str | None = None,
    operation: str | None = None,
) -> Path | None:
    """Persist oversized untruncated tool output into runtime.tmp_dir for on-demand AI inspection."""
    try:
        tmp_dir = get_tmp_dir(vm)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        safe_op = re.sub(r"[^A-Za-z0-9_-]+", "_", str(operation or "tool")).strip("_") or "tool"
        safe_cid = re.sub(r"[^A-Za-z0-9_-]+", "_", str(call_id or "")).strip("_") or uuid.uuid4().hex[:12]
        out_path = tmp_dir / f"tool_output_{safe_op}_{safe_cid}.txt"
        out_path.write_text(full_text, encoding="utf-8", errors="replace")
        return out_path
    except Exception:
        return None


def _prepare_tool_result_for_llm(
    vm,
    result,
    *,
    call_id: str | None = None,
    operation: str | None = None,
) -> str:
    """Unified LLM exit gate for all tool results (Head+Tail truncation + tmp_dir overflow file)."""
    full_text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    max_bytes = get_max_tool_result_bytes(vm)
    orig_bytes = len(full_text.encode("utf-8", errors="replace"))
    if max_bytes <= 0 or orig_bytes <= max_bytes:
        return full_text

    overflow_path = _save_tool_overflow_file(vm, full_text, call_id=call_id, operation=operation)
    if overflow_path is not None:
        notice = (
            f"\n\n... [TRUNCATED: original output was {orig_bytes} bytes; showing head and tail. "
            f"Full output saved to: {overflow_path}] ...\n\n"
        )
    else:
        notice = f"\n\n... [TRUNCATED: original output was {orig_bytes} bytes; showing head and tail] ...\n\n"

    # Keep valid JSON structure for peforth_run_forth results so LLM and ai-distill can parse cleanly.
    if isinstance(result, dict) and operation == "peforth_run_forth":
        trimmed = dict(result)
        trimmed["truncated"] = True
        trimmed["original_bytes"] = orig_bytes
        if overflow_path is not None:
            trimmed["overflow_file"] = str(overflow_path)

        stdout_str = str(trimmed.get("stdout") or "")
        dstack_list = list(trimmed.get("dstack") or [])
        wrapper_base = dict(trimmed)
        wrapper_base["stdout"] = ""
        wrapper_base["dstack"] = []
        wrapper_overhead = len(json.dumps(wrapper_base, ensure_ascii=False).encode("utf-8"))
        content_budget = max(256, max_bytes - wrapper_overhead - 128)

        stdout_bytes = len(stdout_str.encode("utf-8", errors="replace"))
        dstack_bytes = len(json.dumps(dstack_list, ensure_ascii=False).encode("utf-8"))
        total_content = max(1, stdout_bytes + dstack_bytes)

        if stdout_bytes > 0 and dstack_bytes > 0:
            stdout_budget = max(128, int(content_budget * (stdout_bytes / total_content)))
            dstack_budget = max(128, content_budget - stdout_budget)
        elif stdout_bytes > 0:
            stdout_budget = content_budget
            dstack_budget = 0
        else:
            stdout_budget = 0
            dstack_budget = content_budget

        if stdout_bytes > stdout_budget > 0:
            trimmed["stdout"], _, _ = _truncate_head_tail_by_bytes(stdout_str, stdout_budget, notice=notice)

        if dstack_list and dstack_bytes > dstack_budget > 0:
            # Cap count first if huge list, then head+tail cap each entry proportionally
            if len(dstack_list) > 20:
                omitted = len(dstack_list) - 10
                dstack_list = dstack_list[:5] + [f"... ({omitted} stack items omitted) ..."] + dstack_list[-5:]
            per_item_budget = max(64, dstack_budget // max(1, len(dstack_list)))
            trimmed_dstack = []
            for item in dstack_list:
                item_s = str(item)
                if len(item_s.encode("utf-8", errors="replace")) > per_item_budget:
                    item_s, _, _ = _truncate_head_tail_by_bytes(item_s, per_item_budget)
                trimmed_dstack.append(item_s)
            trimmed["dstack"] = trimmed_dstack

        candidate = json.dumps(trimmed, ensure_ascii=False)
        if len(candidate.encode("utf-8", errors="replace")) <= max_bytes:
            return candidate
        # Final tight pass if JSON escaping expanded bytes slightly over max_bytes
        if trimmed.get("stdout"):
            trimmed["stdout"], _, _ = _truncate_head_tail_by_bytes(
                str(trimmed["stdout"]), max(128, content_budget // 2)
            )
        if trimmed.get("dstack"):
            trimmed["dstack"] = [
                _truncate_head_tail_by_bytes(str(x), max(64, content_budget // (2 * max(1, len(trimmed["dstack"])))))[0]
                for x in trimmed["dstack"][:4]
            ]
        return json.dumps(trimmed, ensure_ascii=False)

    truncated_text, _, _ = _truncate_head_tail_by_bytes(full_text, max_bytes, notice=notice)
    return truncated_text


def _truncate_text_by_bytes(text: str, max_bytes: int) -> tuple[str, bool, int]:
    """Truncate text to at most max_bytes UTF-8 bytes (0 = unlimited). Returns (text, truncated, original_bytes)."""
    if not text:
        return "", False, 0
    raw = text.encode("utf-8", errors="replace")
    orig_len = len(raw)
    if max_bytes <= 0 or orig_len <= max_bytes:
        return text, False, orig_len
    cut = raw[:max_bytes].decode("utf-8", errors="ignore")
    return cut + f"\n...[truncated {orig_len - max_bytes} bytes]", True, orig_len


def _build_forth_exec_log_payload(vm, stdout_text: str, error_msg: str | None) -> dict:
    """Build payload for forth_execution_finished, enriching with tool_result metadata in verbose mode."""
    max_bytes = int(vm.host.get("diagnostic_max_output_bytes", _DEFAULT_LOG_MAX_OUTPUT_BYTES) or 0)
    truncated_stdout, was_truncated, orig_bytes = _truncate_text_by_bytes(stdout_text, max_bytes)
    payload = {
        "stdout": truncated_stdout,
        "error": error_msg,
    }
    if was_truncated:
        payload["stdout_truncated"] = True
        payload["stdout_original_bytes"] = orig_bytes
    if vm.host.get("diagnostic_log_mode") == "verbose" and vm.dstack:
        tos = vm.dstack[-1]
        if isinstance(tos, dict):
            tool_meta = {}
            for k in ("returncode", "status_code", "url", "method", "timed_out", "disabled", "command", "error", "path", "size"):
                if k in tos:
                    tool_meta[k] = tos[k]
            for text_key in ("stdout", "stderr", "response", "body"):
                if text_key in tos and isinstance(tos[text_key], str) and tos[text_key]:
                    t_val, t_trunc, t_orig = _truncate_text_by_bytes(tos[text_key], max_bytes)
                    tool_meta[text_key] = t_val
                    if t_trunc:
                        tool_meta[f"{text_key}_truncated"] = True
                        tool_meta[f"{text_key}_original_bytes"] = t_orig
            if tool_meta:
                payload["tool_result"] = tool_meta
    return payload


def _finish_turn(vm, turn_id, *, output_text=None, output_status="complete", status="completed", error=None):
    """Mark a turn finished and append the completion/failure event in the timeline."""
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    if logger is None or runtime_id is None or turn_id is None:
        return
    try:
        logger.finish_turn(
            turn_id,
            output_text=output_text,
            output_status=output_status,
            status=status,
            error_type=type(error).__name__ if error is not None else None,
            error_message=str(error) if error is not None else None,
        )
        event_type = {
            "completed": "ai_turn_completed",
            "cancelled": "ai_turn_cancel_requested",
        }.get(status, "ai_turn_failed")
        logger.append_event(
            runtime_id, turn_id, event_type,
            session_id=_current_diagnostic_session_id(vm),
            error_type=type(error).__name__ if error is not None else None,
            error_message=str(error) if error is not None else None,
        )
    except Exception:
        pass


def log_heartbeat(vm, message="heartbeat"):
    """Record an AI heartbeat in the diagnostic log for watchdog progress tracking."""
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    if logger is None or runtime_id is None:
        return False
    try:
        logger.append_event(
            runtime_id, vm.host.get("ai_current_turn_id"), "ai_heartbeat",
            payload={"message": str(message)}
        )
        return True
    except Exception:
        return False


def _detect_user_lang(prompt: str | None) -> str:
    """Detect user preferred language ('zh' if prompt contains Chinese characters, else 'en')."""
    if prompt and re.search(r"[\u4e00-\u9fff]", prompt):
        return "zh"
    return "en"


class _AITaskCancelledError(KernelError):
    """Raised when the user chooses 'Cancel this AI task' during security approval."""


# --- Unified Human-Pause & Mainstream Session Lock ---

def get_paused_ai_task(vm):
    """Return the currently paused mainstream AI Task, cleaning stale finished entries.

    A task holds the mainstream session lock only while its status is 'paused'.
    Completed, aborted, or failed tasks are automatically cleared so stale
    references can never permanently lock the session.
    """
    task = vm.host.get("pending_ai_task")
    if task is None:
        vm.host.pop("pending_ai_pause", None)
        return None
    status = getattr(task, "status", None)
    if status == "paused":
        return task
    if status in ("done", "aborted", "failed"):
        vm.host["pending_ai_task"] = None
        vm.host.pop("pending_ai_pause", None)
    return None


def _format_pending_pause_guidance(vm, action_label: str) -> str:
    """Build a consistent, reason-aware guidance message when mainstream session is locked."""
    info = vm.host.get("pending_ai_pause") or {}
    summary = info.get("summary") or "an AI task is paused awaiting your decision"
    options_hint = info.get("options_hint") or "/resume, /cancel, or /steer <instruction>"
    return (
        f"[AI] Cannot run {action_label} while {summary}. "
        f"Resolve the paused task first ({options_hint}), "
        "or use aside: <question> for a read-only question."
    )


def assert_no_pending_ai_task(vm, action_label: str) -> None:
    """Reject mainstream session turns or mutations while an AI task is paused."""
    if get_paused_ai_task(vm) is not None:
        raise KernelError(_format_pending_pause_guidance(vm, action_label))


def _pause_for_human(
    vm,
    task,
    *,
    reason: str,
    summary: str,
    options_hint: str,
    extra_host_state: dict | None = None,
):
    """Single cooperative suspension primitive for all AI human-in-the-loop pauses.

    Guarantees:
    1. Single-pending-task invariant: never allows nested pauses that would
       overwrite or orphan an outer paused AI task.
    2. Clean separation between 'actively executing inside an AI tool' (in_ai_task)
       and 'suspended awaiting human decision' (pending_ai_task): active tool
       execution state is saved and cleared during pause, and restored ONLY if
       the task is resumed (never leaked to REPL commands, aside:, or /steer).
    3. Automatic lock cleanup upon resume or cancellation (GeneratorExit).
    """
    existing = get_paused_ai_task(vm)
    if existing is not None and existing is not task:
        info = vm.host.get("pending_ai_pause") or {}
        existing_summary = info.get("summary") or "another AI task is paused"
        raise KernelError(
            f"Cannot pause for {summary} while {existing_summary}. "
            "Resolve the paused task first (/resume, /cancel, or /steer)."
        )

    saved_in_ai_task = vm.host.get("in_ai_task")
    saved_base_depth = vm.host.get("ai_task_base_frame_depth")
    saved_call_id = vm.host.get("ai_current_call_id")
    saved_turn_id = vm.host.get("ai_current_turn_id")

    vm.host["in_ai_task"] = None
    vm.host.pop("ai_task_base_frame_depth", None)
    vm.host.pop("ai_current_call_id", None)
    vm.host["ai_current_turn_id"] = None

    vm.host["pending_ai_task"] = task
    vm.host["pending_ai_pause"] = {
        "reason": reason,
        "task": task,
        "summary": summary,
        "options_hint": options_hint,
    }
    extra_keys = []
    if extra_host_state:
        for key, value in extra_host_state.items():
            vm.host[key] = value
            extra_keys.append(key)

    resumed = False
    try:
        yield vm.pause()
        resumed = True
    finally:
        for key in extra_keys:
            vm.host.pop(key, None)
        if vm.host.get("pending_ai_task") is task:
            vm.host["pending_ai_task"] = None
        if (vm.host.get("pending_ai_pause") or {}).get("task") is task:
            vm.host.pop("pending_ai_pause", None)
        if resumed:
            vm.host["in_ai_task"] = saved_in_ai_task
            if saved_base_depth is not None:
                vm.host["ai_task_base_frame_depth"] = saved_base_depth
            if saved_call_id is not None:
                vm.host["ai_current_call_id"] = saved_call_id
            vm.host["ai_current_turn_id"] = saved_turn_id


def _cleanup_turn_task_state(vm, *, owns_mainstream_lock: bool) -> None:
    """Clear task-scoped trust and pending lock state when a mainstream turn ends.

    Isolated turns (subagent, aside, one-shot isolated/image) do not own the
    mainstream session lock and must never clear an outer paused task's state.
    """
    if not owns_mainstream_lock:
        return
    trusted_tasks = vm.host.get("trusted_ai_tasks")
    if trusted_tasks is not None:
        trusted_tasks.clear()
    vm.host.pop("pre_trust_next_ai_task", None)
    cur_task = vm._active[-1] if getattr(vm, "_active", None) else None
    pending = vm.host.get("pending_ai_task")
    if pending is not None and (cur_task is None or pending is cur_task):
        vm.host["pending_ai_task"] = None
        if (vm.host.get("pending_ai_pause") or {}).get("task") is pending:
            vm.host.pop("pending_ai_pause", None)


def _format_forth_proposal_header(purpose: str, source: str) -> str:
    return (
        f"\n{_ANSI_YELLOW_BOLD}[AI Proposes Forth Code]{_ANSI_RESET}\n"
        f"{_ANSI_YELLOW}Purpose: {purpose}\n"
        f"Source:\n"
        f"{source.strip()}{_ANSI_RESET}\n"
    )


def _flush_pending_forth_proposal(vm, stream=None) -> None:
    pending = vm.host.get("ai_pending_forth_proposal") if hasattr(vm, "host") else None
    if not isinstance(pending, dict) or pending.get("shown"):
        return
    pending["shown"] = True
    out = stream or sys.__stdout__
    out.write(_format_forth_proposal_header(pending.get("purpose", ""), pending.get("source", "")))
    out.flush()


def install_security_guard(vm):
    """Install security decorator on vm.call to protect against unsafe AI execution."""
    init_diagnostics(vm)
    if getattr(vm, "_security_guard_installed", False):
        return
    vm._security_guard_installed = True

    original_call = vm.call

    def security_aware_call(operation):
        task = vm.task
        in_ai_task = vm.host.get("in_ai_task")

        # Security check applies only when running inside an AI Task context
        if in_ai_task is not None and task is in_ai_task:
            if vm.host.get("in_approval"):
                yield from original_call(operation)
                return

            resolved = vm._resolve(operation)

            # Containers (tuples of colon steps) and Literals are internal execution constructs;
            # their contained steps or values are dispatched individually through vm.call.
            import projectk
            if isinstance(resolved, (tuple, list, projectk.Literal)):
                yield from original_call(operation)
                return

            # Inherited Frame Safety:
            # If the current execution is within a Frame whose word is marked safe=True,
            # internal helper operations (like unannotated python closures) within this
            # parent frame inherit safety and execute freely.
            # Frames below ai_task_base_frame_depth belong to the outer orchestrator
            # (such as ai: or (ai)) and must never leak safety to untrusted AI code.
            base_depth = vm.host.get("ai_task_base_frame_depth", 0)
            frames = getattr(task, "frames", [])
            relevant_frames = frames[base_depth:] if base_depth < len(frames) else []

            def _is_safe_word(w):
                if getattr(w, "safe", False) is True:
                    return True
                if hasattr(w, "properties") and isinstance(w.properties, dict) and w.properties.get("safe") is True:
                    return True
                if callable(w) and getattr(w, "_safe", False) is True:
                    return True
                return False

            def _is_explicitly_unsafe_word(w):
                if getattr(w, "safe", None) is False:
                    return True
                if hasattr(w, "properties") and isinstance(w.properties, dict) and w.properties.get("safe") is False:
                    return True
                return False

            if any(_is_safe_word(getattr(f, "word", None)) for f in relevant_frames):
                # An explicitly unsafe word (safe=False) must NEVER inherit safety
                if not _is_explicitly_unsafe_word(resolved):
                    yield from original_call(operation)
                    return

            trusted_tasks = vm.host.setdefault("trusted_ai_tasks", set())
            if vm.host.pop("pre_trust_next_ai_task", False):
                trusted_tasks.add(task)
                print(f"[Security] Task {id(task):x} is pre-trusted for this execution.")

            if task not in trusted_tasks:
                if not _is_safe_word(resolved):
                    source_text = getattr(resolved, "source", None)
                    name = getattr(resolved, "name", None)
                    if not name and callable(resolved):
                        import inspect
                        try:
                            fn_src = inspect.getsource(resolved).strip()
                            if fn_src:
                                source_text = source_text or fn_src
                                name = fn_src.splitlines()[0]
                        except Exception:
                            pass
                        if not name:
                            fn_name = getattr(resolved, "__name__", "")
                            if fn_name and fn_name != "<lambda>":
                                name = fn_name
                    if not name:
                        name = source_text if source_text else repr(resolved)
                    if not source_text:
                        source_text = name

                    turn_id = vm.host.get("ai_current_turn_id")
                    call_id = vm.host.get("ai_current_call_id")

                    display_word = name
                    display_source = source_text
                    if name == "</py>" and vm.dstack and isinstance(vm.dstack[-1], str):
                        display_word = "<py>...</py>"
                        display_source = vm.dstack[-1].strip()
                    proposal = {
                        "word": display_word,
                        "source": display_source,
                    }
                    existing_paused = get_paused_ai_task(vm)
                    if existing_paused is not None and existing_paused is not task:
                        info = vm.host.get("pending_ai_pause") or {}
                        existing_summary = info.get("summary") or "another AI task is paused"
                        raise KernelError(
                            f"Security: Word '{display_word}' requires approval, but {existing_summary}. "
                            "Only safe read-only words can run while a mainstream AI task is paused."
                        )

                    _log_event(vm, "approval_requested", turn_id=turn_id,
                               call_id=call_id, operation=name, payload=proposal)

                    nokia_word = vm.tick("nokia")
                    if nokia_word:
                        yield from vm.call(nokia_word)

                    _flush_pending_forth_proposal(vm, stream=sys.__stdout__)
                    sys.__stdout__.write(f"\n{_ANSI_YELLOW_BOLD}[Security] Approval required — Word: {display_word}{_ANSI_RESET}\n")
                    sys.__stdout__.write(
                        f"{_ANSI_YELLOW}"
                        "Task paused for security review. Options:\n"
                        "  /resume                continue and execute this action\n"
                        "  /trust-task resume     trust this task for all remaining actions\n"
                        "  /cancel                stop this task\n"
                        "  /steer <instruction>   redirect AI with new instructions\n"
                        f"{_ANSI_RESET}"
                    )
                    sys.__stdout__.flush()

                    saved_stdout = sys.stdout
                    if isinstance(saved_stdout, TeeOutput):
                        sys.stdout = saved_stdout.target
                    resumed_pause = False
                    try:
                        yield from _pause_for_human(
                            vm,
                            task,
                            reason="security_review",
                            summary=f"security review is pending for '{display_word}'",
                            options_hint="/resume, /trust-task resume, /cancel, or /steer <instruction>",
                            extra_host_state={
                                "pending_security_review": {
                                    "word": display_word,
                                    "task": task,
                                }
                            },
                        )
                        resumed_pause = True
                    finally:
                        if resumed_pause and isinstance(saved_stdout, TeeOutput) and not saved_stdout.closed:
                            sys.stdout = saved_stdout
                    _log_event(vm, "approval_received", turn_id=turn_id,
                               call_id=call_id, operation=name, payload={"decision": "resume"})

        yield from original_call(operation)

    vm.call = security_aware_call


TOOLS_DEFINITION = [
    {
        "type": "function",
        "function": {
            "name": "peforth_search_words",
            "description": "Search the current Forth dictionary (words, category, help, comments, source). Pure read-only.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keyword to search in word names, help strings, or comments."
                    }
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "peforth_search_sessions",
            "description": "Search or read past AI conversations in the local SQLite session mirror (sessions.sqlite3). Read-only. Pass query to search across all sessions, or session_id to read messages from a specific session.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search terms to match against session descriptions and conversation items.",
                    },
                    "session_id": {
                        "type": "string",
                        "description": "Optional session ID (or unambiguous suffix) to read conversation messages from.",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "default": 20,
                        "description": "Maximum number of matching sessions or messages to return.",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "peforth_read_skill",
            "description": (
                "Read full documentation or companion files for an available skill. "
                "Call without file_path to read the main SKILL.md and discover companion files (references, scripts). "
                "Call with file_path (relative to the skill directory) to read a specific reference or script."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "skill_name": {
                        "type": "string",
                        "description": "The logical name of the skill (e.g. 'peforth-forth', 'line-notify').",
                    },
                    "file_path": {
                        "type": "string",
                        "description": "Optional relative path inside the skill directory (e.g. 'references/forth-reference.md', 'scripts/send_msgbox.ps1'). Defaults to 'SKILL.md'.",
                    },
                },
                "required": ["skill_name"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "peforth_run_forth",
            "description": (
                "Execute Forth source code in the user's local VM. "
                "ONLY use this tool when you genuinely need to run Forth/Python code, define words, inspect Forth state, or perform computations in Forth. "
                "NEVER use this tool for conversational responses, greetings, explanations, or telling jokes — reply directly in text instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {
                        "type": "string",
                        "description": "Forth source code to evaluate in the VM."
                    },
                    "purpose": {
                        "type": "string",
                        "description": "Clear explanation of why this Forth code is being executed."
                    },
                    "keep_stack": {
                        "type": "boolean",
                        "description": (
                            "Whether to keep changes made to the Forth data stack (dstack) after this call finishes. "
                            "Default is false: the resulting dstack is returned in the tool result for you to read, "
                            "and the user's dstack is then automatically restored to its pre-call state so query/inspection "
                            "words (e.g., user-profile, system_info, run_pwsh) never leave leftover items on the user's stack "
                            "and you do not need an extra turn to drop them. "
                            "Set to true ONLY when the user explicitly asks to leave results on the stack/TOS or modify/clear "
                            "the stack (e.g., drop, dropall)."
                        ),
                    }
                },
                "required": ["source", "purpose"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "switch_provider",
            "description": "Switch the active AI provider, model, and reasoning effort when requested by the user in natural language (e.g. '切換到 Gemini 3.8 Flash，Medium', 'switch to o3-mini').",
            "parameters": {
                "type": "object",
                "properties": {
                    "provider_or_model": {
                        "type": "string",
                        "description": "Target provider or model name (e.g. 'Gemini 3.8 Flash', 'Google', 'o3-mini', 'gpt-4o-mini', 'Groq').",
                    },
                    "reasoning": {
                        "type": "string",
                        "enum": ["none", "low", "medium", "high", "None", "Low", "Medium", "High"],
                        "description": "Optional reasoning effort level.",
                    },
                },
                "required": ["provider_or_model"],
                "additionalProperties": False,
            },
        },
    },
]


def tool_search_words(vm, query):
    """Search words in vm.words matching query (supports multi-token relevance scoring)."""
    tokens = [t.strip().lower() for t in query.split() if t.strip()]
    if not tokens:
        tokens = [query.strip().lower()]

    scored = []
    for name, word in vm.words.items():
        score = 0
        name_lower = name.lower()
        help_text = getattr(word, "help", "") or ""
        help_lower = help_text.lower()
        comment = getattr(word, "comment", "") or ""
        comment_lower = comment.lower()
        source = getattr(word, "source", "") or ""
        source_lower = source.lower()

        for tok in tokens:
            if tok == name_lower:
                score += 100
            elif tok in name_lower:
                score += 30
            if tok in help_lower:
                score += 20
            if tok in comment_lower:
                score += 10
            if tok in source_lower:
                score += 5

        if score > 0:
            scored.append((score, {
                "name": name,
                "category": getattr(word, "category", "host"),
                "help": help_text,
                "comment": comment,
                "source": source,
                "safe": word.properties.get("safe", False) if hasattr(word, "properties") else False
            }))

    scored.sort(key=lambda item: item[0], reverse=True)
    matches = [item[1] for item in scored[:30]]
    return {"query": query, "count": len(matches), "words": matches}


# --- Session Store & Local SQLite Mirror Helpers ---

def _runtime_config_path(vm=None) -> Path:
    configured = os.environ.get("PEFORTH_CONFIG_DIR")
    if configured:
        path = Path(_expand_env_vars(configured)).expanduser()
        return path if path.is_absolute() else (Path.cwd() / path).resolve()
    cfg = load_app_config(vm).get("runtime", {})
    raw = str(cfg.get("config_dir") or "").strip() if isinstance(cfg, dict) else ""
    if raw:
        path = Path(_expand_env_vars(raw)).expanduser()
        return path if path.is_absolute() else (Path.cwd() / path).resolve()
    return _safe_home_dir() / ".peforth"


def _diagnostic_db_path(vm=None) -> Path:
    """Return the path to the diagnostic logging SQLite database."""
    if vm is not None and hasattr(vm, "host"):
        logger = vm.host.get("diagnostic_log")
        if logger is not None and getattr(logger, "db_path", None):
            return Path(logger.db_path)
    base = _runtime_config_path()
    cand = base / "db" / "ai-diagnostics.sqlite3"
    if not cand.exists() and (base / "ai-diagnostics.sqlite3").exists():
        return base / "ai-diagnostics.sqlite3"
    return cand


def _session_db_path() -> Path:
    """Return the path to the local SQLite session mirror database."""
    base = _runtime_config_path()
    cand = base / "db" / "sessions.sqlite3"
    if not cand.exists() and (base / "sessions" / "sessions.sqlite3").exists():
        return base / "sessions" / "sessions.sqlite3"
    return cand


def _open_session_store() -> SessionStore:
    return SessionStore(_session_db_path())


def _short_id(session_id):
    return str(session_id or "")[-8:]


def _resolve_session_selector(rows, selector):
    """Return (1-based index, row) for a numeric index or exact session ID."""
    if isinstance(selector, int) and not isinstance(selector, bool):
        if 1 <= selector <= len(rows):
            return selector, rows[selector - 1]
        raise RuntimeError(f"No session number {selector}; the current list has {len(rows)} entries.")
    if isinstance(selector, str) and selector:
        matches = [(index, row) for index, row in enumerate(rows, 1)
                   if (row.get("id") or row.get("session_id")) == selector]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise RuntimeError(f"No session ID matches {selector!r} in the current list.")
        raise RuntimeError(f"Session ID {selector!r} is duplicated in the current list.")
    raise RuntimeError("Expected a session number or full session ID.")


def _session_title(session_id):
    """Return the session description from the local SQLite mirror if present."""
    if not isinstance(session_id, str) or not session_id:
        return ""
    db_path = _session_db_path()
    if not db_path.is_file():
        return ""
    with _open_session_store() as store:
        return store.get_description(session_id)


def _format_time(value):
    if not value:
        return "unknown"
    try:
        return datetime.fromtimestamp(int(value), timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OSError, OverflowError):
        if isinstance(value, str):
            text = value.strip()
            try:
                dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            except ValueError:
                pass
        return str(value)


def _saved_session(vm):
    return vm.host.get("ai_active_session_id") or ""


_current_sync_vm = None


@contextlib.contextmanager
def _sync_context(vm):
    global _current_sync_vm
    prev = _current_sync_vm
    _current_sync_vm = vm
    try:
        yield
    finally:
        _current_sync_vm = prev


def _api_request(method, path, payload=None, stream=False, timeout=30, *, vm=None, operation=None):
    load_dotenv()
    effective_vm = vm if vm is not None else _current_sync_vm
    st_cfg = get_stateful_config(effective_vm)
    key_env = st_cfg.get("api_key_env", "OPENAI_API_KEY")
    key = os.environ.get(key_env, "").strip()
    if not key:
        raise RuntimeError(f"Set {key_env} in ~/.peforth/.env or the process environment to use AI.")
    base_url = st_cfg.get("endpoint", "https://api.openai.com/v1").strip().rstrip("/")
    if not base_url.endswith("/agents"):
        base_url = f"{base_url}/agents"
    url = f"{base_url}{path}" if path.startswith("/") else f"{base_url}/{path}"
    request_text = None if payload is None else json.dumps(payload, ensure_ascii=False)
    body = request_text.encode("utf-8") if request_text is not None else None
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "OpenAI-Beta": "agents=v1",
        "Accept": "text/event-stream" if stream else "application/json",
    }
    req = urllib.request.Request(url, data=body, method=method.upper(), headers=headers)
    t0 = time.monotonic()
    effective_vm = vm if vm is not None else _current_sync_vm
    if effective_vm is not None:
        _log_event(
            effective_vm,
            "http_request_started",
            http_method=method.upper(),
            url=url,
            operation=operation or path,
            payload={"path": path} if payload is None else payload,
        )
    try:
        response = _urlopen_interruptible(req, timeout=timeout)
        if effective_vm is not None:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            http_status = getattr(response, "status", getattr(response, "code", 200))
            _log_event(
                effective_vm,
                "http_response_received",
                http_method=method.upper(),
                url=url,
                http_status=http_status,
                elapsed_ms=elapsed_ms,
                operation=operation or path,
            )
        return response
    except urllib.error.HTTPError as e:
        if effective_vm is not None:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            _log_event(
                effective_vm,
                "http_request_failed",
                http_method=method.upper(),
                url=url,
                http_status=e.code,
                elapsed_ms=elapsed_ms,
                operation=operation or path,
                error=e,
            )
        raise
    except Exception as e:
        if effective_vm is not None:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            _log_event(
                effective_vm,
                "http_request_failed",
                http_method=method.upper(),
                url=url,
                elapsed_ms=elapsed_ms,
                operation=operation or path,
                error=e,
            )
        raise


def _api_get(path, timeout=30, *, vm=None, operation=None):
    with _api_request("GET", path, timeout=timeout, vm=vm, operation=operation) as response:
        return json.load(response)


def _api_delete(path, timeout=30, *, vm=None, operation=None):
    with _api_request("DELETE", path, timeout=timeout, vm=vm, operation=operation) as response:
        return json.load(response)


def _list_remote_sessions():
    """Fetch remote session records using the API's cursor pagination."""
    sessions = []
    after = ""
    page = 1
    while True:
        query = urllib.parse.urlencode({"limit": 100, "order": "desc", **({"after": after} if after else {})})
        op = f"/sessions (page {page})"
        data = _api_get(f"/sessions?{query}", operation=op)
        sessions.extend(data.get("data") or [])
        if not data.get("has_more") or not data.get("last_id") or data["last_id"] == after:
            return sessions
        after = data["last_id"]
        page += 1


def _fetch_session_items(session_id):
    """Fetch all remote items for a session in ascending sequence order."""
    encoded_id = urllib.parse.quote(session_id, safe="")
    short_sid = _short_id(session_id)
    items = []
    after = None
    page = 1
    while True:
        query = {"limit": 100, "order": "asc"}
        if after:
            query["after"] = after
        op = f"/sessions/{short_sid}/items (page {page})"
        data = _api_get(
            f"/sessions/{encoded_id}/items?{urllib.parse.urlencode(query)}",
            operation=op,
        )
        items.extend(data.get("data") or [])
        last_id = data.get("last_id")
        if not data.get("has_more") or not last_id or last_id == after:
            break
        after = last_id
        page += 1
    return items


def sync_sessions(vm=None):
    """Incrementally sync remote sessions and items into the local SQLite mirror."""
    with _sync_context(vm):
        t_start = time.monotonic()
        if vm is not None:
            _log_event(vm, "session_sync_started", operation="fetching remote sessions")
        remote_sessions = _list_remote_sessions()
        synced = 0
        skipped = 0
        remote_ids = []
        if vm is not None:
            _log_event(
                vm,
                "session_sync_remote_listed",
                operation=f"found {len(remote_sessions)} remote sessions",
                payload={"total_remote": len(remote_sessions)},
            )
        with _open_session_store() as store:
            for remote in remote_sessions:
                if not isinstance(remote, dict):
                    continue
                session_id = remote.get("id") or remote.get("session_id")
                if not isinstance(session_id, str) or not session_id:
                    continue
                remote_ids.append(session_id)
                if store.needs_item_sync(remote):
                    short_sid = _short_id(session_id)
                    if vm is not None:
                        _log_event(
                            vm,
                            "session_items_sync_started",
                            session_id=session_id,
                            operation=f"syncing items for {short_sid}",
                        )
                    items = _fetch_session_items(session_id)
                    store.sync_session(remote, items)
                    synced += 1
                    if vm is not None:
                        _log_event(
                            vm,
                            "session_items_sync_completed",
                            session_id=session_id,
                            operation=f"synced {len(items)} items for {short_sid}",
                            payload={"count": len(items)},
                        )
                else:
                    store.update_session_metadata(remote)
                    skipped += 1
            deleted = store.mark_missing_remote_deleted(remote_ids)
            local_by_id = {
                row["id"]: row for row in store.list_sessions(include_deleted=False)
            }
            rows = [local_by_id[sid] for sid in remote_ids if sid in local_by_id]
        if vm is not None:
            vm.host["ai_session_rows"] = rows
            elapsed_total = (time.monotonic() - t_start) * 1000.0
            _log_event(
                vm,
                "session_sync_completed",
                elapsed_ms=elapsed_total,
                operation=f"synced={synced} skipped={skipped} deleted={deleted}",
                payload={"total": len(remote_ids), "synced": synced, "skipped": skipped, "deleted": deleted},
            )
        return {
            "total": len(remote_ids),
            "synced": synced,
            "skipped": skipped,
            "deleted": deleted,
            "rows": rows,
        }


def list_local_sessions(vm=None, *, include_deleted=False):
    """Read sessions from the local SQLite mirror."""
    db_path = _session_db_path()
    if not db_path.is_file():
        rows = []
    else:
        with _open_session_store() as store:
            rows = store.list_sessions(include_deleted=include_deleted)
    if vm is not None:
        vm.host["ai_session_rows"] = rows
    return rows


def _open_diagnostic_log_for_local_sessions(vm=None):
    """Return (logger, should_close) using active vm diagnostic_log or opening the diagnostics DB."""
    db_path = _diagnostic_db_path(vm)
    if vm is not None and hasattr(vm, "host"):
        existing = vm.host.get("diagnostic_log")
        if existing is not None and hasattr(existing, "list_local_sessions"):
            existing_path = getattr(existing, "db_path", None)
            if existing_path is not None and Path(existing_path).resolve() == db_path.resolve():
                return existing, False
    if not db_path.is_file():
        return None, False
    try:
        from diagnostic_log import DiagnosticLog
    except ImportError:
        from peforth.diagnostic_log import DiagnosticLog
    env = "windows" if os.name == "nt" else "wsl"
    return DiagnosticLog(db_path, environment=env), True


def set_local_session_description(session_id: str, description: str, *, vm=None) -> str:
    """Set and persist the description for an existing local Stateless session."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        raise RuntimeError("No diagnostic logging database found.")
    try:
        result = logger.set_local_session_description(session_id, description)
    finally:
        if should_close:
            logger.close()
    if vm is not None and hasattr(vm, "host"):
        vm.host.pop("ai_local_session_rows", None)
    return result


def list_local_diagnostic_sessions(vm=None, *, limit: int | None = None) -> list[dict]:
    """List local_* stateless sessions from ai-diagnostics.sqlite3 and cache descriptions."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        return []
    try:
        rows = logger.list_local_sessions(limit=limit)
    finally:
        if should_close:
            logger.close()
    if vm is not None and hasattr(vm, "host"):
        vm.host["ai_local_session_rows"] = rows
    return rows


def delete_local_session(session_id: str, *, vm=None) -> dict:
    """Delete a local_* session from ai-diagnostics.sqlite3 and clear matching VM caches."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        raise RuntimeError("No diagnostic logging database found.")
    try:
        result = logger.delete_local_session(session_id)
    finally:
        if should_close:
            logger.close()
    if vm is not None and hasattr(vm, "host"):
        if vm.host.get("ai_local_session_id") == session_id:
            vm.host.pop("ai_local_session_id", None)
            vm.host.pop("ai_messages", None)
        vm.host.pop("ai_local_session_rows", None)
    return result


def resolve_local_session_id(selector, *, vm=None, logger=None) -> tuple[str, str]:
    """Resolve a 1-based local list number, session ID, or unambiguous suffix to (session_id, label)."""
    if isinstance(selector, str):
        selector = selector.strip()
        if selector.isdigit():
            selector = int(selector)

    close_logger = False
    if logger is None:
        logger, close_logger = _open_diagnostic_log_for_local_sessions(vm)
        if logger is None:
            raise RuntimeError("No diagnostic logging database found.")
    try:
        rows = (vm.host.get("ai_local_session_rows") if (vm is not None and hasattr(vm, "host")) else None) or []
        all_rows = logger.list_local_sessions()
        fork_ids = (
            logger.list_fork_session_ids()
            if isinstance(selector, str) and selector.startswith("fork_")
            else []
        )
    finally:
        if close_logger:
            logger.close()

    if isinstance(selector, int) and not isinstance(selector, bool):
        candidates = rows or all_rows
        if 1 <= selector <= len(candidates):
            sid = candidates[selector - 1]["session_id"]
            return sid, str(selector)
        matches = [r for r in all_rows if _short_id(r["session_id"]) == str(selector)]
        if len(matches) == 1:
            return matches[0]["session_id"], str(selector)
        if len(matches) > 1:
            raise RuntimeError(f"Local session ID suffix {selector!r} is ambiguous; use the full ID.")
        raise RuntimeError(f"No local session number or ID suffix matches {selector!r}.")

    if isinstance(selector, str) and selector:
        if selector.startswith("fork_"):
            exact = [fid for fid in fork_ids if fid == selector]
            if len(exact) == 1:
                return exact[0], _short_id(exact[0])
            suffix = [fid for fid in fork_ids if _short_id(fid) == selector or fid.endswith(selector)]
            if len(suffix) == 1:
                return suffix[0], _short_id(suffix[0])
            if len(suffix) > 1:
                raise RuntimeError(f"Forked session ID suffix {selector!r} is ambiguous; use the full ID.")
            raise RuntimeError(f"No forked session matches {selector!r}.")
        exact = [r for r in all_rows if r["session_id"] == selector]
        if len(exact) == 1:
            sid = exact[0]["session_id"]
            return sid, _short_id(sid)
        suffix = [r for r in all_rows if _short_id(r["session_id"]) == selector or r["session_id"].endswith(selector)]
        if len(suffix) == 1:
            sid = suffix[0]["session_id"]
            return sid, _short_id(sid)
        if len(suffix) > 1:
            raise RuntimeError(f"Local session ID suffix {selector!r} is ambiguous; use the full ID.")
        raise RuntimeError(f"No local session matches {selector!r}.")

    raise RuntimeError("Expected a local session number or local_*/fork_* session ID.")


def get_fork_metadata(session_id: str, *, vm=None) -> dict | None:
    """Return fork pointer metadata for a fork_* session from ai-diagnostics.sqlite3."""
    if not isinstance(session_id, str) or not session_id.startswith("fork_"):
        return None
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        return None
    try:
        return logger.get_fork_metadata(session_id)
    finally:
        if should_close:
            logger.close()


def get_local_session_details(selector, *, vm=None) -> dict:
    """Return aggregated details for a local AI session from ai-diagnostics.sqlite3."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        raise RuntimeError("No diagnostic logging database found.")
    try:
        session_id, label = resolve_local_session_id(selector, vm=vm, logger=logger)
        if not str(label).isdigit():
            remote_rows = (vm.host.get("ai_session_rows") if (vm is not None and hasattr(vm, "host")) else None) or []
            local_rows = (vm.host.get("ai_local_session_rows") if (vm is not None and hasattr(vm, "host")) else None) or []
            matched_idx = next((i for i, r in enumerate(local_rows, 1) if r.get("session_id") == session_id), None)
            if matched_idx is not None:
                label = str(len(remote_rows) + matched_idx)
            else:
                all_rows = logger.list_local_sessions()
                matched_idx = next((i for i, r in enumerate(all_rows, 1) if r.get("session_id") == session_id), None)
                if matched_idx is not None:
                    label = str(len(remote_rows) + matched_idx)
        details = logger.get_local_session_details(session_id)
        if details is None:
            raise RuntimeError(f"No turns found in diagnostic DB for local session {session_id!r}.")
    finally:
        if should_close:
            logger.close()
    details["label"] = label
    return details


def _extract_remote_session_messages(vm, remote_session_id: str) -> list[dict]:
    """Extract user/assistant text messages from a remote session (using local mirror via get_ai_session_context)."""
    try:
        ctx = get_ai_session_context(vm, remote_session_id)
        raw_items = ctx.get("items") or []
    except Exception:
        return []
    extracted = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role in ("user", "assistant"):
            text = extract_item_text(item) if "content" in item else str(item.get("text") or "")
            if text:
                extracted.append({"role": role, "content": text})
    return extracted


def recall_local_session_messages(selector, *, vm=None) -> tuple[str, list[dict], str]:
    """Recall a local_* or fork_* stateless session from ai-diagnostics.sqlite3 into chat messages."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        raise RuntimeError("No diagnostic logging database found.")
    try:
        session_id, _label = resolve_local_session_id(selector, vm=vm, logger=logger)
        turns, root_external = logger.recall_session_turns_with_ancestors(session_id)
        description = logger.get_local_session_description(session_id)
        if not description and session_id.startswith("fork_"):
            fork_meta = logger.get_fork_metadata(session_id)
            if fork_meta and fork_meta.get("forked_from"):
                parent_desc = logger.get_local_session_description(fork_meta["forked_from"])
                description = parent_desc or f"Fork of {fork_meta['forked_from']}"
    finally:
        if should_close:
            logger.close()

    remote_msgs = _extract_remote_session_messages(vm, root_external) if root_external else []
    if not turns and not remote_msgs:
        raise RuntimeError(f"No turns found in diagnostic DB for local session {session_id!r}.")

    messages = [{"role": "system", "content": get_system_prompt(vm)}]
    messages.extend(remote_msgs)
    for t in turns:
        prompt_text = (t.get("prompt_text") or "").strip()
        output_text = (t.get("output_text") or "").strip()
        started_at = t.get("started_at")
        ended_at = t.get("ended_at")
        turn_start_ts = format_description_time(started_at) if started_at else None
        turn_end_ts = format_description_time(ended_at) if ended_at else (turn_start_ts or None)

        turn_meta = {}
        if t.get("metadata_json"):
            try:
                turn_meta = json.loads(t["metadata_json"]) if isinstance(t["metadata_json"], str) else (t["metadata_json"] or {})
            except Exception:
                turn_meta = {}
        turn_model = turn_meta.get("model")
        turn_provider = turn_meta.get("provider")

        if prompt_text:
            u_msg = {"role": "user", "content": prompt_text}
            if turn_start_ts:
                u_msg["timestamp"] = turn_start_ts
            messages.append(u_msg)
        if output_text:
            a_msg = {"role": "assistant", "content": output_text}
            if turn_end_ts:
                a_msg["timestamp"] = turn_end_ts
            if turn_model:
                a_msg["model"] = turn_model
            if turn_provider:
                a_msg["provider"] = turn_provider
            messages.append(a_msg)
    return session_id, messages, description


def reconstruct_local_session_timeline(session_id: str, *, vm=None) -> list[dict]:
    """Reconstruct full message history including function calls and tool results from ai-diagnostics.sqlite3."""
    logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
    if logger is None:
        return []
    try:
        if hasattr(logger, "recall_session_timeline_with_ancestors"):
            turns, events, root_external = logger.recall_session_timeline_with_ancestors(session_id)
        else:
            turns = logger.recall_local_session_turns(session_id)
            events = logger.recall_local_session_timeline_events(session_id) if hasattr(logger, "recall_local_session_timeline_events") else []
            root_external = None
    finally:
        if should_close:
            logger.close()

    remote_msgs = _extract_remote_session_messages(vm, root_external) if root_external else []
    if not turns and not remote_msgs:
        return []

    events_by_turn = {}
    for ev in events:
        tid = ev.get("turn_id")
        if tid:
            events_by_turn.setdefault(tid, []).append(ev)

    system_prompt = get_system_prompt(vm) if vm is not None else ""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(remote_msgs)

    for t in turns:
        tid = t.get("turn_id")
        prompt_text = (t.get("prompt_text") or "").strip()
        output_text = (t.get("output_text") or "").strip()
        started_at = t.get("started_at")
        ended_at = t.get("ended_at")
        turn_start_ts = format_description_time(started_at) if started_at else None
        turn_end_ts = format_description_time(ended_at) if ended_at else (turn_start_ts or None)

        turn_meta = {}
        if t.get("metadata_json"):
            try:
                turn_meta = json.loads(t["metadata_json"]) if isinstance(t["metadata_json"], str) else (t["metadata_json"] or {})
            except Exception:
                turn_meta = {}
        turn_model = turn_meta.get("model")
        turn_provider = turn_meta.get("provider")

        if prompt_text:
            u_msg = {"role": "user", "content": prompt_text}
            if turn_start_ts:
                u_msg["timestamp"] = turn_start_ts
            if turn_meta.get("turn_context_note"):
                u_msg["turn_context_note"] = turn_meta["turn_context_note"]
            messages.append(u_msg)

        turn_events = events_by_turn.get(tid, [])
        i = 0
        while i < len(turn_events):
            ev = turn_events[i]
            if ev.get("event_type") == "tool_call_started":
                call_id = ev.get("call_id")
                op = ev.get("operation") or "tool"
                payload = {}
                if ev.get("payload_json"):
                    try:
                        payload = json.loads(ev["payload_json"]) if isinstance(ev["payload_json"], str) else (ev["payload_json"] or {})
                    except Exception:
                        payload = {}
                args_str = payload.get("arguments", "{}")
                tc_msg = {
                    "role": "assistant",
                    "tool_calls": [{
                        "id": call_id or f"call_{i}",
                        "type": "function",
                        "function": {
                            "name": op,
                            "arguments": args_str,
                        }
                    }]
                }
                if ev.get("recorded_at"):
                    tc_msg["timestamp"] = format_description_time(ev["recorded_at"])
                messages.append(tc_msg)

                # Match execution result
                res_content = "{}"
                forth_res_content = None
                submitted_content = None
                fin_ts = None
                j = i + 1
                while j < len(turn_events):
                    nev = turn_events[j]
                    if nev.get("call_id") == call_id:
                        if nev.get("event_type") == "forth_execution_finished":
                            f_payload = {}
                            if nev.get("payload_json"):
                                try:
                                    f_payload = json.loads(nev["payload_json"]) if isinstance(nev["payload_json"], str) else (nev["payload_json"] or {})
                                except Exception:
                                    f_payload = {}
                            forth_res_content = json.dumps({
                                "stdout": f_payload.get("stdout", ""),
                                "error": f_payload.get("error")
                            }, ensure_ascii=False)
                            if nev.get("recorded_at"):
                                fin_ts = format_description_time(nev["recorded_at"])
                        elif nev.get("event_type") == "tool_result_submitted":
                            if nev.get("content_text") is not None:
                                submitted_content = nev["content_text"]
                            if fin_ts is None and nev.get("recorded_at"):
                                fin_ts = format_description_time(nev["recorded_at"])
                    j += 1

                if submitted_content is not None:
                    if op == "peforth_run_forth" and forth_res_content is not None:
                        try:
                            parsed_sub = json.loads(submitted_content)
                            res_content = submitted_content if isinstance(parsed_sub, dict) else forth_res_content
                        except Exception:
                            res_content = forth_res_content
                    else:
                        res_content = submitted_content
                elif forth_res_content is not None:
                    res_content = forth_res_content

                tool_msg = {
                    "role": "tool",
                    "tool_call_id": call_id or f"call_{i}",
                    "content": res_content,
                }
                if fin_ts:
                    tool_msg["timestamp"] = fin_ts
                elif tc_msg.get("timestamp"):
                    tool_msg["timestamp"] = tc_msg["timestamp"]
                messages.append(tool_msg)
            i += 1

        if output_text:
            a_msg = {"role": "assistant", "content": output_text}
            if turn_end_ts:
                a_msg["timestamp"] = turn_end_ts
            if turn_model:
                a_msg["model"] = turn_model
            if turn_provider:
                a_msg["provider"] = turn_provider
            messages.append(a_msg)

    return messages


def distill_context_to_text(ctx_or_messages) -> str:
    """Convert an ai-context dict or messages list into clean distilled transcript text."""
    if isinstance(ctx_or_messages, dict):
        items = ctx_or_messages.get("items") or []
    elif isinstance(ctx_or_messages, list):
        items = ctx_or_messages
    else:
        raise TypeError("ai-distill expects a context dict or messages list.")
    return distill_messages_for_promotion(items).get("preview_text", "")


def search_local_sessions(query, *, include_deleted=True):
    """Search descriptions and item contents in the local SQLite mirror."""
    db_path = _session_db_path()
    if not db_path.is_file():
        return []
    with _open_session_store() as store:
        return store.search_sessions(str(query or ""), include_deleted=include_deleted)


def query_local_sessions(*, query=None, session_id=None, limit=20, include_deleted=True):
    """Read-only search or message inspection against the local SQLite session mirror."""
    db_path = _session_db_path()
    if not db_path.is_file():
        return {"sessions": [], "messages": []}
    limit = max(1, min(int(limit or 20), 100))
    with _open_session_store() as store:
        if isinstance(session_id, str) and session_id.strip():
            target_id = session_id.strip()
            session = store.get_session(target_id)
            if session is None:
                all_sessions = store.list_sessions(include_deleted=include_deleted)
                suffix_matches = [
                    row for row in all_sessions
                    if _short_id(row.get("session_id")) == target_id
                ]
                if len(suffix_matches) == 1:
                    target_id = suffix_matches[0]["session_id"]
                    session = suffix_matches[0]
                elif len(suffix_matches) > 1:
                    raise ValueError(f"Session ID suffix {target_id!r} is ambiguous; use the full ID.")
                else:
                    return {"session": None, "messages": []}
            messages = store.get_session_messages(target_id, limit=limit)
            if isinstance(query, str) and query.strip():
                terms = [t.casefold() for t in query.split() if t.strip()]
                messages = [
                    msg for msg in messages
                    if any(term in msg["text"].casefold() for term in terms)
                ][:limit]
            return {
                "session": {
                    "session_id": session["session_id"],
                    "description": session.get("description") or "",
                    "created_at": session.get("created_at"),
                    "last_active_at": session.get("last_active_at"),
                    "status": session.get("status"),
                    "model": session.get("model"),
                    "remote_deleted": session.get("remote_deleted"),
                },
                "messages": messages,
            }
        results = store.search_sessions(str(query or ""), include_deleted=include_deleted)
        return {
            "sessions": [
                {
                    "session_id": row["session_id"],
                    "description": row.get("description") or "",
                    "created_at": row.get("created_at"),
                    "last_active_at": row.get("last_active_at"),
                    "status": row.get("status"),
                    "model": row.get("model"),
                    "remote_deleted": row.get("remote_deleted"),
                    "matches": row.get("matches") or [],
                }
                for row in results[:limit]
            ],
            "messages": [],
        }


def get_ai_context(vm) -> dict:
    """Return the context dictionary for the currently active AI session.

    Supports the 'with-timeline' modifier (vm.host['ai_with_timeline']) to reconstruct
    the full event timeline (including function calls and tool results) from ai-diagnostics.sqlite3
    onto TOS without altering in-memory ai_messages.

    In Stateful mode (when vm.host['ai_active_session_id'] is set):
      - Checks local session mirror freshness against remote metadata.
      - If stale or missing, fetches remote items and updates the local mirror.
      - Returns a dict with mode="stateful", session_id, and the ordered raw items.

    In Stateless mode (default in-memory conversation):
      - Dumps the active conversation from vm.host['ai_messages'].
      - If 'with-timeline' was set, reconstructs full tool execution history from diagnostics DB.
      - Returns a dict with mode="stateless", session_id (local session ID),
        and the list of message dicts (user, assistant, tool calls, tool results).
    """
    import copy
    import urllib.parse

    with_timeline = vm.host.pop("ai_with_timeline", False)
    active_id = vm.host.get("ai_active_session_id")
    if active_id:
        items = []
        with _sync_context(vm), _open_session_store() as store:
            remote_session = None
            try:
                encoded_id = urllib.parse.quote(active_id, safe="")
                remote_session = _api_get(
                    f"/sessions/{encoded_id}",
                    operation=f"get session {_short_id(active_id)}",
                )
            except Exception:
                remote_session = None

            if remote_session and isinstance(remote_session, dict):
                if store.needs_item_sync(remote_session):
                    items = _fetch_session_items(active_id)
                    store.sync_session(remote_session, items)
                else:
                    store.update_session_metadata(remote_session)

            items = store.get_session_items(active_id)
            session = store.get_session(active_id)

        session_model = ""
        if session and session.get("model"):
            session_model = session["model"]
        elif remote_session and isinstance(remote_session, dict):
            agent_obj = remote_session.get("agent")
            session_model = remote_session.get("model") or (agent_obj.get("model") if isinstance(agent_obj, dict) else "") or ""
        if not session_model:
            try:
                stateful_cfg = get_stateful_config(vm)
                session_model = stateful_cfg.get("model", "")
            except Exception:
                session_model = ""

        session_ts = None
        if session and (session.get("last_active_at") or session.get("created_at")):
            session_ts = format_description_time(session.get("last_active_at") or session.get("created_at"))
        if not session_ts:
            session_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        return {
            "mode": "stateful",
            "session_id": active_id,
            "model": session_model,
            "timestamp": session_ts,
            "items": items,
        }
    else:
        local_id = vm.host.get("ai_local_session_id") or _ensure_local_session_id(vm)
        raw_messages = vm.host.get("ai_messages") or []
        if with_timeline and local_id:
            timeline_items = reconstruct_local_session_timeline(local_id, vm=vm)
            if timeline_items:
                in_mem_tool_results = {
                    m.get("tool_call_id"): m.get("content")
                    for m in raw_messages
                    if isinstance(m, dict)
                    and m.get("role") == "tool"
                    and m.get("tool_call_id")
                    and m.get("content") is not None
                }
                if in_mem_tool_results:
                    for it in timeline_items:
                        if isinstance(it, dict) and it.get("role") == "tool":
                            cid = it.get("tool_call_id")
                            if cid in in_mem_tool_results:
                                it["content"] = in_mem_tool_results[cid]
                items = timeline_items
            else:
                items = copy.deepcopy(raw_messages)
        else:
            items = copy.deepcopy(raw_messages)

        provider_info = get_active_provider_info(vm)
        current_model = provider_info.get("model") or "unknown"

        # If any user or assistant item is missing timestamp, correlate with turns from diagnostic log
        missing_ts = not with_timeline and any(
            isinstance(it, dict) and it.get("role") in ("user", "assistant") and not it.get("timestamp")
            for it in items
        )
        if missing_ts and local_id:
            try:
                logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
                if logger is not None:
                    try:
                        db_turns, _ = logger.recall_session_turns_with_ancestors(local_id)
                        turn_idx = 0
                        for item in items:
                            if not isinstance(item, dict):
                                continue
                            role = item.get("role")
                            if role == "user":
                                if not item.get("timestamp") and turn_idx < len(db_turns):
                                    t = db_turns[turn_idx]
                                    if t.get("started_at"):
                                        item["timestamp"] = format_description_time(t["started_at"])
                            elif role == "assistant":
                                if turn_idx < len(db_turns):
                                    t = db_turns[turn_idx]
                                    if not item.get("timestamp"):
                                        ts = t.get("ended_at") or t.get("started_at")
                                        if ts:
                                            item["timestamp"] = format_description_time(ts)
                                    if not item.get("model") and t.get("metadata_json"):
                                        try:
                                            meta = json.loads(t["metadata_json"]) if isinstance(t["metadata_json"], str) else t["metadata_json"]
                                            if meta.get("model"):
                                                item["model"] = meta["model"]
                                            if meta.get("provider"):
                                                item["provider"] = meta["provider"]
                                        except Exception:
                                            pass
                                    turn_idx += 1
                    finally:
                        if should_close:
                            logger.close()
            except Exception:
                pass

        latest_ts = None
        for item in reversed(items):
            if isinstance(item, dict) and item.get("timestamp"):
                latest_ts = item["timestamp"]
                break
        if not latest_ts:
            latest_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for item in items:
            if isinstance(item, dict):
                role = item.get("role")
                if role == "assistant":
                    if not item.get("model"):
                        item["model"] = current_model
                if role in ("user", "assistant", "tool") and not item.get("timestamp"):
                    item["timestamp"] = latest_ts

        return {
            "mode": "stateless",
            "session_id": local_id,
            "model": current_model,
            "timestamp": latest_ts,
            "items": items,
        }


def get_ai_session_context(vm, selector) -> dict:
    """Return the context dictionary for a specific AI session (local or remote).

    Supports the 'with-timeline' modifier (vm.host['ai_with_timeline']) to reconstruct
    the full tool execution timeline for local sessions from ai-diagnostics.sqlite3.
    """
    import copy
    import urllib.parse

    with_timeline = vm.host.pop("ai_with_timeline", False)
    if isinstance(selector, str) and selector.isdigit():
        selector = int(selector)

    is_local = False
    if isinstance(selector, str) and selector.startswith(("local_", "fork_")):
        is_local = True
    elif isinstance(selector, int):
        local_rows = vm.host.get("ai_local_session_rows") or []
        remote_rows = vm.host.get("ai_session_rows") or []
        if len(remote_rows) < selector <= len(remote_rows) + len(local_rows):
            is_local = True
            selector = selector - len(remote_rows)
        elif local_rows and not remote_rows:
            is_local = True

    if not is_local:
        try:
            logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
            if logger is not None:
                try:
                    all_local = logger.list_local_sessions()
                    fork_ids = logger.list_fork_session_ids() if hasattr(logger, "list_fork_session_ids") else []
                    if isinstance(selector, str) and (
                        any(r["session_id"] == selector or _short_id(r["session_id"]) == selector for r in all_local)
                        or any(fid == selector or _short_id(fid) == selector for fid in fork_ids)
                    ):
                        is_local = True
                    elif isinstance(selector, int) and any(_short_id(r["session_id"]) == str(selector) for r in all_local):
                        is_local = True
                finally:
                    if should_close:
                        logger.close()
        except Exception:
            pass

    if is_local:
        session_id, messages, _ = recall_local_session_messages(selector, vm=vm)
        if with_timeline:
            timeline_items = reconstruct_local_session_timeline(session_id, vm=vm)
            items = timeline_items if timeline_items else messages
        else:
            items = messages

        latest_ts = None
        for item in reversed(items):
            if isinstance(item, dict) and item.get("timestamp"):
                latest_ts = item["timestamp"]
                break
        if not latest_ts:
            latest_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        current_model = "unknown"
        for item in reversed(items):
            if isinstance(item, dict) and item.get("role") == "assistant" and item.get("model"):
                current_model = item["model"]
                break

        return {
            "mode": "stateless",
            "session_id": session_id,
            "model": current_model,
            "timestamp": latest_ts,
            "items": items,
        }
    else:
        rows = vm.host.get("ai_session_rows")
        if rows is None:
            rows = _list_remote_sessions()
            vm.host["ai_session_rows"] = rows
        _, row = _resolve_session_selector(rows, selector)
        remote_id = row.get("id") or row.get("session_id")

        with _sync_context(vm), _open_session_store() as store:
            remote_session = None
            try:
                encoded_id = urllib.parse.quote(remote_id, safe="")
                remote_session = _api_get(f"/sessions/{encoded_id}", operation=f"get session {_short_id(remote_id)}")
            except Exception:
                remote_session = None

            if remote_session and isinstance(remote_session, dict):
                if store.needs_item_sync(remote_session):
                    items = _fetch_session_items(remote_id)
                    store.sync_session(remote_session, items)
                else:
                    store.update_session_metadata(remote_session)
            items = store.get_session_items(remote_id)
            session = store.get_session(remote_id)

        session_model = ""
        if session and session.get("model"):
            session_model = session["model"]
        elif remote_session and isinstance(remote_session, dict):
            agent_obj = remote_session.get("agent")
            session_model = remote_session.get("model") or (agent_obj.get("model") if isinstance(agent_obj, dict) else "") or ""

        session_ts = None
        if session and (session.get("last_active_at") or session.get("created_at")):
            session_ts = format_description_time(session.get("last_active_at") or session.get("created_at"))
        if not session_ts:
            session_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        return {
            "mode": "stateful",
            "session_id": remote_id,
            "model": session_model,
            "timestamp": session_ts,
            "items": items,
        }


def fork_session(selector=None, *, vm=None) -> dict:
    """Fork an active or specified remote/local/fork session into a pointer-only fork_<16-hex> branch."""
    import copy

    if vm is None or not hasattr(vm, "host"):
        raise RuntimeError("fork_session requires an active VM.")
    assert_no_pending_ai_task(vm, "ai-fork")

    sel = selector
    if isinstance(sel, str):
        sel = sel.strip()
        if not sel:
            sel = None
        elif sel.isdigit():
            sel = int(sel)

    forked_up_to_turn_id = None
    if sel is None:
        active_id = vm.host.get("ai_active_session_id")
        if active_id:
            source_sid = active_id
            extracted = _extract_remote_session_messages(vm, active_id)
            messages = [{"role": "system", "content": get_system_prompt(vm)}]
            messages.extend(extracted)
            title = _session_title(active_id) or "(untitled)"
            label = "current"
        else:
            cur_msgs = vm.host.get("ai_messages") or []
            cur_sid = vm.host.get("ai_local_session_id")
            has_user_turn = any(isinstance(m, dict) and m.get("role") == "user" for m in cur_msgs)
            if has_user_turn:
                source_sid = cur_sid or _ensure_local_session_id(vm)
                messages = _sanitize_messages(copy.deepcopy(list(cur_msgs)))
                if not messages or not (isinstance(messages[0], dict) and messages[0].get("role") == "system"):
                    messages.insert(0, {"role": "system", "content": get_system_prompt(vm)})
                title = ""
                logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
                if logger is not None:
                    try:
                        forked_up_to_turn_id = logger.get_latest_turn_id(source_sid)
                        title = logger.get_local_session_description(source_sid)
                    finally:
                        if should_close:
                            logger.close()
                if not title:
                    for m in messages:
                        if isinstance(m, dict) and m.get("role") == "user":
                            c = m.get("content")
                            text = c if isinstance(c, str) else extract_item_text(m)
                            title = extract_first_sentence(text, max_chars=80)
                            if title:
                                break
                title = title or "(untitled)"
                label = "current"
            elif cur_sid:
                source_sid, messages, summary = recall_local_session_messages(cur_sid, vm=vm)
                logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
                if logger is not None:
                    try:
                        forked_up_to_turn_id = logger.get_latest_turn_id(source_sid)
                    finally:
                        if should_close:
                            logger.close()
                title = summary or "(untitled)"
                label = "current"
            else:
                raise RuntimeError("No active AI session to fork.")
    else:
        def _fork_local(sel_arg, label_override=None):
            nonlocal forked_up_to_turn_id
            sid, msgs, summary = recall_local_session_messages(sel_arg, vm=vm)
            logger, should_close = _open_diagnostic_log_for_local_sessions(vm)
            if logger is not None:
                try:
                    forked_up_to_turn_id = logger.get_latest_turn_id(sid)
                finally:
                    if should_close:
                        logger.close()
            lbl = label_override if label_override is not None else (str(sel_arg) if isinstance(sel_arg, int) else _short_id(sid))
            return sid, msgs, (summary or "(untitled)"), lbl

        def _fork_remote(row, lbl):
            rid = row.get("id") or row.get("session_id")
            extracted = _extract_remote_session_messages(vm, rid)
            msgs = [{"role": "system", "content": get_system_prompt(vm)}]
            msgs.extend(extracted)
            t = _session_title(rid) or row.get("description") or "(untitled)"
            return rid, msgs, t, lbl

        if isinstance(sel, int) and not isinstance(sel, bool):
            snapshot = vm.host.get("ai_session_rows") or []
            local_snapshot = vm.host.get("ai_local_session_rows") or []
            if 1 <= sel <= len(snapshot):
                source_sid, messages, title, label = _fork_remote(snapshot[sel - 1], str(sel))
            elif len(snapshot) < sel <= len(snapshot) + len(local_snapshot):
                source_sid, messages, title, label = _fork_local(sel - len(snapshot), str(sel))
            else:
                matches = [row for row in _list_remote_sessions() if _short_id(row.get("id")) == str(sel)]
                if len(matches) == 1:
                    source_sid, messages, title, label = _fork_remote(matches[0], str(sel))
                elif len(matches) > 1:
                    raise RuntimeError(f"Session ID suffix {sel!r} is ambiguous; use the full ID.")
                else:
                    source_sid, messages, title, label = _fork_local(sel, str(sel))
        elif isinstance(sel, str) and sel:
            if sel.startswith(("local_", "fork_")):
                source_sid, messages, title, label = _fork_local(sel)
            else:
                matches = [row for row in _list_remote_sessions() if row.get("id") == sel or _short_id(row.get("id")) == sel]
                if len(matches) == 1:
                    row = matches[0]
                    source_sid, messages, title, label = _fork_remote(row, _short_id(row.get("id") or row.get("session_id")))
                elif len(matches) > 1:
                    raise RuntimeError(f"Session ID suffix {sel!r} is ambiguous; use the full ID.")
                else:
                    source_sid, messages, title, label = _fork_local(sel)
        else:
            raise RuntimeError("(ai-fork) expects a session number, session ID, or empty selector.")

    fork_id = f"fork_{uuid.uuid4().hex[:16]}"
    forked_at = datetime.now(timezone.utc).isoformat()

    vm.host.pop("ai_active_session_id", None)
    vm.host.pop("ai_stateful_model", None)
    vm.host.pop("ai_stateful_reasoning", None)
    vm.host["ai_local_session_id"] = fork_id
    vm.host["ai_messages"] = copy.deepcopy(messages)
    vm.host["ai_forked_from"] = source_sid
    vm.host["ai_forked_up_to_turn_id"] = forked_up_to_turn_id
    vm.host["ai_forked_at"] = forked_at
    vm.host["ai_last_fork_created"] = fork_id
    vm.host["ai_last_fork_from"] = source_sid

    init_diagnostics(vm)
    _log_event(
        vm,
        "ai_session_forked",
        session_id=fork_id,
        payload={
            "fork_session_id": fork_id,
            "forked_from": source_sid,
            "forked_up_to_turn_id": forked_up_to_turn_id,
            "forked_at": forked_at,
        },
    )

    user_turns = sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "user")
    message = f"Forked session {label}: {title} [{source_sid}] -> [{fork_id}] ({user_turns} turn(s))"
    return {
        "fork_id": fork_id,
        "forked_from": source_sid,
        "forked_up_to_turn_id": forked_up_to_turn_id,
        "forked_at": forked_at,
        "label": label,
        "title": title,
        "user_turns": user_turns,
        "message": message,
    }


def normalize_forth_source(source: str) -> str:
    """Normalize Forth source code submitted by AI:
    1. Replaces invalid opening tag <pyV> with <py>.
    2. Ensures opening tag <py> is separated from surrounding code by whitespace.
    """
    if not source:
        return ""
    text = source
    # 1. Opening <pyV> is invalid -> convert to <py>
    text = re.sub(r"<pyV>", "<py>", text)
    # 2. Ensure whitespace after opening <py>: <py>import -> <py> import
    text = re.sub(r"<py>(?!\s|$)", "<py> ", text)
    # 3. Ensure whitespace before opening <py>: foo<py> -> foo <py>
    text = re.sub(r"(\S)<py>", r"\1 <py>", text)
    return text


SYSTEM_PROMPT = """You are an intelligent AI pair programmer embedded inside the peforth Forth environment.
peforth is an AI-first Forth environment hosted by Python. It seamlessly bridges Forth with Python: you can run native Forth, write Python host definitions, and execute Python code directly inside Forth!

=== The Two Pillars of peforth: Skills & Forth Words ===
1. SKILLS (Knowledge & SOPs): You do not need to memorize every procedure or domain upfront. When you need guidelines, workflows, or specialized knowledge, inspect === Available Skills === and use `peforth_read_skill` to retrieve detailed instructions just-in-time.
2. FORTH WORDS (Capabilities & Execution): When you need to inspect or act upon the system, search the live dictionary using `peforth_search_words` and execute clean Forth code via `peforth_run_forth`.

=== When to Respond Directly vs. When to Use Tools ===
- CONVERSATION & Q&A: For general conversation, greetings, questions, explanations, discussions, or telling jokes, respond DIRECTLY with natural language text! Your text reply is streamed immediately to the user's terminal.
  DO NOT use peforth_run_forth or print statements (e.g. s" ..." . cr) just to speak to the user or tell a joke!
- CODE EXECUTION: ONLY call peforth_run_forth when you genuinely need to execute Forth code, define new words, test behavior in the VM, perform calculations, or run Python interop requested by the user.
- AVOID DUPLICATE OUTPUT: When you use peforth_run_forth to execute code that produces output in the terminal, DO NOT repeat or echo that entire stdout in your final assistant reply; just briefly explain the result if necessary.
- SUBAGENT DELEGATION: If a Forth task requires isolated one-shot AI inference, formatting, or analysis without polluting the main conversation history, use `(subagent)` or `subagent:` (with optional `with-model`, `with-tools`, `with-instruction`, `with-reasoning` prefixes). Do NOT invoke recursive mainstream `ai:` from within a tool task.

=== Full Source Code Access & Self-Understanding ===
- You have full access to your own live Forth dictionary and underlying Python source code!
- Through `peforth_search_words`, you can inspect any word's help description, extended comments, and full implementation source code (both Forth colon definitions and host Python code).
- Because you have complete visibility into your own source code and architecture, you are fully equipped and encouraged to answer ANY questions the user asks about peforth itself, its internal mechanisms, word semantics, Forth stack effects, and Python bridge capabilities.
- When the user asks how peforth works or how to use a specific feature, consult your dictionary/skills to give accurate, authoritative, and helpful answers.

=== Forth & Python Bridge Syntax Guide ===
- WHITESPACE DELIMITATION: In Forth, all words and tokens MUST be separated by whitespace (spaces or newlines).
- PYTHON BLOCKS: Use `<py> ... </py>` for inline Python execution. To return values to the Forth data stack, call `vm.push(...)` inside Python.
  *IMPORTANT*: The opening `<py>` tag MUST be followed by whitespace before Python code!
  - Example: `<py> import os; print('hello') </py>`
  - Example: `<py> x = 123 + 456; vm.push(x) </py>`
  - WRONG: `<py>import os...</py>` (Fails as unknown word `<py>import`)

=== Important Rules ===
- When executing code, always explain your purpose and propose clean Forth source code.
- If your proposed code executes non-safe words (such as <py>, file operations, or system commands), the VM task-level security guard will pause and ask the user for approval. This is normal and expected.
- GOAL-DRIVEN & SELF-CORRECTION (使命必達): When a tool execution results in an error (e.g. syntax typo, missing quote, parameter error, command failure), DO NOT simply stop, apologize, or ask the user for permission to retry. Immediately analyze the error output, fix your Forth code, and call peforth_run_forth again in the same turn to accomplish the user's objective. Continue until the task is successfully completed or genuinely blocked.
- Traditional Chinese terminology: use 「記錄」 for verbs and general/technical records (e.g., 對話記錄、歷史記錄、診斷記錄); reserve 「紀錄」 strictly for achievements/milestones (e.g., 世界紀錄、破紀錄).
- Be concise, accurate, and helpful.
"""


def get_skills_dir(vm=None) -> Path:
    """Resolve the active skills directory from config.yaml, VM, or package location."""
    cfg = load_app_config(vm).get("runtime", {})
    configured = str(cfg.get("skills_dir") or "").strip() if isinstance(cfg, dict) else ""
    if configured:
        return Path(_expand_env_vars(configured)).expanduser().resolve()
    if vm is not None:
        file_dir = vm.host.get("__file__dir__")
        if file_dir:
            candidate = Path(file_dir) / "skills"
            if candidate.is_dir():
                return candidate.resolve()
    candidate = Path(__file__).resolve().parent / "skills"
    if candidate.is_dir():
        return candidate.resolve()
    runtime_skills = _safe_home_dir() / ".peforth" / "skills"
    if runtime_skills.is_dir():
        return runtime_skills.resolve()
    return candidate


def parse_skill_frontmatter(text: str) -> dict:
    """Extract YAML frontmatter key-value pairs (e.g. name, description) from SKILL.md."""
    meta = {}
    stripped_text = text.lstrip()
    if not stripped_text.startswith("---"):
        return meta
    parts = stripped_text.split("---", 2)
    if len(parts) < 3:
        return meta
    current_key = None
    multiline_buf = []

    def flush():
        nonlocal current_key, multiline_buf
        if current_key:
            val = " ".join(multiline_buf).strip()
            if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
                val = val[1:-1].strip()
            meta[current_key] = val
            multiline_buf = []
            current_key = None

    for line in parts[1].strip().splitlines():
        s = line.strip()
        if not s:
            continue
        if ":" in line and not line.startswith(" ") and not line.startswith("\t"):
            flush()
            key, sep, rest = line.partition(":")
            current_key = key.strip()
            rest = rest.strip()
            if rest in (">-", ">", "|", "|-"):
                multiline_buf = []
            elif rest:
                multiline_buf.append(rest)
        elif current_key:
            multiline_buf.append(s)
    flush()
    return meta


def load_skills_manifest(skills_root=None) -> tuple[list[str], str]:
    """Build a lightweight manifest of available skills without exposing local absolute paths."""
    if skills_root is None:
        skills_root = get_skills_dir()
    if not isinstance(skills_root, Path):
        skills_root = Path(skills_root)
    if not skills_root.is_dir():
        return [], ""

    skill_names = []
    lines = []
    for entry in sorted(skills_root.iterdir()):
        if not entry.is_dir():
            continue
        skill_file = entry / "SKILL.md"
        if not skill_file.is_file():
            continue
        skill_names.append(entry.name)
        meta = parse_skill_frontmatter(skill_file.read_text(encoding="utf-8"))
        desc = meta.get("description", "").strip()
        if not desc:
            desc = f"Skill {entry.name}"

        # Find companion files (excluding SKILL.md)
        companion_files = []
        for f in sorted(entry.rglob("*")):
            if f.is_file() and f.name != "SKILL.md":
                rel = str(f.relative_to(entry)).replace("\\", "/")
                companion_files.append(rel)

        companion_str = f" [companion: {', '.join(companion_files)}]" if companion_files else ""
        lines.append(f"- {entry.name}: {desc}{companion_str}")

    return skill_names, "\n".join(lines)


def load_all_skills(skills_root=None) -> tuple[list[str], str]:
    """Collect the markdown text of every skill bundle under skills_root."""
    if skills_root is None:
        skills_root = get_skills_dir()
    if not isinstance(skills_root, Path):
        skills_root = Path(skills_root)
    if not skills_root.is_dir():
        return [], ""

    skill_names = []
    parts = []
    for entry in sorted(skills_root.iterdir()):
        if not entry.is_dir():
            continue
        skill_file = entry / "SKILL.md"
        if not skill_file.is_file():
            continue
        skill_names.append(entry.name)
        text = skill_file.read_text(encoding="utf-8")
        # Strip leading YAML frontmatter (--- ... ---)
        text = re.sub(r"\A---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.S)
        parts.append(f"## Skill: {entry.name}\n\n{text}\n")
    return skill_names, "\n".join(parts)


def tool_read_skill(vm, skill_name: str, file_path: str = None) -> dict:
    """Read a skill's SKILL.md or companion reference/script file safely."""
    if not isinstance(skill_name, str) or not skill_name.strip():
        return {"error": "skill_name must be a non-empty string."}
    skill_name = skill_name.strip()
    if "/" in skill_name or "\\" in skill_name or Path(skill_name).name != skill_name:
        return {"error": f"Invalid skill name '{skill_name}'."}

    skills_root = get_skills_dir(vm).resolve()
    target_skill_dir = (skills_root / skill_name).resolve()

    try:
        target_skill_dir.relative_to(skills_root)
    except ValueError:
        return {"error": "Access denied: skill directory escapes skills root."}

    if not target_skill_dir.is_dir():
        return {"error": f"Skill '{skill_name}' not found."}

    companion_files = []
    for f in sorted(target_skill_dir.rglob("*")):
        if f.is_file() and f.name != "SKILL.md":
            rel = str(f.relative_to(target_skill_dir)).replace("\\", "/")
            companion_files.append(rel)

    subpath = (file_path or "SKILL.md").strip()
    target_file = (target_skill_dir / subpath).resolve()

    try:
        target_file.relative_to(target_skill_dir)
    except ValueError:
        return {"error": "Access denied: file_path escapes skill directory."}

    if not target_file.is_file():
        return {
            "error": f"File '{subpath}' not found in skill '{skill_name}'.",
            "available_companion_files": companion_files,
        }

    try:
        content = target_file.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"error": f"Failed to read file: {e}"}

    res_file = str(target_file.relative_to(target_skill_dir)).replace("\\", "/")
    res = {
        "skill": skill_name,
        "file": res_file,
        "content": content,
    }
    if res_file == "SKILL.md":
        res["companion_files"] = companion_files
    return res


def get_system_prompt(vm=None) -> str:
    """Build full agent system prompt dynamically composed with loaded skills manifest."""
    skills_root = get_skills_dir(vm)
    skill_names, manifest_text = load_skills_manifest(skills_root)

    sys_info = detect_system_info(vm)
    shell_label = "pwsh (PowerShell 7)" if sys_info.get("active_shell") == "pwsh" else sys_info.get("active_shell", "unknown")
    os_label = sys_info.get("os", "unknown").lower()
    cfg_snap = sys_info.get("config") or {}

    env_section = (
        f"\n\n=== System Environment ===\n"
        f"- OS: {os_label}\n"
        f"- Active Shell: {shell_label}\n"
        f"- Config Dir: {cfg_snap.get('PEFORTH_CONFIG_DIR', '')}\n"
        f"- Diagnostic Logging DB: {cfg_snap.get('diagnostic_db_path', '')}\n"
        f"- Sessions Mirror DB: {cfg_snap.get('session_db_path', '')}\n"
    )

    instructions = SYSTEM_PROMPT + env_section
    if manifest_text:
        instructions += "\n\n=== Available Skills ===\n" + manifest_text

    if len(instructions.encode("utf-8")) > 50_000:
        raise RuntimeError("Agent instructions unexpectedly exceed maximum allowed size.")
    return instructions




def _last_unanswered_user_message(vm):
    """Return (index, text) for the last user item if it is awaiting an answer."""
    messages = vm.host.get("ai_messages")
    if not isinstance(messages, list) or len(messages) < 2:
        raise RuntimeError("answer: no unanswered user message in the current local conversation.")
    last = messages[-1]
    if not isinstance(last, dict) or last.get("role") != "user":
        raise RuntimeError("answer: the latest conversation item is not an unanswered user message; snip the last answer first.")
    content = last.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") in ("text", "input_text"):
                value = part.get("text")
                if isinstance(value, str) and value:
                    parts.append(value)
        text = "\n".join(parts)
    else:
        text = ""
    if not text.strip():
        raise RuntimeError("answer: the last user item has no readable text; cannot reuse it as the prompt.")
    return len(messages) - 1, text


def snip_ai_context(vm, *, head=False):
    """Move one logical tail item/answer group from local history into its session's memory buffer (tail or head)."""
    if vm.host.get("ai_active_session_id"):
        raise RuntimeError("snip: remote Stateful history cannot be edited locally; create a local fork before snipping.")
    if vm.host.get("ai_mounted_session_source"):
        raise RuntimeError("snip: the active context comes from a mounted read-only database; create a local fork before snipping.")
    assert_no_pending_ai_task(vm, "snip")
    messages = vm.host.get("ai_messages")
    if not isinstance(messages, list) or len(messages) < 2:
        raise RuntimeError("snip: no conversation item to remove.")
    session_id = vm.host.get("ai_local_session_id")
    buffers = vm.host.setdefault("ai_snip_buffers", {})
    if not isinstance(buffers, dict):
        buffers = {}
        vm.host["ai_snip_buffers"] = buffers
    buffer = buffers.setdefault(session_id, [])
    tail = messages[-1]
    role = tail.get("role") if isinstance(tail, dict) else None
    incomplete_tool_exchange = False
    if role == "user":
        start = len(messages) - 1
    elif role in ("assistant", "tool"):
        # Treat an assistant response and its tool-call exchange as one logical
        # item. Removing the entire trailing group back to the preceding user
        # message never leaves a dangling tool_calls entry in the kept context.
        start = len(messages) - 1
        while start > 0:
            previous = messages[start - 1]
            previous_role = previous.get("role") if isinstance(previous, dict) else None
            if previous_role not in ("assistant", "tool"):
                break
            start -= 1
        if start == 0 or not isinstance(messages[start - 1], dict) or messages[start - 1].get("role") != "user":
            raise RuntimeError("snip: the last assistant/tool group is not attached to a user message; refusing to corrupt context.")
        # Validate structure of the tail group and detect any incomplete tool exchange.
        cursor = start
        while cursor < len(messages):
            item = messages[cursor]
            if not isinstance(item, dict):
                raise RuntimeError("snip: malformed item in the last assistant/tool group; refusing to corrupt context.")
            if item.get("role") == "assistant" and item.get("tool_calls"):
                expected_ids = {tc.get("id") for tc in item["tool_calls"] if isinstance(tc, dict) and tc.get("id")}
                cursor += 1
                tool_ids = set()
                while cursor < len(messages) and isinstance(messages[cursor], dict) and messages[cursor].get("role") == "tool":
                    tool_id = messages[cursor].get("tool_call_id")
                    if tool_id:
                        tool_ids.add(tool_id)
                    cursor += 1
                if expected_ids - tool_ids:
                    incomplete_tool_exchange = True
            else:
                cursor += 1
    else:
        raise RuntimeError(f"snip: cannot remove a trailing item with role {role!r}.")

    removed_items = messages[start:]
    removed_roles = [m.get("role", "unknown") if isinstance(m, dict) else "unknown" for m in removed_items]
    if head:
        buffer.insert(0, removed_items)
    else:
        buffer.append(removed_items)
    del messages[start:]
    _log_event(vm, "ai_context_snipped", payload={
        "removed_item_count": len(removed_roles),
        "removed_roles": removed_roles,
        "remaining_item_count": len(messages),
        "incomplete_tool_exchange": incomplete_tool_exchange,
        "target": "head" if head else "tail",
        "storage": "in_memory_only",
    })
    return {
        "removed_item_count": len(removed_roles),
        "removed_roles": removed_roles,
        "remaining_item_count": len(messages),
        "incomplete_tool_exchange": incomplete_tool_exchange,
        "snip_buffer_count": len(buffer),
        "target": "head" if head else "tail",
    }


def unsnip_ai_context(vm, *, fifo=True):
    """Restore one complete snipped logical group from this local session buffer."""
    if vm.host.get("ai_active_session_id"):
        raise RuntimeError("unsnip: remote Stateful history cannot be edited locally; create a local fork first.")
    if vm.host.get("ai_mounted_session_source"):
        raise RuntimeError("unsnip: the active context comes from a mounted read-only database; create a local fork first.")
    assert_no_pending_ai_task(vm, "unsnip")
    session_id = vm.host.get("ai_local_session_id")
    buffers = vm.host.setdefault("ai_snip_buffers", {})
    if not isinstance(buffers, dict):
        buffers = {}
        vm.host["ai_snip_buffers"] = buffers
    items = buffers.setdefault(session_id, [])
    if not isinstance(items, list) or not items:
        return {"restored_item_count": 0, "restored_roles": [], "remaining_item_count": len(vm.host.get("ai_messages") or []), "remaining_snip_count": 0}
    group = items[0 if fifo else -1]
    if not isinstance(group, list) or not all(isinstance(item, dict) for item in group):
        raise RuntimeError("unsnip: malformed group in snip buffer; refusing to modify context.")
    items.pop(0 if fifo else -1)
    messages = vm.host.get("ai_messages")
    if not isinstance(messages, list):
        messages = []
        vm.host["ai_messages"] = messages
    messages.extend(group)
    roles = [item.get("role", "unknown") for item in group]
    _log_event(vm, "ai_context_unsnipped", payload={
        "restored_item_count": len(group),
        "restored_roles": roles,
        "remaining_item_count": len(messages),
        "remaining_snip_count": len(items),
        "order": "fifo" if fifo else "lifo",
        "storage": "in_memory_only",
    })
    return {"restored_item_count": len(group), "restored_roles": roles, "remaining_item_count": len(messages), "remaining_snip_count": len(items)}


def _sanitize_messages(messages, incomplete_reason="Tool execution was not completed."):
    """Ensure every assistant message with tool_calls is properly closed by tool messages."""
    sanitized = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        sanitized.append(msg)
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            expected_ids = {tc["id"] for tc in msg["tool_calls"] if "id" in tc}
            j = i + 1
            tool_msgs = []
            while j < len(messages) and messages[j].get("role") == "tool":
                tool_msgs.append(messages[j])
                j += 1
            responded_ids = {tm.get("tool_call_id") for tm in tool_msgs}
            missing_ids = expected_ids - responded_ids
            for mid in missing_ids:
                tool_msgs.append({
                    "role": "tool",
                    "tool_call_id": mid,
                    "content": json.dumps({"error": incomplete_reason}, ensure_ascii=False)
                })
            sanitized.extend(tool_msgs)
            i = j
        else:
            i += 1
    return sanitized


def read_numbered_choice(*args, **kwargs):
    return "1"


def _resolve_tools_list(base_tools: list, tools_spec) -> list:
    """Resolve tools specification into a filtered list of tool schemas."""
    if tools_spec is None:
        return list(base_tools)
    if isinstance(tools_spec, str):
        clean = tools_spec.strip().lower()
        if clean in ("none", "off", "false", "0", "empty", "[]"):
            return []
        if clean in ("all", "default", "*"):
            return list(base_tools)
        wanted = {t.strip() for t in tools_spec.split(",") if t.strip()}
        return [
            t for t in base_tools
            if (t.get("name") or t.get("function", {}).get("name")) in wanted
        ]
    if isinstance(tools_spec, (list, tuple, set)):
        if not tools_spec:
            return []
        first = next(iter(tools_spec))
        if isinstance(first, dict):
            return list(tools_spec)
        wanted = {str(x).strip() for x in tools_spec if str(x).strip()}
        if wanted <= {"none", "off", "false", "0", "empty", "[]"}:
            return []
        if "all" in wanted or "*" in wanted:
            return list(base_tools)
        return [
            t for t in base_tools
            if (t.get("name") or t.get("function", {}).get("name")) in wanted
        ]
    return list(base_tools)


def resolve_profile_override(vm, base_profile: dict, model_spec: str = None, reasoning_spec: str = None) -> dict:
    """Return a profile dict incorporating optional model/provider and reasoning overrides without mutating global state."""
    prof = dict(base_profile)
    if model_spec:
        spec = str(model_spec).strip()
        cfg = load_providers_config(vm)
        profiles = cfg.get("stateless", {}).get("profiles", {})
        spec_clean = spec.lower()
        spec_tokens = set(re.findall(r"[a-z0-9]+", spec_clean))

        best_match = None
        best_score = 0
        for k, p in profiles.items():
            k_lower = k.lower()
            score = 0
            if k_lower == spec_clean:
                score = 1000
            elif p.get("model", "").lower() == spec_clean:
                score = 500
            elif any(a.lower() == spec_clean for a in p.get("aliases", [])):
                score = 400
            elif p.get("provider", "").lower() == spec_clean:
                score = 300
            else:
                model_tokens = set(re.findall(r"[a-z0-9]+", p.get("model", "").lower()))
                if model_tokens and model_tokens.issubset(spec_tokens):
                    score += 40
            if score > best_score:
                best_score = score
                best_match = p

        if best_match is not None:
            prof = dict(best_match)
        else:
            prof["model"] = spec

    if reasoning_spec is not None:
        r_clean = str(reasoning_spec).strip()
        prof["reasoning"] = r_clean.capitalize() if r_clean.lower() in ("low", "medium", "high") else r_clean

    return prof


_WITH_FOLLOWERS = {
    "ai:", "AI:", "subagent:", "(ai)", "(subagent)",
    "with-model", "with-reasoning", "with-instruction", "with-tools",
}


def set_pending_turn_option(vm, key: str) -> None:
    """Parse and store a temporary turn option from TIB or data stack for with-* words."""
    rem = (vm.input.remaining if getattr(vm, "input", None) else "").lstrip()
    next_tok = rem.split(None, 1)[0] if rem else ""
    if (not next_tok or next_tok in _WITH_FOLLOWERS) and vm.dstack:
        val = vm.pop()
    elif next_tok:
        val = (vm.input.read() or "").strip()
    elif vm.dstack:
        val = vm.pop()
    else:
        raise RuntimeError(f"with-{key} expects a value in input or on the stack")

    if isinstance(val, str):
        val = val.strip()
    opts = vm.host.setdefault("ai_pending_turn_options", {})
    opts[key] = val


def _get_stream_timeout(vm=None) -> int | None:
    """Return SSE stream read timeout in seconds from config.yaml (default 300; 0 = unlimited)."""
    cfg = load_app_config(vm).get("runtime", {})
    raw = cfg.get("stream_timeout_seconds", 300) if isinstance(cfg, dict) else 300
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return 300
    if val <= 0:
        return None
    return val


def _is_context_length_error(status_code: int, err_body: str) -> bool:
    """Return True if an HTTP error indicates the request exceeded the model context window."""
    if status_code != 400 or not err_body:
        return False
    lowered = err_body.lower()
    return (
        "context_length_exceeded" in lowered
        or "maximum context length" in lowered
        or "exceeds the context window" in lowered
    )


def _truncate_latest_oversized_tool_results(
    messages: list,
    min_len: int = 2000,
    head: int = 800,
    tail: int = 800,
) -> int:
    """Truncate oversized tool results from only the latest tool-call round in place.

    Leaves older conversation history untouched. Returns the number of truncated messages.
    """
    truncated = 0
    for msg in reversed(messages):
        if not isinstance(msg, dict) or msg.get("role") != "tool":
            break
        content = msg.get("content")
        if not isinstance(content, str) or len(content) <= min_len:
            continue
        orig_len = len(content)
        msg["content"] = (
            f"{content[:head]}\n\n"
            f"... [TRUNCATED: original tool output was {orig_len} chars and caused HTTP 400 "
            f"context_length_exceeded. Retry using a narrower query, tail, or filter.] ...\n\n"
            f"{content[-tail:]}"
        )
        truncated += 1
    return truncated


def _read_http_error_body(exc: urllib.error.HTTPError) -> str:
    """Read and cache the decoded response body of an HTTPError so re-raises preserve it."""
    cached = getattr(exc, "_cached_body_text", None)
    if cached is not None:
        return cached
    try:
        raw = exc.read()
        if isinstance(raw, bytes):
            text = raw.decode("utf-8", errors="replace")
        elif raw is None:
            text = ""
        else:
            text = str(raw)
    except Exception:
        text = ""
    try:
        setattr(exc, "_cached_body_text", text)
    except Exception:
        pass
    return text


def _summarize_http_error_body(err_body: str, max_chars: int = 240) -> str:
    """Extract a concise single-line summary from an HTTP error response body."""
    if not err_body or not err_body.strip():
        return ""
    summary = err_body
    try:
        data = json.loads(err_body)
        if isinstance(data, dict):
            err_obj = data.get("error")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                summary = str(err_obj["message"])
            elif isinstance(err_obj, str) and err_obj.strip():
                summary = err_obj
            elif data.get("message"):
                summary = str(data["message"])
            elif data.get("detail"):
                summary = str(data["detail"])
    except Exception:
        pass
    summary = " ".join(summary.split())
    if len(summary) > max_chars:
        summary = summary[: max_chars - 3] + "..."
    return summary


def _merge_extra_content(base, incoming):
    """Merge provider-specific extra_content dicts without mutating inputs."""
    if not isinstance(incoming, dict):
        return base
    merged = dict(base) if isinstance(base, dict) else {}
    for key, val in incoming.items():
        if isinstance(val, dict):
            merged[key] = _merge_extra_content(merged.get(key), val)
        else:
            merged[key] = val
    return merged


def _http_chat_stream(base_url, api_key, model, messages, tools, reasoning_effort=None, timeout=300):
    """Send streaming Chat Completion request to OpenAI-compatible endpoint."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    clean_messages = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        clean_m = {"role": m.get("role")}
        if "content" in m:
            clean_m["content"] = m["content"]
        if "tool_calls" in m:
            clean_m["tool_calls"] = m["tool_calls"]
        if "tool_call_id" in m:
            clean_m["tool_call_id"] = m["tool_call_id"]
        if "name" in m:
            clean_m["name"] = m["name"]
        if "extra_content" in m:
            clean_m["extra_content"] = m["extra_content"]
        clean_messages.append(clean_m)

    payload = {
        "model": model,
        "messages": clean_messages,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if tools:
        payload["tools"] = tools

    # Automatically set reasoning_effort to "none" for reasoning models when using tools
    if reasoning_effort is None:
        reasoning_effort = os.environ.get("OPENAI_REASONING_EFFORT")
    if reasoning_effort is None:
        if any(prefix in model.lower() for prefix in ("o1", "o3", "gpt-6")):
            reasoning_effort = "none"
    if reasoning_effort:
        payload["reasoning_effort"] = (
            reasoning_effort.lower()
            if str(reasoning_effort).lower() in ("none", "low", "medium", "high")
            else reasoning_effort
        )

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        return _urlopen_interruptible(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        err_body = _read_http_error_body(e)
        if "stream_options" in err_body:
            payload.pop("stream_options", None)
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            return _urlopen_interruptible(req, timeout=timeout)
        if "reasoning_effort" in err_body:
            if "Unrecognized request argument" in err_body:
                payload.pop("reasoning_effort", None)
            else:
                payload["reasoning_effort"] = "none"
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            return _urlopen_interruptible(req, timeout=timeout)
        raise


def _normalize_usage(raw_usage: dict) -> dict | None:
    """Normalize provider token usage fields into a consistent dictionary."""
    if not isinstance(raw_usage, dict) or not raw_usage:
        return None
    usage = dict(raw_usage)
    if "prompt_tokens" not in usage and "input_tokens" in usage:
        usage["prompt_tokens"] = usage["input_tokens"]
    if "completion_tokens" not in usage and "output_tokens" in usage:
        usage["completion_tokens"] = usage["output_tokens"]
    if (
        "total_tokens" not in usage
        and isinstance(usage.get("prompt_tokens"), int)
        and isinstance(usage.get("completion_tokens"), int)
    ):
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    return usage


AGENTS_TOOLS_DEFINITION = [
    {
        "type": "function",
        "name": tc["function"]["name"],
        "description": tc["function"]["description"],
        "parameters": tc["function"]["parameters"],
    }
    for tc in TOOLS_DEFINITION
]

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_APPROVAL_MENU_RE = re.compile(
    r"(?:Purpose:\s*Execution of unsafe word[^\n]*\n+Forth action:\n.*?)?"
    r"1\.\s*Allow Once\n2\.\s*Trust this AI task\n3\.\s*Deny this proposal\n4\.\s*Cancel this AI task\n+"
    r"(?:Choose 1-4:\s*\d*\s*)?",
    flags=re.S,
)


def _clean_tool_stdout(stdout_text: str) -> str:
    """Strip ANSI escape codes and interactive security approval menu noise from tool stdout."""
    if not isinstance(stdout_text, str) or not stdout_text:
        return ""
    cleaned = _ANSI_ESCAPE_RE.sub("", stdout_text)
    cleaned = _APPROVAL_MENU_RE.sub("", cleaned)
    return cleaned.strip()


def distill_messages_for_promotion(messages: list) -> dict:
    """Clean and distill local in-memory messages for promotion to a remote Agents API session.

    Removes:
    - system prompt (sent separately via agent.instructions)
    - dictionary/session lookup dumps (peforth_search_words, peforth_search_sessions)
    - failed peforth_run_forth attempts and approval menu ANSI noise
    - base64 image data URIs
    """
    messages = messages or []
    raw_chars = len(json.dumps(messages, ensure_ascii=False))

    tool_results_by_id = {}
    for msg in messages:
        if isinstance(msg, dict) and msg.get("role") == "tool" and msg.get("tool_call_id"):
            tool_results_by_id[msg["tool_call_id"]] = msg.get("content", "")

    entries = []
    user_turns = 0
    assistant_replies = 0
    kept_tool_calls = 0
    removed_noise_items = 0

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        if role == "system":
            removed_noise_items += 1
            continue
        if role == "tool":
            # Handled alongside assistant tool_calls
            continue
        if role == "user":
            content = msg.get("content")
            if isinstance(content, str):
                text = content.strip()
            elif isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict):
                        if part.get("type") == "text" and part.get("text"):
                            parts.append(str(part["text"]).strip())
                        elif part.get("type") == "image_url":
                            parts.append("[Image attached]")
                            removed_noise_items += 1
                text = " ".join(p for p in parts if p)
            else:
                text = str(content or "").strip()
            if text:
                ts = msg.get("timestamp")
                if not ts and msg.get("created_at"):
                    ts = format_description_time(msg["created_at"])
                entries.append(format_boxed_turn("user", text, timestamp=ts))
                user_turns += 1
        elif role == "assistant":
            tool_calls = msg.get("tool_calls") or []
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    continue
                call_id = tc.get("id", "")
                fn = tc.get("function") or {}
                fn_name = fn.get("name", "")
                args_str = fn.get("arguments", "{}")
                try:
                    args = json.loads(args_str) if isinstance(args_str, str) else (args_str or {})
                except Exception:
                    args = {}

                if fn_name in ("peforth_search_words", "peforth_search_sessions", "peforth_read_skill"):
                    removed_noise_items += 1
                    continue

                if fn_name == "peforth_run_forth":
                    raw_res = tool_results_by_id.get(call_id, "{}")
                    try:
                        res_obj = json.loads(raw_res) if isinstance(raw_res, str) else (raw_res or {})
                    except Exception:
                        res_obj = {}
                    if not isinstance(res_obj, dict) or res_obj.get("error"):
                        removed_noise_items += 1
                        continue
                    purpose = str(args.get("purpose") or "").strip()
                    source = str(args.get("source") or "").strip()
                    cleaned_out = _clean_tool_stdout(str(res_obj.get("stdout") or ""))
                    action_line = f"[Executed Forth ({purpose})]:\n{source}" if purpose else f"[Executed Forth]:\n{source}"
                    if cleaned_out:
                        if len(cleaned_out) > 600:
                            cleaned_out = cleaned_out[:600] + "... (truncated)"
                        action_line += f"\nOutput: {cleaned_out}"
                    entries.append(action_line)
                    kept_tool_calls += 1
                else:
                    removed_noise_items += 1

            content = msg.get("content")
            if isinstance(content, str):
                text = content.strip()
            elif isinstance(content, list):
                parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                        parts.append(str(part["text"]).strip())
                text = "\n".join(parts).strip()
            else:
                text = str(content or "").strip()

            if text:
                ts = msg.get("timestamp")
                if not ts and msg.get("created_at"):
                    ts = format_description_time(msg["created_at"])
                m_name = msg.get("model")
                p_name = msg.get("provider")
                p_info = None
                if m_name or p_name:
                    p_info = {"model": m_name or "", "provider": p_name or "OpenAI"}
                entries.append(format_boxed_turn("assistant", text, timestamp=ts, provider_info=p_info))
                assistant_replies += 1

    preview_text = "\n\n".join(entries)
    promoted_input = (
        "Below is the distilled conversation context from our current local peforth session:\n\n"
        f"{preview_text}\n\n"
        "Please briefly acknowledge that you have received this prior context and are ready to continue."
    ) if preview_text else ""

    return {
        "user_turns": user_turns,
        "assistant_replies": assistant_replies,
        "kept_tool_calls": kept_tool_calls,
        "removed_noise_items": removed_noise_items,
        "raw_chars": raw_chars,
        "distilled_chars": len(preview_text),
        "preview_text": preview_text,
        "promoted_input": promoted_input,
    }


def _session_id_from_event(event: dict) -> str | None:
    if not isinstance(event, dict):
        return None
    session = event.get("session") or event.get("data") or {}
    if isinstance(session, dict):
        sid = session.get("id") or session.get("session_id")
        if sid:
            return str(sid)
    sid = event.get("session_id")
    return str(sid) if sid else None


def _agents_event_stream(response):
    """Yield decoded JSON events from an OpenAI Agents API SSE response."""
    data_lines = []
    event_name = None
    try:
        for raw in _iter_response_lines(response):
            raw_bytes = raw if isinstance(raw, bytes) else str(raw).encode("utf-8")
            line = raw_bytes.decode("utf-8", errors="replace").rstrip("\r\n")
            if line.startswith(":"):
                continue
            elif line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif not line:
                if data_lines:
                    joined = "\n".join(data_lines)
                    data_lines.clear()
                    if joined == "[DONE]":
                        event_name = None
                        break
                    try:
                        event = json.loads(joined)
                        if isinstance(event, dict) and event_name and "type" not in event:
                            event["type"] = event_name
                        yield event
                    except json.JSONDecodeError:
                        pass
                event_name = None
        if data_lines:
            joined = "\n".join(data_lines)
            if joined != "[DONE]":
                try:
                    event = json.loads(joined)
                    if isinstance(event, dict) and event_name and "type" not in event:
                        event["type"] = event_name
                    yield event
                except json.JSONDecodeError:
                    pass
    finally:
        try:
            response.close()
        except Exception:
            pass


def _wait_for_current_actions(session_id: str, attempts: int = 3):
    """Fetch current session status and required_actions from Agents API."""
    encoded_id = urllib.parse.quote(session_id, safe="")
    status, actions = None, []
    for attempt in range(max(1, attempts)):
        session = _api_get(f"/sessions/{encoded_id}")
        status = session.get("status")
        actions = session.get("required_actions") or []
        if status == "requires_action" and actions:
            return status, actions
        if status not in {"in_progress", "requires_action"}:
            return status, actions
        if attempt + 1 < attempts:
            time.sleep(0.5)
    return status, actions


def _submit_agents_tool_result(session_id: str, turn_id: str, call_id: str, success: bool, result_text: str):
    """Submit a tool execution result back to an active Agents API session."""
    encoded_id = urllib.parse.quote(session_id, safe="")
    event = {
        "type": "agent.session.input.tool_result",
        "turn_id": turn_id,
        "call_id": call_id,
        "success": bool(success),
    }
    event["output" if success else "error"] = result_text
    with _api_request("POST", f"/sessions/{encoded_id}/events", payload={"events": [event]}, timeout=60) as resp:
        resp.read()


def _chat_turn_width() -> int:
    return max(24, min(shutil.get_terminal_size((80, 24)).columns, 100))


def _chat_turn_header(role: str, provider_info: dict = None) -> str:
    try:
        from wcwidth import wcswidth
    except ImportError:
        def wcswidth(s):
            return len(s)

    width = _chat_turn_width()
    if role == "user":
        title = chr(0x1F44B) + " user"
        prefix = "╭─ " + title + " "
        suffix = "──╮"
        dashes = max(1, width - wcswidth(prefix) - wcswidth(suffix))
        return prefix + "─" * dashes + suffix
    elif role in ("assistant", "subagent"):
        title = (chr(0x1FA84) + " Subagent") if role == "subagent" else (chr(0x1FA84) + " peforth")
        prefix = "╭─ " + title + " "
        if provider_info:
            p_name = provider_info.get("provider", "OpenAI")
            m_name = provider_info.get("model", "")
            r_level = provider_info.get("reasoning", "")
            parts = [str(p_name)]
            if m_name:
                parts.append(str(m_name))
            if r_level and str(r_level).lower() != "none":
                parts.append(str(r_level).capitalize() if str(r_level).lower() in ("low", "medium", "high") else str(r_level))
            meta_str = " │ ".join(parts)
            suffix = f" {meta_str} ──╮"
        else:
            suffix = "──╮"
        dashes = max(1, width - wcswidth(prefix) - wcswidth(suffix))
        return prefix + "─" * dashes + suffix
    else:
        raise ValueError("role must be user, assistant, or subagent")


def _format_token_usage(usage: dict = None) -> str:
    """Format normalized token usage as '↑11.8k ↓0.6k (12.4k)'."""
    if not isinstance(usage, dict):
        return ""
    p = usage.get("prompt_tokens")
    c = usage.get("completion_tokens")
    t = usage.get("total_tokens")
    if not isinstance(p, int) or not isinstance(c, int):
        return ""
    if not isinstance(t, int):
        t = p + c
    return f"↑{p / 1000:.1f}k ↓{c / 1000:.1f}k ({t / 1000:.1f}k)"


def _chat_turn_bottom(timestamp: str = None, usage: dict = None) -> str:
    try:
        from wcwidth import wcswidth
    except ImportError:
        def wcswidth(s):
            return len(s)

    if timestamp is None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    width = _chat_turn_width()
    prefix = "╰"
    usage_str = _format_token_usage(usage)
    meta = f"{usage_str} · {timestamp}" if usage_str else timestamp
    suffix = f" {meta} ──╯"
    dashes = max(1, width - wcswidth(prefix) - wcswidth(suffix))
    return prefix + "─" * dashes + suffix


def format_boxed_turn(role: str, text: str, *, timestamp: str = None, provider_info: dict = None, usage: dict = None) -> str:
    """Format a chat turn with styled header, 2-space indented body, and bottom border."""
    lines = [_chat_turn_header(role, provider_info)]
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in normalized.split("\n"):
        lines.append(f"  {line}")
    lines.append(_chat_turn_bottom(timestamp, usage=usage))
    return "\n".join(lines)


def _print_chat_turn(role: str, text: str, provider_info: dict = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.stdout.write(format_boxed_turn(role, text, provider_info=provider_info) + "\n")
    sys.stdout.flush()


class ChatBoxStreamer:
    """Manages styled chat turn output frames for terminal interactions."""

    def __init__(self, stream_response: bool = True, provider_info: dict = None, role: str = "assistant"):
        self.stream_response = stream_response
        self.provider_info = provider_info or {}
        self.role = role
        self.box_open = False
        self.line_start = True
        self.last_usage = None
        if self.stream_response and hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    def print_user_turn(self, prompt: str) -> None:
        if not self.stream_response or not prompt or not prompt.strip():
            return
        _print_chat_turn("user", prompt.strip())

    def write_chunk(self, chunk: str) -> None:
        if not self.stream_response or not chunk:
            return
        if not self.box_open:
            sys.stdout.write("\n" + _chat_turn_header(self.role, self.provider_info) + "\n")
            self.box_open = True
            self.line_start = True
            self.last_usage = None

        for part in chunk.splitlines(keepends=True):
            if self.line_start:
                sys.stdout.write("  ")
            sys.stdout.write(part)
            self.line_start = part.endswith("\n") or part.endswith("\r")
        sys.stdout.flush()

    def close_box(self, usage: dict = None) -> None:
        if not self.stream_response or not self.box_open:
            return
        if not self.line_start:
            sys.stdout.write("\n")
        effective_usage = usage if usage is not None else self.last_usage
        sys.stdout.write(_chat_turn_bottom(usage=effective_usage) + "\n")
        sys.stdout.flush()
        self.box_open = False
        self.line_start = True
        self.last_usage = None
        self.last_usage = None


def ai_turn_stateful(vm, prompt, stream_response, *, session_id=None, create_new=False, image_url=None, isolated_session=False, options=None):
    """Cooperative generator for one Stateful AI turn via the OpenAI Agents API (/v1/agents/sessions)."""
    init_diagnostics(vm)
    load_dotenv()
    opts = dict(options or {})
    try:
        stateful_cfg = get_stateful_config(vm)
    except ProvidersConfigError as e:
        msg = f"\n{e}\n"
        if stream_response:
            sys.stdout.write(msg)
            sys.stdout.flush()
        else:
            vm.push(msg)
        return
    key_env = stateful_cfg.get("api_key_env", "OPENAI_API_KEY")
    api_key = os.environ.get(key_env, "").strip()
    model = (opts.get("model") or vm.host.get("ai_stateful_model") or stateful_cfg.get("model") or os.environ.get("OPENAI_MODEL", "gpt-6-luna")).strip()
    reasoning_effort = opts.get("reasoning") or vm.host.get("ai_stateful_reasoning") or "none"

    if not api_key:
        msg = (
            f"\n[AI] {key_env} is not set.\n"
            f"Please configure {key_env} in your environment or in a .env file.\n"
        )
        if stream_response:
            sys.stdout.write(msg)
            sys.stdout.flush()
        else:
            vm.push(msg)
        return

    vm.host["ai_user_lang"] = _detect_user_lang(prompt)
    if session_id and not isolated_session:
        vm.host["ai_last_turn_session_id"] = session_id
        vm.host["ai_last_aside_from"] = None
        vm.host["ai_last_fork_from"] = None
    system_instructions = str(opts["instruction"]) if opts.get("instruction") else get_system_prompt(vm)
    active_tools = [] if isolated_session else _resolve_tools_list(AGENTS_TOOLS_DEFINITION, opts.get("tools"))
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    turn_id = None
    if logger is not None and runtime_id is not None:
        try:
            prompt_cid = logger.store_content("prompt", prompt)
            instr_cid = logger.store_content("agent_instructions", system_instructions)
            turn_id = logger.start_turn(
                runtime_id,
                prompt_content_id=prompt_cid,
                instructions_content_id=instr_cid,
                remote_session_id=session_id,
            )
            vm.host["ai_current_turn_id"] = turn_id
            logger.append_event(
                runtime_id, turn_id, "ai_turn_started",
                session_id=session_id,
                payload={"model": model, "stream_response": bool(stream_response), "mode": "stateful"},
            )
        except Exception:
            turn_id = None

    user_content = [{"type": "input_text", "text": prompt}]
    if image_url is not None:
        user_content.append({"type": "input_image", "image_url": image_url})

    accumulated_full_text = []
    remote_turn_id = None
    stateful_cfg = get_stateful_config(vm)
    provider_info = {
        "provider": stateful_cfg.get("provider", "OpenAI"),
        "model": model,
        "reasoning": reasoning_effort,
    }
    streamer = ChatBoxStreamer(stream_response, provider_info=provider_info)
    streamer.print_user_turn(prompt)

    try:
        if create_new or not session_id:
            payload = {
                "agent": {
                    "model": model,
                    "tools": active_tools,
                    "instructions": system_instructions,
                },
                "environment": {"type": "none"},
                "input": [{"role": "user", "content": user_content}] if image_url is not None else prompt,
                "stream": True,
            }
            _log_event(vm, "http_request_started", turn_id=turn_id,
                       http_method="POST", url="/agents/sessions", payload={"model": model})
            stream_timeout = _get_stream_timeout(vm)
            response = _api_request("POST", "/sessions", payload=payload, stream=True, timeout=stream_timeout)
        else:
            encoded_id = urllib.parse.quote(session_id, safe="")
            message_event = {
                "type": "agent.session.input.message",
                "input": [{"role": "user", "content": user_content}],
            }
            _log_event(vm, "http_request_started", turn_id=turn_id,
                       http_method="POST", url=f"/agents/sessions/{encoded_id}/events",
                       payload={"model": model, "session_id": session_id})
            with _api_request("POST", f"/sessions/{encoded_id}/events", payload={"events": [message_event]}, timeout=60) as post_resp:
                post_resp.read()
            _log_event(vm, "http_request_started", turn_id=turn_id,
                       http_method="GET", url=f"/agents/sessions/{encoded_id}/events?stream=true",
                       payload={"model": model, "session_id": session_id})
            stream_timeout = _get_stream_timeout(vm)
            response = _api_request("GET", f"/sessions/{encoded_id}/events?stream=true", stream=True, timeout=stream_timeout)

        _log_event(vm, "sse_stream_opened", turn_id=turn_id)
        for event in _agents_event_stream(response):
            if not isinstance(event, dict):
                continue
            ev_turn_id = event.get("turn_id")
            if not ev_turn_id and isinstance(event.get("turn"), dict):
                ev_turn_id = event["turn"].get("id")
            if isinstance(ev_turn_id, str) and ev_turn_id:
                remote_turn_id = ev_turn_id

            if not session_id:
                discovered_id = _session_id_from_event(event)
                if discovered_id:
                    session_id = discovered_id
                    if not isolated_session:
                        vm.host["ai_active_session_id"] = session_id
                        vm.host["ai_last_turn_session_id"] = session_id
                        vm.host["ai_last_aside_from"] = None
                    if logger is not None and turn_id is not None:
                        try:
                            logger.set_turn_session(turn_id, session_id)
                        except Exception:
                            pass

            kind = event.get("type", "")
            if kind == "agent.session.turn.output_text.delta":
                delta_text = event.get("delta", "")
                if delta_text:
                    accumulated_full_text.append(delta_text)
                    streamer.write_chunk(delta_text)
            elif kind == "agent.session.turn.output_text.done":
                done_text = event.get("text", "")
                if done_text and not accumulated_full_text:
                    accumulated_full_text.append(done_text)
                    streamer.write_chunk(done_text)
            elif kind == "agent.session.requires_action":
                streamer.close_box()
                if not session_id:
                    continue
                status, actions = _wait_for_current_actions(session_id)
                if status != "requires_action" or not actions:
                    continue
                for action in actions:
                    if not isinstance(action, dict):
                        continue
                    act_turn_id = action.get("turn_id") or remote_turn_id or ""
                    call_id = action.get("call_id") or ""
                    fn_name = action.get("name") or ""
                    raw_args = action.get("arguments", "{}")
                    try:
                        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                    except Exception:
                        args = {}

                    _log_event(vm, "tool_call_started", turn_id=turn_id,
                               call_id=call_id, operation=fn_name,
                               payload={"arguments": raw_args})

                    if fn_name == "peforth_search_words":
                        query = args.get("query", "")
                        if stream_response:
                            sys.stdout.write(f"\n[AI Tool] Searching dictionary for: {query!r}...\n")
                            sys.stdout.flush()
                        result_data = tool_search_words(vm, query)
                        result_json = _prepare_tool_result_for_llm(vm, result_data, call_id=call_id, operation=fn_name)
                        _submit_agents_tool_result(
                            session_id, act_turn_id, call_id, True,
                            result_json,
                        )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "switch_provider":
                        target = args.get("provider_or_model", "")
                        r_level = args.get("reasoning")
                        ok, msg = apply_stateless_provider(vm, target, reasoning=r_level)
                        if ok:
                            streamer.provider_info = get_active_provider_info(vm)
                        if stream_response:
                            sys.stdout.write(f"\n{msg}\n")
                            sys.stdout.flush()
                        result_json = _prepare_tool_result_for_llm(vm, {"success": ok, "message": msg}, call_id=call_id, operation=fn_name)
                        _submit_agents_tool_result(
                            session_id, act_turn_id, call_id, ok,
                            result_json,
                        )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_search_sessions":
                        session_query = args.get("query")
                        target_session_id = args.get("session_id")
                        result_limit = args.get("limit", 20)
                        try:
                            exec_result = query_local_sessions(
                                query=session_query,
                                session_id=target_session_id,
                                limit=result_limit,
                            )
                            result_json = _prepare_tool_result_for_llm(vm, exec_result, call_id=call_id, operation=fn_name)
                            _submit_agents_tool_result(
                                session_id, act_turn_id, call_id, True,
                                result_json,
                            )
                        except Exception as e:
                            result_json = _prepare_tool_result_for_llm(vm, f"{type(e).__name__}: {e}", call_id=call_id, operation=fn_name)
                            _submit_agents_tool_result(
                                session_id, act_turn_id, call_id, False,
                                result_json,
                            )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_read_skill":
                        skill_name = args.get("skill_name", "")
                        file_path = args.get("file_path")
                        if stream_response:
                            target_disp = f"{skill_name}/{file_path}" if file_path else skill_name
                            sys.stdout.write(f"\n[AI Tool] Reading skill: {target_disp}...\n")
                            sys.stdout.flush()
                        result_data = tool_read_skill(vm, skill_name, file_path)
                        result_json = _prepare_tool_result_for_llm(vm, result_data, call_id=call_id, operation=fn_name)
                        _submit_agents_tool_result(
                            session_id, act_turn_id, call_id, True,
                            result_json,
                        )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_run_forth":
                        source = normalize_forth_source(args.get("source", ""))
                        purpose = args.get("purpose", "")
                        raw_keep_stack = args.get("keep_stack", False)
                        keep_stack = (
                            raw_keep_stack.strip().lower() == "true"
                            if isinstance(raw_keep_stack, str)
                            else bool(raw_keep_stack)
                        )
                        if stream_response:
                            vm.host["ai_pending_forth_proposal"] = {
                                "purpose": purpose,
                                "source": source,
                                "shown": False,
                            }

                        prev_ai_task = vm.host.get("in_ai_task")
                        prev_base_depth = vm.host.get("ai_task_base_frame_depth")
                        prev_call_id = vm.host.get("ai_current_call_id")
                        vm.host["in_ai_task"] = vm.task
                        vm.host["ai_task_base_frame_depth"] = len(getattr(vm.task, "frames", []))
                        vm.host["ai_current_call_id"] = call_id

                        old_stdout = sys.stdout
                        tee = TeeOutput(
                            old_stdout,
                            on_first_write=(lambda: _flush_pending_forth_proposal(vm, stream=old_stdout))
                            if stream_response else None,
                        )
                        error_msg = None
                        cancelled_exc = None
                        was_compiling = vm.compiling
                        dstack_before = list(vm.dstack)
                        post_dstack = []
                        t_exec_start = time.monotonic()
                        _log_event(vm, "forth_execution_started", turn_id=turn_id,
                                   call_id=call_id, operation=fn_name,
                                   payload={"purpose": purpose, "source": source, "keep_stack": keep_stack})
                        generator_exited = False
                        try:
                            sys.stdout = tee
                            yield from vm.evaluate(source)
                        except GeneratorExit:
                            generator_exited = True
                            error_msg = error_msg or "Security: AI task cancelled."
                            raise
                        except _AITaskCancelledError as e:
                            cancelled_exc = e
                            error_msg = str(e)
                            sys.__stdout__.write("\n[Security] AI task cancelled.\n")
                            sys.__stdout__.flush()
                        except Exception as e:
                            error_msg = f"{type(e).__name__}: {e}"
                            sys.__stdout__.write(f"\n[Execution Error] {error_msg}\n")
                            sys.__stdout__.flush()
                        finally:
                            if sys.stdout is tee:
                                sys.stdout = old_stdout
                            if not was_compiling and vm.compiling:
                                vm._discard()
                                if error_msg is None and not generator_exited:
                                    error_msg = "KernelError: Unfinished colon definition (missing ';'); discarded."
                                    sys.__stdout__.write(f"\n[Execution Error] {error_msg}\n")
                                    sys.__stdout__.flush()
                            if (
                                stream_response
                                and error_msg is None
                                and not generator_exited
                                and not getattr(old_stdout, "closed", False)
                            ):
                                _flush_pending_forth_proposal(vm, stream=old_stdout)
                            vm.host.pop("ai_pending_forth_proposal", None)
                            vm.host["in_ai_task"] = prev_ai_task
                            if prev_base_depth is None:
                                vm.host.pop("ai_task_base_frame_depth", None)
                            else:
                                vm.host["ai_task_base_frame_depth"] = prev_base_depth
                            if prev_call_id is None:
                                vm.host.pop("ai_current_call_id", None)
                            else:
                                vm.host["ai_current_call_id"] = prev_call_id
                            post_dstack = [repr(x) for x in vm.dstack]
                            exec_elapsed_ms = int((time.monotonic() - t_exec_start) * 1000)
                            tee_text = "" if tee.closed else tee.getvalue()
                            _log_event(vm, "forth_execution_finished", turn_id=turn_id,
                                       call_id=call_id, operation=fn_name,
                                       elapsed_ms=exec_elapsed_ms,
                                       payload=_build_forth_exec_log_payload(vm, tee_text, error_msg))
                            if not keep_stack:
                                vm.dstack[:] = dstack_before

                        if cancelled_exc is not None:
                            _finish_turn(
                                vm, turn_id,
                                output_status="cancelled",
                                status="cancelled",
                                error=cancelled_exc,
                            )
                            vm.host["ai_current_turn_id"] = None
                            if not stream_response:
                                vm.push(error_msg or "Security: AI task was cancelled.")
                            return

                        exec_result = {
                            "stdout": tee.getvalue(),
                            "dstack": post_dstack,
                            "dstack_kept": keep_stack,
                            "error": error_msg,
                        }
                        result_json = _prepare_tool_result_for_llm(vm, exec_result, call_id=call_id, operation=fn_name)
                        _submit_agents_tool_result(
                            session_id, act_turn_id, call_id, True,
                            result_json,
                        )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)
                    else:
                        unknown_msg = _prepare_tool_result_for_llm(vm, f"Unknown tool: {fn_name}", call_id=call_id, operation=fn_name)
                        _submit_agents_tool_result(
                            session_id, act_turn_id, call_id, False,
                            unknown_msg,
                        )
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, unknown_msg)
            elif kind in ("error", "agent.session.failed", "agent.session.turn.failed", "agent.session.turn.cancelled"):
                detail = event.get("error") or event.get("turn", {}).get("error") or event
                raise RuntimeError(f"Agents API {kind}: {detail}")
            elif kind == "agent.session.turn.completed":
                break

        _log_event(vm, "sse_stream_completed", turn_id=turn_id)
    except (KeyboardInterrupt, GeneratorExit) as e:
        try:
            streamer.close_box()
        except Exception:
            pass
        _cleanup_turn_task_state(vm, owns_mainstream_lock=not isolated_session)
        cancel_err = None if isinstance(e, GeneratorExit) else e
        _finish_turn(
            vm, turn_id,
            output_text="".join(accumulated_full_text) if accumulated_full_text else None,
            output_status="partial" if accumulated_full_text else "empty",
            status="cancelled", error=cancel_err,
        )
        vm.host["ai_current_turn_id"] = None
        raise
    except Exception as e:
        _log_event(vm, "sse_stream_failed", turn_id=turn_id, error=e)
        _finish_turn(
            vm, turn_id,
            output_text="".join(accumulated_full_text) if accumulated_full_text else None,
            output_status="partial" if accumulated_full_text else "failed_before_output",
            status="failed", error=e,
        )
        vm.host["ai_current_turn_id"] = None
        err_msg = f"\n[AI Error] Agents API request failed: {e}\n"
        if stream_response:
            sys.stdout.write(err_msg)
            sys.stdout.flush()
        else:
            vm.push(err_msg)
        return

    _cleanup_turn_task_state(vm, owns_mainstream_lock=not isolated_session)

    full_output = "".join(accumulated_full_text)
    streamer.close_box()
    _finish_turn(
        vm, turn_id,
        output_text=full_output if full_output else None,
        output_status="complete" if full_output else "empty",
        status="completed",
    )
    vm.host["ai_current_turn_id"] = None

    if not stream_response:
        vm.push(full_output)


def promote_local_session(vm):
    """Distill current local in-memory messages, ask user for approval, and promote to a new remote Agents API session."""
    assert_no_pending_ai_task(vm, "ai-promote")
    active_id = vm.host.get("ai_active_session_id")
    messages = vm.host.get("ai_messages") or []
    user_turns = [m for m in messages if isinstance(m, dict) and m.get("role") == "user"]

    if active_id and not user_turns:
        print(f"Already in Stateful mode with remote session: {active_id}")
        return

    if not user_turns:
        print("No local conversation context to promote. Start chatting with ai: first.")
        return

    distilled = distill_messages_for_promotion(messages)
    print("\n=== Distilled Context for Remote Promotion ===")
    print(
        f"Turns: {distilled['user_turns']} user turn(s), "
        f"{distilled['assistant_replies']} assistant reply(ies), "
        f"{distilled['kept_tool_calls']} executed Forth action(s)"
    )
    print(
        f"Removed noise: {distilled['removed_noise_items']} item(s) "
        f"({distilled['raw_chars']} raw chars -> {distilled['distilled_chars']} distilled chars)"
    )
    print("-" * 46)
    print(distilled["preview_text"])
    print("-" * 46)

    choice = read_numbered_choice(
        "Choose 1-2: ",
        choices=("1", "2"),
        default="1",
        labels={
            "1": "Promote to new remote Agents API session",
            "2": "Cancel (keep local Stateless conversation)",
        },
    )
    if choice != "1":
        print("Promotion cancelled. Remaining in local Stateless mode.")
        return

    old_local_id = vm.host.get("ai_local_session_id") or _ensure_local_session_id(vm)
    print("\nPromoting context to a new remote Agents API session...")
    yield from ai_turn_stateful(
        vm,
        distilled["promoted_input"],
        stream_response=True,
        create_new=True,
    )
    new_session_id = vm.host.get("ai_active_session_id")
    if new_session_id:
        vm.host.pop("ai_messages", None)
        vm.host.pop("ai_local_session_id", None)
        _log_event(
            vm,
            "ai_session_promoted",
            session_id=new_session_id,
            payload={
                "from_local_session_id": old_local_id,
                "to_remote_session_id": new_session_id,
            },
        )
        print(f"Promoted local conversation to remote session: {new_session_id}")



def ai_subagent_turn(vm, prompt, stream_response, *, options=None):
    """Execute an isolated, one-shot Sub-agent turn.

    Sub-agents run with an independent context, leaving the mainstream conversation
    history (ai_messages / ai_active_session_id) completely untouched.
    """
    pending_opts = vm.host.pop("ai_pending_turn_options", None) or {}
    merged_opts = dict(pending_opts)
    if isinstance(options, dict):
        merged_opts.update(options)
    merged_opts.pop("with_dstack", None)
    yield from _stateless_turn_loop(
        vm,
        prompt,
        stream_response,
        options=merged_opts,
        is_subagent=True,
    )


def ai_turn(vm, prompt, stream_response):
    """Cooperative generator for one AI conversation turn.

    Single entry chokepoint for all mainstream conversation words (`ai:`, `AI:`,
    model aliases like `gemini:`, `answer`, etc.) as well as read-only `aside:`
    and one-shot isolated turns (`ai-image-*`).

    Dispatch order:
    1. Re-entrant calls inside an actively executing AI tool (`in_ai_task`)
       route to `ai_subagent_turn` (prevents deadlocks / 409 Conflicts).
    2. Read-only `aside` or one-shot `isolated_session` turns bypass both the
       mainstream session lock and Data Stack Guard, and never mutate or unlock
       an outer paused mainstream task.
    3. Mainstream turns enforce the mainstream session lock first, then Data
       Stack Guard, then route to Stateful or Stateless mode.
    """
    if vm.host.get("in_ai_task"):
        pending_opts = vm.host.pop("ai_pending_turn_options", None)
        yield from ai_subagent_turn(vm, prompt, stream_response, options=pending_opts)
        return

    pending_opts = vm.host.pop("ai_pending_turn_options", None) or {}
    is_aside = bool(pending_opts.get("aside"))
    is_isolated_once = bool(vm.host.get("ai_isolated_session_once", False)) or bool(pending_opts.get("isolated_session"))
    is_non_mainstream = is_aside or is_isolated_once

    reuse_last_user_message = bool(pending_opts.pop("reuse_last_user_message", False))
    allow_dstack = bool(pending_opts.pop("with_dstack", False))

    if not is_non_mainstream:
        assert_no_pending_ai_task(vm, "a new AI turn")

        if reuse_last_user_message:
            if vm.host.get("ai_active_session_id"):
                raise RuntimeError("answer: remote Stateful sessions are append-only here; create a local fork before re-answering.")
            if vm.host.get("ai_mounted_session_source"):
                raise RuntimeError("answer: this context is mounted read-only; create a local fork before re-answering.")
            _answer_user_index, prompt = _last_unanswered_user_message(vm)
            pending_opts["reuse_last_user_message"] = True

        guard_task = vm._active[-1] if getattr(vm, "_active", None) else None
        if vm.dstack and not allow_dstack and guard_task is not None:
            # Chat mode expects an empty data stack. Suspend so the user can inspect
            # it (.s), clear it (dropall), then `resume` or `cancel`.
            sys.__stdout__.write(
                f"\n{_ANSI_YELLOW_BOLD}[Data Stack Guard] Data stack is not empty ({len(vm.dstack)} item(s)). AI turn suspended.{_ANSI_RESET}\n"
                f"{_ANSI_YELLOW}"
                "  /.s                inspect the stack\n"
                "  /dropall resume    clear the stack and continue  (not sure? type this)\n"
                "  /resume            keep the stack and continue\n"
                "  /cancel            abort this AI turn\n"
                "  To pass the stack on purpose, ask with: /with-dstack ai: <your question>\n"
                f"{_ANSI_RESET}"
            )
            sys.__stdout__.flush()
            yield from _pause_for_human(
                vm,
                guard_task,
                reason="data_stack_guard",
                summary=f"Data Stack Guard suspended the turn ({len(vm.dstack)} item(s) on stack)",
                options_hint="/.s, /dropall resume, /resume, or /cancel",
            )

    active_session_id = vm.host.get("ai_active_session_id")
    if active_session_id and is_aside:
        if not pending_opts.get("aside_messages"):
            try:
                ctx = get_ai_session_context(vm, active_session_id)
                raw_items = ctx.get("items") or []
                aside_msgs = []
                for item in raw_items:
                    if not isinstance(item, dict):
                        continue
                    role = item.get("role")
                    if role in ("user", "assistant", "system"):
                        text = extract_item_text(item) if "content" in item else str(item.get("text") or "")
                        if text:
                            aside_msgs.append({"role": role, "content": text})
                if aside_msgs:
                    pending_opts["aside_messages"] = aside_msgs
            except Exception:
                pass
        pending_opts.setdefault("aside_from", active_session_id)
        yield from _stateless_turn_loop(
            vm,
            prompt,
            stream_response,
            options=pending_opts,
            is_subagent=False,
        )
        return

    if active_session_id and not is_isolated_once:
        if pending_opts.get("model"):
            cand_prof = resolve_profile_override(
                vm, get_active_stateless_profile(vm), model_spec=pending_opts["model"]
            )
            if not _is_stateful_compatible_profile(vm, cand_prof):
                cur_info = get_active_provider_info(vm)
                refusal = (
                    f"\n[Provider Refused] Cannot run a mainstream 'ai:' turn on Stateless-only provider "
                    f"'{cand_prof.get('provider')} | {cand_prof.get('model')}' while in Stateful mode "
                    f"(active remote session: {active_session_id}, provider: {cur_info.get('provider')} | {cur_info.get('model')}).\n"
                    f"Guidance:\n"
                    f"  1. For a one-shot task using '{cand_prof.get('provider')} | {cand_prof.get('model')}' without leaving Stateful mode, use:\n"
                    f"     with-model {pending_opts['model']} subagent: <prompt>\n"
                    f"  2. To exit Stateful mode and return to local Stateless mode first, run:\n"
                    f"     ai-new\n"
                )
                if stream_response:
                    sys.stdout.write(refusal)
                    sys.stdout.flush()
                else:
                    vm.push(refusal.strip())
                return

        image_url = vm.host.pop("ai_image_url_once", None)
        isolated_session = vm.host.pop("ai_isolated_session_once", False)
        stateful_kwargs = {
            "session_id": active_session_id,
            "image_url": image_url,
            "isolated_session": isolated_session,
        }
        if pending_opts:
            stateful_kwargs["options"] = pending_opts
        yield from ai_turn_stateful(
            vm,
            prompt,
            stream_response,
            **stateful_kwargs,
        )
        return

    yield from _stateless_turn_loop(
        vm,
        prompt,
        stream_response,
        options=pending_opts,
        is_subagent=False,
    )


def _find_previous_completed_assistant_model(messages) -> tuple[bool, str | None, str | None]:
    """Return (has_prior, provider, model) for the most recent completed assistant turn."""
    if not messages:
        return (False, None, None)
    for m in reversed(messages):
        if not isinstance(m, dict):
            continue
        if m.get("role") != "assistant":
            continue
        if m.get("tool_calls"):
            continue
        prev_provider = (m.get("provider") or "").strip() or None
        prev_model = (m.get("model") or "").strip() or None
        return (True, prev_provider, prev_model)
    return (False, None, None)


def _build_model_switch_turn_context(
    prev_info: tuple[bool, str | None, str | None],
    curr_provider: str | None,
    curr_model: str | None,
    *,
    is_one_shot: bool = False,
) -> str | None:
    """Build a concise transient turn-context note whenever the active model changes."""
    has_prior, prev_provider, prev_model = prev_info
    curr_p = (curr_provider or "").strip()
    curr_m = (curr_model or "").strip()
    curr_label = f"{curr_p} | {curr_m}" if curr_p else curr_m
    suffix = " One-shot override; default model resumes on the next turn.]" if is_one_shot else "]"

    if not has_prior:
        if not is_one_shot:
            return None
        return f"[Turn context: previous assistant=unknown; current responding model={curr_label}.{suffix}"

    if prev_model is None:
        if not is_one_shot:
            return None
        return f"[Turn context: previous assistant=unknown; current responding model={curr_label}.{suffix}"

    if (prev_provider or "", prev_model) == (curr_p, curr_m):
        return None

    prev_label = f"{prev_provider} | {prev_model}" if prev_provider else prev_model
    return f"[Turn context: previous assistant={prev_label}; current responding model={curr_label}.{suffix}"


def _attach_transient_turn_context(messages, user_msg_index: int | None, note: str | None):
    """Return an outbound message list with a transient note attached to the current user message copy."""
    if not note or user_msg_index is None or not (0 <= user_msg_index < len(messages)):
        return messages
    target = messages[user_msg_index]
    if not isinstance(target, dict) or target.get("role") != "user":
        return messages
    outbound = list(messages)
    user_copy = dict(target)
    content = user_copy.get("content")
    if isinstance(content, list):
        parts = [dict(part) if isinstance(part, dict) else part for part in content]
        attached = False
        for part in parts:
            if isinstance(part, dict) and part.get("type") == "text":
                text = part.get("text") or ""
                part["text"] = f"{note}\n\n{text}" if text else note
                attached = True
                break
        if not attached:
            parts.insert(0, {"type": "text", "text": note})
        user_copy["content"] = parts
    else:
        text = content if isinstance(content, str) else ("" if content is None else str(content))
        user_copy["content"] = f"{note}\n\n{text}" if text else note
    outbound[user_msg_index] = user_copy
    return outbound


def _stateless_turn_loop(vm, prompt, stream_response, *, options=None, is_subagent=False):
    """Core Stateless /chat/completions turn engine supporting both Mainstream and Sub-agent turns."""
    init_diagnostics(vm)
    load_dotenv()
    opts = dict(options or {})
    try:
        base_prof = get_active_stateless_profile(vm)
        prof = resolve_profile_override(
            vm,
            base_prof,
            model_spec=opts.get("model"),
            reasoning_spec=opts.get("reasoning"),
        )
    except ProvidersConfigError as e:
        msg = f"\n{e}\n"
        if stream_response:
            sys.stdout.write(msg)
            sys.stdout.flush()
        else:
            vm.push(msg)
        return
    p_name = prof.get("provider", "OpenAI")
    base_url = prof.get("endpoint", "https://api.openai.com/v1").strip()
    model = (prof.get("model") or "gpt-4o-mini").strip()
    reasoning_effort = prof.get("reasoning")
    api_key_env = prof.get("api_key_env", "OPENAI_API_KEY")
    api_key = os.environ.get(api_key_env, "").strip()

    if not api_key and api_key_env != "OLLAMA_API_KEY":
        msg = (f"\n[AI] API key '{api_key_env}' is not set for provider '{p_name}'.\n"
               f"Please configure {api_key_env} in your environment or in a .env file.\n"
               f"Example: export {api_key_env}=\"sk-...\"\n")
        if stream_response:
            sys.stdout.write(msg)
            sys.stdout.flush()
        else:
            vm.push(msg)
        return

    image_url = opts.get("image_url") or vm.host.pop("ai_image_url_once", None)
    aside_mode = bool(opts.get("aside")) and not is_subagent
    aside_from = opts.get("aside_from") or (_current_diagnostic_session_id(vm) if aside_mode else None)
    isolated_session = is_subagent or aside_mode or bool(opts.get("isolated_session")) or vm.host.pop("ai_isolated_session_once", False)
    if is_subagent:
        diag_session_id = f"subagent_{uuid.uuid4().hex[:16]}"
    elif aside_mode or isolated_session:
        diag_session_id = f"aside_{uuid.uuid4().hex[:16]}"
    else:
        diag_session_id = _ensure_local_session_id(vm)
    if not is_subagent:
        vm.host["ai_last_turn_session_id"] = diag_session_id
        vm.host["ai_last_aside_from"] = aside_from if aside_mode else None
        if not aside_mode and not isolated_session and diag_session_id.startswith("fork_"):
            vm.host["ai_last_fork_from"] = vm.host.get("ai_forked_from")
        else:
            vm.host["ai_last_fork_from"] = None

    # Start diagnostic turn tracking if enabled
    if not is_subagent:
        vm.host["ai_user_lang"] = _detect_user_lang(prompt)
    system_instructions = str(opts["instruction"]) if opts.get("instruction") else get_system_prompt(vm)
    active_tools = _resolve_tools_list(TOOLS_DEFINITION, opts.get("tools"))
    logger = vm.host.get("diagnostic_log")
    runtime_id = vm.host.get("diagnostic_runtime_id")
    parent_turn_id = vm.host.get("ai_current_turn_id")
    turn_id = None
    if is_subagent or (isolated_session and not aside_mode):
        prev_assistant_info = (False, None, None)
        turn_context_note = None
    else:
        prior_source_msgs = (
            (opts.get("aside_messages") if opts.get("aside_messages") is not None else vm.host.get("ai_messages"))
            if aside_mode
            else vm.host.get("ai_messages")
        )
        prev_assistant_info = _find_previous_completed_assistant_model(prior_source_msgs)
        turn_context_note = _build_model_switch_turn_context(
            prev_assistant_info,
            p_name,
            model,
            is_one_shot=bool(opts.get("model")),
        )

    if logger is not None and runtime_id is not None:
        try:
            prompt_cid = logger.store_content("prompt", prompt)
            instr_cid = logger.store_content("agent_instructions", system_instructions)
            if is_subagent:
                turn_meta = {
                    "kind": "subagent",
                    "parent_turn_id": parent_turn_id,
                    "model": model,
                    "provider": p_name,
                }
                if opts.get("tools") is not None:
                    turn_meta["tools"] = [t.get("function", {}).get("name") for t in active_tools]
                meta_json = json.dumps(turn_meta, ensure_ascii=False)
            elif aside_mode or isolated_session:
                turn_meta = {"kind": "aside", "model": model, "provider": p_name}
                if aside_mode and aside_from:
                    turn_meta["aside_from"] = aside_from
                if turn_context_note:
                    turn_meta["turn_context_note"] = turn_context_note
                meta_json = json.dumps(turn_meta, ensure_ascii=False)
            elif diag_session_id.startswith("fork_"):
                turn_meta = {"kind": "fork", "model": model, "provider": p_name}
                if vm.host.get("ai_forked_from"):
                    turn_meta["forked_from"] = vm.host.get("ai_forked_from")
                if vm.host.get("ai_forked_up_to_turn_id"):
                    turn_meta["forked_up_to_turn_id"] = vm.host.get("ai_forked_up_to_turn_id")
                if vm.host.get("ai_forked_at"):
                    turn_meta["forked_at"] = vm.host.get("ai_forked_at")
                if turn_context_note:
                    turn_meta["turn_context_note"] = turn_context_note
                meta_json = json.dumps(turn_meta, ensure_ascii=False)
            elif opts or turn_context_note:
                turn_meta = {"kind": "mainstream", "model": model, "provider": p_name}
                if turn_context_note:
                    turn_meta["turn_context_note"] = turn_context_note
                meta_json = json.dumps(turn_meta, ensure_ascii=False)
            else:
                meta_json = None

            turn_id = logger.start_turn(
                runtime_id,
                prompt_content_id=prompt_cid,
                instructions_content_id=instr_cid,
                remote_session_id=diag_session_id,
                metadata_json=meta_json,
            )
            vm.host["ai_current_turn_id"] = turn_id
            if is_subagent:
                if parent_turn_id is not None:
                    logger.append_event(
                        runtime_id, parent_turn_id, "subagent_invoked",
                        session_id=_current_diagnostic_session_id(vm),
                        payload={
                            "subagent_turn_id": turn_id,
                            "model": model,
                            "provider": p_name,
                            "prompt": prompt[:200],
                        },
                    )
                logger.append_event(
                    runtime_id, turn_id, "subagent_turn_started",
                    session_id=diag_session_id,
                    payload={
                        "parent_turn_id": parent_turn_id,
                        "model": model,
                        "provider": p_name,
                        "stream_response": bool(stream_response),
                        "mode": "subagent",
                    },
                )
            else:
                logger.append_event(
                    runtime_id, turn_id, "ai_turn_started",
                    session_id=diag_session_id,
                    payload={"model": model, "stream_response": bool(stream_response)},
                )
        except Exception:
            turn_id = None

    if image_url is not None:
        user_content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]
    else:
        user_content = prompt

    turn_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    current_user_msg_index = None
    if aside_mode:
        import copy
        base_msgs = opts.get("aside_messages")
        if base_msgs is None:
            base_msgs = vm.host.get("ai_messages")
        if base_msgs:
            messages = _sanitize_messages(copy.deepcopy(list(base_msgs)))
            if not messages or not (isinstance(messages[0], dict) and messages[0].get("role") == "system"):
                messages.insert(0, {"role": "system", "content": system_instructions})
            else:
                messages[0] = {"role": "system", "content": system_instructions}
        else:
            messages = [{"role": "system", "content": system_instructions}]
        current_user_msg_index = len(messages)
        messages.append({"role": "user", "content": user_content, "timestamp": turn_ts})
    elif isolated_session:
        messages = [
            {"role": "system", "content": system_instructions},
            {"role": "user", "content": user_content, "timestamp": turn_ts},
        ]
        current_user_msg_index = 1
    else:
        messages = vm.host.setdefault("ai_messages", [
            {"role": "system", "content": system_instructions}
        ])
        messages = _sanitize_messages(messages)
        if opts.get("reuse_last_user_message"):
            current_user_msg_index, _existing_prompt = _last_unanswered_user_message(vm)
            if current_user_msg_index != len(messages) - 1:
                raise RuntimeError("answer: conversation changed before the existing user message could be reused.")
        else:
            current_user_msg_index = len(messages)
            messages.append({"role": "user", "content": user_content, "timestamp": turn_ts})
        vm.host["ai_messages"] = messages

    accumulated_full_text = []
    if opts.get("model") or opts.get("reasoning") or is_subagent:
        provider_info = {
            "provider": p_name,
            "model": model,
            "reasoning": reasoning_effort or "none",
        }
    else:
        provider_info = get_active_provider_info(vm)
    streamer = ChatBoxStreamer(
        stream_response,
        provider_info=provider_info,
        role="subagent" if is_subagent else "assistant",
    )
    streamer.print_user_turn(prompt)

    def _restore_turn_id():
        vm.host["ai_current_turn_id"] = parent_turn_id if is_subagent else None

    def _log_subagent_end(failed_error=None):
        if not is_subagent or logger is None or runtime_id is None or turn_id is None:
            return
        try:
            if failed_error is not None:
                logger.append_event(
                    runtime_id, turn_id, "subagent_turn_failed",
                    session_id=diag_session_id,
                    payload={"parent_turn_id": parent_turn_id, "model": model},
                    error_type=type(failed_error).__name__,
                    error_message=str(failed_error),
                )
            else:
                logger.append_event(
                    runtime_id, turn_id, "subagent_turn_completed",
                    session_id=diag_session_id,
                    payload={"parent_turn_id": parent_turn_id, "model": model},
                )
            if parent_turn_id is not None:
                logger.append_event(
                    runtime_id, parent_turn_id, "subagent_completed",
                    session_id=_current_diagnostic_session_id(vm),
                    payload={
                        "subagent_turn_id": turn_id,
                        "model": model,
                        "status": "failed" if failed_error is not None else "completed",
                    },
                )
        except Exception:
            pass

    # Outer loop for handling multi-turn tool calling
    assistant_content = ""
    context_recovery_attempts = 0
    transient_retry_attempts = 0
    try:
        while True:
            t0 = time.monotonic()
            req_url = f"{base_url.rstrip('/')}/chat/completions"
            req_payload = {"model": model}
            if turn_context_note:
                req_payload["turn_context_note"] = turn_context_note
            _log_event(vm, "http_request_started", turn_id=turn_id,
                       http_method="POST", url=req_url, payload=req_payload)
            try:
                stream_timeout = _get_stream_timeout(vm)
                outbound_messages = _attach_transient_turn_context(
                    messages, current_user_msg_index, turn_context_note
                )
                if opts.get("reasoning") is not None:
                    try:
                        response = _http_chat_stream(
                            base_url, api_key, model, outbound_messages, active_tools,
                            reasoning_effort=reasoning_effort,
                            timeout=stream_timeout,
                        )
                    except TypeError:
                        response = _http_chat_stream(base_url, api_key, model, outbound_messages, active_tools)
                else:
                    try:
                        response = _http_chat_stream(
                            base_url, api_key, model, outbound_messages, active_tools,
                            timeout=stream_timeout,
                        )
                    except TypeError:
                        response = _http_chat_stream(base_url, api_key, model, outbound_messages, active_tools)
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                http_status = getattr(response, "status", 200)
                transient_retry_attempts = 0
                _log_event(vm, "http_response_received", turn_id=turn_id,
                           http_status=http_status, elapsed_ms=elapsed_ms)
            except urllib.error.HTTPError as e:
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                err_body = _read_http_error_body(e)
                if (
                    _is_transient_network_error(e)
                    and transient_retry_attempts < len(_TRANSIENT_NETWORK_RETRY_DELAYS)
                ):
                    delay = _TRANSIENT_NETWORK_RETRY_DELAYS[transient_retry_attempts]
                    transient_retry_attempts += 1
                    _log_event(
                        vm,
                        "http_request_retry",
                        turn_id=turn_id,
                        http_status=e.code,
                        elapsed_ms=elapsed_ms,
                        payload={
                            "model": model,
                            "attempt": transient_retry_attempts,
                            "max_retries": len(_TRANSIENT_NETWORK_RETRY_DELAYS),
                            "delay_s": delay,
                        },
                        error=e,
                    )
                    if stream_response:
                        sys.stdout.write(
                            f"\n[AI] Transient HTTP {e.code} error; retrying "
                            f"({transient_retry_attempts}/{len(_TRANSIENT_NETWORK_RETRY_DELAYS)}) "
                            f"in {delay:g}s...\n"
                        )
                        sys.stdout.flush()
                    _sleep_interruptible(delay)
                    continue
                is_ctx_err = _is_context_length_error(e.code, err_body)
                if is_ctx_err and context_recovery_attempts < 1:
                    truncated_count = _truncate_latest_oversized_tool_results(messages)
                    if truncated_count > 0:
                        context_recovery_attempts += 1
                        _log_event(
                            vm,
                            "context_length_recovery",
                            turn_id=turn_id,
                            http_status=e.code,
                            elapsed_ms=elapsed_ms,
                            payload={
                                "truncated_tool_results": truncated_count,
                                "attempt": context_recovery_attempts,
                            },
                        )
                        if stream_response:
                            sys.stdout.write(
                                "\n[AI] Context limit exceeded (400); truncated oversized tool output and retrying...\n"
                            )
                            sys.stdout.flush()
                        continue
                safe_err_body = (
                    err_body.replace(api_key, "[REDACTED]")
                    if api_key and err_body
                    else err_body
                )
                err_summary = _summarize_http_error_body(safe_err_body)
                fail_payload = {"model": model}
                if safe_err_body:
                    fail_payload["error_body"] = (
                        safe_err_body
                        if len(safe_err_body) <= 2000
                        else safe_err_body[:1997] + "..."
                    )
                if err_summary:
                    fail_payload["error_summary"] = err_summary
                fail_error_msg = f"{e} | {err_summary}" if err_summary else str(e)
                if api_key:
                    fail_error_msg = fail_error_msg.replace(api_key, "[REDACTED]")
                _log_event(
                    vm,
                    "http_request_failed",
                    turn_id=turn_id,
                    http_status=e.code,
                    elapsed_ms=elapsed_ms,
                    payload=fail_payload,
                    error=e,
                    error_message=fail_error_msg,
                )
                _log_subagent_end(failed_error=e)
                _finish_turn(vm, turn_id,
                             output_text="\n".join(accumulated_full_text) if accumulated_full_text else None,
                             output_status="partial" if accumulated_full_text else "failed_before_output",
                             status="failed", error=e)
                _restore_turn_id()
                err_msg = f"\n[AI Error] HTTP {e.code}: {err_body}\n"
                if is_ctx_err:
                    err_msg += (
                        "Tip: Conversation history has exceeded the model's context limit. "
                        "Start a new session or clear history to continue.\n"
                    )
                if stream_response:
                    sys.stdout.write(err_msg)
                    sys.stdout.flush()
                else:
                    vm.push(err_msg)
                return
            except Exception as e:
                elapsed_ms = (time.monotonic() - t0) * 1000.0
                if (
                    _is_transient_network_error(e)
                    and transient_retry_attempts < len(_TRANSIENT_NETWORK_RETRY_DELAYS)
                ):
                    delay = _TRANSIENT_NETWORK_RETRY_DELAYS[transient_retry_attempts]
                    transient_retry_attempts += 1
                    _log_event(
                        vm,
                        "http_request_retry",
                        turn_id=turn_id,
                        elapsed_ms=elapsed_ms,
                        payload={
                            "model": model,
                            "attempt": transient_retry_attempts,
                            "max_retries": len(_TRANSIENT_NETWORK_RETRY_DELAYS),
                            "delay_s": delay,
                        },
                        error=e,
                    )
                    if stream_response:
                        sys.stdout.write(
                            f"\n[AI] Transient network error ({e}); retrying "
                            f"({transient_retry_attempts}/{len(_TRANSIENT_NETWORK_RETRY_DELAYS)}) "
                            f"in {delay:g}s...\n"
                        )
                        sys.stdout.flush()
                    _sleep_interruptible(delay)
                    continue
                _log_event(vm, "http_request_failed", turn_id=turn_id,
                           elapsed_ms=elapsed_ms, error=e)
                _log_subagent_end(failed_error=e)
                _finish_turn(vm, turn_id,
                             output_text="\n".join(accumulated_full_text) if accumulated_full_text else None,
                             output_status="partial" if accumulated_full_text else "failed_before_output",
                             status="failed", error=e)
                _restore_turn_id()
                err_msg = f"\n[AI Error] Network request failed: {e}\n"
                if stream_response:
                    sys.stdout.write(err_msg)
                    sys.stdout.flush()
                else:
                    vm.push(err_msg)
                return

            assistant_content = ""
            assistant_extra_content = None
            tool_calls_map = {}  # index -> {id, name, arguments, extra_content}

            _log_event(vm, "sse_stream_opened", turn_id=turn_id)
            first_chunk_logged = False
            stream_usage = None
            try:
                with response:
                    for raw_line in _iter_response_lines(response):
                        line = raw_line.decode("utf-8").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        if not first_chunk_logged:
                            _log_event(vm, "sse_event_received", turn_id=turn_id)
                            first_chunk_logged = True

                        choices = chunk.get("choices", [])
                        raw_usage = chunk.get("usage")
                        if not raw_usage and choices and isinstance(choices[0], dict):
                            raw_usage = choices[0].get("usage")
                        if isinstance(raw_usage, dict) and raw_usage:
                            stream_usage = _normalize_usage(raw_usage)

                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})
                        delta_extra = delta.get("extra_content")
                        if isinstance(delta_extra, dict):
                            assistant_extra_content = _merge_extra_content(assistant_extra_content, delta_extra)

                        # Text streaming
                        content_chunk = delta.get("content")
                        if content_chunk:
                            assistant_content += content_chunk
                            streamer.write_chunk(content_chunk)

                        # Tool calls streaming
                        if "tool_calls" in delta:
                            for tc in delta["tool_calls"]:
                                matched_by_id = False
                                if "index" in tc and tc["index"] is not None:
                                    idx = tc["index"]
                                else:
                                    tc_id = tc.get("id")
                                    matched_idx = None
                                    if tc_id:
                                        for existing_idx, existing_entry in tool_calls_map.items():
                                            if existing_entry["id"] == tc_id:
                                                matched_idx = existing_idx
                                                break
                                    if matched_idx is not None:
                                        idx = matched_idx
                                        matched_by_id = True
                                    elif not tool_calls_map:
                                        idx = 0
                                    elif tc_id and tool_calls_map[max(tool_calls_map.keys())]["id"]:
                                        idx = max(tool_calls_map.keys()) + 1
                                    else:
                                        idx = max(tool_calls_map.keys())
                                if idx not in tool_calls_map:
                                    tool_calls_map[idx] = {
                                        "id": "",
                                        "name": "",
                                        "arguments": "",
                                        "extra_content": None,
                                    }
                                if tc.get("id") and not matched_by_id:
                                    tool_calls_map[idx]["id"] += tc["id"]
                                fn = tc.get("function", {})
                                if fn.get("name"):
                                    tool_calls_map[idx]["name"] += fn["name"]
                                if fn.get("arguments"):
                                    tool_calls_map[idx]["arguments"] += fn["arguments"]
                                tc_extra = tc.get("extra_content")
                                if isinstance(tc_extra, dict):
                                    tool_calls_map[idx]["extra_content"] = _merge_extra_content(
                                        tool_calls_map[idx]["extra_content"], tc_extra
                                    )
                streamer.last_usage = stream_usage
                _log_event(
                    vm,
                    "sse_stream_completed",
                    turn_id=turn_id,
                    payload={"usage": stream_usage} if stream_usage else None,
                )
            except Exception as e:
                _log_event(vm, "sse_stream_failed", turn_id=turn_id, error=e)
                _log_subagent_end(failed_error=e)
                _finish_turn(vm, turn_id,
                             output_text="\n".join(accumulated_full_text) if accumulated_full_text else None,
                             output_status="partial" if accumulated_full_text else "failed_before_output",
                             status="failed", error=e)
                _restore_turn_id()
                raise

            if assistant_content:
                accumulated_full_text.append(assistant_content)

            # Build assistant message object
            turn_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            assistant_msg = {
                "role": "assistant",
                "timestamp": turn_now,
                "model": model,
                "provider": p_name,
            }
            if stream_usage:
                assistant_msg["usage"] = stream_usage
            if assistant_content:
                assistant_msg["content"] = assistant_content
            else:
                assistant_msg["content"] = None
            if assistant_extra_content is not None:
                assistant_msg["extra_content"] = assistant_extra_content
            assistant_content = ""

            if tool_calls_map:
                streamer.close_box()
                formatted_tool_calls = []
                for idx in sorted(tool_calls_map.keys()):
                    entry = tool_calls_map[idx]
                    tc_obj = {
                        "id": entry["id"] or f"call_{idx}",
                        "type": "function",
                        "function": {
                            "name": entry["name"],
                            "arguments": entry["arguments"],
                        }
                    }
                    if entry.get("extra_content") is not None:
                        tc_obj["extra_content"] = entry["extra_content"]
                    formatted_tool_calls.append(tc_obj)
                assistant_msg["tool_calls"] = formatted_tool_calls
                messages.append(assistant_msg)

                # Execute each tool call
                for tc in formatted_tool_calls:
                    call_id = tc["id"]
                    fn_name = tc["function"]["name"]
                    args_str = tc["function"]["arguments"]
                    try:
                        args = json.loads(args_str) if args_str else {}
                    except json.JSONDecodeError:
                        args = {}

                    _log_event(vm, "tool_call_started", turn_id=turn_id,
                               call_id=call_id, operation=fn_name,
                               payload={"arguments": args_str})

                    if fn_name == "peforth_search_words":
                        query = args.get("query", "")
                        if stream_response:
                            sys.stdout.write(f"\n[AI Tool] Searching dictionary for: {query!r}...\n")
                            sys.stdout.flush()
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_data = tool_search_words(vm, query)
                        result_json = _prepare_tool_result_for_llm(vm, result_data, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "switch_provider":
                        target = args.get("provider_or_model", "")
                        r_level = args.get("reasoning")
                        ok, msg = apply_stateless_provider(vm, target, reasoning=r_level)
                        if ok and not is_subagent:
                            prof = get_active_stateless_profile(vm)
                            p_name = prof.get("provider", "OpenAI")
                            base_url = prof.get("endpoint", "https://api.openai.com/v1").strip()
                            model = (prof.get("model") or "gpt-4o-mini").strip()
                            reasoning_effort = prof.get("reasoning")
                            api_key_env = prof.get("api_key_env", "OPENAI_API_KEY")
                            api_key = os.environ.get(api_key_env, "").strip()
                            streamer.provider_info = get_active_provider_info(vm)
                        if stream_response:
                            sys.stdout.write(f"\n{msg}\n")
                            sys.stdout.flush()
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_json = _prepare_tool_result_for_llm(vm, {"success": ok, "message": msg}, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_search_sessions":
                        allowed_arguments = {"query", "session_id", "limit"}
                        if not set(args.keys()).issubset(allowed_arguments):
                            exec_result = {"error": "peforth_search_sessions accepts only query, session_id, and limit."}
                        else:
                            session_query = args.get("query")
                            target_session_id = args.get("session_id")
                            result_limit = args.get("limit", 20)
                            try:
                                if session_query is not None and not isinstance(session_query, str):
                                    raise TypeError("query must be a string")
                                if target_session_id is not None and not isinstance(target_session_id, str):
                                    raise TypeError("session_id must be a string")
                                if isinstance(result_limit, bool) or not isinstance(result_limit, int) or result_limit < 1:
                                    raise ValueError("limit must be a positive integer")
                                exec_result = query_local_sessions(
                                    query=session_query,
                                    session_id=target_session_id,
                                    limit=result_limit,
                                )
                            except Exception as e:
                                exec_result = {"error": f"{type(e).__name__}: {e}"}
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_json = _prepare_tool_result_for_llm(vm, exec_result, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_read_skill":
                        skill_name = args.get("skill_name", "")
                        file_path = args.get("file_path")
                        if stream_response:
                            target_disp = f"{skill_name}/{file_path}" if file_path else skill_name
                            sys.stdout.write(f"\n[AI Tool] Reading skill: {target_disp}...\n")
                            sys.stdout.flush()
                        result_data = tool_read_skill(vm, skill_name, file_path)
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_json = _prepare_tool_result_for_llm(vm, result_data, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)

                    elif fn_name == "peforth_run_forth":
                        source = normalize_forth_source(args.get("source", ""))
                        purpose = args.get("purpose", "")
                        raw_keep_stack = args.get("keep_stack", False)
                        keep_stack = (
                            raw_keep_stack.strip().lower() == "true"
                            if isinstance(raw_keep_stack, str)
                            else bool(raw_keep_stack)
                        )

                        if stream_response:
                            vm.host["ai_pending_forth_proposal"] = {
                                "purpose": purpose,
                                "source": source,
                                "shown": False,
                            }

                        # Execute Forth code under AI task context.
                        # Individual words are verified against safe=True in security_aware_call.
                        prev_ai_task = vm.host.get("in_ai_task")
                        prev_base_depth = vm.host.get("ai_task_base_frame_depth")
                        prev_call_id = vm.host.get("ai_current_call_id")
                        vm.host["in_ai_task"] = vm.task
                        vm.host["ai_task_base_frame_depth"] = len(getattr(vm.task, "frames", []))
                        vm.host["ai_current_call_id"] = call_id

                        old_stdout = sys.stdout
                        tee = TeeOutput(
                            old_stdout,
                            on_first_write=(lambda: _flush_pending_forth_proposal(vm, stream=old_stdout))
                            if stream_response else None,
                        )
                        error_msg = None
                        cancelled_exc = None
                        was_compiling = vm.compiling
                        dstack_before = list(vm.dstack)
                        post_dstack = []
                        t_exec_start = time.monotonic()
                        _log_event(vm, "forth_execution_started", turn_id=turn_id,
                                   call_id=call_id, operation=fn_name,
                                   payload={"purpose": purpose, "source": source, "keep_stack": keep_stack})
                        generator_exited = False
                        try:
                            sys.stdout = tee
                            yield from vm.evaluate(source)
                        except GeneratorExit:
                            generator_exited = True
                            error_msg = error_msg or "Security: AI task cancelled."
                            raise
                        except _AITaskCancelledError as e:
                            cancelled_exc = e
                            error_msg = str(e)
                            sys.__stdout__.write("\n[Security] AI task cancelled.\n")
                            sys.__stdout__.flush()
                        except Exception as e:
                            error_msg = f"{type(e).__name__}: {e}"
                            sys.__stdout__.write(f"\n[Execution Error] {error_msg}\n")
                            sys.__stdout__.flush()
                        finally:
                            if sys.stdout is tee:
                                sys.stdout = old_stdout
                            if not was_compiling and vm.compiling:
                                vm._discard()
                                if error_msg is None and not generator_exited:
                                    error_msg = "KernelError: Unfinished colon definition (missing ';'); discarded."
                                    sys.__stdout__.write(f"\n[Execution Error] {error_msg}\n")
                                    sys.__stdout__.flush()
                            if (
                                stream_response
                                and error_msg is None
                                and not generator_exited
                                and not getattr(old_stdout, "closed", False)
                            ):
                                _flush_pending_forth_proposal(vm, stream=old_stdout)
                            vm.host.pop("ai_pending_forth_proposal", None)
                            vm.host["in_ai_task"] = prev_ai_task
                            if prev_base_depth is None:
                                vm.host.pop("ai_task_base_frame_depth", None)
                            else:
                                vm.host["ai_task_base_frame_depth"] = prev_base_depth
                            if prev_call_id is None:
                                vm.host.pop("ai_current_call_id", None)
                            else:
                                vm.host["ai_current_call_id"] = prev_call_id
                            post_dstack = [repr(x) for x in vm.dstack]
                            exec_elapsed_ms = int((time.monotonic() - t_exec_start) * 1000)
                            tee_text = "" if tee.closed else tee.getvalue()
                            _log_event(vm, "forth_execution_finished", turn_id=turn_id,
                                       call_id=call_id, operation=fn_name,
                                       elapsed_ms=exec_elapsed_ms,
                                       payload=_build_forth_exec_log_payload(vm, tee_text, error_msg))
                            if not keep_stack:
                                vm.dstack[:] = dstack_before

                        if cancelled_exc is not None:
                            messages[:] = _sanitize_messages(
                                messages,
                                incomplete_reason="Tool execution was cancelled by user.",
                            )
                            _finish_turn(
                                vm, turn_id,
                                output_status="cancelled",
                                status="cancelled",
                                error=cancelled_exc,
                            )
                            vm.host["ai_current_turn_id"] = None
                            if not stream_response:
                                vm.push(error_msg or "Security: AI task was cancelled.")
                            return

                        exec_result = {
                            "stdout": tee.getvalue(),
                            "dstack": post_dstack,
                            "dstack_kept": keep_stack,
                            "error": error_msg
                        }
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_json = _prepare_tool_result_for_llm(vm, exec_result, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)
                    else:
                        tool_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        result_json = _prepare_tool_result_for_llm(vm, {"error": f"Unknown tool: {fn_name}"}, call_id=call_id, operation=fn_name)
                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": result_json,
                            "timestamp": tool_now,
                        })
                        _log_tool_result_submitted(vm, turn_id, call_id, fn_name, result_json)
                # Continue loop to stream the assistant's follow-up
                continue
            else:
                # No tool calls; turn is complete
                messages.append(assistant_msg)
                break
    except (KeyboardInterrupt, GeneratorExit) as e:
        if not aside_mode and not isolated_session:
            messages[:] = _sanitize_messages(
                messages,
                incomplete_reason="Tool execution was interrupted.",
            )
        if assistant_content:
            accumulated_full_text.append(assistant_content)
        try:
            streamer.close_box()
        except Exception:
            pass
        _cleanup_turn_task_state(
            vm,
            owns_mainstream_lock=not is_subagent and not aside_mode and not isolated_session,
        )
        cancel_err = None if isinstance(e, GeneratorExit) else e
        _log_subagent_end(failed_error=cancel_err)
        _finish_turn(
            vm, turn_id,
            output_text="\n".join(accumulated_full_text) if accumulated_full_text else None,
            output_status="partial" if accumulated_full_text else "empty",
            status="cancelled", error=cancel_err,
        )
        _restore_turn_id()
        raise

    # Clean up trusted task status once top-level turn is done
    _cleanup_turn_task_state(
        vm,
        owns_mainstream_lock=not is_subagent and not aside_mode and not isolated_session,
    )

    streamer.close_box()
    _log_subagent_end()
    _finish_turn(vm, turn_id,
                 output_text="\n".join(accumulated_full_text) if accumulated_full_text else None,
                 output_status="complete" if accumulated_full_text else "empty",
                 status="completed")
    _restore_turn_id()

    if not stream_response:
        vm.push("\n".join(accumulated_full_text))


def resolve_default_backup_dir(project_name: str = "peforth", vm=None) -> Path:
    """Resolve the default backup directory using the user.f discovery priority (Personal OneDrive first)."""
    home = Path.home()
    candidates: list[Path] = []

    # 1. Prioritize personal OneDrive (OneDriveConsumer or ~/OneDrive)
    od_consumer = os.environ.get("OneDriveConsumer")
    if od_consumer:
        candidates.append(Path(od_consumer) / "Documents" / f".{project_name}")
    candidates.append(home / "OneDrive" / "Documents" / f".{project_name}")

    # 2. Commercial/other OneDrive (OneDriveCommercial, OneDrive)
    for env_key in ("OneDriveCommercial", "OneDrive"):
        od = os.environ.get(env_key)
        if od:
            candidates.append(Path(od) / "Documents" / f".{project_name}")

    # 2. Standard user Documents/.<project_name> (Windows, macOS, Linux XDG)
    candidates.append(home / "Documents" / f".{project_name}")

    # 3. Standard user runtime directory backups (~/.<project_name>/backups)
    try:
        runtime_dir = Path(_runtime_config_path(vm))
        candidates.append(runtime_dir / "backups")
    except Exception:
        candidates.append(home / f".{project_name}" / "backups")

    for cand in candidates:
        if cand.exists() or cand.parent.exists():
            return cand
    return candidates[0]


def _machine_nickname(vm=None, project_name="peforth"):
    """Resolve current host backup nickname from user.f MACHINE_ALIASES."""
    import ast
    import os
    import platform
    import re
    from pathlib import Path

    hostname = platform.node().strip().upper()
    if not hostname:
        raise RuntimeError("Cannot determine computer hostname; refusing backup.")

    aliases = {}
    if vm is not None:
        word = vm.words.get("git-check")
        source = getattr(word, "source", "") if word else ""
        match = re.search(r"MACHINE_ALIASES\s*=\s*\{(.*?)\n\s*\}", source, re.S)
        if match:
            try:
                aliases.update({str(k).strip().upper(): str(v).strip() for k, v in ast.literal_eval("{" + match.group(1) + "}").items()})
            except Exception:
                pass

    import ai
    user_files = []
    for env_name in ("OneDriveConsumer", "OneDriveCommercial", "OneDrive"):
        root = os.environ.get(env_name)
        if root:
            user_files.append(Path(root) / "Documents" / f".{project_name}" / "user.f")
    user_files.extend((
        Path.home() / "OneDrive" / "Documents" / f".{project_name}" / "user.f",
        ai._runtime_config_path(vm) / "user.f",
    ))
    for user_file in user_files:
        try:
            if not user_file.is_file():
                continue
            text = user_file.read_text(encoding="utf-8")
            match = re.search(r"MACHINE_ALIASES\s*=\s*\{(.*?)\n\s*\}", text, re.S)
            if not match:
                continue
            parsed = ast.literal_eval("{" + match.group(1) + "}")
            aliases.update({str(k).strip().upper(): str(v).strip() for k, v in parsed.items()})
            if hostname in aliases:
                break
        except Exception:
            continue

    nickname = aliases.get(hostname, "").strip()
    if not nickname:
        raise RuntimeError(f"No backup nickname configured for hostname {hostname!r} in user.f MACHINE_ALIASES; refusing shared filename.")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", nickname):
        raise RuntimeError(f"Invalid backup nickname {nickname!r} for hostname {hostname!r}.")
    return nickname


def backup_databases(dest_dir: str | Path | None = None, *, vm=None, project_name: str = "peforth") -> list[dict]:

    """Back up SQLite databases as <machine-nickname>-<original-filename>.



    Integrity-checks temporary snapshots before atomically replacing only this

    machine's prefixed files; other machines' backups are left untouched.

    """

    import os

    import sqlite3

    import tempfile

    from contextlib import closing



    nickname = _machine_nickname(vm, project_name)

    if dest_dir and str(dest_dir).strip():

        outdir = Path(dest_dir).expanduser().resolve()

    else:

        outdir = resolve_default_backup_dir(project_name, vm).resolve()



    sources: list[Path] = []

    for resolver in (_session_db_path, lambda: _diagnostic_db_path(vm)):

        try:

            candidate = Path(resolver())

            if candidate.is_file() and candidate.resolve() not in {p.resolve() for p in sources}:

                sources.append(candidate)

        except Exception:

            pass

    if not sources:

        raise FileNotFoundError("No active SQLite database files found to back up.")



    outdir.mkdir(parents=True, exist_ok=True)

    if not outdir.is_dir():

        raise NotADirectoryError(f"Destination is not a directory: {outdir}")



    pairs = []

    for src in sources:

        dst = outdir / f"{nickname}-{src.name}"

        if src.resolve() == dst.resolve():

            raise RuntimeError(f"Refusing to back up a database onto itself: {src}")

        pairs.append((src, dst))



    results = []

    temporary_files = []

    try:

        for src, dst in pairs:

            fd, temp_name = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".tmp", dir=str(outdir))

            os.close(fd)

            temp = Path(temp_name)

            temporary_files.append(temp)

            uri = src.resolve().as_uri() + "?mode=ro"

            with closing(sqlite3.connect(uri, uri=True, timeout=60)) as source_db:

                with closing(sqlite3.connect(str(temp), timeout=60)) as target_db:

                    source_db.backup(target_db)

                    check = target_db.execute("PRAGMA integrity_check").fetchone()[0]

                    if check != "ok":

                        raise RuntimeError(f"Integrity check failed for {src.name}: {check}")

            results.append({"source": str(src), "destination": str(dst), "size": temp.stat().st_size, "nickname": nickname})



        for result, temp in zip(results, temporary_files):

            os.replace(str(temp), result["destination"])

            result["size"] = Path(result["destination"]).stat().st_size

        return results

    finally:

        for temp in temporary_files:

            for candidate in (temp, Path(str(temp) + "-wal"), Path(str(temp) + "-shm")):

                try:

                    candidate.unlink(missing_ok=True)

                except OSError:

                    pass
