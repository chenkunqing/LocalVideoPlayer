import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from annotation.shapes import Style, TextShape
from screenshot_editor import ScreenshotEditorDialog

_APP = QApplication.instance() or QApplication([])


class ScreenshotEditorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = os.path.join(self.temp_dir.name, "source.png")
        image = QImage(800, 600, QImage.Format.Format_ARGB32)
        image.fill(QColor("#336699"))
        self.assertTrue(image.save(self.source))
        self.output = os.path.join(self.temp_dir.name, "edited.jpg")
        self.dialog = ScreenshotEditorDialog(self.source, self.output, "KF-01")
        self.dialog.resize(1180, 740)
        self.dialog.show()
        QApplication.processEvents()
        self.canvas = self.dialog._canvas
        self.toolbar = self.dialog._toolbar

    def tearDown(self):
        self.dialog.close()
        self.dialog.deleteLater()
        QApplication.processEvents()

    def _wheel_at_image(self, x, y, delta, modifiers=Qt.KeyboardModifier.NoModifier):
        pos = self.canvas._to_widget(QPointF(x, y))
        event = QWheelEvent(
            pos, pos, QPoint(0, 0), QPoint(0, delta),
            Qt.MouseButton.NoButton, modifiers,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        self.canvas.wheelEvent(event)

    def _drag_image(self, start_xy, end_xy):
        start = self.canvas._to_widget(QPointF(*start_xy)).toPoint()
        end = self.canvas._to_widget(QPointF(*end_xy)).toPoint()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(self.canvas, end)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier, end)
        QApplication.processEvents()

    def _add_text(self, x, y, text):
        self.toolbar.select_tool("text")
        self.canvas._start_text(QPointF(x, y))
        self.canvas._text_edit.setPlainText(text)
        self.canvas.commit_pending_edit()

    def test_wheel_zoom_and_fit(self):
        fit_scale = self.canvas._scale
        self.toolbar.select_tool("rect")
        self._wheel_at_image(400, 300, 120)
        self.assertGreater(self.canvas._scale, fit_scale)
        self.assertEqual(
            self.toolbar._zoom_label.text(), f"{round(self.canvas._scale * 100)}%"
        )
        self._wheel_at_image(400, 300, -120)
        self.assertAlmostEqual(self.canvas._scale, fit_scale, places=3)

        self.canvas.zoom_in()
        self.assertGreater(self.canvas._scale, fit_scale)
        self.canvas.fit_to_window()
        self.assertAlmostEqual(self.canvas._scale, fit_scale, places=3)

    def test_ctrl_wheel_zooms_while_editing_text(self):
        self.toolbar.select_tool("text")
        self.canvas._start_text(QPointF(100, 100))
        self.canvas._text_edit.setPlainText("abc")
        scale_before = self.canvas._scale
        pos = QPointF(20, 10)
        event = QWheelEvent(
            pos, pos, QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        self.canvas.eventFilter(self.canvas._text_edit, event)
        QApplication.processEvents()
        self.assertIsNone(self.canvas._text_edit)
        self.assertGreater(self.canvas._scale, scale_before)
        self.assertEqual(len(self.canvas.model.shapes), 1)

    def test_move_text_and_badge_with_undo(self):
        self._add_text(200, 200, "hello")
        self.toolbar.select_tool("badge")
        self.canvas._begin_shape(QPointF(500, 300))
        text_start = self.canvas.model.shapes[0].position
        badge_start = self.canvas.model.shapes[1].center

        self.toolbar.select_tool("move")
        self._drag_image((210, 210), (310, 260))
        text_after = self.canvas.model.shapes[0].position
        self.assertAlmostEqual(text_after.x() - text_start.x(), 100, delta=2)
        self.assertAlmostEqual(text_after.y() - text_start.y(), 50, delta=2)

        self._drag_image((500, 300), (450, 350))
        badge_after = self.canvas.model.shapes[1].center
        self.assertAlmostEqual(badge_after.x() - badge_start.x(), -50, delta=2)
        self.assertAlmostEqual(badge_after.y() - badge_start.y(), 50, delta=2)

        self.canvas.model.undo()
        self.assertAlmostEqual(self.canvas.model.shapes[1].center.x(), badge_start.x(), delta=0.01)
        self.canvas.model.undo()
        self.assertAlmostEqual(
            self.canvas.model.shapes[0].position.x(), text_start.x(), delta=0.01
        )

    def test_wheel_realtime_font_size_for_text_and_badge(self):
        self.toolbar.select_tool("text")
        self.assertEqual(self.toolbar.font_size(), 22)
        self._wheel_at_image(700, 500, 120)
        self.assertEqual(self.toolbar.font_size(), 24)
        self.assertEqual(self.canvas.style.font_size, 24)

        self.toolbar.font_spin.setValue(22)
        self.canvas._start_text(QPointF(100, 100))
        self.canvas._text_edit.setPlainText("hello")
        edit_before = self.canvas._text_edit.font().pixelSize()
        pos = QPointF(20, 10)
        event = QWheelEvent(
            pos, pos, QPoint(0, 0), QPoint(0, 120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        self.canvas.eventFilter(self.canvas._text_edit, event)
        self.assertGreater(self.canvas._text_edit.font().pixelSize(), edit_before)
        self.canvas.commit_pending_edit()
        self.assertEqual(self.canvas.model.shapes[0].style.font_size, 24)

        self.toolbar.select_tool("text")
        self._wheel_at_image(120, 110, 120)
        self._wheel_at_image(120, 110, 120)
        self.assertEqual(self.canvas.model.shapes[0].style.font_size, 28)
        self.canvas.model.undo()
        self.assertEqual(self.canvas.model.shapes[0].style.font_size, 24)

        self.toolbar.select_tool("badge")
        self.canvas._begin_shape(QPointF(500, 300))
        badge = self.canvas.model.shapes[-1]
        badge_size = badge.style.font_size
        self._wheel_at_image(500, 300, -120)
        self.assertEqual(badge.style.font_size, badge_size - 2)
        self.canvas.model.undo()
        self.assertEqual(self.canvas.model.shapes[-1].style.font_size, badge_size)

    def test_save_edited_image(self):
        self.toolbar.select_tool("rect")
        self.canvas._begin_shape(QPointF(100, 100))
        self.canvas._update_draft(QPointF(300, 250))
        self.canvas._commit_draft()
        self.dialog._save()
        self.assertTrue(os.path.isfile(self.output))
        saved = QImage(self.output)
        self.assertEqual((saved.width(), saved.height()), (800, 600))

    def test_text_shape_style_can_be_resized_for_wrapping(self):
        shape = TextShape(QPointF(10, 10), "line", Style(QColor("#ff3b30"), 4, 20), 100)
        self.assertEqual(shape.style.font_size, 20)


if __name__ == "__main__":
    unittest.main()
