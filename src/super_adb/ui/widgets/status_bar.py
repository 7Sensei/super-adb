from collections.abc import Callable

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class StatusBar(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
        cancel_operation: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statusStrip")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        self.status_label = QLabel("Siap")
        self.status_label.setObjectName("statusMessage")
        layout.addWidget(self.status_label, 1)

        self.busy_pill = QFrame(self)
        self.busy_pill.setObjectName("busyPill")
        self.busy_pill.setFixedWidth(144)
        pill_layout = QHBoxLayout(self.busy_pill)
        pill_layout.setContentsMargins(8, 4, 8, 4)
        pill_layout.setSpacing(6)
        self.busy_label = QLabel("SIAP", self.busy_pill)
        self.busy_label.setObjectName("busyLabel")
        pill_layout.addWidget(self.busy_label)
        pill_layout.addStretch(1)
        self.cancel_button = QPushButton("Batal", self.busy_pill)
        self.cancel_button.setObjectName("cancelOperation")
        self.cancel_button.setFixedWidth(48)
        self.cancel_button.setFixedHeight(24)
        self.cancel_button.setVisible(False)
        if cancel_operation is not None:
            self.cancel_button.clicked.connect(cancel_operation)
        pill_layout.addWidget(self.cancel_button)
        layout.addWidget(self.busy_pill)

        self.elapsed_label = QLabel("")
        self.elapsed_label.setObjectName("elapsedTime")
        layout.addWidget(self.elapsed_label)

        separator = QFrame(self)
        separator.setObjectName("statusSeparator")
        separator.setFrameShape(QFrame.Shape.VLine)
        layout.addWidget(separator)

        self.device_count = QLabel("0 perangkat")
        self.device_count.setObjectName("deviceCount")
        layout.addWidget(self.device_count)
        self._busy = False
        self._can_cancel = False

    def set_status(self, message: str) -> None:
        self.status_label.setText(message)

    def set_busy(self, busy: bool, elapsed: str = "") -> None:
        self._busy = busy
        self.busy_label.setText("BERJALAN" if busy else "SIAP")
        self.busy_pill.setProperty("active", busy)
        self.busy_pill.style().unpolish(self.busy_pill)
        self.busy_pill.style().polish(self.busy_pill)
        self.elapsed_label.setText(elapsed if busy else "")
        self._update_cancel_button()

    def set_can_cancel(self, can_cancel: bool) -> None:
        self._can_cancel = can_cancel
        self._update_cancel_button()

    def _update_cancel_button(self) -> None:
        self.cancel_button.setVisible(self._busy and self._can_cancel)

    def set_device_count(self, count: int) -> None:
        self.device_count.setText(f"{count} perangkat")
