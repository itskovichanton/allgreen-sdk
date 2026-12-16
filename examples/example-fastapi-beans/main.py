import os
import sys
from pathlib import Path


def _bootstrap() -> None:
    """This example's package, plus the SDK checkout when it sits two levels up.

    config.yml is read from the working directory. A run configuration often
    starts in the repository root, so switch to this example's directory.
    """
    here = Path(__file__).resolve().parent
    os.chdir(here)
    repo = here.parents[1]
    entries = [here]
    if (repo / "src" / "allgreen" / "infra_middleware.py").is_file():
        entries.append(repo)
    # The checkout has to win over an already installed copy of the SDK.
    # A path that is only appended later still loses to site-packages.
    for path in reversed(entries):
        entry = str(path)
        if entry in sys.path:
            sys.path.remove(entry)
        sys.path.insert(0, entry)


_bootstrap()

from src.mybootstrap_core_itskovichanton.di import injector  # noqa: E402
from src.mybootstrap_core_itskovichanton.events import exit_signal  # noqa: E402

from src.allgreen.example.app import ExampleApp  # noqa: E402


def main() -> None:
    app = injector().inject(ExampleApp)
    app.run()


def quit(signo, _frame):
    print("Interrupted by %d, shutting down" % signo)
    exit_signal.set()


if __name__ == "__main__":
    import signal

    for sig in ("TERM", "HUP", "INT"):
        sig_name = "SIG" + sig
        if hasattr(signal, sig_name):
            sig_obj = getattr(signal, sig_name)
            if sig_obj:
                signal.signal(sig_obj, quit)
    main()
