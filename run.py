from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn


def _open_window(url: str) -> None:
    time.sleep(1.0)
    # Prefer native desktop-like app window in Edge or Chrome on Windows
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ]
    for exe in candidates:
        if exe.exists():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--window-size=1440,920"])
                return
            except Exception:
                pass
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run LiquidFlow — Precision PDF Editor")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--workers", type=int, default=int(os.environ.get("WEB_CONCURRENCY", "1")))
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if not args.no_browser and args.host in ("127.0.0.1", "localhost"):
        threading.Thread(target=_open_window, args=(url,), daemon=True).start()

    uvicorn.run(
        "backend.app:app",
        host=args.host,
        port=args.port,
        workers=max(1, args.workers),
        proxy_headers=True,
        log_level="info",
    )


if __name__ == "__main__":
    main()
