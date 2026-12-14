"""Users page: account CRUD (admin only)."""

import asyncio

import flet as ft
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell, current_user
from src.allgreen.adminui.roles import (
    ALL_ROLES,
    ROLE_ADMIN,
    ROLE_LABELS,
    ROLE_MANAGER,
    is_admin,
)
from src.allgreen.adminui.theme import AppColors, accent_button_style
from src.allgreen.adminui.usecase.users import UserUpsertRequest, UsersUseCase
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException


def _err_text(ex: BaseException) -> str:
    if isinstance(ex, CoreException):
        return ex.message or str(ex) or "Error"
    return str(ex) or "Error"


@bean
class UsersPage:
    """Shared shell: SQLite user management."""

    app_shell: AppShell
    app_nav: AppNav
    users_uc: UsersUseCase

    def init(self, **kwargs):
        self.app_nav.register(
            "Users",
            "/users",
            icon=ft.Icons.GROUP_OUTLINED,
            order=30,
            mount=self.mount,
            roles=(ROLE_ADMIN,),
            summary="Local accounts for this admin. An admin can add, edit, and remove them.",
        )

    def mount(self, page: ft.Page) -> None:
        user = current_user(page)
        if not is_admin(user):
            page.go("/main")
            return

        status = ft.Text("", size=13, color=AppColors.text_secondary)
        rows_list = ft.ListView(expand=True, spacing=0, padding=0)
        header_row = ft.Row(spacing=0, tight=True)

        col_specs = [
            ("username", "Username", 160.0),
            ("name", "Name", 220.0),
            ("role", "Role", 120.0),
            ("actions", "", 200.0),
        ]

        def _header() -> None:
            header_row.controls = [
                ft.Container(
                    width=w,
                    padding=ft.padding.symmetric(horizontal=8, vertical=6),
                    content=ft.Text(title, size=12, weight=ft.FontWeight.W_600, color=AppColors.text_secondary),
                )
                for _, title, w in col_specs
            ]

        def _close_dialog(_e=None):
            page.pop_dialog()

        def _show_form(*, create: bool, username: str = "", name: str = "", role: str = ROLE_MANAGER):
            username_field = ft.TextField(
                label="Username",
                value=username,
                read_only=not create,
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
            )
            name_field = ft.TextField(
                label="Name",
                value=name,
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
            )
            password_field = ft.TextField(
                label="Password" if create else "New password (leave blank to keep)",
                password=True,
                can_reveal_password=True,
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
            )
            role_dd = ft.Dropdown(
                label="Role",
                value=role if role in ALL_ROLES else ROLE_MANAGER,
                options=[ft.DropdownOption(key=r, text=ROLE_LABELS.get(r, r)) for r in ALL_ROLES],
                filled=True,
                bgcolor=AppColors.field_fill,
                border_radius=12,
                width=280,
            )
            err = ft.Text("", size=12, color="#DC2626")

            async def _save(_e=None):
                err.value = ""
                page.update()
                try:
                    await asyncio.to_thread(
                        self.users_uc.upsert,
                        UserUpsertRequest(
                            username=(username_field.value or "").strip(),
                            name=(name_field.value or "").strip(),
                            password=password_field.value or "",
                            role=role_dd.value or ROLE_MANAGER,
                            create=create,
                        ),
                    )
                except BaseException as ex:
                    err.value = _err_text(ex)
                    page.update()
                    return
                _close_dialog()
                await _reload()

            dlg = ft.AlertDialog(
                modal=True,
                title=ft.Text("New user" if create else "Edit user"),
                content=ft.Column(
                    tight=True,
                    spacing=12,
                    width=420,
                    controls=[username_field, name_field, password_field, role_dd, err],
                ),
                actions=[
                    ft.TextButton("Cancel", on_click=_close_dialog),
                    ft.FilledButton("Save", style=accent_button_style(), on_click=lambda e: asyncio.create_task(_save(e))),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )
            page.show_dialog(dlg)

        def _confirm_delete(username: str):
            actor = (current_user(page).username if current_user(page) else None) or ""

            async def _do(_e=None):
                try:
                    await asyncio.to_thread(
                        lambda: self.users_uc.delete(username, actor_username=actor)
                    )
                except BaseException as ex:
                    status.value = _err_text(ex)
                    _close_dialog()
                    page.update()
                    return
                _close_dialog()
                await _reload()

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Delete user?"),
                    content=ft.Text(f"Permanently delete «{username}»?"),
                    actions=[
                        ft.TextButton("Cancel", on_click=_close_dialog),
                        ft.FilledButton(
                            "Delete",
                            style=ft.ButtonStyle(bgcolor="#DC2626", color=AppColors.on_accent),
                            on_click=lambda e: asyncio.create_task(_do(e)),
                        ),
                    ],
                    actions_alignment=ft.MainAxisAlignment.END,
                )
            )

        def _apply_rows(accounts) -> None:
            rows_list.controls.clear()
            for a in accounts:
                uname = a.username or ""
                cells = [
                    ft.Container(
                        width=160.0,
                        padding=ft.padding.symmetric(horizontal=8, vertical=8),
                        content=ft.Text(uname, size=13, weight=ft.FontWeight.W_500),
                    ),
                    ft.Container(
                        width=220.0,
                        padding=ft.padding.symmetric(horizontal=8, vertical=8),
                        content=ft.Text(a.name or "", size=13),
                    ),
                    ft.Container(
                        width=120.0,
                        padding=ft.padding.symmetric(horizontal=8, vertical=8),
                        content=ft.Text(ROLE_LABELS.get(a.role or "", a.role or ""), size=13),
                    ),
                    ft.Container(
                        width=200.0,
                        padding=ft.padding.symmetric(horizontal=4, vertical=4),
                        content=ft.Row(
                            spacing=4,
                            tight=True,
                            controls=[
                                ft.TextButton(
                                    "Edit",
                                    icon=ft.Icons.EDIT_OUTLINED,
                                    on_click=lambda _e, u=uname, n=a.name or "", r=a.role or ROLE_MANAGER: _show_form(
                                        create=False, username=u, name=n, role=r
                                    ),
                                ),
                                ft.TextButton(
                                    "Delete",
                                    icon=ft.Icons.DELETE_OUTLINE,
                                    style=ft.ButtonStyle(color="#DC2626"),
                                    on_click=lambda _e, u=uname: _confirm_delete(u),
                                ),
                            ],
                        ),
                    ),
                ]
                rows_list.controls.append(
                    ft.Container(
                        content=ft.Row(spacing=0, tight=True, controls=cells),
                        border=ft.Border(bottom=ft.BorderSide(1, "#E2E8F0")),
                    )
                )
            status.value = f"Users: {len(accounts)}"

        async def _reload(_e=None):
            status.value = "Loading…"
            page.update()
            try:
                accounts = await asyncio.to_thread(self.users_uc.list_users)
                _apply_rows(accounts)
            except BaseException as ex:
                status.value = f"Error: {_err_text(ex)}"
                rows_list.controls.clear()
            page.update()

        add_btn = ft.FilledButton(
            content="Add",
            icon=ft.Icons.PERSON_ADD_ALT_1,
            style=accent_button_style(),
            on_click=lambda _e: _show_form(create=True),
        )

        _header()
        body = ft.Column(
            expand=True,
            spacing=12,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text("Users", size=20, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                        add_btn,
                    ],
                ),
                status,
                ft.Container(
                    content=header_row,
                    border=ft.Border(bottom=ft.BorderSide(1, "#CBD5E1")),
                ),
                ft.Container(expand=True, content=rows_list),
            ],
        )
        self.app_shell.mount(page, body, title=f"{self.app_shell.app_name} — Users")
        asyncio.create_task(_reload())
