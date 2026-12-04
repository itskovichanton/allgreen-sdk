"""Brand UI assets — logos and assets directory."""

from pathlib import Path

import flet as ft

from src.allgreen.adminui.frontend.paths import PATH_PRODUCT_LOGO
from src.allgreen.adminui.theme import AppColors

ASSETS_DIR = str(Path(__file__).resolve().parent / "assets")
LOGO_SRC = "allgreenlogo.png"
_LOGO_BYTES = (Path(ASSETS_DIR) / LOGO_SRC).read_bytes()
_PRODUCT_ASPECT = 420 / 264


def public_url(host: str, port: int, path: str) -> str:
    display_host = "127.0.0.1" if host in ("0.0.0.0", "*", "") else host
    if not path.startswith("/"):
        path = "/" + path
    return f"http://{display_host}:{port}{path}"


def logo_url(host: str, port: int) -> str:
    return public_url(host, port, LOGO_SRC)


def product_logo_url(host: str, port: int) -> str:
    return public_url(host, port, PATH_PRODUCT_LOGO)


def resolve_product_logo_file(configured: str) -> Path | None:
    raw = (configured or "").strip()
    if not raw:
        return None
    for candidate in (Path(raw), Path.cwd() / raw):
        if candidate.is_file():
            return candidate.resolve()
    return None


def company_logo(*, size: int = 80, src: str | bytes | None = None) -> ft.Container:
    """Allgreen logo. `src` is a URL or bytes; default is embedded PNG."""
    return ft.Container(
        width=size,
        height=size,
        border_radius=16,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        image=ft.DecorationImage(
            src=src if src is not None else _LOGO_BYTES,
            fit=ft.BoxFit.COVER,
        ),
    )


def product_logo(*, src: str, height: int = 80) -> ft.Container:
    """Product logo (wide)."""
    return ft.Container(
        width=int(height * _PRODUCT_ASPECT),
        height=height,
        border_radius=16,
        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
        image=ft.DecorationImage(src=src, fit=ft.BoxFit.COVER),
    )


def logos_header(
    *,
    company_src: str,
    product_src: str | None = None,
    size: int = 80,
    plus_color: str | None = None,
) -> ft.Control:
    """Allgreen always; optional product: logo + plus + logo."""
    company = company_logo(src=company_src, size=size)
    if not product_src:
        return company
    return ft.Row(
        tight=True,
        spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        alignment=ft.MainAxisAlignment.CENTER,
        controls=[
            company,
            ft.Text(
                "+",
                size=max(18, size // 3 + 4),
                weight=ft.FontWeight.W_600,
                color=plus_color or AppColors.text_secondary,
            ),
            product_logo(src=product_src, height=size),
        ],
    )
