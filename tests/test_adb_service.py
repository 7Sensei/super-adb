import io
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from super_adb.services.adb_service import SubprocessAdbService
from super_adb.services.cancel_token import CancelToken
from super_adb.services.errors import (
    AdbCancelledError,
    AdbError,
    AdbNotFoundError,
    AdbTimeoutError,
)


class FakeProcess:
    def __init__(self, output: str, returncode: int = 0) -> None:
        self.stdout = io.StringIO(output)
        self.returncode = returncode

    def __enter__(self) -> "FakeProcess":
        return self

    def __exit__(self, *args: object) -> None:
        self.stdout.close()

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode


class BlockingOutput:
    def __init__(self, process: "BlockingProcess") -> None:
        self.process = process

    def __iter__(self) -> "BlockingOutput":
        return self

    def __next__(self) -> str:
        self.process.finished.wait(timeout=3)
        raise StopIteration


class BlockingProcess:
    def __init__(self) -> None:
        self.finished = threading.Event()
        self.started = threading.Event()
        self.returncode: int | None = None
        self.stdout = BlockingOutput(self)
        self.calls: list[str] = []
        self.killed = False

    def __enter__(self) -> "BlockingProcess":
        self.started.set()
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.calls.append("terminate")

    def wait(self, timeout: float | None = None) -> int:
        if timeout is not None and not self.killed:
            raise subprocess.TimeoutExpired("adb", timeout)
        if not self.finished.wait(timeout=3):
            raise subprocess.TimeoutExpired("adb", timeout)
        return self.returncode or 0

    def kill(self) -> None:
        self.calls.append("kill")
        self.killed = True
        self.returncode = -9
        self.finished.set()


def execute_with_process_output(output: str, returncode: int) -> str:
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="adb"),
        patch(
            "super_adb.services.adb_service.subprocess.Popen",
            return_value=FakeProcess(output, returncode),
        ),
    ):
        return SubprocessAdbService().execute(["adb", "shell", "getprop"], lambda line: None)


def test_execute_finds_adb_streams_lines_and_returns_output() -> None:
    process = FakeProcess("List of devices attached\nserial-1\tdevice\n")
    lines: list[str] = []
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="C:/platform/adb.exe"),
        patch("super_adb.services.adb_service.subprocess.Popen", return_value=process) as popen,
    ):
        output = SubprocessAdbService().execute(["adb", "devices"], lines.append)

    assert output == "List of devices attached\nserial-1\tdevice"
    assert lines == ["List of devices attached", "serial-1\tdevice"]
    assert popen.call_args.args[0] == ["C:/platform/adb.exe", "devices"]
    assert popen.call_args.kwargs.get("shell", False) is False
    assert popen.call_args.kwargs["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_execute_reports_adb_not_found() -> None:
    with patch("super_adb.services.adb_service.shutil.which", return_value=None):
        with pytest.raises(AdbNotFoundError, match="ADB tidak ditemukan"):
            SubprocessAdbService().execute(["adb", "devices"], lambda line: None)


def test_execute_reports_device_offline() -> None:
    with pytest.raises(AdbError, match="offline"):
        execute_with_process_output("error: device offline", returncode=1)


def test_execute_reports_device_unauthorized() -> None:
    with pytest.raises(AdbError, match="diotorisasi"):
        execute_with_process_output("error: device unauthorized", returncode=1)


def test_execute_reports_nonzero_returncode() -> None:
    with pytest.raises(AdbError, match="kode 2"):
        execute_with_process_output("unknown command", returncode=2)


def test_execute_rejects_non_list_command() -> None:
    with pytest.raises(AdbError, match="list"):
        SubprocessAdbService().execute("adb devices", lambda line: None)  # type: ignore[arg-type]


def test_close_terminates_active_process_and_kills_after_timeout() -> None:
    process = BlockingProcess()
    service = SubprocessAdbService()
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="adb"),
        patch("super_adb.services.adb_service.subprocess.Popen", return_value=process),
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        command = executor.submit(service.execute, ["adb", "logcat"], lambda line: None)
        assert process.started.wait(timeout=2)

        service.close()

        with pytest.raises(AdbError, match="kode -9"):
            command.result(timeout=2)

    assert process.calls == ["terminate", "kill"]


@pytest.mark.parametrize(
    "command",
    [["adb", "devices"], ["adb", "connect", "192.0.2.1:5555"]],
    ids=["list-devices", "wireless-connect"],
)
def test_hanging_command_timeout_terminates_and_kills_process(command: list[str]) -> None:
    process = BlockingProcess()
    service = SubprocessAdbService(command_timeout=0.01)
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="adb"),
        patch("super_adb.services.adb_service.subprocess.Popen", return_value=process),
    ):
        with pytest.raises(AdbTimeoutError, match="melewati batas waktu 0.01 detik"):
            service.execute(command, lambda line: None)

    assert process.calls == ["terminate", "kill"]


def test_service_methods_build_expected_global_and_device_commands() -> None:
    service = SubprocessAdbService()
    token = CancelToken()
    with patch.object(service, "execute", return_value="ok") as execute:
        service.pair("192.0.2.1:37000", "123456", lambda line: None)
        assert execute.call_args.args[0] == [
            "adb",
            "pair",
            "192.0.2.1:37000",
            "123456",
        ]
        assert execute.call_args.kwargs["timeout"] == 30.0

        service.push("serial-1", "C:\\files\\a.bin", "/sdcard/a.bin", lambda line: None, token)
        assert execute.call_args.args[0] == [
            "adb",
            "-s",
            "serial-1",
            "push",
            "C:\\files\\a.bin",
            "/sdcard/a.bin",
        ]
        assert execute.call_args.kwargs["cancel_token"] is token

        service.pull("serial-1", "/sdcard/a.bin", "C:\\files\\a.bin", lambda line: None, token)
        assert execute.call_args.args[0] == [
            "adb",
            "-s",
            "serial-1",
            "pull",
            "/sdcard/a.bin",
            "C:\\files\\a.bin",
        ]
        service.install(
            "serial-1",
            ["base.apk", "split.apk"],
            ["-r", "-g"],
            lambda line: None,
            token,
        )
        assert execute.call_args.args[0] == [
            "adb",
            "-s",
            "serial-1",
            "install-multiple",
            "-r",
            "-g",
            "base.apk",
            "split.apk",
        ]
        service.install("serial-1", ["base.apk"], ["-d"], lambda line: None, token)
        assert execute.call_args.args[0] == [
            "adb",
            "-s",
            "serial-1",
            "install",
            "-d",
            "base.apk",
        ]
        service.kill_server(lambda line: None)
        assert execute.call_args.args[0] == ["adb", "kill-server"]
        service.start_server(lambda line: None)
        assert execute.call_args.args[0] == ["adb", "start-server"]
        assert execute.call_args.kwargs["timeout"] == 15.0
        service.version(lambda line: None)
        assert execute.call_args.args[0] == ["adb", "version"]


def test_server_status_returns_clear_message_when_adb_does_not_support_it() -> None:
    service = SubprocessAdbService()
    lines: list[str] = []
    with patch.object(
        service,
        "execute",
        side_effect=AdbError("Perintah ADB gagal (kode 1): adb: unknown command server-status"),
    ):
        output = service.server_status(lines.append)

    assert output == "adb Anda belum mendukung server-status"
    assert lines == [output]


def test_pair_timeout_redacts_code_and_stops_its_process() -> None:
    process = BlockingProcess()
    service = SubprocessAdbService()
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="adb"),
        patch("super_adb.services.adb_service.subprocess.Popen", return_value=process),
        patch("super_adb.services.adb_service.time.monotonic", side_effect=[0.0, 31.0]),
    ):
        with pytest.raises(AdbTimeoutError, match="30 detik") as error:
            service.pair("192.0.2.1:37000", "123456", lambda line: None)

    assert "123456" not in str(error.value)
    assert "******" in str(error.value)
    assert process.calls == ["terminate", "kill"]


def test_cancellation_stops_only_the_process_with_its_token() -> None:
    cancelled_process = BlockingProcess()
    completed_process = FakeProcess("transfer complete\n")
    service = SubprocessAdbService()
    cancel_token = CancelToken()
    other_token = CancelToken()
    with (
        patch("super_adb.services.adb_service.shutil.which", return_value="adb"),
        patch(
            "super_adb.services.adb_service.subprocess.Popen",
            side_effect=[cancelled_process, completed_process],
        ),
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        cancelled = executor.submit(
            service.push,
            "serial-1",
            "local",
            "/remote",
            lambda line: None,
            cancel_token,
        )
        assert cancelled_process.started.wait(timeout=2)
        completed = executor.submit(
            service.pull,
            "serial-2",
            "/remote",
            "local",
            lambda line: None,
            other_token,
        )
        assert completed.result(timeout=2) == "transfer complete"
        cancel_token.cancel()
        with pytest.raises(AdbCancelledError, match="dibatalkan"):
            cancelled.result(timeout=2)

    assert cancelled_process.calls == ["terminate", "kill"]
    assert completed_process.returncode == 0
