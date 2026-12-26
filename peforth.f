\ peforth.f - peforth system default extensions and modules.
\ peforth 2.1.0

include base.f
include auxiliary.f
include ai.f
include ai2.f
include herdr.f
include office.f
include repl.f

\ --- Load optional private user profile (user.f) ---
<py>
import os
from pathlib import Path

def _load_user_profile():
    home = Path.home()
    candidates = []

    # 1. Prioritize personal OneDrive (OneDriveConsumer or ~/OneDrive)
    od_consumer = os.environ.get("OneDriveConsumer")
    if od_consumer:
        candidates.append(Path(od_consumer) / "Documents" / ".peforth" / "user.f")
    candidates.append(home / "OneDrive" / "Documents" / ".peforth" / "user.f")

    # 1b. Commercial/other OneDrive
    for env_key in ("OneDriveCommercial", "OneDrive"):
        od = os.environ.get(env_key)
        if od:
            candidates.append(Path(od) / "Documents" / ".peforth" / "user.f")

    # 2. Standard user Documents/.peforth (Windows, macOS, Linux XDG)
    candidates.append(home / "Documents" / ".peforth" / "user.f")

    # 3. Standard user runtime directory (~/.peforth)
    try:
        import ai
        runtime_dir = ai._runtime_config_path(vm)
        candidates.append(Path(runtime_dir) / "user.f")
    except Exception:
        candidates.append(home / ".peforth" / "user.f")

    # 4. Current working directory
    candidates.append(Path("user.f"))

    seen = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except Exception:
            resolved = candidate
        if resolved in seen:
            continue
        seen.add(resolved)
        if candidate.is_file():
            vm.host["user_profile_file"] = str(candidate)
            vm.dictate(f'include "{candidate.as_posix()}"')
            break

_load_user_profile()
</py>

\ --- Launch CLI or REPL if not headless ---
code ?repl
    yield from vm.call(vm.tick("?cli"))
    end-code
    // ( -- ) Launch CLI dispatcher or interactive REPL if not headless.
    /// Delegates to ?cli.
?repl

