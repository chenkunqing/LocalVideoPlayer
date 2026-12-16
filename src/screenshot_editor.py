"""截图编辑器 — 标注、裁剪、文字、高亮、遮罩"""

import copy
import math
import os

from PySide6.QtCore import Qt, QPoint, QRect
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from theme import theme

TOOLS = [
    ("select", "选择"),
    ("arrow", "箭头"),
    ("rect", "方框"),
    ("ellipse", "圆形"),
    ("pen", "自由笔"),
    ("text", "文字"),
    ("highlight", "高亮"),
    ("mask", "遮罩"),
    ("crop", "裁剪"),
]

COLORS = [
    ("标注", "#f59e0b"),
    ("高亮", "#facc15"),
    ("文字", "#ffffff"),
    ("强调", "#ef4444"),
]


class ImageCanvas(QWidget):
    """截图绘制画布"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = QImage()
        self._original = QImage()
        self._shapes = []
        self._undo = []
        self._redo = []
        self._tool = "select"
        self._color = QColor("#f59e0b")
        self._font_size = 28
        self._drawing = False
        self._start = QPoint()
        self._end = QPoint()
        self._points = []
        self.setMouseTracking(True)
        self.setMinimumSize(640, 360)

    def load(self, path):
        image = QImage(path)
        if image.isNull():
            return False
        self._image = image.copy()
        self._original = image.copy()
        self._shapes = []
        self._undo = []
        self._redo = []
        self.update()
        return True

    def set_tool(self, tool):
        self._tool = tool
        self._drawing = False
        self.update()

    def set_color(self, color):
        self._color = QColor(color)

    def set_font_size(self, size):
        self._font_size = max(8, int(size))

    def _image_rect(self):
        if self._image.isNull():
            return QRect()
        ratio = min(
            self.width() / max(self._image.width(), 1),
            self.height() / max(self._image.height(), 1),
        )
        width = int(self._image.width() * ratio)
        height = int(self._image.height() * ratio)
        return QRect((self.width() - width) // 2, (self.height() - height) // 2, width, height)

    def _to_image_point(self, point):
        rect = self._image_rect()
        if not rect.width() or not rect.height():
            return QPoint()
        x = (point.x() - rect.left()) * self._image.width() / rect.width()
        y = (point.y() - rect.top()) * self._image.height() / rect.height()
        return QPoint(int(round(x)), int(round(y)))

    def _push_history(self):
        self._undo.append((self._image.copy(), copy.deepcopy(self._shapes)))
        self._redo.clear()

    def undo(self):
        if not self._undo:
            return False
        self._redo.append((self._image.copy(), copy.deepcopy(self._shapes)))
        image, shapes = self._undo.pop()
        self._image = image
        self._shapes = shapes
        self.update()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append((self._image.copy(), copy.deepcopy(self._shapes)))
        image, shapes = self._redo.pop()
        self._image = image
        self._shapes = shapes
        self.update()
        return True

    def reset(self):
        self._push_history()
        self._image = self._original.copy()
        self._shapes = []
        self.update()

    def render_image(self):
        image = QImage(self._image.size(), QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.drawImage(0, 0, self._image)
        for shape in self._shapes:
            self._draw_shape(painter, shape)
        painter.end()
        return image

    def save(self, path):
        if self._image.isNull():
            return False
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        return self.render_image().save(path, "JPG", 95)

    def _draw_shape(self, painter, shape):
        kind = shape["type"]
        color = QColor(shape.get("color", "#f59e0b"))
        painter.save()

        if kind == "rect":
            painter.setPen(QPen(color, 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(shape["rect"])
        elif kind == "ellipse":
            painter.setPen(QPen(color, 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(shape["rect"])
        elif kind == "highlight":
            painter.setPen(QPen(QColor("#facc15"), 3))
            painter.setBrush(QBrush(QColor(250, 204, 21, 90)))
            painter.drawRect(shape["rect"])
        elif kind == "mask":
            painter.setPen(QPen(QColor("#71717a"), 2))
            painter.setBrush(QBrush(QColor("#18181b")))
            painter.drawRect(shape["rect"])
            rect = shape["rect"]
            for offset in range(0, max(rect.width(), rect.height()), 14):
                painter.drawLine(rect.left() + offset, rect.top(), rect.left(), rect.top() + offset)
        elif kind == "arrow":
            start = shape["start"]
            end = shape["end"]
            painter.setPen(QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(start, end)
            angle = math.atan2(end.y() - start.y(), end.x() - start.x())
            head = 18
            for delta in (2.6, -2.6):
                x = end.x() - head * math.cos(angle + delta)
                y = end.y() - head * math.sin(angle + delta)
                painter.drawLine(end, QPoint(int(x), int(y)))
        elif kind == "pen":
            painter.setPen(QPen(color, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPolyline(shape["points"])
        elif kind == "text":
            font = QFont()
            font.setPointSize(int(shape.get("size", 28)))
            font.setBold(True)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text = shape["text"]
            width = metrics.horizontalAdvance(text)
            height = metrics.height()
            origin = shape["pos"]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 170)))
            painter.drawRoundedRect(
                origin.x() - 8, origin.y() - height,
                width + 16, height + 12, 6, 6,
            )
            painter.setPen(QPen(color))
            painter.drawText(origin.x(), origin.y(), text)

        painter.restore()

    def mousePressEvent(self, event):
        if self._image.isNull() or event.button() != Qt.MouseButton.LeftButton:
            return
        point = self._to_image_point(event.position().toPoint())

        if self._tool == "text":
            text, ok = QInputDialog.getText(self, "添加文字", "输入文字：")
            if ok and text.strip():
                self._push_history()
                self._shapes.append({
                    "type": "text",
                    "pos": point,
                    "text": text.strip(),
                    "color": self._color.name(),
                    "size": self._font_size,
                })
                self.update()
            return

        self._drawing = True
        self._start = point
        self._end = point
        self._points = [point]
        self.update()

    def mouseMoveEvent(self, event):
        if not self._drawing:
            return
        point = self._to_image_point(event.position().toPoint())
        self._end = point
        if self._tool == "pen":
            self._points.append(point)
        self.update()

    def mouseReleaseEvent(self, event):
        if not self._drawing:
            return
        self._drawing = False
        point = self._to_image_point(event.position().toPoint())
        self._end = point

        if self._tool == "crop":
            rect = QRect(self._start, self._end).normalized()
            if rect.width() >= 20 and rect.height() >= 20:
                self._push_history()
                self._image = self._image.copy(rect)
                self._shapes = []
            self.update()
            return

        if self._tool == "select":
            return

        shape = {"color": self._color.name()}
        if self._tool in ("rect", "ellipse", "highlight", "mask"):
            shape.update({"type": self._tool, "rect": QRect(self._start, self._end).normalized()})
        elif self._tool == "arrow":
            shape.update({"type": "arrow", "start": self._start, "end": self._end})
        elif self._tool == "pen":
            shape.update({"type": "pen", "points": list(self._points)})
        else:
            return

        rect = shape.get("rect")
        if rect is not None and (rect.width() < 3 or rect.height() < 3):
            return

        self._push_history()
        self._shapes.append(shape)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        if self._image.isNull():
            painter.setPen(QColor(theme.color("text_dim")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "截图无法加载")
            return

        rect = self._image_rect()
        image = self.render_image().scaled(
            rect.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        painter.drawImage(rect.topLeft(), image)
        if self._drawing and self._tool == "crop":
            preview = QRect(self._start, self._end).normalized()
            scale_x = rect.width() / max(self._image.width(), 1)
            scale_y = rect.height() / max(self._image.height(), 1)
            widget_preview = QRect(
                rect.left() + int(preview.left() * scale_x),
                rect.top() + int(preview.top() * scale_y),
                int(preview.width() * scale_x),
                int(preview.height() * scale_y),
            )
            painter.setPen(QPen(QColor("#ffffff"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(widget_preview)


class ScreenshotEditorDialog(QDialog):
    """截图编辑弹窗"""

    def __init__(self, source_path, output_path, title, parent=None):
        super().__init__(parent)
        self._source_path = source_path
        self._output_path = output_path
        self.setWindowTitle(f"编辑截图 · {title}")
        self.resize(1180, 760)
        self.setMinimumSize(900, 600)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self._status = QLabel("选择工具后，在截图上拖动即可编辑")
        root.addWidget(self._status)

        body = QHBoxLayout()
        body.setSpacing(10)

        tool_box = QVBoxLayout()
        group = QButtonGroup(self)
        for key, label in TOOLS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("toolButton")
            if key == "select":
                button.setChecked(True)
            group.addButton(button)
            button.clicked.connect(lambda _checked=False, k=key, l=label: self._on_tool(k, l))
            tool_box.addWidget(button)
        tool_box.addStretch()
        body.addLayout(tool_box)

        center = QVBoxLayout()
        self._canvas = ImageCanvas()
        center.addWidget(self._canvas, 1)
        body.addLayout(center, 1)

        side = QVBoxLayout()
        side.addWidget(QLabel("颜色"))
        for label, color in COLORS:
            button = QPushButton(label)
            button.setObjectName("colorButton")
            button.setStyleSheet(f"background:{color}; color:{'#000' if color == '#ffffff' or color == '#facc15' else '#fff'};")
            button.clicked.connect(lambda _checked=False, c=color, l=label: self._on_color(c, l))
            side.addWidget(button)
        side.addSpacing(10)
        side.addWidget(QLabel("文字大小"))
        self._font_spin = QSpinBox()
        self._font_spin.setRange(12, 120)
        self._font_spin.setSingleStep(2)
        self._font_spin.setValue(self._canvas._font_size)
        self._font_spin.setToolTip("添加文字时使用的字号")
        self._font_spin.valueChanged.connect(self._on_font_size)
        side.addWidget(self._font_spin)
        side.addStretch()
        body.addLayout(side)

        root.addLayout(body, 1)

        actions = QHBoxLayout()
        self._undo_button = QPushButton("撤销")
        self._redo_button = QPushButton("重做")
        self._reset_button = QPushButton("恢复原图")
        self._cancel_button = QPushButton("取消")
        self._save_button = QPushButton("保存编辑")
        self._save_button.setObjectName("saveButton")
        actions.addWidget(self._undo_button)
        actions.addWidget(self._redo_button)
        actions.addWidget(self._reset_button)
        actions.addStretch()
        actions.addWidget(self._cancel_button)
        actions.addWidget(self._save_button)
        root.addLayout(actions)

        self._undo_button.clicked.connect(self._undo)
        self._redo_button.clicked.connect(self._redo)
        self._reset_button.clicked.connect(self._reset)
        self._cancel_button.clicked.connect(self.reject)
        self._save_button.clicked.connect(self._save)

        if not self._canvas.load(source_path):
            QMessageBox.warning(self, "打开失败", "截图无法读取。")
            self.reject()

        self._apply_theme()
        theme.theme_changed.connect(self._apply_theme)

    def _on_tool(self, tool, label):
        self._canvas.set_tool(tool)
        self._status.setText(f"当前工具：{label}")

    def _on_color(self, color, label):
        self._canvas.set_color(color)
        self._status.setText(f"当前颜色：{label}")

    def _on_font_size(self, size):
        self._canvas.set_font_size(size)
        self._status.setText(f"文字大小：{size}")

    def _undo(self):
        self._status.setText("已撤销" if self._canvas.undo() else "没有可撤销的操作")

    def _redo(self):
        self._status.setText("已重做" if self._canvas.redo() else "没有可重做的操作")

    def _reset(self):
        self._canvas.reset()
        self._status.setText("已恢复原图")

    def _save(self):
        if self._canvas.save(self._output_path):
            self.accept()
        else:
            QMessageBox.critical(self, "保存失败", "编辑后的截图无法保存。")

    def _apply_theme(self):
        self.setStyleSheet(f"""
            QDialog {{ background: {theme.color('bg')}; }}
            QLabel {{ color: {theme.color('text')}; }}
            QWidget {{ background: {theme.color('bg')}; }}
            QPushButton {{
                background: {theme.color('panel')};
                border: 1px solid {theme.color('border')};
                border-radius: 7px;
                padding: 8px 12px;
            }}
            QPushButton:hover {{ background: {theme.color('hover')}; }}
            QSpinBox {{
                background: {theme.color('input_bg')};
                border: 1px solid {theme.color('border')};
                border-radius: 6px;
                padding: 6px;
                min-width: 56px;
            }}
            #toolButton:checked {{ border-color: {theme.color('accent')}; color: {theme.color('accent_light')}; }}
            #saveButton {{
                background: {theme.color('accent')};
                border-color: {theme.color('accent')};
                color: white;
            }}
        """)
