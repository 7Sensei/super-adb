from PySide6.QtWidgets import QDialog, QWidget

from super_adb.ui.dialogs import InstallDialog, UninstallDialog
from super_adb.ui.pages.actions import ActionDefinition, ActionPage
from super_adb.ui.theme.manager import ThemeManager
from super_adb.viewmodels.main_viewmodel import MainViewModel


class AppsPage(ActionPage):
    def __init__(
        self,
        viewmodel: MainViewModel,
        theme_manager: ThemeManager,
        parent: QWidget | None = None,
    ) -> None:
        actions: list[ActionDefinition] = [
            (
                "install-apk",
                "Pilih & Install APK",
                "Pilih file APK dari komputer untuk dipasang.",
                "download.svg",
                lambda: self._install_apk(viewmodel),
                "primary",
            ),
            (
                "list-apps",
                "List Semua Aplikasi",
                "Tampilkan daftar package pada perangkat.",
                "package.svg",
                viewmodel.list_apps,
                "default",
            ),
            (
                "uninstall-app",
                "Uninstall Aplikasi",
                "Masukkan nama package aplikasi yang akan dihapus.",
                "trash-2.svg",
                lambda: self._uninstall_app(viewmodel),
                "danger",
            ),
        ]
        super().__init__(actions, theme_manager, parent)

    def _install_apk(self, viewmodel: MainViewModel) -> None:
        dialog = InstallDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            viewmodel.install_apks(dialog.selected_apks, dialog.options)

    def _uninstall_app(self, viewmodel: MainViewModel) -> None:
        dialog = UninstallDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            viewmodel.uninstall_app(dialog.package_name, dialog.keep_data)
