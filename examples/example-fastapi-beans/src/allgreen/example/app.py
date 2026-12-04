from src.mybootstrap_core_itskovichanton.app import Application
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.example.backend.counter import Counter
from src.allgreen.example.backend.pulse import Pulse
from src.allgreen.example.frontend.home import ExampleHome  # noqa: F401 — replaces the admin home page
from src.allgreen.example.frontend.server import Server


@bean
class ExampleApp(Application):
    """The process root. Listing Counter and Pulse here starts them."""

    server: Server
    counter: Counter
    pulse: Pulse

    def run(self):
        self.server.start()
