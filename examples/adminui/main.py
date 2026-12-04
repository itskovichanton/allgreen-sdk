"""Demo admin UI. Run from this directory: python main.py"""

import sys
from pathlib import Path


def _bootstrap() -> None:
    """Use the SDK checkout when this demo sits inside it."""
    here = Path(__file__).resolve().parent
    repo = here.parents[1]
    if (repo / "src" / "allgreen" / "adminui" / "bootstrap.py").is_file():
        entry = str(repo)
        if entry not in sys.path:
            sys.path.insert(0, entry)


_bootstrap()

from src.mybootstrap_core_itskovichanton.di import injector  # noqa: E402

from src.allgreen.adminui.test.app import UITestApp  # noqa: E402


def main() -> None:
    app = injector().inject(UITestApp)
    app.run()


def quit_handler(signo, _frame):
    print("Interrupted by %d, shutting down" % signo)
    raise SystemExit(0)


if __name__ == "__main__":
    import signal

    for sig in ("TERM", "HUP", "INT"):
        sig_name = "SIG" + sig
        if hasattr(signal, sig_name):
            sig_obj = getattr(signal, sig_name)
            if sig_obj:
                signal.signal(sig_obj, quit_handler)
    main()
