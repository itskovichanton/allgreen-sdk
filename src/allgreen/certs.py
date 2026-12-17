"""File-backed journal of client certificates.

A process declares a named slot (`pkcs` or `pem`). Versions live under
``config_service.dir("certs")/<slot>/<id>/`` with a ``manifest.yaml``.
The current version is the id stored in ``<slot>/current``. History is kept.
The id bound at startup is remembered for the life of the process; a later
change is reported as a restart, and the callers keep using what they loaded.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

import yaml
from cryptography import x509
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_private_key,
    pkcs12,
)
from src.mybootstrap_ioc_itskovichanton.config import ConfigService
from src.mybootstrap_ioc_itskovichanton.ioc import bean
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException

from src.allgreen.apis.common.hc.backend.hc import HealthCheckUsecase

KIND_PKCS = "pkcs"
KIND_PEM = "pem"
_KINDS = (KIND_PKCS, KIND_PEM)
_EXPIRY_DAYS = 20
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")

# Slot name -> current version id observed when the slot was first declared
# in this process. Survives a second IoC build of CertManager.
_bound_ids: dict[str, str | None] = {}


@dataclass(frozen=True)
class SlotInfo:
    name: str
    kind: str
    instruction: str = ""


@dataclass(frozen=True)
class CertVersion:
    id: str
    slot: str
    kind: str
    uploaded_at: str
    original_filename: str
    comment: str
    subject: str
    not_after: str
    current: bool
    key_filename: str = ""


@dataclass(frozen=True)
class PkcsCert:
    id: str
    path: str
    password: str


@dataclass(frozen=True)
class PemPair:
    id: str
    cert_path: str
    key_path: str


class CertManager(Protocol):
    def declare(self, name: str, kind: str, instruction: str = "") -> None:
        ...

    def slots(self) -> list[SlotInfo]:
        ...

    def versions(self, name: str) -> list[CertVersion]:
        ...

    def add_pkcs(self, name: str, filename: str, data: bytes, password: str, comment: str = "") -> CertVersion:
        ...

    def add_pem(
        self,
        name: str,
        cert_filename: str,
        cert_data: bytes,
        key_filename: str,
        key_data: bytes,
        comment: str = "",
    ) -> CertVersion:
        ...

    def set_current(self, name: str, version_id: str) -> None:
        ...

    def current_pkcs(self, name: str) -> PkcsCert | None:
        ...

    def current_pem(self, name: str) -> PemPair | None:
        ...

    def restart_required(self, name: str) -> bool:
        ...


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime | None = None) -> str:
    moment = moment or _now()
    return moment.strftime("%Y%m%dT%H%M%S%fZ")


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _not_after(cert) -> datetime:
    moment = getattr(cert, "not_valid_after_utc", None)
    if moment is None:
        moment = cert.not_valid_after
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _subject(cert) -> str:
    try:
        return cert.subject.rfc4514_string()
    except Exception:
        return str(cert.subject)


def _public_bytes(key) -> bytes:
    return key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)


def _check_name(name: str) -> str:
    name = (name or "").strip()
    if not _NAME.match(name):
        raise CoreException(message=f"Invalid certificate slot name: {name!r}")
    return name


def _check_kind(kind: str) -> str:
    kind = (kind or "").strip()
    if kind not in _KINDS:
        raise CoreException(message=f"Unknown certificate kind: {kind!r}")
    return kind


def _comment(value: str) -> str:
    return (value or "").strip()[:2000]


def _load_yaml(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise CoreException(message=f"Certificate manifest is not a mapping: {path}")
    return data


def _write_text(path: str, text: str) -> None:
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)


def _write_bytes(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, path)


def _inspect_pkcs(data: bytes, password: str) -> tuple[str, datetime]:
    raw = password.encode("utf-8") if password else None
    try:
        key, cert, _chain = pkcs12.load_key_and_certificates(data, raw)
    except Exception as ex:
        raise CoreException(message="PKCS#12 file could not be opened with this password") from ex
    if key is None or cert is None:
        raise CoreException(message="PKCS#12 file must contain a certificate and a private key")
    return _subject(cert), _not_after(cert)


def _inspect_pem(cert_data: bytes, key_data: bytes) -> tuple[str, datetime]:
    try:
        cert = x509.load_pem_x509_certificate(cert_data)
    except Exception as ex:
        raise CoreException(message="Certificate file is not a PEM certificate") from ex
    try:
        key = load_pem_private_key(key_data, password=None)
    except TypeError as ex:
        raise CoreException(message="Private key is encrypted. Upload an unencrypted key") from ex
    except Exception as ex:
        raise CoreException(message="Key file is not an unencrypted PEM private key") from ex
    if _public_bytes(cert) != _public_bytes(key):
        raise CoreException(message="Certificate and private key do not match")
    return _subject(cert), _not_after(cert)


@bean
class CertManagerImpl(CertManager):
    config_service: ConfigService
    hc: HealthCheckUsecase

    def init(self, **kwargs):
        self._checked: set[str] = set()
        for slot in self.slots():
            _bound_ids.setdefault(slot.name, self._current_id(slot.name))
            self._attach(slot.name)

    def declare(self, name: str, kind: str, instruction: str = "") -> None:
        name = _check_name(name)
        kind = _check_kind(kind)
        instruction = (instruction or "").strip()
        folder = self._slot_dir(name)
        os.makedirs(folder, exist_ok=True)
        existing = self._slot_file(name)
        if existing is not None and existing.get("kind") != kind:
            raise CoreException(
                message=f"Certificate slot {name} is {existing.get('kind')}, not {kind}",
            )
        _write_text(
            os.path.join(folder, "slot.yaml"),
            yaml.safe_dump(
                {"name": name, "kind": kind, "instruction": instruction},
                sort_keys=False,
                allow_unicode=True,
            ),
        )
        _bound_ids.setdefault(name, self._current_id(name))
        self._attach(name)

    def slots(self) -> list[SlotInfo]:
        root = self._root()
        found: list[SlotInfo] = []
        if not os.path.isdir(root):
            return found
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name, "slot.yaml")
            if not os.path.isfile(path):
                continue
            data = _load_yaml(path)
            found.append(
                SlotInfo(
                    name=str(data.get("name") or name),
                    kind=str(data.get("kind") or ""),
                    instruction=str(data.get("instruction") or ""),
                )
            )
        return found

    def versions(self, name: str) -> list[CertVersion]:
        name = _check_name(name)
        current = self._current_id(name)
        folder = self._slot_dir(name)
        rows: list[CertVersion] = []
        if not os.path.isdir(folder):
            return rows
        for version_id in os.listdir(folder):
            manifest_path = os.path.join(folder, version_id, "manifest.yaml")
            if not os.path.isfile(manifest_path):
                continue
            data = _load_yaml(manifest_path)
            rows.append(self._version_from(name, version_id, data, current))
        rows.sort(key=lambda row: row.id, reverse=True)
        return rows

    def add_pkcs(self, name: str, filename: str, data: bytes, password: str, comment: str = "") -> CertVersion:
        slot = self._require(name, KIND_PKCS)
        if not data:
            raise CoreException(message="PKCS#12 file is empty")
        subject, not_after = _inspect_pkcs(data, password or "")
        version_id = self._new_id(slot.name)
        folder = os.path.join(self._slot_dir(slot.name), version_id)
        self._write_version(
            folder,
            {"cert.p12": data},
            self._manifest(
                version_id,
                slot,
                filename or "cert.p12",
                comment,
                subject,
                not_after,
                password=password or "",
            ),
        )
        self._autoselect(slot.name, version_id)
        return self._read_version(slot.name, version_id)

    def add_pem(
        self,
        name: str,
        cert_filename: str,
        cert_data: bytes,
        key_filename: str,
        key_data: bytes,
        comment: str = "",
    ) -> CertVersion:
        slot = self._require(name, KIND_PEM)
        if not cert_data or not key_data:
            raise CoreException(message="Certificate and key files are required")
        subject, not_after = _inspect_pem(cert_data, key_data)
        version_id = self._new_id(slot.name)
        folder = os.path.join(self._slot_dir(slot.name), version_id)
        self._write_version(
            folder,
            {"cert.pem": cert_data, "key.pem": key_data},
            self._manifest(
                version_id,
                slot,
                cert_filename or "cert.pem",
                comment,
                subject,
                not_after,
                key_filename=key_filename or "key.pem",
            ),
        )
        self._autoselect(slot.name, version_id)
        return self._read_version(slot.name, version_id)

    def set_current(self, name: str, version_id: str) -> None:
        name = _check_name(name)
        version_id = (version_id or "").strip()
        if not _VERSION.match(version_id):
            raise CoreException(message="Unknown certificate version")
        manifest_path = os.path.join(self._slot_dir(name), version_id, "manifest.yaml")
        if not os.path.isfile(manifest_path):
            raise CoreException(message="Unknown certificate version")
        _write_text(os.path.join(self._slot_dir(name), "current"), version_id + "\n")

    def current_pkcs(self, name: str) -> PkcsCert | None:
        slot = self._require(name, KIND_PKCS)
        version_id = self._current_id(slot.name)
        if not version_id:
            return None
        folder = os.path.join(self._slot_dir(slot.name), version_id)
        data = _load_yaml(os.path.join(folder, "manifest.yaml"))
        path = os.path.join(folder, "cert.p12")
        if not os.path.isfile(path):
            raise CoreException(message=f"Current PKCS#12 file is missing for {slot.name}")
        return PkcsCert(id=version_id, path=path, password=str(data.get("password") or ""))

    def current_pem(self, name: str) -> PemPair | None:
        slot = self._require(name, KIND_PEM)
        version_id = self._current_id(slot.name)
        if not version_id:
            return None
        folder = os.path.join(self._slot_dir(slot.name), version_id)
        cert_path = os.path.join(folder, "cert.pem")
        key_path = os.path.join(folder, "key.pem")
        if not os.path.isfile(cert_path) or not os.path.isfile(key_path):
            raise CoreException(message=f"Current certificate pair is missing for {slot.name}")
        return PemPair(id=version_id, cert_path=cert_path, key_path=key_path)

    def restart_required(self, name: str) -> bool:
        name = _check_name(name)
        if name not in _bound_ids:
            return False
        return _bound_ids[name] != self._current_id(name)

    def _require(self, name: str, kind: str) -> SlotInfo:
        name = _check_name(name)
        kind = _check_kind(kind)
        for slot in self.slots():
            if slot.name == name:
                if slot.kind != kind:
                    raise CoreException(message=f"Certificate slot {name} is {slot.kind}, not {kind}")
                return slot
        raise CoreException(message=f"Certificate slot {name} is not declared")

    def _root(self) -> str:
        return self.config_service.dir("certs")

    def _slot_dir(self, name: str) -> str:
        return os.path.join(self._root(), name)

    def _slot_file(self, name: str) -> dict | None:
        path = os.path.join(self._slot_dir(name), "slot.yaml")
        if not os.path.isfile(path):
            return None
        return _load_yaml(path)

    def _current_id(self, name: str) -> str | None:
        path = os.path.join(self._slot_dir(name), "current")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as handle:
            value = handle.read().strip()
        return value or None

    def _new_id(self, name: str) -> str:
        version_id = _stamp()
        while os.path.exists(os.path.join(self._slot_dir(name), version_id)):
            version_id = _stamp()
        return version_id

    def _manifest(
        self,
        version_id: str,
        slot: SlotInfo,
        filename: str,
        comment: str,
        subject: str,
        not_after: datetime,
        password: str | None = None,
        key_filename: str = "",
    ) -> dict:
        data = {
            "id": version_id,
            "slot": slot.name,
            "kind": slot.kind,
            "uploaded_at": _iso(_now()),
            "original_filename": os.path.basename(filename) or filename,
            "comment": _comment(comment),
            "subject": subject,
            "not_after": _iso(not_after),
        }
        if key_filename:
            data["key_filename"] = os.path.basename(key_filename) or key_filename
        if password is not None:
            data["password"] = password
        return data

    def _write_version(self, folder: str, files: dict[str, bytes], manifest: dict) -> None:
        staging = folder + ".tmp"
        os.makedirs(staging, exist_ok=True)
        try:
            for filename, data in files.items():
                _write_bytes(os.path.join(staging, filename), data)
            _write_text(
                os.path.join(staging, "manifest.yaml"),
                yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True),
            )
            os.replace(staging, folder)
        except Exception:
            if os.path.isdir(staging):
                for filename in os.listdir(staging):
                    try:
                        os.remove(os.path.join(staging, filename))
                    except OSError:
                        pass
                try:
                    os.rmdir(staging)
                except OSError:
                    pass
            raise

    def _autoselect(self, name: str, version_id: str) -> None:
        ids = [
            entry
            for entry in os.listdir(self._slot_dir(name))
            if os.path.isfile(os.path.join(self._slot_dir(name), entry, "manifest.yaml"))
        ]
        if len(ids) == 1:
            self.set_current(name, version_id)

    def _read_version(self, name: str, version_id: str) -> CertVersion:
        data = _load_yaml(os.path.join(self._slot_dir(name), version_id, "manifest.yaml"))
        return self._version_from(name, version_id, data, self._current_id(name))

    def _version_from(self, name: str, version_id: str, data: dict, current: str | None) -> CertVersion:
        return CertVersion(
            id=str(data.get("id") or version_id),
            slot=name,
            kind=str(data.get("kind") or ""),
            uploaded_at=str(data.get("uploaded_at") or ""),
            original_filename=str(data.get("original_filename") or ""),
            comment=str(data.get("comment") or ""),
            subject=str(data.get("subject") or ""),
            not_after=str(data.get("not_after") or ""),
            current=current == (data.get("id") or version_id),
            key_filename=str(data.get("key_filename") or ""),
        )

    def _attach(self, name: str) -> None:
        if name in self._checked:
            return
        self._checked.add(name)
        manager = self

        def check(slot_name=name):
            return manager._health(slot_name)

        check.__name__ = "cert_" + re.sub(r"[^0-9A-Za-z_]+", "_", name).strip("_")
        self.hc.get_health().add_check(check)

    def _health(self, name: str) -> tuple[bool, str]:
        try:
            return self._health_message(name)
        except BaseException as ex:
            text = getattr(ex, "message", None) or str(ex)
            return False, f"warning: Failed to check certificate {name}: {text}"

    def _health_message(self, name: str) -> tuple[bool, str]:
        slot = self._slot_file(name) or {}
        notes: list[str] = []
        version_id = self._current_id(name)
        if not version_id:
            notes.append(f"No current certificate for {name}.")
        else:
            try:
                not_after = self._expiry(name, version_id, str(slot.get("kind") or ""))
                left = not_after - _now()
                if left.days <= _EXPIRY_DAYS:
                    notes.append(
                        f"Certificate {name} ({version_id}) expires on {_iso(not_after)} "
                        f"({left.days} days left)."
                    )
            except CoreException as ex:
                notes.append(ex.message or str(ex))
        if self.restart_required(name):
            notes.append("Restart the service to apply the current certificate.")
        if not notes:
            return True, "ok"
        instruction = str(slot.get("instruction") or "").strip()
        if instruction:
            notes.append(instruction)
        return False, "warning: " + " ".join(notes)

    def _expiry(self, name: str, version_id: str, kind: str) -> datetime:
        folder = os.path.join(self._slot_dir(name), version_id)
        if kind == KIND_PKCS:
            path = os.path.join(folder, "cert.p12")
            manifest = _load_yaml(os.path.join(folder, "manifest.yaml"))
            with open(path, "rb") as handle:
                _subject_text, moment = _inspect_pkcs(handle.read(), str(manifest.get("password") or ""))
            return moment
        if kind == KIND_PEM:
            with open(os.path.join(folder, "cert.pem"), "rb") as handle:
                cert = x509.load_pem_x509_certificate(handle.read())
            return _not_after(cert)
        raise CoreException(message=f"Certificate slot {name} has an unknown kind")
