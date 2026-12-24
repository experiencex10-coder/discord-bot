"""マイルームホームページの公開住所と、サーバーメンバー用の入場リンク。"""

from __future__ import annotations

import atexit
import hashlib
import hmac
import os
import platform
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
TUNNEL_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
ENTER_TTL_SEC = 30 * 60

_tunnel_proc: subprocess.Popen[str] | None = None
_tunnel_lock = threading.Lock()


def homepage_port() -> int:
    raw = os.getenv("HOMEPAGE_PORT", "8080").strip() or "8080"
    try:
        port = int(raw)
    except ValueError:
        return 8080
    if 1 <= port <= 65535:
        return port
    return 8080


def lan_ipv4() -> str:
    candidates: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            address = info[4][0]
            if address and not address.startswith("127."):
                candidates.append(address)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            address = probe.getsockname()[0]
            if address and not address.startswith("127."):
                candidates.append(address)
        finally:
            probe.close()
    except OSError:
        pass

    unique: list[str] = []
    for address in candidates:
        if address not in unique:
            unique.append(address)

    def score(address: str) -> int:
        if address.startswith("192.168.") or address.startswith("10."):
            return 2
        parts = address.split(".")
        if len(parts) == 4 and parts[0] == "172":
            try:
                second = int(parts[1])
            except ValueError:
                return 0
            if 16 <= second <= 31:
                return 2
        return 1

    unique.sort(key=score, reverse=True)
    return unique[0] if unique else ""


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _is_loopback_url(url: str) -> bool:
    return _host(url) in {"127.0.0.1", "localhost", "::1"}


def _is_private_url(url: str) -> bool:
    host = _host(url)
    if host.startswith("192.168.") or host.startswith("10.") or host.startswith("169.254."):
        return True
    parts = host.split(".")
    if len(parts) == 4 and parts[0] == "172":
        try:
            second = int(parts[1])
        except ValueError:
            return False
        return 16 <= second <= 31
    return False


def configured_public_url() -> str:
    raw = os.getenv("HOMEPAGE_URL", "").strip().rstrip("/")
    if raw and not _is_loopback_url(raw) and not _is_private_url(raw):
        return raw
    return ""


def homepage_url() -> str:
    public = os.getenv("HOMEPAGE_PUBLIC_URL", "").strip().rstrip("/")
    if public:
        return public
    configured = configured_public_url()
    if configured:
        return configured
    raw = os.getenv("HOMEPAGE_URL", "").strip().rstrip("/")
    if raw and not _is_loopback_url(raw):
        return raw
    lan = lan_ipv4()
    if lan:
        return f"http://{lan}:{homepage_port()}"
    if raw:
        return raw
    return f"http://127.0.0.1:{homepage_port()}"


def homepage_secret() -> str:
    secret = os.getenv("HOMEPAGE_SECRET", "").strip()
    if secret:
        return secret
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if token:
        return token[:64]
    return "restart-myroom-local"


def make_enter_token(user_id: int, ttl_sec: int = ENTER_TTL_SEC) -> str:
    exp = int(time.time()) + max(60, ttl_sec)
    payload = f"{int(user_id)}.{exp}"
    sig = hmac.new(homepage_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def read_enter_token(token: str) -> int | None:
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        return None
    user_raw, exp_raw, sig = parts
    if not user_raw.isdigit() or not exp_raw.isdigit():
        return None
    payload = f"{user_raw}.{exp_raw}"
    expected = hmac.new(homepage_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None
    if int(exp_raw) < int(time.time()):
        return None
    return int(user_raw)


def homepage_enter_url(user_id: int) -> str:
    return f"{homepage_url()}/auth/enter?token={make_enter_token(user_id)}"


def wait_for_homepage(port: int | None = None, timeout: float = 8.0) -> bool:
    port = homepage_port() if port is None else port
    deadline = time.time() + timeout
    while time.time() < deadline:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.settimeout(0.3)
        try:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return True
        finally:
            probe.close()
        time.sleep(0.2)
    return False


def _cloudflared_name() -> str:
    return "cloudflared.exe" if os.name == "nt" else "cloudflared"


def _cloudflared_download_url() -> str:
    machine = platform.machine().lower()
    arm = machine in {"arm64", "aarch64"}
    if os.name == "nt":
        name = "cloudflared-windows-arm64.exe" if arm else "cloudflared-windows-amd64.exe"
    elif sys_platform_darwin():
        name = "cloudflared-darwin-arm64" if arm else "cloudflared-darwin-amd64"
    else:
        name = "cloudflared-linux-arm64" if arm else "cloudflared-linux-amd64"
    return f"https://github.com/cloudflare/cloudflared/releases/latest/download/{name}"


def sys_platform_darwin() -> bool:
    return platform.system().lower() == "darwin"


def ensure_cloudflared() -> Path:
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    path = TOOLS_DIR / _cloudflared_name()
    if path.exists() and path.stat().st_size > 0:
        return path
    tmp = path.with_suffix(path.suffix + ".download")
    with urlopen(_cloudflared_download_url(), timeout=60) as response:
        tmp.write_bytes(response.read())
    tmp.replace(path)
    if os.name != "nt":
        path.chmod(0o755)
    return path


def _stop_tunnel() -> None:
    global _tunnel_proc
    proc = _tunnel_proc
    _tunnel_proc = None
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def start_public_tunnel(timeout: float = 45.0) -> str:
    configured = configured_public_url()
    if configured:
        os.environ["HOMEPAGE_PUBLIC_URL"] = configured
        return configured
    if os.getenv("HOMEPAGE_TUNNEL", "1").strip().lower() in {"0", "false", "no"}:
        return ""
    current = os.getenv("HOMEPAGE_PUBLIC_URL", "").strip().rstrip("/")
    if current:
        return current

    with _tunnel_lock:
        current = os.getenv("HOMEPAGE_PUBLIC_URL", "").strip().rstrip("/")
        if current:
            return current
        exe = ensure_cloudflared()
        log_path = TOOLS_DIR / "cloudflared.log"
        if log_path.exists():
            log_path.unlink()
        proc = subprocess.Popen(
            [
                str(exe),
                "tunnel",
                "--no-autoupdate",
                "--logfile",
                str(log_path),
                "--url",
                f"http://127.0.0.1:{homepage_port()}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        global _tunnel_proc
        _tunnel_proc = proc
        atexit.register(_stop_tunnel)

        found = ""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            if log_path.exists():
                text = log_path.read_text(encoding="utf-8", errors="replace")
                match = TUNNEL_URL_RE.search(text)
                if match:
                    found = match.group(0).rstrip("/")
                    break
            time.sleep(0.3)
        if found:
            os.environ["HOMEPAGE_PUBLIC_URL"] = found
            return found
        _stop_tunnel()
        return ""
