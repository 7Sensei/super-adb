from PySide6.QtWidgets import QComboBox, QDialog, QWidget

from super_adb.ui.dialogs import InstallDialog, UninstallDialog
from super_adb.ui.pages.actions import ActionDefinition, ActionPage
from super_adb.ui.theme.manager import ThemeManager
from super_adb.ui.widgets.action_card import ActionCard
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
                "Pilih jenis package untuk ditampilkan dari perangkat.",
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
        list_apps_card = next(
            (
                card
                for card in self.findChildren(ActionCard)
                if card.action_id == "list-apps"
            ),
            None,
        )
        if list_apps_card is None:
            raise RuntimeError("Kartu List Semua Aplikasi tidak ditemukan.")
        self.package_type_selector = QComboBox(list_apps_card)
        self.package_type_selector.setObjectName("packageTypeSelector")
        self.package_type_selector.addItem("Pilih jenis package", None)
        self.package_type_selector.addItem("Package sistem", "system")
        self.package_type_selector.addItem("Package terinstal", "installed")
        self.package_type_selector.currentIndexChanged.connect(
            lambda index: self._list_selected_packages(viewmodel, index)
        )
        list_apps_card.replace_action_button(self.package_type_selector)

    def _install_apk(self, viewmodel: MainViewModel) -> None:
        dialog = InstallDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            viewmodel.install_apks(dialog.selected_apks, dialog.options)

    def _uninstall_app(self, viewmodel: MainViewModel) -> None:
        dialog = UninstallDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            viewmodel.uninstall_app(dialog.package_name, dialog.keep_data)

    def _list_selected_packages(self, viewmodel: MainViewModel, index: int) -> None:
        package_type = self.package_type_selector.itemData(index)
        if package_type in {"system", "installed"}:
            viewmodel.list_apps(package_type)
