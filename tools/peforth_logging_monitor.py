"""Live terminal monitor for peforth SQLite diagnostic logging."""
from __future__ import annotations

import argparse
from collections.abc import Iterable, Iterator
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.peforth_watchdog import (
    ReminderManager,
    Watchdog,
    validate_lookback_hours,
)


EMOJI = {
    "runtime_started": "🚀",
    "runtime_finished": "🏁",
    "session_sync_started": "🔄",
    "session_sync_remote_listed": "📋",
    "session_items_sync_started": "📥",
    "session_items_sync_completed": "📦",
    "session_sync_completed": "✨",
    "http_request_started": "🌐",
    "http_response_received": "✅",
    "http_request_failed": "❌",
    "http_response_payload": "📦",
    "http_response_closed": "🔒",
    "sse_stream_opened": "📡",
    "sse_event_received": "📨",
    "sse_heartbeat": "💓",
    "sse_stream_completed": "✅",
    "sse_stream_failed": "❌",
    "sse_stream_closed": "🔌",
    "tool_call_started": "🛠️",
    "tool_result_submitted": "📤",
    "approval_requested": "🙋",
    "approval_received": "👍",
    "forth_execution_started": "▶️",
    "forth_execution_finished": "⏹️",
    "subagent_invoked": "🤖",
    "subagent_completed": "🎉",
    "subagent_turn_started": "🌱",
    "subagent_turn_completed": "🌳",
    "subagent_turn_failed": "💥",
}


def default_database() -> Path:
    configured = os.environ.get("PEFORTH_CONFIG_DIR")
    if configured:
        directory = Path(os.path.expanduser(os.path.expandvars(configured.strip())))
    else:
        try:
            home = Path.home()
        except Exception:
            home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or tempfile.gettempdir())
        directory = home / ".peforth"
    cand_db = directory / "db" / "ai-diagnostics.sqlite3"
    if not cand_db.exists() and (directory / "ai-diagnostics.sqlite3").exists():
        return directory / "ai-diagnostics.sqlite3"
    return cand_db


def connect_readonly(path: Path) -> sqlite3.Connection:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        conn_init = sqlite3.connect(str(path.expanduser().resolve()))
        conn_init.close()
    resolved = str(path.expanduser().resolve())
    uri = f"file:{quote(resolved, safe='/:')}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def iter_new_events(connection: sqlite3.Connection, last_event_id: int) -> list[dict]:
    cursor = connection.execute(
        "SELECT * FROM timeline WHERE event_id > ? ORDER BY event_id", (last_event_id,)
    )
    rows = cursor.fetchall()
    if cursor.description and rows and not isinstance(rows[0], sqlite3.Row):
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in rows]
    return [dict(row) for row in rows]


def iter_events_through(connection: sqlite3.Connection, high_water_event_id: int) -> Iterator[dict]:
    """Stream existing event history through a captured high-water ID."""
    cursor = connection.execute(
        "SELECT * FROM timeline WHERE event_id <= ? ORDER BY event_id",
        (high_water_event_id,),
    )
    names = [column[0] for column in cursor.description or ()]
    while rows := cursor.fetchmany(1000):
        for row in rows:
            if isinstance(row, sqlite3.Row):
                yield dict(row)
            else:
                yield dict(zip(names, row))


def list_runtime_ids(connection: sqlite3.Connection) -> list[tuple[str, str]]:
    """Return stable eight-character labels and their full runtime UUIDs."""
    rows = connection.execute(
        "SELECT runtime_id FROM runtimes ORDER BY started_at, runtime_id"
    ).fetchall()
    runtime_ids = [row[0] for row in rows]
    labels = [runtime_id[:8] for runtime_id in runtime_ids]
    if len(labels) != len(set(labels)):
        raise ValueError("runtime ID prefix collision among 8-character labels; use full UUIDs to disambiguate")
    return list(zip(labels, runtime_ids))


def _payload(row: dict) -> dict:
    try:
        value = json.loads(row.get("payload_json") or "{}")
        return value if isinstance(value, dict) else {}
    except (TypeError, json.JSONDecodeError):
        return {}


def _time(value: str | None) -> str:
    if not value:
        return "??:??:??"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return value


def _description(row: dict) -> str:
    event_type = row.get("event_type") or "unknown event"
    descriptions = {
        "runtime_started": "runtime started",
        "runtime_finished": "runtime finished",
        "session_sync_started": "session sync started",
        "session_sync_remote_listed": "remote sessions listed",
        "session_items_sync_started": "session items sync started",
        "session_items_sync_completed": "session items sync completed",
        "session_sync_completed": "session sync completed",
        "http_request_started": "HTTP request started",
        "http_response_received": "HTTP response received",
        "http_request_failed": "HTTP request failed",
        "sse_stream_opened": "SSE stream opened",
        "sse_event_received": "SSE event received",
        "sse_heartbeat": "SSE heartbeat",
        "sse_stream_completed": "SSE stream completed",
        "sse_stream_failed": "SSE stream failed",
        "sse_stream_closed": "SSE stream closed",
        "tool_call_started": "tool call started",
        "tool_result_submitted": "tool result submitted",
        "approval_requested": "approval requested",
        "approval_received": "approval received",
        "forth_execution_started": "Forth execution started",
        "forth_execution_finished": "Forth execution finished",
        "subagent_invoked": "Sub-agent invoked",
        "subagent_completed": "Sub-agent completed",
        "subagent_turn_started": "Sub-agent turn started",
        "subagent_turn_completed": "Sub-agent turn completed",
        "subagent_turn_failed": "Sub-agent turn failed",
    }
    description = descriptions.get(event_type, event_type.replace("_", " "))
    operation = row.get("operation")
    if operation:
        description += f" ({operation})"
    if event_type in ("subagent_invoked", "subagent_completed", "subagent_turn_started", "subagent_turn_completed", "subagent_turn_failed"):
        pl = _payload(row)
        details = []
        if pl.get("model"):
            details.append(f"model={pl['model']}")
        if pl.get("subagent_turn_id"):
            details.append(f"sub_turn={str(pl['subagent_turn_id'])[:8]}")
        if pl.get("parent_turn_id"):
            details.append(f"parent={str(pl['parent_turn_id'])[:8]}")
        if details:
            description += f" ({', '.join(details)})"
    event_name = _payload(row).get("event_type")
    if event_name and event_name != event_type:
        description += f" [{event_name}]"
    if row.get("http_status") is not None:
        description += f" status={row['http_status']}"
    if row.get("elapsed_ms") is not None:
        description += f" elapsed={row['elapsed_ms']:.0f}ms"
    if row.get("error_message"):
        description += f": {row['error_message']}"
    return description


def format_event(row: dict) -> str:
    event_type = row.get("event_type") or ""
    runtime_label = str(row.get("runtime_id") or "????????")[:8].ljust(8, "?")
    return f"{runtime_label} {_time(row.get('recorded_at'))} {EMOJI.get(event_type, '🔎')} {_description(row)}"


def _event_key(row: dict) -> tuple:
    """Identify display-equivalent adjacent events without using event_id/time."""
    return (
        str(row.get("runtime_id") or ""), row.get("event_type"), row.get("operation"),
        row.get("http_status"), row.get("error_type"), row.get("error_message"),
        _payload(row).get("event_type"),
    )


def render_event_stream(rows: Iterable[dict]) -> Iterator[str]:
    """Render a possibly large event stream with bounded memory."""
    previous_key = None
    repeat_count = 0
    pending_line = None
    for row in rows:
        key = _event_key(row)
        if key == previous_key:
            repeat_count += 1
            continue
        if pending_line is not None:
            yield pending_line + (f" ×{repeat_count}" if repeat_count > 1 else "")
        pending_line = format_event(row)
        previous_key = key
        repeat_count = 1
    if pending_line is not None:
        yield pending_line + (f" ×{repeat_count}" if repeat_count > 1 else "")


def render_events(rows: Iterable[dict]) -> list[str]:
    """Render events, collapsing consecutive display-equivalent events."""
    return list(render_event_stream(rows))


def _lookback_hours(value: str) -> float:
    try:
        return validate_lookback_hours(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _start_message_box(issue: dict):
    command = [
        sys.executable, str(Path(__file__).resolve()), "--notify", "--wait",
        "--title", issue["title"], "--message", issue["message"],
        "--session-id", str(issue.get("session_id") or ""),
    ]
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
               "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(command, **options)


def _show_message_box(title: str, message: str, session_id: str = "") -> None:
    # Ensure Windows CRLF for Windows Forms TextBox
    crlf_msg = message.replace("\r\n", "\n").replace("\n", "\r\n")
    clip_text = crlf_msg
    t_b64 = base64.b64encode(title.encode("utf-8")).decode("ascii")
    m_b64 = base64.b64encode(crlf_msg.encode("utf-8")).decode("ascii")
    c_b64 = base64.b64encode(clip_text.encode("utf-8")).decode("ascii")

    ps_cmd = "powershell.exe" if (os.name == "nt" or sys.platform.startswith("linux")) else None
    if ps_cmd:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "Add-Type -AssemblyName System.Drawing; "
            "[System.Windows.Forms.Application]::EnableVisualStyles(); "
            f"$title = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{t_b64}')); "
            f"$msg = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{m_b64}')); "
            f"$clip = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{c_b64}')); "
            "$form = New-Object System.Windows.Forms.Form; "
            "$form.Text = $title; "
            "$form.Size = New-Object System.Drawing.Size(560, 420); "
            "$form.StartPosition = 'CenterScreen'; "
            "$form.TopMost = $true; "
            "$form.FormBorderStyle = 'FixedDialog'; "
            "$form.MaximizeBox = $false; "
            "$form.MinimizeBox = $false; "
            "$tb = New-Object System.Windows.Forms.TextBox; "
            "$tb.Multiline = $true; "
            "$tb.ReadOnly = $true; "
            "$tb.ScrollBars = 'Vertical'; "
            "$tb.Font = New-Object System.Drawing.Font('Consolas', 9.5); "
            "$tb.Location = New-Object System.Drawing.Point(16, 16); "
            "$tb.Size = New-Object System.Drawing.Size(512, 300); "
            "$tb.Text = $msg; "
            "$btnClip = New-Object System.Windows.Forms.Button; "
            "$btnClip.Text = 'Clip'; "
            "$btnClip.Location = New-Object System.Drawing.Point(310, 330); "
            "$btnClip.Size = New-Object System.Drawing.Size(100, 34); "
            "$btnClip.Font = New-Object System.Drawing.Font('Segoe UI', 9.5); "
            "$btnClip.Add_Click({ $textToCopy = if ($tb.SelectionLength -gt 0) { $tb.SelectedText } else { $msg }; [System.Windows.Forms.Clipboard]::SetText($textToCopy); $form.Close() }); "
            "$btnClose = New-Object System.Windows.Forms.Button; "
            "$btnClose.Text = 'Close'; "
            "$btnClose.Location = New-Object System.Drawing.Point(428, 330); "
            "$btnClose.Size = New-Object System.Drawing.Size(100, 34); "
            "$btnClose.Font = New-Object System.Drawing.Font('Segoe UI', 9.5); "
            "$btnClose.DialogResult = [System.Windows.Forms.DialogResult]::OK; "
            "$btnClose.Add_Click({ $form.Close() }); "
            "$form.Controls.Add($tb); "
            "$form.Controls.Add($btnClip); "
            "$form.Controls.Add($btnClose); "
            "$form.CancelButton = $btnClose; "
            "$form.ShowDialog() | Out-Null"
        )
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        try:
            subprocess.run(
                [ps_cmd, "-NoProfile", "-NonInteractive", "-STA", "-WindowStyle", "Hidden",
                 "-EncodedCommand", encoded],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return
        except Exception:
            pass

    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, title, 0x30)
        return
    raise OSError("Windows Message Box notifications require Windows or WSL")


def monitor(database: Path, interval: float, *, watchdog_enabled: bool = True,
            orphan_lookback_hours: float = 0) -> None:
    if interval <= 0:
        raise ValueError("interval must be positive")
    connection = connect_readonly(database)
    last_event_id = 0
    watchdog = None
    reminders = None
    high_water_event_id = 0
    if watchdog_enabled:
        watchdog = Watchdog(connection, orphan_lookback_hours=orphan_lookback_hours)
        high_water_event_id = watchdog.initialize()
        reminders = ReminderManager(_start_message_box)
    print(f"👀 peforth logging monitor | {database}", flush=True)
    if watchdog_enabled:
        print("   Watchdog enabled; Windows Message Box alerts are active", flush=True)
        # The terminal replays history, while the watchdog's independent cursor
        # starts at its initialization high-water mark and handles only new events.
        for line in render_event_stream(iter_events_through(connection, high_water_event_id)):
            print(line, flush=True)
        assert watchdog is not None and reminders is not None
        reminders.update(watchdog.current_issues())
    print("   waiting for activity; press Ctrl-C to stop", flush=True)
    try:
        while True:
            if watchdog is not None:
                events = watchdog.poll()
            else:
                events = iter_new_events(connection, last_event_id)
                if events:
                    last_event_id = max(int(row["event_id"]) for row in events)
            for line in render_events(events):
                print(line, flush=True)
            if watchdog is not None:
                reminders.update(watchdog.current_issues())
            time.sleep(interval)
            connection.close()
            connection = connect_readonly(database)
            if watchdog is not None:
                watchdog.connection = connection
    finally:
        connection.close()


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Monitor peforth SQLite diagnostic logging and show live activity.",
        allow_abbrev=False,
    )
    result.add_argument(
        "-d", "--database", type=Path, default=default_database(),
        help="SQLite database to monitor (default: %(default)s)",
    )
    result.add_argument(
        "-i", "--interval", type=float, default=0.5,
        help="polling interval in seconds (default: %(default)s)",
    )
    result.add_argument(
        "--runtime-map", action="store_true",
        help="print eight-character runtime IDs and full UUIDs, then exit",
    )
    result.add_argument(
        "--watchdog-off", action="store_true",
        help="disable Watchdog alerts (enabled by default); logging monitor remains active",
    )
    result.add_argument(
        "--orphan-lookback-hours", type=_lookback_hours, default=0,
        help=("scan this many recent hours for pre-existing orphan runtimes at startup; "
              "0 disables the historical scan (default: %(default)s)"),
    )
    result.add_argument("--notify", action="store_true", help=argparse.SUPPRESS)
    result.add_argument("--wait", action="store_true", help=argparse.SUPPRESS)
    result.add_argument("--title", default="peforth Watchdog", help=argparse.SUPPRESS)
    result.add_argument("--message", default="", help=argparse.SUPPRESS)
    result.add_argument("--session-id", default="", help=argparse.SUPPRESS)
    return result


def main(argv: list[str] | None = None) -> int:
    # Resolve the configured runtime .env before parser defaults read PEFORTH_CONFIG_DIR.
    try:
        from ai import load_dotenv
    except ImportError:
        try:
            from peforth.ai import load_dotenv
        except ImportError:
            try:
                from peforth.ai_bridge import load_dotenv
            except ImportError:
                def load_dotenv():
                    pass

    load_dotenv()
    args = parser().parse_args(argv)
    try:
        if args.notify:
            if not args.wait:
                raise ValueError("--notify requires --wait")
            _show_message_box(args.title, args.message, session_id=args.session_id)
            return 0
        if args.runtime_map:
            connection = connect_readonly(args.database)
            try:
                for short_id, runtime_id in list_runtime_ids(connection):
                    print(f"{short_id}  {runtime_id}")
            finally:
                connection.close()
            return 0
        monitor(args.database, args.interval, watchdog_enabled=not args.watchdog_off,
                orphan_lookback_hours=args.orphan_lookback_hours)
    except KeyboardInterrupt:
        print("\n👋 logging monitor stopped", flush=True)
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"peforth_logging_monitor: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
