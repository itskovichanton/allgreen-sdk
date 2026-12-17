"""Journal of declared certificate slots. Place it on any admin page."""

import asyncio

import flet as ft
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.adminui.theme import AppColors, accent_button_style
from src.allgreen.certs import KIND_PEM, KIND_PKCS, CertManager

_RESTART = "Restart the service to apply the current certificate."
_KIND_TITLE = {
    KIND_PKCS: "PKCS#12",
    KIND_PEM: "Certificate and key",
}


class CertManagerControl:
    """Two journals, one per kind. The current version is highlighted.

    The single version of a slot becomes current on upload. Later versions stay
    in the journal until someone marks one current. Nothing here deletes a version.
    """

    def __init__(self, manager: CertManager):
        self.manager = manager
        self._page: ft.Page | None = None
        self._host = ft.Column(spacing=20)
        self._shown = False

    def build(self, page: ft.Page) -> ft.Control:
        self._page = page
        self._render()
        self._shown = True
        return self._host

    def _render(self) -> None:
        slots = self.manager.slots()
        controls: list[ft.Control] = []
        pending = [slot.name for slot in slots if self.manager.restart_required(slot.name)]
        if pending:
            names = ", ".join(pending)
            controls.append(self._banner(f"{_RESTART} ({names})"))
        for kind in (KIND_PKCS, KIND_PEM):
            group = [slot for slot in slots if slot.kind == kind]
            if not group:
                continue
            controls.append(
                ft.Text(
                    _KIND_TITLE[kind],
                    size=18,
                    weight=ft.FontWeight.W_700,
                    color=AppColors.text_primary,
                )
            )
            controls.extend(self._slot_block(slot.name, slot.kind) for slot in group)
        if not slots:
            controls.append(
                ft.Text(
                    "This process has not declared any certificate slots.",
                    size=14,
                    color=AppColors.text_secondary,
                )
            )
        self._host.controls = controls
        if self._shown and self._page is not None:
            self._page.update()

    def _banner(self, text: str) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=14, vertical=12),
            bgcolor="#FEF3C7",
            border_radius=12,
            content=ft.Text(text, size=14, color="#92400E", selectable=True),
        )

    def _slot_block(self, name: str, kind: str) -> ft.Control:
        versions = self.manager.versions(name)
        status = ft.Text("", size=13, selectable=True)
        comment = ft.TextField(
            label="Comment",
            dense=True,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_radius=12,
        )
        cards = [self._version_card(name, version, status) for version in versions]
        if not cards:
            cards.append(
                ft.Text("No certificates yet.", size=13, color=AppColors.text_secondary)
            )
        upload = self._pkcs_form(name, comment, status) if kind == KIND_PKCS else self._pem_form(name, comment, status)
        return ft.Container(
            padding=16,
            border=ft.border.all(1, "#E2E8F0"),
            border_radius=16,
            content=ft.Column(
                spacing=12,
                controls=[
                    ft.Text(name, size=16, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                    ft.Column(spacing=8, controls=cards),
                    upload,
                    status,
                ],
            ),
        )

    def _version_card(self, name: str, version, status: ft.Text) -> ft.Control:
        current = version.current
        filename = version.original_filename
        if version.key_filename:
            filename = f"{filename} + {version.key_filename}"
        lines = [
            ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text(version.id, size=13, weight=ft.FontWeight.W_600, color=AppColors.text_primary),
                    *([self._current_chip()] if current else []),
                ],
            ),
            ft.Text(filename or "—", size=13, color=AppColors.text_secondary, selectable=True),
            ft.Text(
                f"Expires {version.not_after or '—'}",
                size=13,
                color=AppColors.text_secondary,
                selectable=True,
            ),
        ]
        if version.subject:
            lines.append(
                ft.Text(version.subject, size=12, color=AppColors.text_secondary, selectable=True)
            )
        if version.comment:
            lines.append(ft.Text(version.comment, size=13, color=AppColors.text_primary, selectable=True))
        if not current:
            lines.append(
                ft.OutlinedButton(
                    "Make current",
                    icon=ft.Icons.CHECK,
                    on_click=lambda _e, slot=name, version_id=version.id, label=status: self._make_current(
                        slot, version_id, label
                    ),
                )
            )
        return ft.Container(
            padding=12,
            bgcolor=AppColors.accent_soft if current else AppColors.field_fill,
            border=ft.border.all(2 if current else 1, AppColors.accent if current else "#E2E8F0"),
            border_radius=12,
            content=ft.Column(spacing=4, controls=lines),
        )

    def _current_chip(self) -> ft.Control:
        return ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=2),
            bgcolor=AppColors.accent,
            border_radius=8,
            content=ft.Text("Current", size=12, weight=ft.FontWeight.W_600, color=AppColors.on_accent),
        )

    def _pkcs_form(self, name: str, comment: ft.TextField, status: ft.Text) -> ft.Control:
        picked = {"name": "", "data": None}
        file_name = ft.Text("No file selected", size=13, color=AppColors.text_secondary)
        password = ft.TextField(
            label="Password",
            password=True,
            can_reveal_password=True,
            dense=True,
            filled=True,
            bgcolor=AppColors.field_fill,
            border_radius=12,
            width=280,
        )

        async def choose(_e=None):
            files = await ft.FilePicker().pick_files(
                dialog_title="PKCS#12 certificate",
                allow_multiple=False,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["p12", "pfx"],
                with_data=True,
            )
            if not files:
                return
            chosen = files[0]
            picked["name"] = chosen.name or "cert.p12"
            picked["data"] = chosen.bytes
            file_name.value = picked["name"]
            file_name.color = AppColors.text_primary
            self._page.update()

        def save(_e=None):
            if not picked["data"]:
                self._show(status, "Choose a .p12 or .pfx file", failed=True)
                return
            try:
                self.manager.add_pkcs(name, picked["name"], picked["data"], password.value or "", comment.value or "")
            except CoreException as ex:
                self._show(status, ex.message or "Could not save the certificate", failed=True)
                return
            self._show(status, "Saved.", failed=False)
            self._render()

        return self._form(
            choose,
            file_name,
            [password, comment],
            save,
            "Choose PKCS#12",
        )

    def _pem_form(self, name: str, comment: ft.TextField, status: ft.Text) -> ft.Control:
        picked = {"cert_name": "", "cert": None, "key_name": "", "key": None}
        cert_label = ft.Text("No certificate selected", size=13, color=AppColors.text_secondary)
        key_label = ft.Text("No key selected", size=13, color=AppColors.text_secondary)

        async def choose_cert(_e=None):
            files = await ft.FilePicker().pick_files(
                dialog_title="Certificate",
                allow_multiple=False,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pem", "crt", "cer"],
                with_data=True,
            )
            if not files:
                return
            chosen = files[0]
            picked["cert_name"] = chosen.name or "cert.pem"
            picked["cert"] = chosen.bytes
            cert_label.value = picked["cert_name"]
            cert_label.color = AppColors.text_primary
            self._page.update()

        async def choose_key(_e=None):
            files = await ft.FilePicker().pick_files(
                dialog_title="Private key",
                allow_multiple=False,
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pem", "key"],
                with_data=True,
            )
            if not files:
                return
            chosen = files[0]
            picked["key_name"] = chosen.name or "key.pem"
            picked["key"] = chosen.bytes
            key_label.value = picked["key_name"]
            key_label.color = AppColors.text_primary
            self._page.update()

        def save(_e=None):
            if not picked["cert"] or not picked["key"]:
                self._show(status, "Choose a certificate and a private key", failed=True)
                return
            try:
                self.manager.add_pem(
                    name,
                    picked["cert_name"],
                    picked["cert"],
                    picked["key_name"],
                    picked["key"],
                    comment.value or "",
                )
            except CoreException as ex:
                self._show(status, ex.message or "Could not save the certificate", failed=True)
                return
            self._show(status, "Saved.", failed=False)
            self._render()

        return ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.OutlinedButton(
                            "Choose certificate",
                            icon=ft.Icons.UPLOAD_FILE,
                            on_click=lambda e: asyncio.create_task(choose_cert(e)),
                        ),
                        cert_label,
                    ],
                ),
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.OutlinedButton(
                            "Choose key",
                            icon=ft.Icons.KEY,
                            on_click=lambda e: asyncio.create_task(choose_key(e)),
                        ),
                        key_label,
                    ],
                ),
                comment,
                ft.FilledButton(
                    "Save",
                    icon=ft.Icons.SAVE,
                    height=40,
                    style=accent_button_style(),
                    on_click=save,
                ),
            ],
        )

    def _form(self, choose, file_name: ft.Text, fields: list[ft.Control], save, choose_label: str) -> ft.Control:
        return ft.Column(
            spacing=8,
            controls=[
                ft.Row(
                    spacing=12,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.OutlinedButton(
                            choose_label,
                            icon=ft.Icons.UPLOAD_FILE,
                            on_click=lambda e: asyncio.create_task(choose(e)),
                        ),
                        file_name,
                    ],
                ),
                *fields,
                ft.FilledButton(
                    "Save",
                    icon=ft.Icons.SAVE,
                    height=40,
                    style=accent_button_style(),
                    on_click=save,
                ),
            ],
        )

    def _make_current(self, name: str, version_id: str, status: ft.Text) -> None:
        try:
            self.manager.set_current(name, version_id)
        except CoreException as ex:
            self._show(status, ex.message or "Could not assign the certificate", failed=True)
            return
        self._render()

    def _show(self, status: ft.Text, text: str, *, failed: bool) -> None:
        status.value = text
        status.color = "#DC2626" if failed else "#15803D"
        if self._page is not None:
            self._page.update()
