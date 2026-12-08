from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from super_adb.ui.pages.actions import ActionDefinition, ActionPage
from super_adb.ui.theme.manager import ThemeManager
from super_adb.viewmodels.main_viewmodel import MainViewModel


class SystemPage(ActionPage):
    def __init__(
        self,
        viewmodel: MainViewModel,
        theme_manager: ThemeManager,
        parent: QWidget | None = None,
    ) -> None:
        actions: list[ActionDefinition] = [
            (
                "check-devices",
                "Cek Perangkat Terhubung",
                "Perbarui daftar perangkat ADB yang terhubung.",
                "refresh-cw.svg",
                viewmodel.check_devices,
                "primary",
            ),
            (
                "basic-info",
                "Info Perangkat Dasar",
                "Tampilkan merek, model, dan nama produk.",
                "smartphone.svg",
                viewmodel.show_basic_info,
                "primary",
            ),
            (
                "hardware",
                "Cek Hardware Lengkap",
                "Tampilkan versi Android, prosesor, layar, dan RAM.",
                "cpu.svg",
                viewmodel.check_hardware,
                "primary",
            ),
            (
                "battery",
                "Status Baterai",
                "Tampilkan informasi baterai perangkat.",
                "battery-charging.svg",
                viewmodel.show_battery_status,
                "primary",
            ),
            (
                "reboot",
                "Reboot Normal",
                "Mulai ulang perangkat Android yang dipilih.",
                "power.svg",
                viewmodel.reboot_device,
                "danger",
            ),
            (
                "reset-adb",
                "Reset ADB",
                "Mulai ulang server ADB dan muat ulang daftar perangkat.",
                "refresh-cw.svg",
                self._confirm_reset,
                "primary",
            ),
            (
                "adb-diagnostics",
                "Diagnostik ADB",
                "Tampilkan versi ADB dan status server di log.",
                "activity.svg",
                viewmodel.show_adb_diagnostics,
                "primary",
            ),
        ]
        super().__init__(actions, theme_manager, parent)
        reset_button = self.findChild(QPushButton, "action-reset-adb")
        if reset_button is None:
            raise RuntimeError("Tombol Reset ADB tidak ditemukan.")
        self.reset_button = reset_button
        self._viewmodel = viewmodel
        self._unsubscribe_busy = viewmodel.is_busy.subscribe(self._set_reset_enabled)
        self._set_reset_enabled(viewmodel.is_busy.value)

    def dispose(self) -> None:
        self._unsubscribe_busy()

    def _set_reset_enabled(self, busy: bool) -> None:
        self.reset_button.setEnabled(not busy)

    def _confirm_reset(self) -> None:
        answer = QMessageBox.question(
            self,
            "Reset ADB",
            "Mulai ulang server ADB?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._viewmodel.reset_adb()
