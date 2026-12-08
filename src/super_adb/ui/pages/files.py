from pathlib import Path, PurePosixPath

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from super_adb.models.log_entry import LogEntry
from super_adb.viewmodels.main_viewmodel import MainViewModel

_DEVICE_TOOLTIP = "Pilih perangkat ADB berstatus device terlebih dahulu."
_QUICK_REMOTE_PATHS = (
    "/sdcard/Download/",
    "/sdcard/DCIM/",
    "/sdcard/Pictures/",
    "/sdcard/Documents/",
)


class FilesPage(QWidget):
    def __init__(
        self,
        viewmodel: MainViewModel,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._viewmodel = viewmodel
        self._active_form: str | None = None
        self._unsubscribers = [
            viewmodel.can_run_device_commands.subscribe(self._device_availability_changed),
            viewmodel.log_line.connect(self._show_operation_error),
            viewmodel.is_busy.subscribe(self._operation_finished),
        ]

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setObjectName("filesPageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget(scroll)
        content.setObjectName("filesPageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 8, 8)
        layout.setSpacing(12)

        push_card = QFrame(content)
        push_card.setObjectName("card")
        push_layout = QVBoxLayout(push_card)
        push_layout.setContentsMargins(16, 14, 16, 14)
        push_layout.setSpacing(8)
        push_title = QLabel("Kirim ke HP (push)", push_card)
        push_title.setObjectName("panelTitle")
        push_layout.addWidget(push_title)

        local_row = QHBoxLayout()
        self.push_local_path = QLineEdit(push_card)
        self.push_local_path.setObjectName("pushLocalPath")
        self.push_local_path.setPlaceholderText("Pilih berkas atau folder lokal...")
        local_row.addWidget(self.push_local_path, 1)
        self.choose_file_button = QPushButton("Pilih berkas", push_card)
        self.choose_file_button.setObjectName("choosePushFile")
        self.choose_file_button.clicked.connect(self._choose_file)
        local_row.addWidget(self.choose_file_button)
        self.choose_push_folder_button = QPushButton("Pilih folder", push_card)
        self.choose_push_folder_button.setObjectName("choosePushFolder")
        self.choose_push_folder_button.clicked.connect(self._choose_push_folder)
        local_row.addWidget(self.choose_push_folder_button)
        push_layout.addLayout(local_row)

        destination_row = QHBoxLayout()
        self.push_remote_path = QComboBox(push_card)
        self.push_remote_path.setObjectName("pushRemotePath")
        self.push_remote_path.setEditable(True)
        self.push_remote_path.addItems(_QUICK_REMOTE_PATHS)
        self.push_remote_path.setCurrentText(_QUICK_REMOTE_PATHS[0])
        destination_row.addWidget(self.push_remote_path, 1)
        self.push_button = self._primary_button("Kirim", "pushFiles", push_card)
        self.push_button.clicked.connect(self._push_files)
        destination_row.addWidget(self.push_button)
        push_layout.addLayout(destination_row)

        self.push_error = self._error_label(push_card)
        push_layout.addWidget(self.push_error)
        help_text = QLabel(
            "Lokasi di HP diketik manual. Browser folder HP menyusul bersama fitur shell.",
            push_card,
        )
        help_text.setObjectName("mutedText")
        help_text.setWordWrap(True)
        push_layout.addWidget(help_text)
        layout.addWidget(push_card)

        pull_card = QFrame(content)
        pull_card.setObjectName("card")
        pull_layout = QVBoxLayout(pull_card)
        pull_layout.setContentsMargins(16, 14, 16, 14)
        pull_layout.setSpacing(8)
        pull_title = QLabel("Ambil dari HP (pull)", pull_card)
        pull_title.setObjectName("panelTitle")
        pull_layout.addWidget(pull_title)

        self.pull_remote_path = QLineEdit(pull_card)
        self.pull_remote_path.setObjectName("pullRemotePath")
        self.pull_remote_path.setPlaceholderText("Path berkas atau folder di HP...")
        pull_layout.addWidget(self.pull_remote_path)

        local_destination_row = QHBoxLayout()
        self.pull_local_folder = QLineEdit(pull_card)
        self.pull_local_folder.setObjectName("pullLocalFolder")
        self.pull_local_folder.setPlaceholderText("Pilih folder tujuan di komputer...")
        local_destination_row.addWidget(self.pull_local_folder, 1)
        self.choose_pull_folder_button = QPushButton("Pilih folder", pull_card)
        self.choose_pull_folder_button.setObjectName("choosePullFolder")
        self.choose_pull_folder_button.clicked.connect(self._choose_pull_folder)
        local_destination_row.addWidget(self.choose_pull_folder_button)
        self.pull_button = self._primary_button("Ambil", "pullFiles", pull_card)
        self.pull_button.clicked.connect(self._pull_files)
        local_destination_row.addWidget(self.pull_button)
        pull_layout.addLayout(local_destination_row)
        self.pull_error = self._error_label(pull_card)
        pull_layout.addWidget(self.pull_error)
        layout.addWidget(pull_card)
        layout.addStretch(1)

        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        self._device_availability_changed(viewmodel.can_run_device_commands.value)

    def dispose(self) -> None:
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()

    @staticmethod
    def _primary_button(text: str, object_name: str, parent: QWidget) -> QPushButton:
        button = QPushButton(text, parent)
        button.setObjectName(object_name)
        button.setProperty("variant", "primary")
        button.style().unpolish(button)
        button.style().polish(button)
        return button

    @staticmethod
    def _error_label(parent: QWidget) -> QLabel:
        label = QLabel("", parent)
        label.setObjectName("fileValidationError")
        label.setWordWrap(True)
        label.setVisible(False)
        return label

    def _device_availability_changed(self, available: bool) -> None:
        for button in (self.push_button, self.pull_button):
            button.setEnabled(available)
            button.setToolTip("" if available else _DEVICE_TOOLTIP)

    def _show_operation_error(self, entry: LogEntry) -> None:
        if entry.kind != "error" or self._active_form is None:
            return
        label = self.push_error if self._active_form == "push" else self.pull_error
        label.setText(entry.text.removeprefix("Error: "))
        label.setVisible(True)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Pilih berkas untuk dikirim")
        if path:
            self.push_local_path.setText(path)

    def _choose_push_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pilih folder untuk dikirim")
        if path:
            self.push_local_path.setText(path)

    def _choose_pull_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Pilih folder tujuan")
        if path:
            self.pull_local_folder.setText(path)

    def _push_files(self) -> None:
        self._active_form = "push"
        self.push_error.clear()
        self.push_error.setVisible(False)
        self._viewmodel.push(
            self.push_local_path.text(),
            self.push_remote_path.currentText(),
        )
        if not self._viewmodel.is_busy.value:
            self._active_form = None

    def _pull_files(self) -> None:
        self._active_form = "pull"
        self.pull_error.clear()
        self.pull_error.setVisible(False)
        remote = self.pull_remote_path.text()
        local_folder = self.pull_local_folder.text()
        name = PurePosixPath(remote.rstrip("/")).name
        if (
            name
            and Path(local_folder).is_dir()
            and Path(local_folder, name).is_file()
        ):
            answer = QMessageBox.question(
                self,
                "Timpa berkas?",
                f"Berkas {name} sudah ada. Timpa berkas tersebut?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._active_form = None
                return
        self._viewmodel.pull(remote, local_folder)
        if not self._viewmodel.is_busy.value:
            self._active_form = None

    def _operation_finished(self, busy: bool) -> None:
        if not busy:
            self._active_form = None
