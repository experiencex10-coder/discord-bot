"""マイルームのホームページを起動する。"""

from __future__ import annotations

import threading
from pathlib import Path

from dotenv import load_dotenv

from web.app import create_app

load_dotenv(Path(__file__).resolve().parent / ".env")

app = create_app()


if __name__ == "__main__":
    from utils.homepage import homepage_port, homepage_url, start_public_tunnel, wait_for_homepage

    port = homepage_port()
    thread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False, threaded=True),
        name="homepage",
        daemon=True,
    )
    thread.start()
    if not wait_for_homepage(port):
        raise SystemExit("ホームページを起動できませんでした。")
    public = start_public_tunnel()
    print(f"ホームページ: {public or homepage_url()}", flush=True)
    thread.join()
