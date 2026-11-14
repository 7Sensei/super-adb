from __future__ import annotations

import ipaddress
import re
from pathlib import Path

_INSTALL_OPTIONS = ("-r", "-d", "-g", "-t")


def validate_host_port(value: str) -> str:
    host, separator, port_text = value.rpartition(":")
    if not separator or not port_text.isascii() or not port_text.isdecimal():
        raise ValueError("Alamat harus menggunakan format IPv4:port.")
    try:
        ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError as error:
        raise ValueError("Alamat harus menggunakan format IPv4:port.") from error
    port = int(port_text)
    if not 1 <= port <= 65535:
        raise ValueError("Port harus berada di antara 1 dan 65535.")
    return value


def validate_pairing_code(value: str) -> str:
    if re.fullmatch(r"[0-9]{6}", value) is None:
        raise ValueError("Kode pairing harus terdiri dari tepat 6 digit.")
    return value


def validate_remote_path(value: str) -> str:
    if value.startswith("-"):
        raise ValueError("Path HP tidak boleh diawali dengan '-'.")
    if not value.startswith("/"):
        raise ValueError("Path HP harus diawali dengan '/'.")
    if "\0" in value or "\n" in value or "\r" in value:
        raise ValueError("Path HP tidak boleh berisi NUL atau baris baru.")
    if len(value) > 4096:
        raise ValueError("Path HP maksimal 4096 karakter.")
    return value


def validate_push_paths(local: str, remote: str) -> tuple[str, str]:
    validate_local_path(local, "Path lokal")
    validate_remote_path(remote)
    path = Path(local)
    if not path.is_file() and not path.is_dir():
        raise ValueError("Path lokal harus berupa berkas atau folder yang ada.")
    return local, remote


def validate_pull_paths(remote: str, local: str) -> tuple[str, str]:
    validate_remote_path(remote)
    validate_local_path(local, "Folder tujuan")
    if not Path(local).is_dir():
        raise ValueError("Folder tujuan harus berupa folder yang ada.")
    return remote, local


def validate_apk_paths(paths: list[str]) -> list[str]:
    if not paths:
        raise ValueError("Pilih minimal satu berkas APK.")
    for path in paths:
        validate_local_path(path, "Path APK")
        apk = Path(path)
        if not apk.is_file():
            raise ValueError(f"Path APK tidak ditemukan atau bukan berkas: {path}")
        if apk.suffix.lower() != ".apk":
            raise ValueError(f"Berkas harus berekstensi .apk: {path}")
    return paths


def validate_install_options(options: list[str]) -> list[str]:
    if len(options) != len(set(options)):
        raise ValueError("Opsi install tidak boleh berulang.")
    invalid = [option for option in options if option not in _INSTALL_OPTIONS]
    if invalid:
        raise ValueError(f"Opsi install tidak didukung: {', '.join(invalid)}.")
    selected = set(options)
    return [option for option in _INSTALL_OPTIONS if option in selected]


def validate_local_path(value: str, label: str) -> str:
    if not value:
        raise ValueError(f"{label} wajib diisi.")
    if value.startswith("-"):
        raise ValueError(f"{label} tidak boleh diawali dengan '-'.")
    if not Path(value).is_absolute():
        raise ValueError(f"{label} harus berupa path absolut.")
    return value
