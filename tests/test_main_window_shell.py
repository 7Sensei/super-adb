import hashlib
import os
import sys
import time
from concurrent.futures import Executor, Future
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QImage, QPainter, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyleOptionButton,
    QToolButton,
    QWidget,
)

from super_adb.models.app_settings import AppSettings
from super_adb.models.device import Device
from super_adb.models.device_info import DeviceInfo
from super_adb.models.log_entry import LogEntry
from super_adb.services.cancel_token import CancelToken
from super_adb.services.errors import AdbNotFoundError
from super_adb.services.settings_store import JsonSettingsStore, SettingsStore
from super_adb.ui import main_window as main_window_module
from super_adb.ui.dialogs import InstallDialog, PairDialog, UninstallDialog
from super_adb.ui.main_window import MainWindow
from super_adb.ui.pages import apps as apps_page
from super_adb.ui.pages import network as network_page
from super_adb.ui.theme.manager import ThemeManager
from super_adb.ui.theme.tokens import THEMES
from super_adb.viewmodels.main_viewmodel import MainViewModel
from super_adb.viewmodels.settings_viewmodel import SettingsViewModel


def latin_font_families() -> list[str]:
    families = QFontDatabase.families(QFontDatabase.WritingSystem.Latin)
    if not families and sys.platform == "win32":
        fonts_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for filename in ("segoeui.ttf", "arial.ttf", "consola.ttf"):
            font_path = fonts_dir / filename
            if font_path.exists():
                QFontDatabase.addApplicationFont(str(font_path))
        families = QFontDatabase.families(QFontDatabase.WritingSystem.Latin)
    return families


class FakeAdb:
    def __init__(self) -> None:
        self.commands: list[list[str]] = []
        self.closed = False

    def close(self) -> None:
        self.closed = True

    def execute(self, command, on_line):
        self.commands.append(command)
        if command[1:2] == ["devices"]:
            return "List of devices attached\nserial-1\tdevice\n"
        return ""

    def get_device_info(self, serial: str) -> DeviceInfo:
        return DeviceInfo(
            serial=serial,
            state="device",
            brand="Google",
            model="Pixel 8",
            product_name="shiba",
            android_version="14",
            api_level=34,
            chipset="Tensor",
            cpu_abi="arm64-v8a",
            screen_w=1080,
            screen_h=2400,
            density=420,
            ram_gb=8.0,
            battery_level=75,
            charging=True,
        )

    def install(self, serial, apks, options, on_line, cancel_token):
        command = "install" if len(apks) == 1 else "install-multiple"
        self.commands.append(
            ["adb", "-s", serial, command, *options, *apks]
        )
        return ""

    def kill_server(self, on_line):
        self.commands.append(["adb", "kill-server"])
        on_line("ADB server stopped")
        return "ADB server stopped"

    def start_server(self, on_line):
        self.commands.append(["adb", "start-server"])
        on_line("ADB server started")
        return "ADB server started"

    def version(self, on_line):
        self.commands.append(["adb", "version"])
        on_line("Android Debug Bridge version 1.0.41")
        return "Android Debug Bridge version 1.0.41"

    def server_status(self, on_line):
        self.commands.append(["adb", "server-status"])
        on_line("adb Anda belum mendukung server-status")
        return "adb Anda belum mendukung server-status"


class MissingAdb(FakeAdb):
    def execute(self, command, on_line):
        self.commands.append(command)
        raise AdbNotFoundError("ADB tidak ditemukan. Tambahkan Android Platform Tools ke PATH.")


class ImmediateDispatcher:
    def __init__(self) -> None:
        self.closed = False

    def post(self, callback) -> None:
        callback()

    def close(self) -> None:
        self.closed = True


class SyncExecutor(Executor):
    def __init__(self) -> None:
        self.shutdown_calls: list[tuple[bool, bool]] = []

    def submit(self, fn, /, *args, **kwargs):
        future = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except Exception as error:
            future.set_exception(error)
        return future

    def shutdown(self, wait=True, *, cancel_futures=False) -> None:
        self.shutdown_calls.append((wait, cancel_futures))


class FakeSettingsStore(SettingsStore):
    def __init__(self, settings: AppSettings | None = None) -> None:
        self.settings = settings or AppSettings()

    def load(self) -> AppSettings:
        return self.settings

    def save(self, settings: AppSettings) -> None:
        self.settings = settings


def build_window(
    qapp: QApplication,
    window_settings: QSettings | None = None,
    settings_store: SettingsStore | None = None,
) -> MainWindow:
    dispatcher = ImmediateDispatcher()
    viewmodel = MainViewModel(FakeAdb(), dispatcher, SyncExecutor())
    settings_viewmodel = SettingsViewModel(settings_store or FakeSettingsStore())
    theme_manager = ThemeManager(qapp)
    return MainWindow(
        viewmodel,
        settings_viewmodel,
        theme_manager,
        dispatcher,
        window_settings,
    )


@pytest.mark.parametrize(
    ("initial_mode", "selector_mode", "toggle_mode"),
    (("dark", "light", "dark"), ("light", "dark", "light")),
)
def test_theme_changes_stay_synchronized_and_persist(
    qtbot,
    qapp: QApplication,
    tmp_path,
    initial_mode: str,
    selector_mode: str,
    toggle_mode: str,
) -> None:
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode=initial_mode, font_family="Poppins"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    settings_page = window.page_stack.widget(5)

    def assert_theme(mode: str) -> None:
        tokens = window._theme_manager.tokens
        palette = qapp.palette()
        assert palette.color(QPalette.ColorRole.Base) == QColor(tokens.surface)
        assert palette.color(QPalette.ColorRole.Window) == QColor(tokens.bg)
        assert settings_page.theme_selector.currentData() == mode
        assert window._settings_viewmodel.theme_mode.value == mode
        assert store.load().theme_mode == mode

    assert_theme(initial_mode)
    settings_page.theme_selector.setCurrentIndex(
        settings_page.theme_selector.findData(selector_mode)
    )
    assert_theme(selector_mode)

    qtbot.mouseClick(window._theme_button, Qt.MouseButton.LeftButton)
    assert_theme(toggle_mode)


def test_system_theme_change_keeps_system_mode_selected_and_persisted(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Poppins"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    settings_page = window.page_stack.widget(5)
    settings_page.theme_selector.setCurrentIndex(
        settings_page.theme_selector.findData("system")
    )

    window._theme_manager._system_theme_changed(Qt.ColorScheme.Light)
    assert window._theme_manager.tokens.bg == THEMES["light"].bg
    assert qapp.palette().color(QPalette.ColorRole.Base) == QColor(THEMES["light"].surface)
    assert qapp.palette().color(QPalette.ColorRole.Window) == QColor(THEMES["light"].bg)
    assert settings_page.theme_selector.currentData() == "system"
    assert window._settings_viewmodel.theme_mode.value == "system"
    assert store.load().theme_mode == "system"


def test_available_saved_font_is_applied_at_startup(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    families = latin_font_families()
    if not families:
        pytest.skip("Tidak ada font Latin terpasang.")
    family = next((name for name in families if QFontDatabase.hasFamily(name)), None)
    if family is None:
        pytest.skip("Tidak ada keluarga font tersedia.")

    original_font = qapp.font()
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family=family))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)

    assert window._theme_manager.font_family == family
    assert f'font-family: "{family}"' in qapp.styleSheet()
    assert qapp.font() == original_font

    window.close()
    qapp.setFont(original_font)


def test_selecting_font_only_changes_preview_until_applied(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    families = latin_font_families()
    initial = next((name for name in families if name != "Arial"), None)
    selected = next((name for name in families if name != initial and name != "Arial"), None)
    if initial is None or selected is None:
        pytest.skip("Diperlukan dua keluarga font Latin selain Arial.")

    original_font = qapp.font()
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Arial"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    window.show()
    settings_page = window.page_stack.widget(5)
    assert settings_page.font_list.minimumHeight() >= 240
    assert settings_page._fonts == sorted(settings_page._fonts, key=str.casefold)
    assert len({family.casefold() for family in settings_page._fonts}) == len(
        settings_page._fonts
    )
    settings_page.font_search.setText(selected.upper())
    assert all(
        selected.casefold() in settings_page.font_list.item(index).text().casefold()
        for index in range(settings_page.font_list.count())
        if not settings_page.font_list.item(index).isHidden()
    )
    settings_page.font_search.clear()
    initial_count = settings_page.font_list.count()
    item = settings_page.font_list.findItems(selected, Qt.MatchFlag.MatchExactly)[0]
    settings_page.font_list.setCurrentItem(item)
    settings_page.font_search.setText("__super_adb_no_such_font__")
    assert settings_page._preview_family == selected
    assert not any(
        not settings_page.font_list.item(index).isHidden()
        for index in range(settings_page.font_list.count())
    )
    settings_page.font_search.clear()
    assert settings_page.font_list.currentItem().text() == selected
    assert settings_page.font_list.count() == initial_count

    assert settings_page.preview.text() == "Pratinjau: The quick brown fox 0123456789"
    assert settings_page.preview.font().family() == selected
    assert qapp.font().family() == original_font.family()
    assert store.load().font_family == "Arial"

    started = time.perf_counter()
    QTest.mouseClick(settings_page.apply_font_button, Qt.MouseButton.LeftButton)
    assert not settings_page.apply_font_button.isEnabled()
    qtbot.waitUntil(
        lambda: settings_page.current_font.text() == f"Font aktif: {selected}",
        timeout=1000,
    )
    elapsed = time.perf_counter() - started
    assert window._theme_manager.font_family == selected
    assert f'font-family: "{selected}"' in qapp.styleSheet()
    assert qapp.font() == original_font
    assert store.load().font_family == selected
    assert elapsed < 1
    assert settings_page.font_list.count() == initial_count

    window.close()
    qapp.setFont(original_font)


def test_restore_default_font_applies_and_saves_default(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    original_font = qapp.font()
    default_family = "Poppins" if QFontDatabase.hasFamily("Poppins") else "Segoe UI"
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Arial"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    qapp.setFont(QFont("Arial"))
    settings_page = window.page_stack.widget(5)

    QTest.mouseClick(settings_page.default_font_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: settings_page.current_font.text() == f"Font aktif: {default_family}",
        timeout=1000,
    )

    assert window._theme_manager.font_family == default_family
    assert store.load().font_family == default_family

    window.close()
    qapp.setFont(original_font)


def test_font_application_sequence_is_deterministic(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    sequence = ["Segoe UI", "Arial", "Segoe UI", "Poppins"]
    if not all(QFontDatabase.hasFamily(family) for family in sequence):
        pytest.skip("Diperlukan font Segoe UI, Arial, dan Poppins.")
    original_font = qapp.font()
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Segoe UI"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    page = window.page_stack.widget(5)

    for family in sequence:
        page.font_list.setCurrentItem(page._font_items[family])
        QTest.mouseClick(page.apply_font_button, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(
            lambda family=family: page.current_font.text() == f"Font aktif: {family}",
            timeout=1000,
        )
        assert window._theme_manager.font_family == family
        assert store.load().font_family == family

    window.close()
    qapp.setFont(original_font)


def test_failed_font_application_keeps_previous_font_and_setting(
    qtbot,
    qapp: QApplication,
    tmp_path,
    monkeypatch,
) -> None:
    if not QFontDatabase.hasFamily("Arial"):
        pytest.skip("Diperlukan font Arial.")
    original_font = qapp.font()
    qapp.setFont(QFont("Arial"))
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Arial"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    page = window.page_stack.widget(5)
    requested = next(
        family for family in page._fonts if family != "Arial"
    )
    monkeypatch.setattr(window._theme_manager, "set_font_family", lambda family: None)
    page.font_list.setCurrentItem(page._font_items[requested])

    QTest.mouseClick(page.apply_font_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: page.current_font.text() == f"Font {requested} tidak dapat diterapkan",
        timeout=1000,
    )

    assert qapp.font().family() == "Arial"
    assert store.load().font_family == "Arial"

    window.close()
    qapp.setFont(original_font)


def test_font_buttons_are_right_aligned_primary_and_width_stable(
    qapp: QApplication,
    tmp_path,
) -> None:
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Arial"))
    window = build_window(qapp, settings_store=store)
    page = window.page_stack.widget(5)
    button_layout = page.apply_font_button.parentWidget().layout()
    initial_width = page.apply_font_button.width()

    assert page.apply_font_button.property("variant") == "primary"
    assert page.default_font_button.property("variant") is None
    assert button_layout.itemAt(button_layout.count() - 1).widget() is page.apply_font_button
    assert button_layout.itemAt(button_layout.count() - 2).widget() is page.default_font_button

    page.apply_font_button.setText("Menerapkan...")
    assert page.apply_font_button.width() == initial_width
    page.apply_font_button.setText("Terapkan")
    assert page.apply_font_button.width() == initial_width

    window.close()


def test_native_font_change_rerenders_application_widgets(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    if qapp.platformName() != "windows":
        pytest.skip("Regresi font visual harus dijalankan pada Qt native Windows.")
    if not all(QFontDatabase.hasFamily(family) for family in ("Segoe UI", "Comic Sans MS")):
        pytest.skip("Diperlukan font Segoe UI dan Comic Sans MS.")

    original_font = qapp.font()
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Segoe UI"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    window.resize(1400, 850)
    window.show()
    qtbot.wait(100)

    def snapshots() -> dict[str, tuple[QFontInfo, QImage]]:
        captures: dict[str, tuple[QFontInfo, QImage]] = {}
        window._set_page("system")
        qapp.processEvents()
        system_widgets = {
            "judul top bar": window.findChild(QWidget, "appTitle"),
            "judul halaman": window._page_title,
            "judul kartu aksi": window.findChild(QWidget, "actionTitle"),
            "tombol aksi": window.findChild(QPushButton, "action-hardware"),
            "label panel perangkat": window._device_panel.device_name,
            "label status": window._status_bar.status_label,
        }
        for label, widget in system_widgets.items():
            assert widget is not None
            captures[label] = (QFontInfo(widget.font()), widget.grab().toImage())

        window._set_page("settings")
        qapp.processEvents()
        settings_page = window._settings_page
        settings_page.current_font.setText("Font aktif: Segoe UI")
        captures["label Pengaturan"] = (
            QFontInfo(settings_page.current_font.font()),
            settings_page.current_font.grab().toImage(),
        )
        selector = settings_page.theme_selector
        selector.showPopup()
        qtbot.wait(40)
        popup = selector.view()
        captures["item popup combobox"] = (QFontInfo(popup.font()), popup.grab().toImage())
        selector.hidePopup()
        qapp.processEvents()

        for label, dialog_type, size in (
            ("PairDialog", PairDialog, (560, 380)),
            ("InstallDialog", InstallDialog, (600, 560)),
        ):
            dialog = dialog_type(window)
            dialog.resize(*size)
            dialog.show()
            qapp.processEvents()
            captures[label] = (QFontInfo(dialog.font()), dialog.grab().toImage())
            dialog.close()
        return captures

    window._apply_font("Segoe UI")
    qtbot.wait(50)
    before = snapshots()
    window._apply_font("Comic Sans MS")
    qtbot.wait(100)
    after = snapshots()

    unchanged = []
    for label, (before_font, before_image) in before.items():
        after_font, after_image = after[label]
        before_image = before_image.convertToFormat(QImage.Format.Format_ARGB32)
        after_image = after_image.convertToFormat(QImage.Format.Format_ARGB32)
        before_hash = hashlib.sha256(
            f"{before_image.width()}x{before_image.height()}".encode()
            + bytes(before_image.bits())
        ).hexdigest()
        after_hash = hashlib.sha256(
            f"{after_image.width()}x{after_image.height()}".encode()
            + bytes(after_image.bits())
        ).hexdigest()
        if before_hash == after_hash:
            unchanged.append(
                f"{label}: QFontInfo {before_font.family()} -> {after_font.family()}, "
                f"image hash {before_hash}"
            )

    assert not unchanged, "Widget tidak merender ulang setelah ganti font: " + "; ".join(
        unchanged
    )

    window.close()
    qapp.setFont(original_font)


def test_unavailable_saved_font_uses_fallback_without_overwriting_store(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    latin_font_families()
    original_font = qapp.font()
    saved_family = "SuperAdbUnavailableFont"
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family=saved_family))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    settings_page = window.page_stack.widget(5)

    assert window._theme_manager.font_family == "Segoe UI"
    assert settings_page.current_font.text() == (
        f"Font aktif: {saved_family} (tidak tersedia, memakai Segoe UI)"
    )
    assert store.load().font_family == saved_family

    window.close()
    qapp.setFont(original_font)


def test_main_window_builds_shell_and_navigation(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()

    assert window.minimumWidth() == 1000
    assert window.minimumHeight() == 650
    assert window.page_stack.count() == 9
    assert window.page_stack.currentIndex() == 0

    window.activateWindow()
    window.setFocus()
    qtbot.wait(50)
    qtbot.keyClick(window, Qt.Key.Key_2, modifier=Qt.KeyboardModifier.ControlModifier)
    assert window.page_stack.currentIndex() == 1
    assert window.icon_rail.current_page == "apps"

    for shortcut, page, index in (
        (3, "files", 2),
        (4, "logcat", 3),
        (5, "network", 4),
        (6, "settings", 5),
        (1, "system", 0),
    ):
        qtbot.keyClick(
            window,
            getattr(Qt.Key, f"Key_{shortcut}"),
            modifier=Qt.KeyboardModifier.ControlModifier,
        )
        assert window.page_stack.currentIndex() == index
        assert window.icon_rail.current_page == page

    window._log_panel.append_text("clear me")
    qtbot.keyClick(window, Qt.Key.Key_L, modifier=Qt.KeyboardModifier.ControlModifier)
    assert window._log_panel.output.toPlainText() == ""
    commands_before_refresh = len(window._viewmodel._adb_service.commands)
    qtbot.keyClick(window, Qt.Key.Key_F5)
    assert len(window._viewmodel._adb_service.commands) == commands_before_refresh + 1


def test_hamburger_opens_mode_sidebar_with_adb_and_placeholder_modes(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(30)

    assert window._mode_sidebar.isHidden()
    assert window.icon_rail.menu_button.text() == ""
    assert not window.icon_rail.menu_button.icon().isNull()

    QTest.mouseClick(window.icon_rail.menu_button, Qt.MouseButton.LeftButton)
    assert window._mode_sidebar.isVisible()

    expected_modes = {
        "adb": "ADB",
        "shell": "Shell",
        "recovery": "Recovery",
        "fastboot": "Fastboot",
    }
    for mode, label in expected_modes.items():
        button = window._mode_sidebar.findChild(QToolButton, f"mode-{mode}")
        assert button is not None
        assert button.text() == label
        assert not button.icon().isNull()

    for mode, index in (("shell", 6), ("recovery", 7), ("fastboot", 8)):
        button = window._mode_sidebar.findChild(QToolButton, f"mode-{mode}")
        assert button is not None
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert window._mode_sidebar.isHidden()
        assert window._mode_sidebar.current_mode == mode
        assert window.page_stack.currentIndex() == index
        assert window._page_title.text() == expected_modes[mode]
        assert "belum tersedia" in window._page_description.text()
        assert not window.findChild(QToolButton, "rail-apps").isEnabled()
        if mode != "fastboot":
            QTest.mouseClick(window.icon_rail.menu_button, Qt.MouseButton.LeftButton)

    QTest.mouseClick(window.icon_rail.menu_button, Qt.MouseButton.LeftButton)
    adb_button = window._mode_sidebar.findChild(QToolButton, "mode-adb")
    assert adb_button is not None
    QTest.mouseClick(adb_button, Qt.MouseButton.LeftButton)
    assert window._mode_sidebar.current_mode == "adb"
    assert window.page_stack.currentIndex() == 0
    assert window.findChild(QToolButton, "rail-apps").isEnabled()


def test_pages_expose_all_existing_actions_and_settings(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)

    expected_actions = (
        (0, {
            "action-check-devices",
            "action-basic-info",
            "action-hardware",
            "action-battery",
            "action-reboot",
            "action-reset-adb",
            "action-adb-diagnostics",
        }),
        (1, {"action-install-apk", "action-list-apps", "action-uninstall-app"}),
        (
            4,
            {
                "action-pair-wireless",
                "action-enable-tcpip",
                "action-connect-wireless",
                "action-disconnect-devices",
            },
        ),
    )
    for index, expected in expected_actions:
        page = window.page_stack.widget(index)
        actual = {button.objectName() for button in page.findChildren(QPushButton)}
        if index == 1:
            expected = expected - {"action-list-apps"}
        assert actual == expected

    apps_page = window.page_stack.widget(1)
    package_type_selector = apps_page.findChild(QComboBox, "packageTypeSelector")
    assert package_type_selector is not None
    assert [
        package_type_selector.itemText(index)
        for index in range(package_type_selector.count())
    ] == ["Pilih jenis package", "Package sistem", "Package terinstal"]

    files_page = window.page_stack.widget(2)
    assert files_page.findChild(QPushButton, "pushFiles") is not None
    assert files_page.findChild(QPushButton, "pullFiles") is not None

    settings = window.page_stack.widget(5)
    theme_selector = settings.findChild(QComboBox, "themeSelector")
    assert theme_selector is not None
    theme_selector.setCurrentIndex(theme_selector.findData("light"))
    assert window._settings_viewmodel.theme_mode.value == "light"


def test_files_page_controls_validate_inline_and_disable_without_device(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    page = window.page_stack.widget(2)
    window._viewmodel._update_devices([])

    assert not page.push_button.isEnabled()
    assert not page.pull_button.isEnabled()
    assert page.push_button.toolTip() == (
        "Pilih perangkat ADB berstatus device terlebih dahulu."
    )
    assert page.pull_button.toolTip() == page.push_button.toolTip()

    window._viewmodel._update_devices([Device("serial-1", "device")])
    assert page.push_button.isEnabled()
    assert page.pull_button.isEnabled()

    page.push_local_path.setText("relative.file")
    page.push_remote_path.setCurrentText("/sdcard/Download/")
    page._push_files()
    assert not page.push_error.isHidden()
    assert "absolut" in page.push_error.text()

    page.pull_remote_path.setText("relative/path")
    page.pull_local_folder.setText("relative-folder")
    page._pull_files()
    assert not page.pull_error.isHidden()
    assert "Path HP" in page.pull_error.text()


def test_cancelled_pull_overwrite_clears_active_form(
    qtbot,
    qapp: QApplication,
    monkeypatch,
    tmp_path,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    page = window.page_stack.widget(2)
    local_file = tmp_path / "existing.txt"
    local_file.write_text("existing", encoding="utf-8")
    page.pull_remote_path.setText("/sdcard/Download/existing.txt")
    page.pull_local_folder.setText(str(tmp_path))
    window._viewmodel._adb_service.commands.clear()
    monkeypatch.setattr(
        "super_adb.ui.pages.files.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )

    page._pull_files()
    window._viewmodel.log_line.emit(LogEntry(kind="error", text="Error: unrelated error"))

    assert page._active_form is None
    assert page.pull_error.isHidden()
    assert window._viewmodel._adb_service.commands == []


def test_action_buttons_set_primary_and_danger_variants(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)

    system_primary_actions = (
        "action-check-devices",
        "action-basic-info",
        "action-hardware",
        "action-battery",
        "action-reset-adb",
        "action-adb-diagnostics",
    )
    for action_id in system_primary_actions:
        button = window.findChild(QPushButton, action_id)
        assert button is not None and button.property("variant") == "primary"

    reboot = window.findChild(QPushButton, "action-reboot")
    install = window.findChild(QPushButton, "action-install-apk")
    uninstall = window.findChild(QPushButton, "action-uninstall-app")
    connect = window.findChild(QPushButton, "action-connect-wireless")
    package_type_selector = window.findChild(QComboBox, "packageTypeSelector")

    assert reboot is not None and reboot.property("variant") == "danger"
    assert install is not None and install.property("variant") == "primary"
    assert uninstall is not None and uninstall.property("variant") == "danger"
    assert connect is not None and connect.property("variant") == "primary"
    assert package_type_selector is not None


def test_apps_package_type_dropdown_runs_selected_package_filter(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window._viewmodel._update_devices([Device("serial-1", "device")])
    selector = window.findChild(QComboBox, "packageTypeSelector")
    assert selector is not None

    selector.setCurrentIndex(selector.findData("system"))
    assert window._viewmodel._adb_service.commands[-1] == [
        "adb",
        "-s",
        "serial-1",
        "shell",
        "pm",
        "list",
        "packages",
        "-s",
    ]

    selector.setCurrentIndex(selector.findData("installed"))
    assert window._viewmodel._adb_service.commands[-1] == [
        "adb",
        "-s",
        "serial-1",
        "shell",
        "pm",
        "list",
        "packages",
        "-3",
    ]


@pytest.mark.parametrize("mode", ["dark", "light"])
@pytest.mark.parametrize(
    ("action_id", "variant", "idle_token", "active_token"),
    [
        ("action-check-devices", "primary", "surface", "accent"),
        ("action-reboot", "danger", "surface", "danger"),
    ],
)
def test_action_buttons_change_from_neutral_to_variant_color_on_hover(
    qtbot,
    qapp: QApplication,
    mode: str,
    action_id: str,
    variant: str,
    idle_token: str,
    active_token: str,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window._theme_manager.apply(mode)
    window.show()
    qtbot.wait(50)

    button = window.findChild(QPushButton, action_id)
    assert button is not None
    assert button.property("variant") == variant
    tokens = window._theme_manager.tokens
    point = QPoint(button.width() - 8, button.height() // 2)

    def render_color(hovered: bool) -> QColor:
        option = QStyleOptionButton()
        option.initFrom(button)
        option.rect = button.rect()
        option.text = button.text()
        option.state |= QStyle.StateFlag.State_Raised
        if hovered:
            option.state |= QStyle.StateFlag.State_MouseOver
        else:
            option.state &= ~QStyle.StateFlag.State_MouseOver
        image = QImage(button.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        button.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, button)
        painter.end()
        return image.pixelColor(point)

    color_before = render_color(False)
    color_after = render_color(True)

    assert color_before == QColor(getattr(tokens, idle_token))
    assert color_after == QColor(getattr(tokens, active_token))


def test_install_dialog_requires_apks_and_returns_selected_options(
    qtbot,
    tmp_path,
    monkeypatch,
) -> None:
    first_apk = str(tmp_path / "base.apk")
    split_apk = str(tmp_path / "split.apk")
    dialog = InstallDialog()
    qtbot.addWidget(dialog)
    dialog.show()

    qtbot.mouseClick(dialog.install_button, Qt.MouseButton.LeftButton)
    assert not dialog.validation_label.isHidden()
    assert dialog.validation_label.text() == "Pilih minimal satu berkas APK."

    monkeypatch.setattr(
        "super_adb.ui.dialogs.QFileDialog.getOpenFileNames",
        lambda *args: ([first_apk, split_apk], "APK Files (*.apk)"),
    )
    qtbot.mouseClick(dialog.choose_apks_button, Qt.MouseButton.LeftButton)
    dialog.reinstall_checkbox.setChecked(True)
    dialog.downgrade_checkbox.setChecked(True)
    dialog.grant_permissions_checkbox.setChecked(True)
    dialog.test_only_checkbox.setChecked(True)
    qtbot.mouseClick(dialog.install_button, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.selected_apks == [first_apk, split_apk]
    assert dialog.options == ["-r", "-d", "-g", "-t"]


def test_uninstall_dialog_has_keep_data_option(qtbot) -> None:
    dialog = UninstallDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.mouseClick(dialog.confirm_button, Qt.MouseButton.LeftButton)
    assert not dialog.validation_label.isHidden()

    dialog.package_input.setText("com.example.app")
    dialog.keep_data_checkbox.setChecked(True)
    qtbot.mouseClick(dialog.confirm_button, Qt.MouseButton.LeftButton)

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.package_name == "com.example.app"
    assert dialog.keep_data is True


def test_pair_dialog_validates_host_port_and_password_code(qtbot) -> None:
    dialog = PairDialog()
    qtbot.addWidget(dialog)
    dialog.show()

    qtbot.mouseClick(dialog.pair_button, Qt.MouseButton.LeftButton)
    assert not dialog.validation_label.isHidden()
    assert "IPv4:port" in dialog.validation_label.text()

    dialog.host_port_input.setText("192.0.2.1:37000")
    dialog.code_input.setText("12345")
    assert dialog.code_input.echoMode() == QLineEdit.EchoMode.Password
    qtbot.mouseClick(dialog.pair_button, Qt.MouseButton.LeftButton)
    assert "tepat 6 digit" in dialog.validation_label.text()
    assert dialog.result() != QDialog.DialogCode.Accepted

    dialog.code_input.setText("123456")
    qtbot.mouseClick(dialog.pair_button, Qt.MouseButton.LeftButton)
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.host_port == "192.0.2.1:37000"
    assert dialog.pairing_code == "123456"


def test_system_action_cards_fit_compact_grid(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.resize(1920, 1080)
    window.show()
    qtbot.wait(50)

    system_page = window.page_stack.widget(0)
    cards = system_page.findChildren(QFrame, "actionCard")
    scroll = system_page.findChild(QScrollArea, "actionPageScroll")
    assert len(cards) == 7
    assert scroll is not None
    assert all(card.maximumHeight() <= 96 for card in cards)
    assert system_page._columns == 2
    assert scroll.verticalScrollBar().maximum() == 0


def test_reset_adb_requires_confirmation_and_is_disabled_while_busy(
    qtbot,
    qapp: QApplication,
    monkeypatch,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()
    system_page = window._system_page
    button = system_page.reset_button
    adb = window._viewmodel._adb_service
    adb.commands.clear()

    window._viewmodel.is_busy.value = True
    assert not button.isEnabled()
    window._viewmodel.is_busy.value = False
    assert button.isEnabled()

    monkeypatch.setattr(
        "super_adb.ui.pages.system.QMessageBox.question",
        lambda *args: QMessageBox.StandardButton.No,
    )
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert adb.commands == []

    monkeypatch.setattr(
        "super_adb.ui.pages.system.QMessageBox.question",
        lambda *args: QMessageBox.StandardButton.Yes,
    )
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)
    assert adb.commands == [
        ["adb", "kill-server"],
        ["adb", "start-server"],
        ["adb", "devices", "-l"],
    ]


def test_adb_diagnostics_card_writes_version_and_server_status_to_log(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()
    adb = window._viewmodel._adb_service
    adb.commands.clear()
    button = window.findChild(QPushButton, "action-adb-diagnostics")
    assert button is not None

    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    assert adb.commands == [["adb", "version"], ["adb", "server-status"]]
    log = window._log_panel.output.toPlainText()
    assert "Android Debug Bridge version 1.0.41" in log
    assert "adb Anda belum mendukung server-status" in log


def test_splitter_ratio_is_persisted(qtbot, qapp: QApplication, tmp_path) -> None:
    window_settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    window = build_window(qapp, window_settings)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(50)
    window._content_splitter.setSizes([550, 450])
    window.close()

    saved_sizes = window_settings.value("window/content-splitter-sizes")
    assert saved_sizes is not None
    assert len(saved_sizes) == 2

    restored = build_window(qapp, window_settings)
    qtbot.addWidget(restored)
    restored.show()
    qtbot.wait(50)
    sizes = restored._content_splitter.sizes()
    assert sizes[0] / sum(sizes) == pytest.approx(0.55, abs=0.05)


def test_splitter_defaults_to_55_45(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.resize(1920, 1080)
    window.show()
    qtbot.wait(50)

    sizes = window._content_splitter.sizes()
    assert sizes[0] / sum(sizes) == pytest.approx(0.55, abs=0.03)
    assert window._content_splitter.handleWidth() == 4


def test_windows_title_bar_uses_dwm_fallback_attribute(
    qtbot,
    qapp: QApplication,
    monkeypatch,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    attributes: list[int] = []

    def set_window_attribute(hwnd, attribute, value, size) -> int:
        attributes.append(attribute)
        return 1 if attribute == 20 else 0

    monkeypatch.setattr(main_window_module.sys, "platform", "win32")
    monkeypatch.setattr(
        main_window_module.ctypes,
        "windll",
        SimpleNamespace(dwmapi=SimpleNamespace(DwmSetWindowAttribute=set_window_attribute)),
        raising=False,
    )

    window._apply_title_bar_theme(window._theme_manager.tokens)
    window._theme_manager.apply("light")

    assert attributes == [20, 19, 20, 19]


def test_main_window_polls_and_displays_devices(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)

    assert window._poll_timer.interval() == 3000
    assert window._device_info_timer.interval() == 30_000
    assert window._elapsed_timer.interval() == 250

    window._viewmodel.devices.value = [Device(serial="serial-1", state="device")]
    assert window._device_chips.selector.count() == 1
    assert window._status_bar.device_count.text() == "1 perangkat"

    window._device_chips.selector.activated.emit(0)
    assert window._viewmodel.selected_serial.value == "serial-1"

    qtbot.mouseClick(window._theme_button, Qt.MouseButton.LeftButton)
    assert window._settings_viewmodel.theme_mode.value == "light"


def test_missing_adb_is_visible_in_status_and_log(qtbot, qapp: QApplication) -> None:
    dispatcher = ImmediateDispatcher()
    viewmodel = MainViewModel(MissingAdb(), dispatcher, SyncExecutor())
    settings_viewmodel = SettingsViewModel(FakeSettingsStore())
    theme_manager = ThemeManager(qapp)
    window = MainWindow(viewmodel, settings_viewmodel, theme_manager, dispatcher)
    qtbot.addWidget(window)

    message = "ADB tidak ditemukan. Tambahkan Android Platform Tools ke PATH."
    assert window._status_bar.status_label.text() == message
    assert f"Error: {message}" in window._log_panel.output.toPlainText()


def test_page_actions_preserve_install_uninstall_and_wireless_flows(
    qtbot,
    qapp: QApplication,
    monkeypatch,
    tmp_path,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()
    viewmodel = window._viewmodel
    adb = viewmodel._adb_service
    adb.commands.clear()

    apk_path = tmp_path / "sample.apk"
    apk_path.write_text("apk", encoding="utf-8")

    def accept_install(dialog):
        dialog._selected_apks = [str(apk_path)]
        return QDialog.DialogCode.Accepted

    def accept_uninstall(dialog):
        dialog.package_input.setText("com.example.sample")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(apps_page.InstallDialog, "exec", accept_install)
    monkeypatch.setattr(apps_page.UninstallDialog, "exec", accept_uninstall)
    window.icon_rail.pageRequested.emit("apps")
    for action_id in ("install-apk", "uninstall-app"):
        button = window.findChild(QPushButton, f"action-{action_id}")
        assert button is not None
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    monkeypatch.setattr(network_page, "ask_device_ip", lambda parent: "192.0.2.1:5555")
    window.icon_rail.pageRequested.emit("network")
    connect_button = window.findChild(QPushButton, "action-connect-wireless")
    assert connect_button is not None
    qtbot.mouseClick(connect_button, Qt.MouseButton.LeftButton)

    assert adb.commands == [
        ["adb", "-s", "serial-1", "install", str(apk_path)],
        ["adb", "-s", "serial-1", "uninstall", "com.example.sample"],
        ["adb", "connect", "192.0.2.1:5555"],
    ]
    assert f"Menjalankan: adb -s serial-1 install {apk_path}" in (
        window._log_panel.output.toPlainText()
    )


def test_device_panel_shows_available_details_and_connection_state(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window._viewmodel.device_info.value is not None)
    panel = window._device_panel

    assert panel.state_badge.text() == "ONLINE"
    assert panel.device_name.text() == "Pixel 8"
    assert panel._rows["android"].text() == "14"
    assert panel._rows["resolution"].text() == "1080 × 2400"
    assert panel._rows["ram"].text() == "8 GB"
    assert panel.battery_bar.value() == 75
    assert panel.battery_bar.format() == ""
    assert panel.battery_level_label.text() == "Baterai 75%"
    assert panel.battery_status.text() == "Sedang mengisi daya"
    assert not panel.mockup.grab().isNull()

    window._viewmodel._update_devices([Device("serial-1", "unauthorized")])
    assert panel.state_badge.text() == "UNAUTHORIZED"
    assert panel.mockup.device_state == "unauthorized"
    assert panel._rows["brand"].text() == "—"
    assert panel.battery_bar.isHidden()
    assert panel.battery_level_label.isHidden()

    window._viewmodel._update_devices([Device("serial-1", "offline")])
    assert panel.state_badge.text() == "OFFLINE"
    assert panel.mockup.device_state == "offline"

    window._viewmodel.select_device(None)
    assert panel.state_badge.text() == "TIDAK ADA DEVICE"
    assert panel.mockup.device_state == "none"


def test_device_chip_shows_model_short_serial_and_full_tooltip(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    serial = "serial-123456789"

    window._viewmodel._update_devices(
        [Device(serial, "device", model="Pixel 8")]
    )

    selector = window._device_chips.selector
    assert selector.itemText(0) == "Pixel 8  ·  serial-12…  ·  Siap"
    assert selector.itemData(0, Qt.ItemDataRole.ToolTipRole) == (
        "Pixel 8  ·  serial-123456789  ·  device"
    )


def test_device_selector_shows_placeholder_without_active_selection(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)

    window._viewmodel.select_device(None)
    window._viewmodel._update_devices(
        [
            Device("serial-1", "device"),
            Device("serial-2", "device"),
        ]
    )

    selector = window._device_chips.selector
    assert window._viewmodel.selected_serial.value is None
    assert window._viewmodel.can_run_device_commands.value is False
    assert selector.currentIndex() == -1
    assert selector.placeholderText() == "Pilih perangkat"

    selector.activated.emit(1)

    assert window._viewmodel.selected_serial.value == "serial-2"
    assert selector.currentIndex() == 1


def test_cancel_button_visibility_callback_and_busy_pill_width(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    status_bar = window._status_bar
    pill_width = status_bar.busy_pill.width()

    window._viewmodel.is_busy.value = True
    assert status_bar.cancel_button.isHidden()
    assert status_bar.busy_pill.width() == pill_width

    token = CancelToken()
    window._viewmodel._active_cancel_token = token
    window._viewmodel.can_cancel.value = True
    assert not status_bar.cancel_button.isHidden()
    qtbot.mouseClick(status_bar.cancel_button, Qt.MouseButton.LeftButton)
    assert token.cancelled is True
    assert status_bar.busy_pill.width() == pill_width

    window._viewmodel.can_cancel.value = False
    assert status_bar.cancel_button.isHidden()
    window._viewmodel.is_busy.value = False


def test_device_panel_fits_1080p_without_scroll(qtbot, qapp: QApplication) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.resize(1920, 1080)
    window.show()
    qtbot.wait(50)

    panel = window._device_panel
    rows = panel.findChildren(QWidget, "deviceDetailRow")
    assert panel.width() == 320
    assert 180 <= panel.mockup.height() <= 340
    assert rows
    assert panel.battery_bar.width() == rows[0].width()
    assert panel._scroll_area.verticalScrollBar().maximum() == 0


def test_closing_window_stops_timers_dispatcher_service_and_executor(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    window_settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    window = build_window(qapp, window_settings)
    window.show()
    qtbot.wait(20)
    window.resize(1100, 700)
    qtbot.wait(20)
    qtbot.addWidget(window)

    window.close()

    assert not window._poll_timer.isActive()
    assert not window._device_info_timer.isActive()
    assert not window._elapsed_timer.isActive()
    assert window._viewmodel._adb_service.closed
    assert window._viewmodel._executor.shutdown_calls == [(False, True)]
    assert window._dispatcher.closed
    assert window_settings.value("window/geometry") is not None

    restored = build_window(qapp, window_settings)
    qtbot.addWidget(restored)
    restored.show()
    qtbot.wait(20)
    assert restored.height() == window.height()


def test_logcat_page_navigation_collapses_and_restores_log_panel_splitter(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    window_settings = QSettings(str(tmp_path / "splitter.ini"), QSettings.Format.IniFormat)
    window = build_window(qapp, window_settings)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)

    initial_sizes = window._content_splitter.sizes()
    assert len(initial_sizes) == 2
    assert initial_sizes[1] > 0

    window._set_page("logcat")
    logcat_sizes = window._content_splitter.sizes()
    assert logcat_sizes[1] == 0

    window.close()
    saved_sizes = window_settings.value("window/content-splitter-sizes")
    assert saved_sizes is not None
    assert int(saved_sizes[1]) > 0
    assert int(saved_sizes[1]) == initial_sizes[1]

    restored = build_window(qapp, window_settings)
    qtbot.addWidget(restored)
    restored.show()
    qtbot.wait(20)
    assert restored._content_splitter.sizes()[1] > 0

    restored._set_page("logcat")
    assert restored._content_splitter.sizes()[1] == 0
    restored._set_page("system")
    assert restored._content_splitter.sizes()[1] > 0


def test_logcat_command_logged_to_terminal_without_stream_lines(
    qtbot,
    qapp: QApplication,
) -> None:
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()

    window._viewmodel._update_devices([Device("serial-1", "device")])
    assert window._viewmodel.selected_serial.value == "serial-1"

    window._logcat_viewmodel.start()
    output_text = window._log_panel.output.toPlainText()
    assert "> Menjalankan: adb -s serial-1 logcat -v threadtime" in output_text

    sample_lines = [
        "11-14 10:20:30.123  1234  5678 I TestTag : Sample log message 1",
        "11-14 10:20:30.124  1234  5678 D TestTag : Sample log message 2",
    ]
    window._logcat_viewmodel._receive_batch(window._logcat_viewmodel._generation, sample_lines)

    output_after_stream = window._log_panel.output.toPlainText()
    assert "Sample log message 1" not in output_after_stream
    assert "Sample log message 2" not in output_after_stream


def test_closing_window_while_logcat_streaming_stops_adb_without_error(
    qtbot,
    qapp: QApplication,
) -> None:
    from super_adb.services.logcat_service import LogcatService

    class FakeHandle:
        def __init__(self, on_end) -> None:
            self.on_end = on_end
            self.active = True

        def stop(self) -> None:
            if self.active:
                self.active = False
                self.on_end(-15, None)

    class FakeLogcatService(LogcatService):
        def __init__(self) -> None:
            self.closed = False
            self.handle = None

        def start_stream(self, serial, on_batch, on_end):
            self.handle = FakeHandle(on_end)
            return self.handle

        def dump(self, serial, count):
            return []

        def clear_buffer(self, serial):
            pass

        def close(self) -> None:
            self.closed = True

    fake_service = FakeLogcatService()
    window = build_window(qapp)
    qtbot.addWidget(window)
    window.show()

    window._viewmodel._update_devices([Device("serial-1", "device")])
    window._logcat_viewmodel._service = fake_service
    window._logcat_viewmodel.start()
    assert window._logcat_viewmodel.running.value is True

    # Closing window must stop logcat stream and close service without error
    window.close()
    assert window._logcat_viewmodel._closed is True
    assert fake_service.closed is True


def test_native_font_change_keeps_logcat_table_monospace(
    qtbot,
    qapp: QApplication,
    tmp_path,
) -> None:
    if qapp.platformName() != "windows":
        pytest.skip("Regresi font visual harus dijalankan pada Qt native Windows.")
    if not all(QFontDatabase.hasFamily(family) for family in ("Segoe UI", "Comic Sans MS")):
        pytest.skip("Diperlukan font Segoe UI dan Comic Sans MS.")

    original_font = qapp.font()
    store = JsonSettingsStore(tmp_path / "settings.json")
    store.save(AppSettings(theme_mode="dark", font_family="Segoe UI"))
    window = build_window(qapp, settings_store=store)
    qtbot.addWidget(window)
    window.resize(1280, 720)
    window.show()
    qtbot.wait(50)

    window._set_page("logcat")
    status_label = window._logcat_page.status_label
    image_before = status_label.grab().toImage()

    window._apply_font("Comic Sans MS")
    qtbot.wait(100)

    image_after = status_label.grab().toImage()

    # Application label re-renders with Comic Sans MS
    before_bytes = bytes(image_before.convertToFormat(QImage.Format.Format_ARGB32).bits())
    after_bytes = bytes(image_after.convertToFormat(QImage.Format.Format_ARGB32).bits())
    assert before_bytes != after_bytes

    # Table retains monospace style in stylesheet
    assert "Cascadia Mono" in qapp.styleSheet() and "Consolas" in qapp.styleSheet()

    window.close()
    qapp.setFont(original_font)


