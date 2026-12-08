from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QToolButton, QVBoxLayout, QWidget

from super_adb.ui.icons import load_icon
from super_adb.ui.theme.manager import ThemeManager
from super_adb.ui.theme.tokens import ThemeTokens


class ModeSidebar(QFrame):
    modeRequested = Signal(str)

    _MODES = (
        ("adb", "ADB", "plug-zap.svg"),
        ("shell", "Shell", "terminal.svg"),
        ("recovery", "Recovery", "refresh-cw.svg"),
        ("fastboot", "Fastboot", "zap.svg"),
    )

    def __init__(
        self,
        theme_manager: ThemeManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("modeSidebar")
        self.setFixedWidth(184)
        self._theme_manager = theme_manager
        self._current_mode = "adb"
        self._buttons: dict[str, QToolButton] = {}
        self._icon_names = {mode: icon for mode, _, icon in self._MODES}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 12)
        layout.setSpacing(8)

        title = QLabel("MODE", self)
        title.setObjectName("modeSidebarTitle")
        layout.addWidget(title)

        for mode, label, _icon_name in self._MODES:
            button = QToolButton(self)
            button.setObjectName(f"mode-{mode}")
            button.setText(label)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIconSize(QSize(20, 20))
            button.setFixedHeight(44)
            button.setCheckable(True)
            button.setAccessibleName(label)
            button.clicked.connect(
                lambda _checked=False, selected_mode=mode: self.modeRequested.emit(
                    selected_mode
                )
            )
            layout.addWidget(button)
            self._buttons[mode] = button

        layout.addStretch(1)
        self._theme_manager.themeChanged.connect(self._refresh_icons)
        self._refresh_icons(self._theme_manager.tokens)

    @property
    def current_mode(self) -> str:
        return self._current_mode

    def set_current_mode(self, mode: str) -> None:
        if mode not in self._buttons:
            raise ValueError(f"Mode tidak dikenal: {mode!r}")
        self._current_mode = mode
        for name, button in self._buttons.items():
            active = name == mode
            button.setChecked(active)
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_icons(self._theme_manager.tokens)

    def _refresh_icons(self, tokens: ThemeTokens) -> None:
        for mode, button in self._buttons.items():
            color = tokens.accent_text if mode == self._current_mode else tokens.muted
            button.setIcon(load_icon(self._icon_names[mode], color))
