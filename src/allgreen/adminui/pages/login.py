"""Login page: centered form, sign-in via POST /webui/login."""

import asyncio

import flet as ft
import httpx
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_pyauth_itskovichanton.entities import User as Account

from src.allgreen.adminui.brand import logos_header, logo_url, product_logo_url
from src.allgreen.adminui.frontend.paths import PATH_LOGIN
from src.allgreen.adminui.theme import AppColors, accent_button_style, apply_theme
from src.allgreen.adminui.ui_title import resolve_ui_title


@bean(
    port=("server.port", int, 8550),
    host=("server.host", str, "127.0.0.1"),
    ui_title=("ui.title", str, ""),
    developer=("ui.developer", str, "Anton Itskovich"),
    product_logo=("ui.product_logo", str, ""),
)
class LoginPage:
    config_service: ConfigService

    @property
    def app_name(self) -> str:
        return resolve_ui_title(self.config_service, self.ui_title)

    def mount(self, page: ft.Page) -> None:
        apply_theme(page)
        page.title = self.app_name

        login_field = ft.TextField(
            label="Username",
            hint_text="username",
            prefix_icon=ft.Icons.PERSON_OUTLINE,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_color=ft.Colors.TRANSPARENT,
            focused_border_color=AppColors.accent,
            border_radius=14,
            cursor_color=AppColors.accent,
            color=AppColors.text_primary,
            autofocus=True,
            keyboard_type=ft.KeyboardType.TEXT,
            on_submit=lambda _e: password_field.focus(),
        )
        password_field = ft.TextField(
            label="PIN",
            hint_text="Allgreen PIN or local password",
            prefix_icon=ft.Icons.LOCK_OUTLINE,
            password=True,
            can_reveal_password=True,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_color=ft.Colors.TRANSPARENT,
            focused_border_color=AppColors.accent,
            border_radius=14,
            cursor_color=AppColors.accent,
            color=AppColors.text_primary,
            on_submit=lambda _e: asyncio.create_task(_submit()),
        )
        submit_btn = ft.FilledButton(
            "Sign in",
            icon=ft.Icons.LOGIN,
            height=48,
            width=360,
            disabled=True,
            style=accent_button_style(),
            on_click=lambda _e: asyncio.create_task(_submit()),
        )

        def _can_submit() -> bool:
            return bool((login_field.value or "").strip()) and bool(password_field.value or "")

        def _refresh_submit(_e=None) -> None:
            submit_btn.disabled = not _can_submit()
            page.update()

        def _show_error(message: str) -> None:
            page.show_dialog(ft.SnackBar(message))

        async def _submit(_e=None) -> None:
            if not _can_submit() or submit_btn.disabled:
                return
            submit_btn.disabled = True
            page.update()
            try:
                account = await asyncio.to_thread(
                    self._login,
                    (login_field.value or "").strip(),
                    password_field.value or "",
                )
            except Exception as ex:
                _show_error(str(ex) or "Sign-in failed")
                submit_btn.disabled = False
                page.update()
                return
            page.session.store.set("user", account)
            await page.push_route("/main")

        login_field.on_change = _refresh_submit
        password_field.on_change = _refresh_submit

        card_width = 440 if (self.product_logo or "").strip() else 400
        card = ft.Container(
            width=card_width,
            padding=ft.Padding.symmetric(horizontal=32, vertical=36),
            bgcolor=AppColors.card,
            border_radius=24,
            shadow=ft.BoxShadow(
                blur_radius=32,
                spread_radius=0,
                color=ft.Colors.with_opacity(0.35, ft.Colors.BLACK),
                offset=ft.Offset(0, 16),
            ),
            content=ft.Column(
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=0,
                tight=True,
                controls=[
                    logos_header(
                        company_src=logo_url(self.host, self.port),
                        product_src=product_logo_url(self.host, self.port) if (self.product_logo or "").strip() else None,
                    ),
                    ft.Container(height=16),
                    ft.Text(
                        self.app_name,
                        size=28,
                        weight=ft.FontWeight.W_700,
                        color=AppColors.text_primary,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Container(height=6),
                    ft.Text(
                        "Sign in to continue",
                        size=14,
                        color=AppColors.text_secondary,
                        text_align=ft.TextAlign.CENTER,
                    ),
                    ft.Container(height=28),
                    login_field,
                    ft.Container(height=12),
                    password_field,
                    ft.Container(height=24),
                    submit_btn,
                ],
            ),
        )

        footer = ft.Text(
            f"Allgreen\nDeveloper: {self.developer}",
            size=13,
            color=AppColors.footer,
            text_align=ft.TextAlign.CENTER,
        )

        page.add(
            ft.Container(
                expand=True,
                alignment=ft.Alignment.CENTER,
                padding=24,
                gradient=ft.LinearGradient(
                    begin=ft.Alignment.TOP_CENTER,
                    end=ft.Alignment.BOTTOM_CENTER,
                    colors=[AppColors.gradient_top, AppColors.gradient_bottom],
                ),
                content=ft.Column(
                    expand=True,
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=20,
                    scroll=ft.ScrollMode.AUTO,
                    controls=[card, footer],
                ),
            )
        )

    def _login(self, username: str, password: str) -> Account:
        host = "127.0.0.1" if self.host in ("0.0.0.0", "*", "") else self.host
        url = f"http://{host}:{self.port}{PATH_LOGIN}"
        response = httpx.post(url, json={"username": username, "password": password}, timeout=10.0)
        try:
            payload = response.json()
        except Exception:
            raise RuntimeError(f"Server returned non-JSON (HTTP {response.status_code})") from None
        error = payload.get("error") if isinstance(payload, dict) else None
        if error:
            raise RuntimeError(error.get("message") or "Sign-in error")
        data = payload.get("result") if isinstance(payload, dict) else None
        if not data:
            raise RuntimeError("Empty server response")
        return Account(
            id=data.get("id"),
            username=data.get("username"),
            name=data.get("name"),
            role=data.get("role"),
        )
