import base64
import json
import os
import re
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from graphic_exporter import build_html
from graphic_importer import import_html_manual
from keyframe_manager import KeyframeManager
from utils import edited_keyframe_shot_path, keyframe_shot_path


class GraphicExporterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.image_path = os.path.join(self.temp_dir.name, "frame.jpg")
        with open(self.image_path, "wb") as f:
            f.write(b"fake-jpeg-data")

    def test_build_html_embeds_image_and_keeps_frame_order(self):
        html = build_html("测试视频", [
            {"time": 12.5, "image_path": self.image_path, "note": "第一段"},
            {"time": 30.0, "image_path": self.image_path, "note": "第二段"},
        ])

        encoded = base64.b64encode(b"fake-jpeg-data").decode("ascii")
        self.assertIn(f"data:image/jpeg;base64,{encoded}", html)
        self.assertLess(html.index("0:12"), html.index("0:30"))
        self.assertEqual(html.count("<tr"), 3)
        self.assertIn("<th>关键帧截图</th><th>备注说明</th>", html)

    def test_build_html_has_screenshot_size_switcher(self):
        html = build_html("测试视频", [
            {"time": 12.5, "image_path": self.image_path, "note": "第一段"},
        ])

        for size, label in (("large", "大"), ("medium", "中"), ("small", "小")):
            self.assertIn(f'data-size="{size}"', html)
            self.assertIn(f">{label}</button>", html)
        self.assertIn('data-shot-size="large"', html)
        self.assertIn('data-shot-size="small"', html)
        self.assertIn("--shot-width", html)
        self.assertIn('data-theme="dark"', html)
        self.assertIn('id="themeToggle">夜间模式</button>', html)
        self.assertIn('id="viewToggle">仅看图片</button>', html)
        self.assertIn('body[data-view="images"] td.note-cell', html)
        self.assertIn("grid-template-columns: repeat(var(--cols), minmax(0, 1fr))", html)
        for cols in ("2", "3", "4", "5"):
            self.assertIn(f'data-cols="{cols}"', html)
        self.assertIn('id="searchInput"', html)
        self.assertIn('placeholder="搜索备注关键词"', html)
        self.assertIn("applySearch", html)
        self.assertIn('id="emptyResult"', html)

    def test_build_html_escapes_note_and_shows_placeholder(self):
        html = build_html("<视频>", [
            {"time": 1.0, "image_path": self.image_path, "note": "<script>alert(1)</script>"},
            {"time": 2.0, "image_path": self.image_path, "note": ""},
        ])

        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;视频&gt;", html)
        self.assertIn("暂无备注", html)


class KeyframeNoteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.video = os.path.join(self.temp_dir.name, "demo.mp4")
        self.manager = KeyframeManager(self.temp_dir.name)
        self.manager.add_keyframe(self.video, 5.0)
        self.manager.add_keyframe(self.video, 10.0)

    def test_notes_persist_and_are_removed_with_keyframe(self):
        self.manager.set_notes(self.video, {5.0: "开场", 10.0: "结尾"})

        reloaded = KeyframeManager(self.temp_dir.name)
        self.assertEqual(reloaded.get_notes(self.video), {5.0: "开场", 10.0: "结尾"})

        self.assertTrue(reloaded.delete_keyframe(self.video, 5.0))
        self.assertEqual(reloaded.get_notes(self.video), {10.0: "结尾"})

    def test_remove_keyframe_only_removes_exact_time(self):
        self.manager.set_notes(self.video, {5.0: "A", 10.0: "B"})

        self.assertFalse(self.manager.remove_keyframe(self.video, 6.0))
        self.assertTrue(self.manager.remove_keyframe(self.video, 10.0))

        self.assertEqual(self.manager.get_keyframes(self.video), [5.0])
        self.assertEqual(self.manager.get_notes(self.video), {5.0: "A"})

    def test_legacy_keyframe_data_has_no_notes(self):
        legacy = {
            list(self.manager._data.keys())[0]: {
                "path": self.video,
                "keyframes": [1.0, 2.0],
            }
        }
        with open(os.path.join(self.temp_dir.name, "keyframes.json"), "w", encoding="utf-8") as f:
            json.dump(legacy, f)

        reloaded = KeyframeManager(self.temp_dir.name)
        self.assertEqual(reloaded.get_notes(self.video), {})


class KeyframePathTests(unittest.TestCase):
    def test_edited_path_is_separate_from_original(self):
        original = keyframe_shot_path("demo.mp4", 12.5, "shots")
        edited = edited_keyframe_shot_path("demo.mp4", 12.5, "shots")

        self.assertNotEqual(original, edited)
        self.assertTrue(edited.endswith("_edited.jpg"))
        self.assertIn("012500", original)
        self.assertNotEqual(
            keyframe_shot_path("demo.mp4", 12.5, "shots"),
            keyframe_shot_path("demo.mp4", 12.6, "shots"),
        )


class GraphicImporterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.video = os.path.join(self.temp_dir.name, "demo.mp4")
        self.shot_dir = os.path.join(self.temp_dir.name, "shots")
        self.image_path = os.path.join(self.temp_dir.name, "frame.jpg")
        with open(self.image_path, "wb") as f:
            f.write(b"fake-jpeg-data")

    def test_import_roundtrip_restores_notes_and_images(self):
        html = build_html("演示视频", [
            {"time": 12.5, "image_path": self.image_path, "note": "第一段"},
            {"time": 30.0, "image_path": self.image_path, "note": "第二段"},
        ])

        imported = import_html_manual(html, self.video, self.shot_dir)

        self.assertEqual([frame["time"] for frame in imported], [12.5, 30.0])
        self.assertEqual([frame["note"] for frame in imported], ["第一段", "第二段"])
        for frame in imported:
            with open(frame["image_path"], "rb") as f:
                self.assertEqual(f.read(), b"fake-jpeg-data")

    def test_import_fallback_without_manifest(self):
        html = build_html("演示视频", [
            {"time": 12.0, "image_path": self.image_path, "note": "第一行\n第二行"},
        ])
        html = re.sub(r'<script id="graphic-manifest".*?</script>', "", html, flags=re.S)
        html = re.sub(r'<tr data-time="[^"]+">', "<tr>", html)

        imported = import_html_manual(html, self.video, self.shot_dir)

        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["time"], 12.0)
        self.assertEqual(imported[0]["note"], "第一行\n第二行")
        self.assertTrue(os.path.isfile(imported[0]["image_path"]))


if __name__ == "__main__":
    unittest.main()
