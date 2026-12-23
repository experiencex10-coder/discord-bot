"""マイルームのホームページを起動する。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from web.app import create_app

load_dotenv(Path(__file__).resolve().parent / ".env")

app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("HOMEPAGE_PORT", "8080"))
    app.run(host="0.0.0.0", port=port, debug=False)
