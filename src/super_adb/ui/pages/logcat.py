from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QTimer,
)
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from super_adb.models.logcat_entry import LogcatEntry
from super_adb.ui.icons import load_icon
from super_adb.ui.theme.manager import ThemeManager
from super_adb.ui.theme.tokens import ThemeTokens
from super_adb.viewmodels.base import Observable
from super_adb.viewmodels.logcat_viewmodel import LogcatViewModel

_DISABLED_DEVICE_TOOLTIP = "Pilih perangkat ADB berstatus device terlebih dahulu."
_ROOT_INDEX = QModelIndex()


class LogcatTableModel(QAbstractTableModel):
    HEADERS = ("Waktu", "PID", "Level", "Tag", "Pesan")

    def __init__(
        self,
        tokens: ThemeTokens,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._entries: list[LogcatEntry] = []
        self._color_map = self._build_color_map(tokens)

    @staticmethod
    def _build_color_map(tokens: ThemeTokens) -> dict[str, str]:
        return {
            "V": tokens.muted,
            "D": tokens.muted,
            "I": tokens.text,
            "W": tokens.warning,
            "E": tokens.danger,
            "F": tokens.danger,
            "M": tokens.muted,
        }

    def set_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._color_map = self._build_color_map(tokens)
        if self._entries:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._entries) - 1, len(self.HEADERS) - 1),
                [Qt.ItemDataRole.ForegroundRole],
            )

    def rowCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        if parent.isValid():
            return 0
        return len(self._entries)

    def columnCount(
        self,
        parent: QModelIndex | QPersistentModelIndex = _ROOT_INDEX,
    ) -> int:
        if parent.isValid():
            return 0
        return len(self.HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if not index.isValid() or not (0 <= index.row() < len(self._entries)):
            return None
        entry = self._entries[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return entry.time or ""
            if column == 1:
                return str(entry.pid) if entry.pid is not None else ""
            if column == 2:
                return entry.level
            if column == 3:
                return entry.tag
            if column == 4:
                return entry.message
        elif role == Qt.ItemDataRole.ForegroundRole:
            color_hex = self._color_map.get(entry.level, self._tokens.text)
            from PySide6.QtGui import QColor

            return QColor(color_hex)
        elif role == Qt.ItemDataRole.FontRole:
            if entry.level == "F":
                font = QFont()
                font.setBold(True)
                return font
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        return None

    def reset_entries(self, entries: list[LogcatEntry]) -> None:
        self.beginResetModel()
        self._entries = list(entries)
        self.endResetModel()

    def append_batch(self, batch: list[LogcatEntry]) -> None:
        if not batch:
            return
        start_row = len(self._entries)
        end_row = start_row + len(batch) - 1
        self.beginInsertRows(QModelIndex(), start_row, end_row)
        self._entries.extend(batch)
        self.endInsertRows()

    def get_raw(self, row: int) -> str:
        if 0 <= row < len(self._entries):
            return self._entries[row].raw
        return ""


class LogcatPage(QWidget):
    def __init__(
        self,
        viewmodel: LogcatViewModel,
        theme_manager: ThemeManager,
        can_run_device_commands: Observable[bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("logcatPage")
        self._viewmodel = viewmodel
        self._theme_manager = theme_manager
        self._can_run = can_run_device_commands
        self._unsubscribers: list[Callable[[], None]] = []
        self._auto_scroll = True
        self._pending_batch: list[LogcatEntry] = []

        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(50)  # 20 Hz (paling banyak 20 Hz)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending_batch)

        self._tag_timer = QTimer(self)
        self._tag_timer.setInterval(250)  # Debounce 250 ms di View
        self._tag_timer.setSingleShot(True)
        self._tag_timer.timeout.connect(self._apply_tag_filter)

        self._search_timer = QTimer(self)
        self._search_timer.setInterval(250)  # Debounce 250 ms di View
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._apply_search_filter)

        self._build_ui()
        self._connect_signals()
        self._on_running_changed(self._viewmodel.running.value)
        self._on_paused_changed(self._viewmodel.paused.value)
        if self._can_run is not None:
            self._on_can_run_changed(self._can_run.value)
        self._update_status()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # 1. Toolbar
        toolbar = QFrame(self)
        toolbar.setObjectName("logcatToolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(8, 6, 8, 6)
        toolbar_layout.setSpacing(8)

        self.start_stop_button = QPushButton("Mulai", toolbar)
        self.start_stop_button.setObjectName("logcatStartStop")
        self.start_stop_button.setProperty("variant", "primary")
        self.start_stop_button.clicked.connect(self._toggle_start_stop)
        toolbar_layout.addWidget(self.start_stop_button)

        self.pause_resume_button = QPushButton("Jeda", toolbar)
        self.pause_resume_button.setObjectName("logcatPauseResume")
        self.pause_resume_button.setEnabled(False)
        self.pause_resume_button.clicked.connect(self._viewmodel.toggle_pause)
        toolbar_layout.addWidget(self.pause_resume_button)

        self.clear_view_button = QPushButton("Bersihkan", toolbar)
        self.clear_view_button.setObjectName("logcatClearView")
        self.clear_view_button.setToolTip("Bersihkan tampilan logcat saat ini")
        self.clear_view_button.clicked.connect(self._viewmodel.clear_view)
        toolbar_layout.addWidget(self.clear_view_button)

        self.clear_device_buffer_button = QPushButton("Hapus Buffer HP", toolbar)
        self.clear_device_buffer_button.setObjectName("logcatClearDeviceBuffer")
        self.clear_device_buffer_button.setToolTip("Hapus buffer logcat pada perangkat")
        self.clear_device_buffer_button.clicked.connect(self._confirm_clear_device_buffer)
        toolbar_layout.addWidget(self.clear_device_buffer_button)

        self.dump_button = QPushButton("Ambil 2000 Terakhir", toolbar)
        self.dump_button.setObjectName("logcatDumpRecent")
        self.dump_button.setToolTip("Ambil 2000 baris logcat terakhir dari perangkat")
        self.dump_button.clicked.connect(lambda: self._viewmodel.dump_recent(2000))
        toolbar_layout.addWidget(self.dump_button)

        self.export_button = QPushButton("Simpan ke Berkas", toolbar)
        self.export_button.setObjectName("logcatExport")
        self.export_button.setToolTip("Simpan log yang tampil ke berkas teks")
        self.export_button.clicked.connect(self._export_to_file)
        toolbar_layout.addWidget(self.export_button)

        toolbar_layout.addStretch(1)

        self.scroll_bottom_button = QPushButton("Ke bawah", toolbar)
        self.scroll_bottom_button.setObjectName("logcatScrollBottom")
        self.scroll_bottom_button.setToolTip("Gulir ke dasar tampilan")
        self.scroll_bottom_button.clicked.connect(self._scroll_to_bottom)
        self.scroll_bottom_button.setVisible(False)
        toolbar_layout.addWidget(self.scroll_bottom_button)

        layout.addWidget(toolbar)

        # 2. Filter Bar
        filter_bar = QFrame(self)
        filter_bar.setObjectName("logcatFilterBar")
        filter_layout = QHBoxLayout(filter_bar)
        filter_layout.setContentsMargins(8, 6, 8, 6)
        filter_layout.setSpacing(8)

        level_label = QLabel("Level:", filter_bar)
        filter_layout.addWidget(level_label)

        self.level_combo = QComboBox(filter_bar)
        self.level_combo.setObjectName("logcatLevelCombo")
        self.level_combo.addItems(["V", "D", "I", "W", "E", "F"])
        self.level_combo.setCurrentText(self._viewmodel.min_level.value)
        self.level_combo.currentTextChanged.connect(self._viewmodel.set_min_level)
        filter_layout.addWidget(self.level_combo)

        self.tag_input = QLineEdit(filter_bar)
        self.tag_input.setObjectName("logcatTagInput")
        self.tag_input.setPlaceholderText("Filter Tag...")
        self.tag_input.textChanged.connect(lambda _: self._tag_timer.start(250))
        filter_layout.addWidget(self.tag_input, 1)

        self.search_input = QLineEdit(filter_bar)
        self.search_input.setObjectName("logcatSearchInput")
        self.search_input.setPlaceholderText("Cari Teks...")
        self.search_input.textChanged.connect(lambda _: self._search_timer.start(250))
        filter_layout.addWidget(self.search_input, 2)

        layout.addWidget(filter_bar)

        # 3. Virtual Table View
        self._model = LogcatTableModel(self._theme_manager.tokens, self)
        self._table = QTableView(self)
        self._table.setObjectName("logcatTable")
        self._table.setModel(self._model)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.setShowGrid(False)
        self._table.setWordWrap(False)

        header = self._table.horizontalHeader()
        header.setObjectName("logcatHeader")
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._table.setColumnWidth(0, 135)
        self._table.setColumnWidth(1, 55)
        self._table.setColumnWidth(2, 45)
        self._table.setColumnWidth(3, 130)

        vertical_header = self._table.verticalHeader()
        vertical_header.setVisible(False)
        vertical_header.setDefaultSectionSize(22)

        self._table.verticalScrollBar().valueChanged.connect(self._on_scroll_changed)

        copy_shortcut = QShortcut(QKeySequence.StandardKey.Copy, self._table)
        copy_shortcut.activated.connect(self._copy_selected_rows)

        layout.addWidget(self._table, 1)

        # 4. Status Bar
        self.status_label = QLabel("Siap - 0 baris (tampil 0)", self)
        self.status_label.setObjectName("logcatStatus")
        layout.addWidget(self.status_label)

        self._refresh_icons(self._theme_manager.tokens)

    def _connect_signals(self) -> None:
        self._unsubscribers.extend(
            [
                self._viewmodel.running.subscribe(self._on_running_changed),
                self._viewmodel.paused.subscribe(self._on_paused_changed),
                self._viewmodel.total_count.subscribe(lambda _: self._update_status()),
                self._viewmodel.visible_count.subscribe(lambda _: self._update_status()),
                self._viewmodel.status.subscribe(self._on_status_message),
                self._viewmodel.batch_appended.connect(self._on_batch_appended),
                self._viewmodel.reset.connect(self._on_reset),
            ]
        )
        if self._can_run is not None:
            self._unsubscribers.append(
                self._can_run.subscribe(self._on_can_run_changed)
            )
        self._theme_manager.themeChanged.connect(self._on_theme_changed)

    def _refresh_icons(self, tokens: ThemeTokens) -> None:
        play_color = tokens.accent_text if self._viewmodel.running.value is False else tokens.text
        self.start_stop_button.setIcon(
            load_icon(
                "square.svg" if self._viewmodel.running.value else "play.svg",
                tokens.danger_fill_text if self._viewmodel.running.value else play_color,
                16,
            )
        )
        self.pause_resume_button.setIcon(
            load_icon(
                "play.svg" if self._viewmodel.paused.value else "pause.svg",
                tokens.text,
                16,
            )
        )
        self.clear_view_button.setIcon(load_icon("trash-2.svg", tokens.text, 16))
        self.clear_device_buffer_button.setIcon(load_icon("trash-2.svg", tokens.text, 16))
        self.dump_button.setIcon(load_icon("download.svg", tokens.text, 16))
        self.export_button.setIcon(load_icon("download.svg", tokens.text, 16))
        self.scroll_bottom_button.setIcon(load_icon("arrow-down.svg", tokens.text, 16))

    def _on_theme_changed(self, tokens: ThemeTokens) -> None:
        self._model.set_tokens(tokens)
        self._refresh_icons(tokens)

    def _toggle_start_stop(self) -> None:
        if self._viewmodel.running.value:
            self._viewmodel.stop()
        else:
            self._viewmodel.start()

    def _on_running_changed(self, running: bool) -> None:
        tokens = self._theme_manager.tokens
        if running:
            self.start_stop_button.setText("Berhenti")
            self.start_stop_button.setProperty("variant", "danger")
            self.start_stop_button.setToolTip("Hentikan stream logcat")
            self.pause_resume_button.setEnabled(True)
        else:
            self.start_stop_button.setText("Mulai")
            self.start_stop_button.setProperty("variant", "primary")
            self.start_stop_button.setToolTip("Mulai stream logcat")
            self.pause_resume_button.setEnabled(False)

        self.start_stop_button.style().unpolish(self.start_stop_button)
        self.start_stop_button.style().polish(self.start_stop_button)
        self._refresh_icons(tokens)
        if self._can_run is not None and not self._can_run.value:
            self._apply_device_disabled_state()
        self._update_status()

    def _on_paused_changed(self, paused: bool) -> None:
        tokens = self._theme_manager.tokens
        if paused:
            self.pause_resume_button.setText("Lanjut")
            self.pause_resume_button.setToolTip("Lanjutkan stream logcat")
        else:
            self.pause_resume_button.setText("Jeda")
            self.pause_resume_button.setToolTip("Jeda stream logcat")
        self._refresh_icons(tokens)
        self._update_status()

    def _on_can_run_changed(self, can_run: bool) -> None:
        if can_run:
            self.start_stop_button.setEnabled(True)
            self.clear_device_buffer_button.setEnabled(True)
            self.dump_button.setEnabled(True)
            self._on_running_changed(self._viewmodel.running.value)
            self.clear_device_buffer_button.setToolTip("Hapus buffer logcat pada perangkat")
            self.dump_button.setToolTip("Ambil 2000 baris logcat terakhir dari perangkat")
        else:
            self._apply_device_disabled_state()

    def _apply_device_disabled_state(self) -> None:
        self.start_stop_button.setEnabled(False)
        self.start_stop_button.setToolTip(_DISABLED_DEVICE_TOOLTIP)
        self.clear_device_buffer_button.setEnabled(False)
        self.clear_device_buffer_button.setToolTip(_DISABLED_DEVICE_TOOLTIP)
        self.dump_button.setEnabled(False)
        self.dump_button.setToolTip(_DISABLED_DEVICE_TOOLTIP)

    def _on_batch_appended(self, entries: list[LogcatEntry]) -> None:
        self._pending_batch.extend(entries)
        if not self._flush_timer.isActive():
            self._flush_timer.start(50)

    def _flush_pending_batch(self) -> None:
        if not self._pending_batch:
            return
        batch = self._pending_batch
        self._pending_batch = []
        self._model.append_batch(batch)
        if self._auto_scroll:
            self._table.scrollToBottom()

    def _on_reset(self, _: None = None) -> None:
        self._flush_timer.stop()
        self._pending_batch.clear()
        self._model.reset_entries(self._viewmodel.snapshot_visible())
        if self._auto_scroll:
            self._table.scrollToBottom()

    def flush(self) -> None:
        """Segera pasang entri pending ke model (berguna untuk pengujian)."""
        if self._flush_timer.isActive():
            self._flush_timer.stop()
        self._flush_pending_batch()

    def _on_scroll_changed(self, value: int) -> None:
        scrollbar = self._table.verticalScrollBar()
        at_bottom = value >= (scrollbar.maximum() - 4)
        self._auto_scroll = at_bottom
        self.scroll_bottom_button.setVisible(not at_bottom)

    def _scroll_to_bottom(self) -> None:
        self._auto_scroll = True
        self._table.scrollToBottom()
        self.scroll_bottom_button.setVisible(False)

    def _apply_tag_filter(self) -> None:
        self._viewmodel.set_tag_query(self.tag_input.text().strip())

    def _apply_search_filter(self) -> None:
        self._viewmodel.set_text_query(self.search_input.text().strip())

    def _copy_selected_rows(self) -> None:
        selection_model = self._table.selectionModel()
        if selection_model is None:
            return
        selected_indexes = selection_model.selectedRows()
        if not selected_indexes:
            return
        rows = sorted(index.row() for index in selected_indexes)
        lines = [self._model.get_raw(row) for row in rows]
        text = "\n".join(lines)
        QApplication.clipboard().setText(text)

    def _confirm_clear_device_buffer(self) -> None:
        reply = QMessageBox.question(
            self,
            "Konfirmasi Hapus Buffer",
            "Hapus buffer logcat pada perangkat? Riwayat log sistem di HP akan dikosongkan.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._viewmodel.clear_device_buffer()

    def _export_to_file(self) -> None:
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Simpan Logcat",
            "",
            "Log Files (*.txt *.log);;Semua Berkas (*)",
        )
        if not file_path:
            return
        target = Path(file_path)
        if target.exists():
            reply = QMessageBox.question(
                self,
                "Konfirmasi Timpa Berkas",
                f"Berkas '{target.name}' sudah ada. Apakah Anda ingin menimpanya?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        self._viewmodel.export_visible(file_path, overwrite=True)

    def _update_status(self) -> None:
        total = self._format_number(self._viewmodel.total_count.value)
        visible = self._format_number(self._viewmodel.visible_count.value)
        if self._viewmodel.running.value:
            prefix = "Dijeda" if self._viewmodel.paused.value else "Berjalan"
        else:
            prefix = "Berhenti" if self._viewmodel.total_count.value > 0 else "Siap"
        self.status_label.setText(f"{prefix} - {total} baris (tampil {visible})")

    def _on_status_message(self, message: str) -> None:
        self._update_status()

    @staticmethod
    def _format_number(number: int) -> str:
        return f"{number:,}".replace(",", ".")

    def dispose(self) -> None:
        self._flush_timer.stop()
        self._tag_timer.stop()
        self._search_timer.stop()
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()
