from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from super_adb.viewmodels.validation import validate_host_port, validate_pairing_code


class InstallDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pilih & Install APK")
        self.setObjectName("installDialog")
        self._selected_apks: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        self.choose_apks_button = QPushButton("Pilih APK...", self)
        self.choose_apks_button.setObjectName("chooseInstallApks")
        self.choose_apks_button.clicked.connect(self._choose_apks)
        layout.addWidget(self.choose_apks_button)

        self.apk_list = QListWidget(self)
        self.apk_list.setObjectName("selectedApks")
        self.apk_list.setMinimumHeight(100)
        layout.addWidget(self.apk_list)

        self.reinstall_checkbox = QCheckBox("Pasang ulang dan simpan data (-r)", self)
        self.reinstall_checkbox.setObjectName("installOptionReinstall")
        layout.addWidget(self.reinstall_checkbox)
        self.downgrade_checkbox = QCheckBox("Izinkan downgrade (-d)", self)
        self.downgrade_checkbox.setObjectName("installOptionDowngrade")
        layout.addWidget(self.downgrade_checkbox)
        self.grant_permissions_checkbox = QCheckBox("Beri semua izin (-g)", self)
        self.grant_permissions_checkbox.setObjectName("installOptionGrantPermissions")
        layout.addWidget(self.grant_permissions_checkbox)
        self.test_only_checkbox = QCheckBox("Izinkan APK uji (-t)", self)
        self.test_only_checkbox.setObjectName("installOptionTestOnly")
        layout.addWidget(self.test_only_checkbox)

        help_text = QLabel(
            "Lebih dari satu APK dipasang sebagai satu aplikasi (split APK). "
            "Pilih satu APK per aplikasi.",
            self,
        )
        help_text.setObjectName("mutedText")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)

        self.validation_label = QLabel("", self)
        self.validation_label.setObjectName("dialogValidationError")
        self.validation_label.setWordWrap(True)
        self.validation_label.setVisible(False)
        layout.addWidget(self.validation_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("Batal", self)
        cancel_button.setObjectName("cancelInstall")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        self.install_button = QPushButton("Install", self)
        self.install_button.setObjectName("confirmInstall")
        self.install_button.setProperty("variant", "primary")
        self.install_button.style().unpolish(self.install_button)
        self.install_button.style().polish(self.install_button)
        self.install_button.clicked.connect(self._accept_install)
        buttons.addWidget(self.install_button)
        layout.addLayout(buttons)

    @property
    def selected_apks(self) -> list[str]:
        return list(self._selected_apks)

    @property
    def options(self) -> list[str]:
        return [
            option
            for checkbox, option in (
                (self.reinstall_checkbox, "-r"),
                (self.downgrade_checkbox, "-d"),
                (self.grant_permissions_checkbox, "-g"),
                (self.test_only_checkbox, "-t"),
            )
            if checkbox.isChecked()
        ]

    def _choose_apks(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Pilih APK",
            "",
            "APK Files (*.apk)",
        )
        if not paths:
            return
        self._selected_apks = paths
        self.apk_list.clear()
        self.apk_list.addItems(paths)
        self.validation_label.clear()
        self.validation_label.setVisible(False)

    def _accept_install(self) -> None:
        if not self._selected_apks:
            self.validation_label.setText("Pilih minimal satu berkas APK.")
            self.validation_label.setVisible(True)
            return
        self.accept()


class UninstallDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Uninstall App")
        self.setObjectName("uninstallDialog")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        self.package_input = QLineEdit(self)
        self.package_input.setObjectName("uninstallPackage")
        form.addRow("Nama package", self.package_input)
        layout.addLayout(form)

        self.keep_data_checkbox = QCheckBox("Simpan data aplikasi (-k)", self)
        self.keep_data_checkbox.setObjectName("uninstallKeepData")
        layout.addWidget(self.keep_data_checkbox)

        self.validation_label = QLabel("", self)
        self.validation_label.setObjectName("dialogValidationError")
        self.validation_label.setVisible(False)
        layout.addWidget(self.validation_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("Batal", self)
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        self.confirm_button = QPushButton("Uninstall", self)
        self.confirm_button.setObjectName("confirmUninstall")
        self.confirm_button.setProperty("variant", "danger")
        self.confirm_button.style().unpolish(self.confirm_button)
        self.confirm_button.style().polish(self.confirm_button)
        self.confirm_button.clicked.connect(self._accept_uninstall)
        buttons.addWidget(self.confirm_button)
        layout.addLayout(buttons)

    @property
    def package_name(self) -> str:
        return self.package_input.text()

    @property
    def keep_data(self) -> bool:
        return self.keep_data_checkbox.isChecked()

    def _accept_uninstall(self) -> None:
        if not self.package_name:
            self.validation_label.setText("Masukkan nama package.")
            self.validation_label.setVisible(True)
            return
        self.accept()


class PairDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pairing nirkabel")
        self.setObjectName("pairDialog")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        self.host_port_input = QLineEdit(self)
        self.host_port_input.setObjectName("pairHostPort")
        self.host_port_input.setPlaceholderText("192.0.2.1:37000")
        form.addRow("IP:port pairing", self.host_port_input)
        self.code_input = QLineEdit(self)
        self.code_input.setObjectName("pairingCode")
        self.code_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.code_input.setMaxLength(6)
        self.code_input.setPlaceholderText("6 digit")
        form.addRow("Kode pairing (6 digit)", self.code_input)
        layout.addLayout(form)

        help_text = QLabel(
            "Di HP: Opsi Pengembang > Debugging nirkabel > Pasangkan perangkat "
            "dengan kode pairing. Kode berlaku selama layar pairing di HP masih terbuka.",
            self,
        )
        help_text.setObjectName("mutedText")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)

        self.validation_label = QLabel("", self)
        self.validation_label.setObjectName("dialogValidationError")
        self.validation_label.setWordWrap(True)
        self.validation_label.setVisible(False)
        layout.addWidget(self.validation_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_button = QPushButton("Batal", self)
        cancel_button.setObjectName("cancelPairing")
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(cancel_button)
        self.pair_button = QPushButton("Pair", self)
        self.pair_button.setObjectName("confirmPairing")
        self.pair_button.setProperty("variant", "primary")
        self.pair_button.style().unpolish(self.pair_button)
        self.pair_button.style().polish(self.pair_button)
        self.pair_button.clicked.connect(self._accept_pairing)
        buttons.addWidget(self.pair_button)
        layout.addLayout(buttons)

    @property
    def host_port(self) -> str:
        return self.host_port_input.text()

    @property
    def pairing_code(self) -> str:
        return self.code_input.text()

    def _accept_pairing(self) -> None:
        try:
            validate_host_port(self.host_port)
            validate_pairing_code(self.pairing_code)
        except ValueError as error:
            self.validation_label.setText(str(error))
            self.validation_label.setVisible(True)
            return
        self.accept()


def ask_device_ip(parent: QWidget) -> str | None:
    value, accepted = QInputDialog.getText(
        parent,
        "Connect Wireless",
        "Masukkan IP:port perangkat (port berbeda dari pairing):",
        QLineEdit.EchoMode.Normal,
    )
    return value if accepted and value else None
