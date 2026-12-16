"""标注工具栏：工具 / 颜色 / 线宽字号 / 撤销重做。

来源：Snipdraw（MIT License，见 LICENSE-Snipdraw.txt），按图文工作台做了精简。
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

TOOLS: list[tuple[str, str, str]] = [
    ("move", "移动", "V"),
    ("rect", "矩形", "R"),
    ("ellipse", "椭圆", "E"),
    ("arrow", "箭头", "A"),
    ("pen", "画笔", "P"),
    ("highlight", "高亮", "H"),
    ("text", "文字", "T"),
    ("mosaic", "马赛克", "M"),
    ("badge", "序号", "N"),
]

COLORS = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759", "#2f7cf6", "#ffffff", "#000000"]

STYLE_SHEET = """
QFrame#annotationToolbar {
    background: #232326;
    border: 1px solid #3a3a3f;
    border-radius: 10px;
}
QFrame#annotationToolbar QLabel {
    color: #c9ccd1;
    font-size: 12px;
    background: transparent;
}
QFrame#annotationToolbar QToolButton {
    color: #e8e8e8;
    border: none;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}
QFrame#annotationToolbar QToolButton:hover { background: rgba(255, 255, 255, 0.14); }
QFrame#annotationToolbar QToolButton:checked { background: #2f7cf6; color: #ffffff; }
QFrame#annotationToolbar QToolButton:disabled { color: rgba(255, 255, 255, 0.3); }
QFrame#annotationToolbar QSpinBox {
    background: #1a1a1d;
    color: #e8e8e8;
    border: 1px solid #3a3a3f;
    border-radius: 5px;
    padding: 2px 4px;
    min-width: 44px;
}
"""


class AnnotationToolbar(QFrame):
    toolChanged = Signal(str)
    styleChanged = Signal()
    undoRequested = Signal()
    redoRequested = Signal()
    clearRequested = Signal()
    zoomInRequested = Signal()
    zoomOutRequested = Signal()
    zoomFitRequested = Signal()

    def __init__(self, color: QColor, width: int = 4, font_size: int = 22,
                 mosaic_block: int = 8, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("annotationToolbar")
        self.setStyleSheet(STYLE_SHEET)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._tool = "rect"
        self._color = QColor(color)

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 7, 10, 7)
        root.setSpacing(6)

        tools_row = QHBoxLayout()
        tools_row.setSpacing(2)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QToolButton] = {}
        for key, label, shortcut in TOOLS:
            button = QToolButton(self)
            button.setText(label)
            button.setCheckable(True)
            button.setToolTip(f"{label}（{shortcut}）")
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _=False, k=key: self.select_tool(k))
            self._group.addButton(button)
            self._buttons[key] = button
            tools_row.addWidget(button)
            if key == "rect":
                button.setChecked(True)

        tools_row.addStretch(1)
        self.undo_button = self._action(tools_row, "撤销", "Ctrl+Z", self.undoRequested)
        self.redo_button = self._action(tools_row, "重做", "Ctrl+Shift+Z", self.redoRequested)
        self._action(tools_row, "清空", "", self.clearRequested)
        root.addLayout(tools_row)

        style_row = QHBoxLayout()
        style_row.setSpacing(4)
        self._color_buttons: list[QToolButton] = []
        for value in COLORS:
            swatch = QToolButton(self)
            swatch.setFixedSize(QSize(18, 18))
            swatch.setCheckable(True)
            swatch.setToolTip(value)
            swatch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            swatch.setStyleSheet(
                f"QToolButton {{ background: {value}; border: 1px solid rgba(255,255,255,0.35);"
                f" border-radius: 4px; }}"
                f" QToolButton:checked {{ border: 2px solid #ffffff; }}"
            )
            swatch.clicked.connect(lambda _=False, v=value: self._select_color(v))
            self._color_buttons.append(swatch)
            style_row.addWidget(swatch)
        self._select_color(self._color.name())

        style_row.addSpacing(12)
        style_row.addWidget(QLabel("粗细", self))
        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(1, 12)
        self.width_spin.setValue(int(width))
        self.width_spin.setToolTip("线条粗细（按截图像素计算）")
        self.width_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.width_spin.valueChanged.connect(lambda _v: self.styleChanged.emit())
        style_row.addWidget(self.width_spin)

        style_row.addWidget(QLabel("字号", self))
        self.font_spin = QSpinBox(self)
        self.font_spin.setRange(10, 96)
        self.font_spin.setValue(int(font_size))
        self.font_spin.setToolTip("文字 / 序号大小（按截图像素计算），工具下滚轮可快速调整")
        self.font_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.font_spin.valueChanged.connect(lambda _v: self.styleChanged.emit())
        style_row.addWidget(self.font_spin)

        style_row.addWidget(QLabel("马赛克", self))
        self.mosaic_spin = QSpinBox(self)
        self.mosaic_spin.setRange(2, 40)
        self.mosaic_spin.setValue(int(mosaic_block))
        self.mosaic_spin.setToolTip("马赛克颗粒大小，工具下滚轮可快速调整")
        self.mosaic_spin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.mosaic_spin.valueChanged.connect(lambda _v: self.styleChanged.emit())
        style_row.addWidget(self.mosaic_spin)
        style_row.addStretch(1)

        self._action(style_row, "缩小", "Ctrl+滚轮 / Ctrl+-", self.zoomOutRequested)
        self._zoom_label = QLabel("100%", self)
        self._zoom_label.setMinimumWidth(46)
        self._zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        style_row.addWidget(self._zoom_label)
        self._action(style_row, "放大", "Ctrl+滚轮 / Ctrl++", self.zoomInRequested)
        self._action(style_row, "适应", "Ctrl+0", self.zoomFitRequested)

        root.addLayout(style_row)

        self.set_undo_state(False, False)

    def _action(self, row: QHBoxLayout, text: str, tip: str, signal) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        if tip:
            button.setToolTip(f"{text}（{tip}）")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(signal.emit)
        row.addWidget(button)
        return button

    def _select_tool(self, key: str) -> None:
        self._tool = key
        self.toolChanged.emit(key)

    def select_tool(self, key: str) -> None:
        button = self._buttons.get(key)
        if button is None:
            return
        button.setChecked(True)
        self._select_tool(key)

    def _select_color(self, value: str) -> None:
        self._color = QColor(value)
        for button in self._color_buttons:
            button.setChecked(button.toolTip().lower() == value.lower())
        self.styleChanged.emit()

    def current_tool(self) -> str:
        return self._tool

    def color(self) -> QColor:
        return QColor(self._color)

    def line_width(self) -> float:
        return float(self.width_spin.value())

    def font_size(self) -> int:
        return int(self.font_spin.value())

    def mosaic_block(self) -> int:
        return int(self.mosaic_spin.value())

    def set_undo_state(self, can_undo: bool, can_redo: bool) -> None:
        self.undo_button.setEnabled(can_undo)
        self.redo_button.setEnabled(can_redo)

    def set_zoom_percent(self, percent: int) -> None:
        self._zoom_label.setText(f"{max(1, int(percent))}%")
