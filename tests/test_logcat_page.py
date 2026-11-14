from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication, QMessageBox

from super_adb.models.logcat_entry import LogcatEntry
from super_adb.ui.pages.logcat import LogcatPage, LogcatTableModel
from super_adb.ui.theme.manager import ThemeManager
from super_adb.viewmodels.base import Observable, Signal


class ImmediateDispatcher:
    def post(self, callback) -> None:
        callback()


class DummyLogcatViewModel:
    def __init__(self) -> None:
        self.running = Observable(False)
        self.paused = Observable(False)
        self.total_count = Observable(0)
        self.visible_count = Observable(0)
        self.status = Observable("Siap")
        self.min_level = Observable("V")
        self.tag_query = Observable("")
        self.text_query = Observable("")
        self.batch_appended: Signal[list[LogcatEntry]] = Signal()
        self.reset: Signal[None] = Signal()
        self.command_log: Signal[str] = Signal()

        self.start_called = False
        self.stop_called = False
        self.clear_view_called = False
        self.clear_device_buffer_called = False
        self.dump_recent_called: list[int] = []
        self.export_calls: list[tuple[str, bool]] = []
        self._visible: list[LogcatEntry] = []

    def start(self) -> None:
        self.start_called = True
        self.running.value = True

    def stop(self) -> None:
        self.stop_called = True
        self.running.value = False

    def toggle_pause(self) -> None:
        self.paused.value = not self.paused.value

    def clear_view(self) -> None:
        self.clear_view_called = True
        self._visible.clear()
        self.total_count.value = 0
        self.visible_count.value = 0
        self.reset.emit(None)

    def clear_device_buffer(self) -> None:
        self.clear_device_buffer_called = True

    def dump_recent(self, count: int) -> None:
        self.dump_recent_called.append(count)

    def set_min_level(self, level: str) -> None:
        self.min_level.value = level

    def set_tag_query(self, query: str) -> None:
        self.tag_query.value = query

    def set_text_query(self, query: str) -> None:
        self.text_query.value = query

    def snapshot_visible(self) -> list[LogcatEntry]:
        return list(self._visible)

    def export_visible(self, path: str | Path, overwrite: bool = False) -> bool:
        self.export_calls.append((str(path), overwrite))
        return True


def make_sample_entry(
    seq: int = 1,
    level: str = "I",
    tag: str = "TestTag",
    message: str = "Sample message",
) -> LogcatEntry:
    return LogcatEntry(
        seq=seq,
        time="11-14 10:20:30.123",
        pid=1234,
        tid=5678,
        level=level,  # type: ignore[arg-type]
        tag=tag,
        message=message,
        raw=f"11-14 10:20:30.123  1234  5678 {level} {tag}: {message}",
    )


@pytest.fixture
def theme_manager(qapp: QApplication) -> ThemeManager:
    return ThemeManager(qapp, "Segoe UI")


def test_logcat_table_model_columns_and_color_roles(theme_manager: ThemeManager) -> None:
    tokens = theme_manager.tokens
    model = LogcatTableModel(tokens)
    assert model.columnCount() == 5
    assert [model.headerData(i, Qt.Orientation.Horizontal) for i in range(5)] == [
        "Waktu", "PID", "Level", "Tag", "Pesan",
    ]

    entries = [
        make_sample_entry(1, "V", "TagV", "Verbose msg"),
        make_sample_entry(2, "D", "TagD", "Debug msg"),
        make_sample_entry(3, "I", "TagI", "Info msg"),
        make_sample_entry(4, "W", "TagW", "Warning msg"),
        make_sample_entry(5, "E", "TagE", "Error msg"),
        make_sample_entry(6, "F", "TagF", "Fatal msg"),
    ]
    model.reset_entries(entries)
    assert model.rowCount() == 6

    # Verify column text
    assert model.data(model.index(0, 0)) == "11-14 10:20:30.123"
    assert model.data(model.index(0, 1)) == "1234"
    assert model.data(model.index(0, 2)) == "V"
    assert model.data(model.index(0, 3)) == "TagV"
    assert model.data(model.index(0, 4)) == "Verbose msg"

    # Verify colors
    assert model.data(model.index(0, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.muted)
    assert model.data(model.index(1, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.muted)
    assert model.data(model.index(2, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.text)
    assert model.data(model.index(3, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.warning)
    assert model.data(model.index(4, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.danger)
    assert model.data(model.index(5, 2), Qt.ItemDataRole.ForegroundRole) == QColor(tokens.danger)

    # Verify Fatal level font is bold
    fatal_font = model.data(model.index(5, 2), Qt.ItemDataRole.FontRole)
    assert isinstance(fatal_font, QFont)
    assert fatal_font.bold() is True

    # Info level font is None (regular)
    assert model.data(model.index(2, 2), Qt.ItemDataRole.FontRole) is None


def test_logcat_page_buttons_disabled_without_device(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(False)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    # Without device: device action buttons are disabled with exact tooltip
    expected_tooltip = "Pilih perangkat ADB berstatus device terlebih dahulu."
    assert not page.start_stop_button.isEnabled()
    assert page.start_stop_button.toolTip() == expected_tooltip
    assert not page.clear_device_buffer_button.isEnabled()
    assert page.clear_device_buffer_button.toolTip() == expected_tooltip
    assert not page.dump_button.isEnabled()
    assert page.dump_button.toolTip() == expected_tooltip

    # When device connects and is ready
    can_run.value = True
    assert page.start_stop_button.isEnabled()
    assert page.clear_device_buffer_button.isEnabled()
    assert page.dump_button.isEnabled()
    assert page.start_stop_button.toolTip() != expected_tooltip


def test_logcat_page_start_stop_toggle_and_pause_resume(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    # Initially stopped
    assert page.start_stop_button.text() == "Mulai"
    assert page.start_stop_button.property("variant") == "primary"
    assert not page.pause_resume_button.isEnabled()

    # Click Mulai -> calls vm.start()
    qtbot.mouseClick(page.start_stop_button, Qt.MouseButton.LeftButton)
    assert vm.start_called is True
    assert page.start_stop_button.text() == "Berhenti"
    assert page.start_stop_button.property("variant") == "danger"
    assert page.pause_resume_button.isEnabled()

    # Pause / Resume toggle
    assert page.pause_resume_button.text() == "Jeda"
    qtbot.mouseClick(page.pause_resume_button, Qt.MouseButton.LeftButton)
    assert vm.paused.value is True
    assert page.pause_resume_button.text() == "Lanjut"

    qtbot.mouseClick(page.pause_resume_button, Qt.MouseButton.LeftButton)
    assert vm.paused.value is False
    assert page.pause_resume_button.text() == "Jeda"

    # Click Berhenti -> calls vm.stop()
    qtbot.mouseClick(page.start_stop_button, Qt.MouseButton.LeftButton)
    assert vm.stop_called is True
    assert page.start_stop_button.text() == "Mulai"
    assert page.start_stop_button.property("variant") == "primary"


def test_logcat_page_filter_debounce_250ms(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    # Level combo is immediate
    page.level_combo.setCurrentText("W")
    assert vm.min_level.value == "W"

    # Tag input debounce
    page.tag_input.setText("ActivityManager")
    # Immediately after typing, VM query is still empty due to 250ms debounce
    assert vm.tag_query.value == ""
    # Wait for debounce timer to fire
    qtbot.waitUntil(lambda: vm.tag_query.value == "ActivityManager", timeout=500)

    # Search input debounce
    page.search_input.setText("NullPointer")
    assert vm.text_query.value == ""
    qtbot.waitUntil(lambda: vm.text_query.value == "NullPointer", timeout=500)


def test_logcat_page_batch_flushing_and_auto_scroll(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)
    page.show()

    # Append batch via signal
    entries = [make_sample_entry(i, "I", "Tag", f"Msg {i}") for i in range(1, 11)]
    vm.batch_appended.emit(entries)

    # Wait for flush (20 Hz timer = 50ms)
    qtbot.waitUntil(lambda: page._model.rowCount() == 10, timeout=500)

    # Auto scroll button is initially hidden because we are at the bottom
    assert not page.scroll_bottom_button.isVisible()


def test_logcat_page_ctrl_c_copies_raw_text(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    entries = [
        make_sample_entry(1, "I", "Tag1", "Message 1"),
        make_sample_entry(2, "E", "Tag2", "Message 2"),
    ]
    page._model.reset_entries(entries)

    # Select both rows
    page._table.selectAll()
    page._copy_selected_rows()

    clipboard_text = QApplication.clipboard().text()
    assert entries[0].raw in clipboard_text
    assert entries[1].raw in clipboard_text


def test_logcat_page_status_label_format(qtbot, theme_manager: ThemeManager) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    vm.total_count.value = 12345
    vm.visible_count.value = 2100
    vm.running.value = True

    assert page.status_label.text() == "Berjalan - 12.345 baris (tampil 2.100)"

    vm.running.value = False
    assert page.status_label.text() == "Berhenti - 12.345 baris (tampil 2.100)"


def test_logcat_page_confirm_clear_device_buffer(
    qtbot,
    theme_manager: ThemeManager,
    monkeypatch,
) -> None:
    vm = DummyLogcatViewModel()
    can_run = Observable(True)
    page = LogcatPage(vm, theme_manager, can_run_device_commands=can_run)
    qtbot.addWidget(page)

    # When user cancels confirmation dialog
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No
    )
    page._confirm_clear_device_buffer()
    assert vm.clear_device_buffer_called is False

    # When user confirms
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes
    )
    page._confirm_clear_device_buffer()
    assert vm.clear_device_buffer_called is True


def test_logcat_page_filter_changes_visible_rows(
    qtbot,
    theme_manager: ThemeManager,
) -> None:
    from super_adb.services.logcat_service import LogcatService
    from super_adb.viewmodels.logcat_viewmodel import LogcatViewModel

    class SimpleLogcatService(LogcatService):
        def start_stream(self, serial, on_batch, on_end):
            return Mock()

        def dump(self, serial, count):
            return []

        def clear_buffer(self, serial):
            pass

        def close(self):
            pass

    serial_obs = Observable("serial-1")
    vm = LogcatViewModel(SimpleLogcatService(), serial_obs, ImmediateDispatcher())
    page = LogcatPage(vm, theme_manager)
    qtbot.addWidget(page)

    sample_lines = [
        "11-14 10:20:30.100  100  100 V Tag1: verbose line",
        "11-14 10:20:30.200  100  100 D Tag1: debug line",
        "11-14 10:20:30.300  100  100 I Tag2: info line",
        "11-14 10:20:30.400  100  100 W Tag2: warning line",
        "11-14 10:20:30.500  100  100 E Tag3: error line",
    ]
    vm._receive_batch(vm._generation, sample_lines)
    page.flush()
    assert page._model.rowCount() == 5

    # Filter by minimum level W -> only W and E visible (2 rows)
    page.level_combo.setCurrentText("W")
    page.flush()
    assert page._model.rowCount() == 2

    # Filter by tag Tag3 -> only E visible (1 row)
    page.tag_input.setText("Tag3")
    page._apply_tag_filter()
    page.flush()
    assert page._model.rowCount() == 1


def test_logcat_page_paused_stream_does_not_add_visible_rows(
    qtbot,
    theme_manager: ThemeManager,
) -> None:
    from super_adb.services.logcat_service import LogcatService
    from super_adb.viewmodels.logcat_viewmodel import LogcatViewModel

    class SimpleLogcatService(LogcatService):
        def start_stream(self, serial, on_batch, on_end):
            return Mock()

        def dump(self, serial, count):
            return []

        def clear_buffer(self, serial):
            pass

        def close(self):
            pass

    serial_obs = Observable("serial-1")
    vm = LogcatViewModel(SimpleLogcatService(), serial_obs, ImmediateDispatcher())
    page = LogcatPage(vm, theme_manager)
    qtbot.addWidget(page)

    sample_lines = [
        "11-14 10:20:30.100  100  100 I Tag1: first line",
    ]
    vm._receive_batch(vm._generation, sample_lines)
    page.flush()
    assert page._model.rowCount() == 1

    # Pause stream
    vm.toggle_pause()
    assert vm.paused.value is True

    # Incoming new lines while paused
    new_lines = [
        "11-14 10:20:30.200  100  100 I Tag1: second line",
        "11-14 10:20:30.300  100  100 I Tag1: third line",
    ]
    vm._receive_batch(vm._generation, new_lines)
    page.flush()

    # Visible rows remain 1 while paused!
    assert page._model.rowCount() == 1
    assert vm.total_count.value == 3
    assert vm.visible_count.value == 1

    # Unpause -> all 3 rows become visible
    vm.toggle_pause()
    page.flush()
    assert page._model.rowCount() == 3


def test_logcat_page_scroll_bottom_button_restores_auto_scroll(
    qtbot,
    theme_manager: ThemeManager,
) -> None:
    vm = DummyLogcatViewModel()
    page = LogcatPage(vm, theme_manager)
    qtbot.addWidget(page)
    page.resize(600, 300)
    page.show()

    entries = [make_sample_entry(i, "I", "Tag", f"Line {i}") for i in range(100)]
    page._model.reset_entries(entries)
    page._table.scrollToBottom()
    qtbot.wait(20)

    # Initially at bottom -> scroll_bottom_button is hidden
    assert not page.scroll_bottom_button.isVisible()

    # User scrolls to top
    page._table.verticalScrollBar().setValue(0)
    qtbot.wait(20)
    assert not page._auto_scroll
    assert page.scroll_bottom_button.isVisible()

    # User clicks "Ke bawah" button
    qtbot.mouseClick(page.scroll_bottom_button, Qt.MouseButton.LeftButton)
    qtbot.wait(20)
    assert page._auto_scroll
    assert not page.scroll_bottom_button.isVisible()


def test_synthetic_load_20k_lines_per_second(
    qapp: QApplication,
    theme_manager: ThemeManager,
) -> None:
    import time

    vm = DummyLogcatViewModel()
    vm.running.value = True
    page = LogcatPage(vm, theme_manager)
    page.show()

    batch_1k = [
        make_sample_entry(i, "I", "Benchmark", f"Message line {i}")
        for i in range(1000)
    ]

    max_event_time = 0.0
    start_time = time.perf_counter()

    # 200 iterations * 1,000 lines = 200,000 lines (simulates 20,000 lines/sec over 10s)
    for _ in range(200):
        vm.total_count.value += 1000
        vm.visible_count.value += 1000
        vm.batch_appended.emit(batch_1k)

        t0 = time.perf_counter()
        qapp.processEvents()
        duration = time.perf_counter() - t0
        if duration > max_event_time:
            max_event_time = duration

    total_duration = time.perf_counter() - start_time
    page.dispose()

    # UI remains responsive (max event processing time well under 100ms)
    assert max_event_time < 0.1
    print(
        f"\n[Load Test] 200.000 baris diproses dalam {total_duration:.3f}s. "
        f"Event terlama: {max_event_time * 1000:.2f} ms"
    )
