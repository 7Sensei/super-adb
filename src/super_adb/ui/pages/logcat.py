from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from super_adb.ui.theme.manager import ThemeManager
from super_adb.viewmodels.logcat_viewmodel import LogcatViewModel


class LogcatPage(QWidget):
    def __init__(
        self,
        viewmodel: LogcatViewModel,
        theme_manager: ThemeManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("logcatPage")
        self._viewmodel = viewmodel
        self._theme_manager = theme_manager

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._placeholder = QLabel("Halaman Logcat", self)
        self._placeholder.setObjectName("logcatPlaceholder")
        layout.addWidget(self._placeholder)
