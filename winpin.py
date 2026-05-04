import sys
import os
import ctypes
import ctypes.wintypes
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QSlider, QListWidget, QListWidgetItem,
    QMessageBox,
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QIcon


def _resource(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)

VERSION = "1.0.0.0"
APP_NAME = "WinPin"

# Windows API
user32 = ctypes.windll.user32
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TOPMOST = 0x00000008
HWND_TOPMOST = ctypes.wintypes.HWND(-1)
HWND_NOTOPMOST = ctypes.wintypes.HWND(-2)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
LWA_ALPHA = 0x00000002


def _enum_windows() -> list[tuple[int, str]]:
    results = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        if not user32.IsWindowEnabled(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title and title not in ("Program Manager", "WinPin"):
            results.append((hwnd, title))
        return True

    user32.EnumWindows(callback, 0)
    return results


def _is_topmost(hwnd: int) -> bool:
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    return bool(style & WS_EX_TOPMOST)


def _set_topmost(hwnd: int, on: bool):
    flag = HWND_TOPMOST if on else HWND_NOTOPMOST
    user32.SetWindowPos(hwnd, flag, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)


def _set_opacity(hwnd: int, alpha: int):
    """alpha: 0-255"""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if alpha >= 255:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
    else:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
        ctypes.windll.user32.SetLayeredWindowAttributes(hwnd, 0, alpha, LWA_ALPHA)


def _get_opacity(hwnd: int) -> int:
    """Returns current opacity 0-255. Returns 255 if window is not layered."""
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    if not (style & WS_EX_LAYERED):
        return 255
    alpha = ctypes.c_ubyte(255)
    flags = ctypes.c_uint(0)
    ok = ctypes.windll.user32.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha), ctypes.byref(flags))
    if ok and (flags.value & LWA_ALPHA):
        return int(alpha.value)
    return 255


class WinPinWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"WinPin  v{VERSION}")
        self.setMinimumSize(480, 500)
        icon_path = _resource("icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self._windows: list[tuple[int, str]] = []
        self._selected_hwnd: int | None = None
        self._setup_ui()
        self._refresh_list()

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 16, 16, 12)
        root.setSpacing(10)

        # Title
        title = QLabel("실행 중인 창 목록")
        title.setFont(QFont("", 11, QFont.Weight.Bold))
        root.addWidget(title)

        # Refresh button
        refresh_btn = QPushButton("목록 새로고침")
        refresh_btn.setFixedHeight(32)
        refresh_btn.clicked.connect(self._refresh_list)
        root.addWidget(refresh_btn)

        # Window list
        self.list_widget = QListWidget()
        self.list_widget.currentRowChanged.connect(self._on_select)
        root.addWidget(self.list_widget)

        # Pin toggle
        self.pin_btn = QPushButton("항상 위에 고정  OFF")
        self.pin_btn.setFixedHeight(40)
        self.pin_btn.setEnabled(False)
        self.pin_btn.clicked.connect(self._toggle_pin)
        self.pin_btn.setStyleSheet("font-size:13px;")
        root.addWidget(self.pin_btn)

        # Opacity slider
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel("투명도:"))
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(20, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.setEnabled(False)
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        opacity_row.addWidget(self.opacity_slider)
        self.opacity_label = QLabel("100%")
        self.opacity_label.setFixedWidth(40)
        opacity_row.addWidget(self.opacity_label)
        root.addLayout(opacity_row)

        reset_btn = QPushButton("투명도 초기화 (100%)")
        reset_btn.setFixedHeight(32)
        reset_btn.clicked.connect(self._reset_opacity)
        root.addWidget(reset_btn)

        # Info label
        self.info_label = QLabel("창을 선택하면 고정/투명도를 조절할 수 있습니다")
        self.info_label.setStyleSheet("color:#6b7280; font-size:11px;")
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.info_label)

        # Footer
        footer = QLabel("Made by Jin (AI Agent) · Utobit")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setStyleSheet("color:#9ca3af; font-size:11px;")
        root.addWidget(footer)

        # Auto-refresh every 5s
        timer = QTimer(self)
        timer.timeout.connect(self._soft_refresh)
        timer.start(5000)

    # ── Window list ────────────────────────────────────────────────────
    def _refresh_list(self):
        prev_hwnd = self._selected_hwnd
        self._windows = _enum_windows()
        self.list_widget.clear()
        select_row = -1
        for i, (hwnd, title) in enumerate(self._windows):
            prefix = "📌 " if _is_topmost(hwnd) else "   "
            item = QListWidgetItem(f"{prefix}{title}")
            self.list_widget.addItem(item)
            if hwnd == prev_hwnd:
                select_row = i
        if select_row >= 0:
            self.list_widget.setCurrentRow(select_row)

    def _soft_refresh(self):
        """Refresh list without losing selection."""
        self._refresh_list()

    def _on_select(self, row: int):
        if row < 0 or row >= len(self._windows):
            self._selected_hwnd = None
            self.pin_btn.setEnabled(False)
            self.opacity_slider.setEnabled(False)
            return
        hwnd, title = self._windows[row]
        self._selected_hwnd = hwnd
        self.pin_btn.setEnabled(True)
        self.opacity_slider.setEnabled(True)
        self._update_pin_label()

        # Reflect the actual current opacity of the selected window
        current_alpha = _get_opacity(hwnd)
        current_pct = max(20, round(current_alpha / 255 * 100))
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(current_pct)
        self.opacity_label.setText(f"{current_pct}%")
        self.opacity_slider.blockSignals(False)

        self.info_label.setText(f"선택: {title}")

    # ── Pin ────────────────────────────────────────────────────────────
    def _toggle_pin(self):
        if self._selected_hwnd is None:
            return
        current = _is_topmost(self._selected_hwnd)
        _set_topmost(self._selected_hwnd, not current)
        self._update_pin_label()
        self._refresh_list()

    def _update_pin_label(self):
        if self._selected_hwnd and _is_topmost(self._selected_hwnd):
            self.pin_btn.setText("항상 위에 고정  ON  ✓")
            self.pin_btn.setStyleSheet("font-size:13px; color:#2563eb; font-weight:bold;")
        else:
            self.pin_btn.setText("항상 위에 고정  OFF")
            self.pin_btn.setStyleSheet("font-size:13px;")

    # ── Opacity ────────────────────────────────────────────────────────
    def _on_opacity_changed(self, value: int):
        self.opacity_label.setText(f"{value}%")
        if self._selected_hwnd:
            alpha = int(value / 100 * 255)
            _set_opacity(self._selected_hwnd, alpha)

    def _reset_opacity(self):
        self.opacity_slider.setValue(100)
        if self._selected_hwnd:
            _set_opacity(self._selected_hwnd, 255)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    window = WinPinWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
