"""Misc page: Runtime section with process info and controls."""

import asyncio

import flet as ft
from src.mybootstrap_core_itskovichanton.redis_service import RedisService
from src.mybootstrap_ioc_itskovichanton.ioc import bean

from src.allgreen.adminui.pages.nav import AppNav
from src.allgreen.adminui.pages.shell import AppShell, current_user
from src.allgreen.adminui.process_runtime import (
    RuntimeInfo,
    collect_runtime,
    exit_process,
    format_rss,
    format_started,
    format_uptime,
    kill_process,
    systemctl_action,
)
from src.allgreen.adminui.roles import ROLE_ADMIN, is_admin
from src.allgreen.adminui.theme import AppColors, accent_button_style


@bean
class MiscPage:
    """Shared shell: how the current process is running. Admin only."""

    app_shell: AppShell
    app_nav: AppNav
    redis_service: RedisService

    def init(self, **kwargs):
        self.app_nav.register(
            "Misc",
            "/misc",
            icon=ft.Icons.TUNE,
            order=40,
            mount=self.mount,
            roles=(ROLE_ADMIN,),
            summary="How this process is running. Restart or stop it, or clear this project's Redis.",
        )

    def mount(self, page: ft.Page) -> None:
        user = current_user(page)
        if not is_admin(user):
            page.go("/main")
            return

        state: dict[str, RuntimeInfo | None] = {"info": None}
        values: dict[str, ft.Text] = {}

        def fact(key: str, label: str) -> ft.Control:
            value = ft.Text("…", size=13, color=AppColors.text_primary, selectable=True)
            values[key] = value
            return ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[
                    ft.Container(
                        width=150,
                        content=ft.Text(label, size=13, color=AppColors.text_secondary),
                    ),
                    ft.Container(expand=True, content=value),
                ],
            )

        status = ft.Text("", size=13, color=AppColors.text_secondary)

        stop_btn = ft.OutlinedButton(
            content="Stop",
            icon=ft.Icons.STOP,
            disabled=True,
            tooltip="systemctl stop",
            on_click=lambda _e: _ask_systemctl("stop"),
        )
        restart_btn = ft.FilledButton(
            content="Restart",
            icon=ft.Icons.RESTART_ALT,
            disabled=True,
            tooltip="systemctl restart",
            style=accent_button_style(),
            on_click=lambda _e: _ask_systemctl("restart"),
        )
        exit_btn = ft.OutlinedButton(
            content="Exit",
            icon=ft.Icons.POWER_SETTINGS_NEW,
            tooltip="sys.exit(0)",
            on_click=lambda _e: _ask_exit(),
        )
        kill_btn = ft.FilledButton(
            content="Kill",
            icon=ft.Icons.HIGHLIGHT_OFF,
            tooltip="os._exit(1)",
            style=ft.ButtonStyle(bgcolor="#DC2626", color=AppColors.on_accent),
            on_click=lambda _e: _ask_kill(),
        )

        def _apply(info: RuntimeInfo) -> None:
            state["info"] = info
            rows = {
                "pid": str(info.pid),
                "ppid": info.parent,
                "user": info.user,
                "host": info.hostname,
                "system": info.system,
                "python": info.python,
                "command": info.command,
                "cwd": info.cwd,
                "started": format_started(info),
                "uptime": format_uptime(info),
                "rss": format_rss(info),
                "cpu": info.cpu,
                "load": info.loadavg,
                "systemd": info.systemd,
                "container": info.container,
            }
            for key, text in rows.items():
                values[key].value = text
            has_unit = bool(info.systemd_service)
            stop_btn.disabled = not has_unit
            restart_btn.disabled = not has_unit
            unit_tip = info.systemd_service or "process is not a systemd service"
            stop_btn.tooltip = f"systemctl stop {unit_tip}"
            restart_btn.tooltip = f"systemctl restart {unit_tip}"

        def _close(_e=None):
            page.pop_dialog()

        def _confirm(title: str, body: str, label: str, on_ok, *, danger: bool = False):
            style = (
                ft.ButtonStyle(bgcolor="#DC2626", color=AppColors.on_accent)
                if danger
                else accent_button_style()
            )
            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=ft.Text(title),
                    content=ft.Text(body),
                    actions=[
                        ft.TextButton("Cancel", on_click=_close),
                        ft.FilledButton(label, style=style, on_click=on_ok),
                    ],
                    actions_alignment=ft.MainAxisAlignment.END,
                )
            )

        def _ask_systemctl(action: str):
            info = state["info"]
            if info is None or not info.systemd_service:
                status.value = "No systemd service for this process"
                status.color = "#DC2626"
                page.update()
                return
            verb = "Stop" if action == "stop" else "Restart"
            mode = "--user " if info.systemd_user else ""

            def go(_e):
                _close()
                asyncio.create_task(_run_systemctl(action))

            _confirm(
                f"{verb} process?",
                f"Will run systemctl {mode}{action} {info.systemd_service}.",
                verb,
                go,
                danger=action == "stop",
            )

        async def _run_systemctl(action: str):
            info = state["info"]
            if info is None or not info.systemd_service:
                return
            status.value = f"systemctl {action} {info.systemd_service}…"
            status.color = AppColors.text_secondary
            stop_btn.disabled = True
            restart_btn.disabled = True
            page.update()
            try:
                ok, message = await asyncio.to_thread(systemctl_action, action, info)
            except BaseException as ex:
                ok, message = False, str(ex) or "Error"
            status.value = message
            status.color = AppColors.text_secondary if ok else "#DC2626"
            if state["info"] is not None:
                has_unit = bool(state["info"].systemd_service)
                stop_btn.disabled = not has_unit
                restart_btn.disabled = not has_unit
            page.update()

        def _ask_exit():
            def go(_e):
                _close()
                exit_process()

            _confirm(
                "Exit process?",
                "Will call sys.exit(0). The interpreter shuts down normally.",
                "Exit",
                go,
            )

        redis_status = ft.Text("", size=13, color=AppColors.text_secondary)
        project = self.redis_service.config_service.app_name()
        clear_redis_btn = ft.OutlinedButton(
            content="Clear Redis",
            icon=ft.Icons.DELETE_SWEEP,
            tooltip=f"Delete keys of {project}",
            on_click=lambda _e: _ask_clear_redis(),
        )

        def _ask_clear_redis():
            name = self.redis_service.config_service.app_name()
            address = self.redis_service.get_address()

            def go(_e):
                _close()
                asyncio.create_task(_clear_redis())

            _confirm(
                "Warning: clear this project's Redis?",
                f"This deletes every Redis key of {name} at {address}. "
                "Moments, sessions, cache, and queues of this project are removed. "
                "Keys of other projects stay. This cannot be undone.",
                "Clear Redis",
                go,
                danger=True,
            )

        async def _clear_redis():
            name = self.redis_service.config_service.app_name()
            clear_redis_btn.disabled = True
            redis_status.value = f"Clearing Redis keys of {name}…"
            redis_status.color = AppColors.text_secondary
            page.update()
            try:
                removed = await asyncio.to_thread(self.redis_service.clear)
            except BaseException as ex:
                redis_status.value = str(ex) or "Failed to clear Redis"
                redis_status.color = "#DC2626"
            else:
                redis_status.value = f"Deleted {removed} Redis keys of {name}"
                redis_status.color = AppColors.text_secondary
            clear_redis_btn.disabled = False
            page.update()

        def _ask_kill():
            def go(_e):
                _close()
                kill_process()

            _confirm(
                "Kill process?",
                "Will call os._exit(1). The process ends immediately without atexit or buffer flush.",
                "Kill",
                go,
                danger=True,
            )

        async def _reload(_e=None):
            status.value = "Refreshing…"
            status.color = AppColors.text_secondary
            page.update()
            try:
                info = await asyncio.to_thread(collect_runtime)
            except BaseException as ex:
                status.value = str(ex) or "Failed to read process info"
                status.color = "#DC2626"
                page.update()
                return
            _apply(info)
            status.value = ""
            page.update()

        refresh_btn = ft.IconButton(
            icon=ft.Icons.REFRESH,
            tooltip="Refresh",
            on_click=lambda e: asyncio.create_task(_reload(e)),
        )

        section = ft.Container(
            padding=20,
            border_radius=16,
            bgcolor=AppColors.field_fill,
            content=ft.Column(
                spacing=14,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text("Runtime", size=16, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                            refresh_btn,
                        ],
                    ),
                    ft.Column(
                        spacing=8,
                        controls=[
                            fact("pid", "PID"),
                            fact("ppid", "Parent"),
                            fact("user", "User"),
                            fact("host", "Host"),
                            fact("system", "System"),
                            fact("python", "Python"),
                            fact("command", "Command"),
                            fact("cwd", "Working directory"),
                            fact("started", "Started"),
                            fact("uptime", "Uptime"),
                            fact("rss", "Memory (RSS)"),
                            fact("cpu", "CPU, %"),
                            fact("load", "Load"),
                            fact("systemd", "systemd"),
                            fact("container", "Container"),
                        ],
                    ),
                    ft.Row(
                        spacing=8,
                        wrap=True,
                        controls=[stop_btn, restart_btn, exit_btn, kill_btn],
                    ),
                    ft.Text(
                        "Stop and Restart run systemctl for this process's service. "
                        "Exit — sys.exit(0). Kill — os._exit(1).",
                        size=12,
                        color=AppColors.text_secondary,
                    ),
                    status,
                ],
            ),
        )

        body = ft.Column(
            expand=True,
            spacing=16,
            scroll=ft.ScrollMode.AUTO,
            controls=[
                ft.Text("Misc", size=20, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                section,
                ft.Container(
                    padding=20,
                    border_radius=16,
                    bgcolor=AppColors.field_fill,
                    content=ft.Column(
                        spacing=14,
                        controls=[
                            ft.Text("Redis", size=16, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                            ft.Text(
                                f"Clear Redis deletes keys of {project} only. "
                                "Other projects on the same Redis are left in place. "
                                "A warning asks for confirmation first.",
                                size=12,
                                color=AppColors.text_secondary,
                            ),
                            ft.Row(spacing=8, controls=[clear_redis_btn]),
                            redis_status,
                        ],
                    ),
                ),
            ],
        )
        self.app_shell.mount(page, body, title=f"{self.app_shell.app_name} — Misc")
        asyncio.create_task(_reload())
