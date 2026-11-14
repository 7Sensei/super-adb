import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from super_adb.models.device import Device
from super_adb.models.device_info import DeviceInfo
from super_adb.models.log_entry import LogEntry
from super_adb.services.cancel_token import CancelToken
from super_adb.services.errors import AdbCancelledError, AdbNotFoundError
from super_adb.viewmodels.base import Observable, Signal
from super_adb.viewmodels.main_viewmodel import MainViewModel


class FakeAdb:
    def __init__(
        self,
        output: str = "",
        error: Exception | None = None,
        device_info: DeviceInfo | None = None,
    ) -> None:
        self.output = output
        self.error = error
        self.commands: list[list[str]] = []
        self.special_calls: list[tuple[str, tuple[object, ...]]] = []
        self.closed = False
        self.block_cancellable = False
        self.operation_started = threading.Event()

        self.info = device_info or DeviceInfo(serial="serial-1", state="device")

    def close(self) -> None:
        self.closed = True

    def execute(
        self,
        command: list[str],
        on_line: Callable[[str], None],
        timeout: float | None = None,
    ) -> str:
        self.commands.append(command)
        if self.error is not None:
            raise self.error
        for line in self.output.splitlines():
            on_line(line)
        return self.output

    def get_device_info(self, serial: str) -> DeviceInfo:
        return DeviceInfo(
            serial=serial,
            state=self.info.state,
            brand=self.info.brand,
            model=self.info.model,
            product_name=self.info.product_name,
            android_version=self.info.android_version,
            api_level=self.info.api_level,
            chipset=self.info.chipset,
            cpu_abi=self.info.cpu_abi,
            screen_w=self.info.screen_w,
            screen_h=self.info.screen_h,
            density=self.info.density,
            ram_gb=self.info.ram_gb,
            battery_level=self.info.battery_level,
            charging=self.info.charging,
        )

    def _special_operation(
        self,
        name: str,
        arguments: tuple[object, ...],
        on_line: Callable[[str], None],
        cancel_token: CancelToken | None = None,
    ) -> str:
        self.special_calls.append((name, arguments))
        if cancel_token is not None and self.block_cancellable:
            self.operation_started.set()
            while not cancel_token.cancelled:
                threading.Event().wait(0.01)
        if cancel_token is not None and cancel_token.cancelled:
            raise AdbCancelledError("Operasi ADB dibatalkan.")
        if self.error is not None:
            raise self.error
        on_line(str(arguments[-1]) if name == "pair" else f"{name} complete")
        return "ok"

    def pair(self, host_port: str, code: str, on_line: Callable[[str], None]) -> str:
        return self._special_operation("pair", (host_port, code), on_line)

    def push(
        self,
        serial: str,
        local: str,
        remote: str,
        on_line: Callable[[str], None],
        cancel_token: CancelToken,
    ) -> str:
        return self._special_operation(
            "push", (serial, local, remote), on_line, cancel_token
        )

    def pull(
        self,
        serial: str,
        remote: str,
        local: str,
        on_line: Callable[[str], None],
        cancel_token: CancelToken,
    ) -> str:
        return self._special_operation(
            "pull", (serial, remote, local), on_line, cancel_token
        )

    def install(
        self,
        serial: str,
        apks: list[str],
        options: list[str],
        on_line: Callable[[str], None],
        cancel_token: CancelToken,
    ) -> str:
        return self._special_operation(
            "install", (serial, tuple(apks), tuple(options)), on_line, cancel_token
        )

    def kill_server(self, on_line: Callable[[str], None]) -> str:
        return self._special_operation("kill-server", (), on_line)

    def start_server(self, on_line: Callable[[str], None]) -> str:
        return self._special_operation("start-server", (), on_line)

    def version(self, on_line: Callable[[str], None]) -> str:
        return self._special_operation("version", (), on_line)

    def server_status(self, on_line: Callable[[str], None]) -> str:
        return self._special_operation("server-status", (), on_line)


class ImmediateDispatcher:
    def post(self, callback: Callable[[], None]) -> None:
        callback()


class SyncExecutor(ThreadPoolExecutor):
    def __init__(self) -> None:
        super().__init__(max_workers=1)

    def submit(self, fn, /, *args, **kwargs) -> Future:
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)
        return future


class QueuedExecutor:
    def __init__(self) -> None:
        self.tasks: list[tuple[Future, Callable, tuple, dict]] = []

    def submit(self, fn: Callable, /, *args, **kwargs) -> Future:
        future = Future()
        self.tasks.append((future, fn, args, kwargs))
        return future

    def run_next(self) -> None:
        future, fn, args, kwargs = self.tasks.pop(0)
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)

    def run_all(self) -> None:
        while self.tasks:
            self.run_next()


def make_viewmodel(service: FakeAdb) -> MainViewModel:
    return MainViewModel(service, ImmediateDispatcher(), SyncExecutor())


def test_check_devices_updates_device_state_and_streams_log() -> None:
    service = FakeAdb(
        "List of devices attached\nserial-1\tdevice\nserial-2\toffline\nserial-3\tunauthorized"
    )
    viewmodel = make_viewmodel(service)
    lines: list[str] = []
    viewmodel.log.connect(lines.append)

    viewmodel.check_devices()

    assert service.commands == [["adb", "devices", "-l"]]
    assert viewmodel.devices.value == [
        Device("serial-1", "device"),
        Device("serial-2", "offline"),
        Device("serial-3", "unauthorized"),
    ]
    assert "serial-2\toffline" in lines
    assert viewmodel.is_busy.value is False
    assert viewmodel.status.value == "Selesai"


def test_missing_adb_is_reported_in_state_and_log() -> None:
    viewmodel = make_viewmodel(FakeAdb(error=AdbNotFoundError("ADB tidak ditemukan.")))
    viewmodel._update_devices([Device("serial-1", "device")])
    viewmodel.select_device("serial-1")
    lines: list[str] = []
    viewmodel.log.connect(lines.append)

    viewmodel.show_battery_status()

    assert viewmodel.status.value == "ADB tidak ditemukan."
    assert "Error: ADB tidak ditemukan." in lines
    assert viewmodel.is_busy.value is False


def test_existing_actions_dispatch_their_original_adb_commands() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    viewmodel = make_viewmodel(service)
    viewmodel.check_devices()
    service.commands.clear()
    actions = [
        viewmodel.check_devices,
        viewmodel.show_basic_info,
        viewmodel.check_hardware,
        viewmodel.show_battery_status,
        viewmodel.reboot_device,
        viewmodel.list_apps,
        lambda: viewmodel.install_apk("app.apk"),
        lambda: viewmodel.uninstall_app("com.example.app"),
        viewmodel.enable_tcpip,
        lambda: viewmodel.connect_wireless("192.168.1.2"),
        viewmodel.disconnect_devices,
    ]

    for action in actions:
        action()

    assert [command[:3] for command in service.commands] == [
        ["adb", "devices", "-l"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "-s", "serial-1"],
        ["adb", "connect", "192.168.1.2"],
        ["adb", "disconnect"],
    ]
    assert [command[:2] for command in service.commands] == [
        ["adb", "devices"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "-s"],
        ["adb", "connect"],
        ["adb", "disconnect"],
    ]
    assert service.commands[6] == ["adb", "-s", "serial-1", "install", "app.apk"]
    assert service.commands[7] == [
        "adb",
        "-s",
        "serial-1",
        "uninstall",
        "com.example.app",
    ]
    assert service.commands[9] == ["adb", "connect", "192.168.1.2"]
    assert service.commands[2][4].startswith("echo '=== PLATFORM & OS ===';")
    assert "cat /proc/meminfo" in service.commands[2][4]


def test_uninstall_can_keep_application_data() -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    viewmodel._update_devices([Device("serial-1", "device")])

    viewmodel.uninstall_app("com.example.app", keep_data=True)

    assert service.commands[-1] == [
        "adb",
        "-s",
        "serial-1",
        "uninstall",
        "-k",
        "com.example.app",
    ]


def test_observable_notifies_only_when_value_changes_and_unsubscribes() -> None:
    observable = Observable(1)
    observed: list[int] = []
    unsubscribe = observable.subscribe(observed.append)

    observable.value = 1
    observable.value = 2
    unsubscribe()
    observable.value = 3

    assert observed == [2]


def test_signal_emits_event_without_state() -> None:
    signal: Signal[str] = Signal()
    observed: list[str] = []
    signal.connect(observed.append)

    signal.emit("new log line")

    assert observed == ["new log line"]


def test_close_shuts_down_owned_executor_without_waiting() -> None:
    executor = Mock()
    service = FakeAdb()
    with patch("super_adb.viewmodels.main_viewmodel.ThreadPoolExecutor", return_value=executor):
        viewmodel = MainViewModel(service, ImmediateDispatcher())

    viewmodel.close()

    executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    assert service.closed


def test_reset_adb_restarts_server_and_polls_devices() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    viewmodel = make_viewmodel(service)
    lifecycle_events: list[str] = []
    viewmodel.lifecycle_event.connect(lifecycle_events.append)

    viewmodel.reset_adb()

    assert service.commands == [
        ["adb", "kill-server"],
        ["adb", "start-server"],
        ["adb", "devices"],
    ]
    assert lifecycle_events == ["reset"]
    assert viewmodel.selected_serial.value == "serial-1"
    assert viewmodel.is_busy.value is False
    assert viewmodel.status.value == "Selesai"


def test_reset_adb_is_rejected_while_another_operation_is_running() -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    lifecycle_events: list[str] = []
    viewmodel.lifecycle_event.connect(lifecycle_events.append)
    viewmodel.is_busy.value = True

    viewmodel.reset_adb()

    assert service.commands == []
    assert lifecycle_events == []
    assert viewmodel.is_busy.value is True
    assert viewmodel.status.value == (
        "Reset ADB tidak dapat dilakukan saat operasi lain sedang berjalan."
    )


def test_reboot_emits_lifecycle_event_before_running_command() -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    lifecycle_events: list[str] = []
    viewmodel.lifecycle_event.connect(lifecycle_events.append)
    viewmodel._update_devices([Device("serial-1", "device")])
    viewmodel.select_device("serial-1")

    viewmodel.reboot_device()

    assert lifecycle_events == ["reboot"]
    assert service.commands[-1] == ["adb", "-s", "serial-1", "reboot"]


@pytest.mark.parametrize(
    ("method_name", "argument", "label"),
    [
        ("install_apk", "-payload.apk", "Path APK"),
        ("uninstall_app", "-k", "Package name"),
        ("connect_wireless", "-192.0.2.1", "IP"),
    ],
)
def test_rejects_dialog_arguments_that_start_with_a_dash(
    method_name: str, argument: str, label: str
) -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    lines: list[str] = []
    viewmodel.log.connect(lines.append)

    getattr(viewmodel, method_name)(argument)

    assert service.commands == []
    assert viewmodel.status.value == f"{label} tidak boleh diawali dengan '-'."
    assert lines == [f"{label} tidak boleh diawali dengan '-'."]


def test_auto_selects_one_online_device_and_updates_command_availability() -> None:
    viewmodel = make_viewmodel(FakeAdb())

    viewmodel._update_devices([Device("online-1", "device"), Device("offline-1", "offline")])

    assert viewmodel.selected_serial.value == "online-1"
    assert viewmodel.can_run_device_commands.value is True
    viewmodel.select_device("offline-1")
    assert viewmodel.selected_serial.value == "offline-1"
    assert viewmodel.can_run_device_commands.value is False


def test_poll_devices_is_silent_and_does_not_overlap() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    executor = QueuedExecutor()
    viewmodel = MainViewModel(service, ImmediateDispatcher(), executor)
    logs: list[object] = []
    changes: list[list[Device]] = []
    viewmodel.log_line.connect(logs.append)
    viewmodel.devices.subscribe(changes.append)

    viewmodel.poll_devices()
    viewmodel.poll_devices()

    assert len(executor.tasks) == 1
    assert viewmodel.is_busy.value is False
    assert viewmodel.status.value == "Siap"
    assert logs == []
    executor.run_all()
    assert len(changes) == 1
    assert viewmodel.selected_serial.value == "serial-1"

    viewmodel.poll_devices()
    executor.run_all()
    assert len(changes) == 1
    assert logs == []


def test_log_line_emits_typed_log_entries() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    viewmodel = make_viewmodel(service)
    entries = []
    viewmodel.log_line.connect(entries.append)

    viewmodel.check_devices()

    assert any(entry.kind == "command" for entry in entries)
    assert any(entry.kind == "output" for entry in entries)
    assert all(entry.kind in {"command", "output", "error", "info"} for entry in entries)


def test_devices_long_output_parses_known_attributes_and_states() -> None:
    output = """\
* daemon started successfully
List of devices attached
serial-1 device product:panther model:Pixel_7_Pro transport_id:4
serial-2 offline product:unknown model:Test_Device transport_id:5 extra:ignored
serial-3 unauthorized
serial-4 no permissions (user is not in the plugdev group)
serial-5 device
malformed-row

"""

    devices = MainViewModel._parse_devices(output)

    assert devices == [
        Device("serial-1", "device", "Pixel 7 Pro", "panther", 4),
        Device("serial-2", "offline", "Test Device", "unknown", 5),
        Device("serial-3", "unauthorized"),
        Device("serial-4", "no permissions"),
        Device("serial-5", "device"),
    ]


def test_pair_masks_code_in_command_and_output_logs() -> None:
    viewmodel = make_viewmodel(FakeAdb())
    entries: list[LogEntry] = []
    viewmodel.log_line.connect(entries.append)

    viewmodel.pair("192.0.2.1:37000", "123456")

    texts = [entry.text for entry in entries]
    assert "123456" not in "\n".join(texts)
    assert "> Menjalankan: adb pair 192.0.2.1:37000 ******" in texts
    assert any(
        entry.text.startswith("Pairing berhasil. Sambungkan lewat Connect memakai IP:port")
        and entry.kind == "info"
        for entry in entries
    )
    assert viewmodel.can_cancel.value is False


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("pair", ("invalid:port", "123456")),
        ("pair", ("192.0.2.1:37000", "wrong")),
        ("push", ("relative.bin", "/sdcard/file")),
        ("push", ("C:\\file.bin", "relative")),
        ("pull", ("/sdcard/file", "relative-folder")),
        ("install_apks", ([], [])),
        ("install_apks", (["relative.apk"], [])),
    ],
)
def test_invalid_operation_input_is_logged_without_calling_adb(
    method: str, args: tuple[object, ...]
) -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    entries: list[LogEntry] = []
    viewmodel.log_line.connect(entries.append)

    getattr(viewmodel, method)(*args)

    assert service.special_calls == []
    assert entries[-1].kind == "error"


def test_install_rejects_untrusted_or_duplicate_options_without_calling_adb(
    tmp_path: Path,
) -> None:
    apk = tmp_path / "app.apk"
    apk.write_text("apk", encoding="utf-8")
    service = FakeAdb()
    viewmodel = make_viewmodel(service)
    for options in (["--user"], ["-r", "-r"]):
        entries: list[LogEntry] = []
        viewmodel.log_line.connect(entries.append)

        viewmodel.install_apks([str(apk)], options)

        assert service.special_calls == []
        assert entries[-1].kind == "error"


def test_push_pull_and_multi_apk_install_use_selected_device_and_fixed_options(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.bin"
    source.write_text("data", encoding="utf-8")
    base_apk = tmp_path / "base.apk"
    split_apk = tmp_path / "split.apk"
    base_apk.write_text("base", encoding="utf-8")
    split_apk.write_text("split", encoding="utf-8")
    service = FakeAdb(output="serial-1\tdevice")
    viewmodel = make_viewmodel(service)
    viewmodel._update_devices([Device("serial-1", "device")])

    viewmodel.push(str(source), "/sdcard/source.bin")
    viewmodel.pull("/sdcard/source.bin", str(tmp_path))
    viewmodel.install_apks([str(base_apk), str(split_apk)], ["-t", "-r", "-g"])

    assert service.special_calls == [
        ("push", ("serial-1", str(source), "/sdcard/source.bin")),
        ("pull", ("serial-1", "/sdcard/source.bin", str(tmp_path))),
        (
            "install",
            ("serial-1", (str(base_apk), str(split_apk)), ("-r", "-g", "-t")),
        ),
    ]


def test_cancel_operation_logs_info_and_clears_busy_state(tmp_path: Path) -> None:
    source = tmp_path / "source.bin"
    source.write_text("data", encoding="utf-8")
    service = FakeAdb()
    service.block_cancellable = True
    executor = ThreadPoolExecutor(max_workers=1)
    viewmodel = MainViewModel(service, ImmediateDispatcher(), executor)
    viewmodel._update_devices([Device("serial-1", "device")])
    entries: list[LogEntry] = []
    viewmodel.log_line.connect(entries.append)
    finished = threading.Event()
    viewmodel.is_busy.subscribe(lambda busy: finished.set() if not busy else None)

    viewmodel.push(str(source), "/sdcard/source.bin")

    assert service.operation_started.wait(timeout=2)
    assert viewmodel.can_cancel.value is True
    token = viewmodel._active_cancel_token
    assert token is not None
    viewmodel.cancel_operation()
    assert token.cancelled is True
    assert finished.wait(timeout=2)

    assert viewmodel.is_busy.value is False
    assert viewmodel.can_cancel.value is False
    assert any(entry.text == "Dibatalkan" and entry.kind == "info" for entry in entries)
    viewmodel.close()


def test_reset_adb_is_rejected_while_busy() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    executor = QueuedExecutor()
    viewmodel = MainViewModel(service, ImmediateDispatcher(), executor)
    viewmodel._update_devices([Device("serial-1", "device")])
    viewmodel.show_battery_status()

    viewmodel.reset_adb()

    assert viewmodel.is_busy.value is True
    assert service.special_calls == []
    assert viewmodel.status.value == "ADB sedang menjalankan operasi lain."


def test_reset_adb_restarts_server_then_polls_devices() -> None:
    service = FakeAdb(output="serial-1\tdevice")
    viewmodel = make_viewmodel(service)

    viewmodel.reset_adb()

    assert service.special_calls == [
        ("kill-server", ()),
        ("start-server", ()),
    ]
    assert ["adb", "devices", "-l"] in service.commands


def test_adb_diagnostics_call_version_and_server_status() -> None:
    service = FakeAdb()
    viewmodel = make_viewmodel(service)

    viewmodel.show_adb_diagnostics()

    assert service.special_calls == [
        ("version", ()),
        ("server-status", ()),
    ]
