from pathlib import Path

import pytest

from super_adb.viewmodels.validation import (
    validate_apk_paths,
    validate_host_port,
    validate_install_options,
    validate_pairing_code,
    validate_pull_paths,
    validate_push_paths,
    validate_remote_path,
)


@pytest.mark.parametrize(
    "value",
    ["192.0.2.1:1", "127.0.0.1:37000", "255.255.255.255:65535"],
)
def test_validate_host_port_accepts_ipv4_and_valid_port(value: str) -> None:
    assert validate_host_port(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "example.com:37000",
        "2001:db8::1:37000",
        "256.0.0.1:37000",
        "192.0.2.1",
        "192.0.2.1:",
        "192.0.2.1:0",
        "192.0.2.1:65536",
        "192.0.2.1:port",
    ],
)
def test_validate_host_port_rejects_invalid_addresses(value: str) -> None:
    with pytest.raises(ValueError, match="IPv4|Port"):
        validate_host_port(value)


def test_validate_pairing_code_accepts_exactly_six_digits() -> None:
    assert validate_pairing_code("001234") == "001234"
    for value in ("12345", "1234567", "12a456", " 12345"):
        with pytest.raises(ValueError, match="6 digit"):
            validate_pairing_code(value)


def test_validate_remote_path_accepts_spaces_and_limit() -> None:
    path = "/" + "x" * 4095
    assert validate_remote_path("/sdcard/My Documents/app.apk") == "/sdcard/My Documents/app.apk"
    assert validate_remote_path(path) == path


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("relative/path", "diawali"),
        ("-remote", "diawali"),
        ("/path\x00name", "NUL"),
        ("/path\nname", "NUL"),
        ("/path\rname", "NUL"),
        ("/" + "x" * 4096, "4096"),
    ],
)
def test_validate_remote_path_rejects_invalid_values(value: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        validate_remote_path(value)


def test_validate_push_paths_requires_existing_absolute_file_or_directory(
    tmp_path: Path,
) -> None:
    file_path = tmp_path / "source.bin"
    file_path.write_text("data", encoding="utf-8")
    assert validate_push_paths(str(file_path), "/sdcard/source.bin") == (
        str(file_path),
        "/sdcard/source.bin",
    )
    assert validate_push_paths(str(tmp_path), "/sdcard/folder") == (
        str(tmp_path),
        "/sdcard/folder",
    )
    for path in ("relative.bin", "-source.bin", str(tmp_path / "missing.bin")):
        with pytest.raises(ValueError):
            validate_push_paths(path, "/sdcard/source.bin")


def test_validate_pull_paths_requires_existing_destination_folder(tmp_path: Path) -> None:
    file_path = tmp_path / "not-a-folder"
    file_path.write_text("data", encoding="utf-8")
    assert validate_pull_paths("/sdcard/app.apk", str(tmp_path)) == (
        "/sdcard/app.apk",
        str(tmp_path),
    )
    for path in ("relative-folder", "-folder", str(file_path), str(tmp_path / "missing")):
        with pytest.raises(ValueError):
            validate_pull_paths("/sdcard/app.apk", path)


def test_validate_apk_paths_requires_existing_absolute_apk_files(tmp_path: Path) -> None:
    apk = tmp_path / "base.apk"
    apk.write_text("apk", encoding="utf-8")
    upper_case_apk = tmp_path / "split.APK"
    upper_case_apk.write_text("apk", encoding="utf-8")
    paths = [str(apk), str(upper_case_apk)]
    assert validate_apk_paths(paths) == paths
    for invalid in (
        [],
        ["relative.apk"],
        ["-payload.apk"],
        [str(tmp_path / "missing.apk")],
        [str(tmp_path / "not-an-apk.txt")],
    ):
        with pytest.raises(ValueError):
            validate_apk_paths(invalid)


def test_validate_install_options_canonicalizes_order_and_rejects_duplicates() -> None:
    assert validate_install_options(["-t", "-r", "-g"]) == ["-r", "-g", "-t"]
    assert validate_install_options([]) == []
    with pytest.raises(ValueError, match="berulang"):
        validate_install_options(["-r", "-r"])
    with pytest.raises(ValueError, match="tidak didukung"):
        validate_install_options(["--user", "0"])
