"""Windows Firewall helper: lets phones reach the scanner server on every network type."""
import re
import subprocess
import sys

RULE = "TRD Smart POS Scanner"
_NO_WINDOW = 0x08000000


def supported():
    return sys.platform == "win32"


def rule_allows(port):
    """True if an inbound allow rule for this TCP port exists (any network profile)."""
    if not supported():
        return True
    try:
        r = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE}"],
                           capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW)
    except Exception:  # noqa: BLE001
        return False
    return r.returncode == 0 and re.search(rf"\b{int(port)}\b", r.stdout or "") is not None


def enable(port):
    """Ask Windows (UAC prompt) to open the port on Private, Public and Domain networks.
    Returns True if the elevated command was started."""
    if not supported():
        return False
    import ctypes
    cmd = (f'netsh advfirewall firewall delete rule name="{RULE}" & '
           f'netsh advfirewall firewall add rule name="{RULE}" dir=in action=allow '
           f'protocol=TCP localport={int(port)} profile=any')
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", f"/c {cmd}", None, 0)
    except Exception:  # noqa: BLE001
        return False
    return int(rc) > 32
