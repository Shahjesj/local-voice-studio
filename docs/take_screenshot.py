"""Take a screenshot of the Local Voice Studio GUI under Xvfb.

Usage:  xvfb-run -a .venv/bin/python docs/take_screenshot.py [output.png] [page]
Opens the GUI, switches to the given page (default TTS), waits
for layout to settle, captures the screen with mss while the app
is still alive.
"""

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshot.png"
PAGE = sys.argv[2] if len(sys.argv) > 2 else "TTS"


def capture(out: Path) -> bool:
    try:
        import mss
        import mss.tools

        with mss.mss() as sct:
            shot = sct.grab(sct.monitors[0])
            mss.tools.to_png(shot.rgb, shot.size, output=str(out))
        return out.exists() and out.stat().st_size > 10_000
    except Exception as exc:  # noqa: BLE001
        print("screenshot failed:", exc)
        return False


def main() -> int:
    from voice_studio.gui import StudioApp

    app = StudioApp()
    if PAGE != "TTS":
        app.show_page(PAGE)

    def shot():
        time.sleep(1.2)
        app.update_idletasks()
        app.update()
        ok = capture(OUT)
        print("screenshot:", "ok" if ok else "FAILED", OUT)
        app.after(200, app.destroy)

    threading.Thread(target=shot, daemon=True).start()
    app.mainloop()
    return 0 if OUT.exists() else 1


if __name__ == "__main__":
    raise SystemExit(main())
