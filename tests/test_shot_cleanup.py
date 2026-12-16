import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from keyframe_manager import KeyframeManager
from utils import (
    cleanup_orphan_shots,
    delete_keyframe_shots,
    edited_keyframe_shot_path,
    keyframe_shot_path,
)


class ShotCleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.data_dir = os.path.join(self.temp_dir.name, "data")
        self.shot_dir = os.path.join(self.data_dir, "graphic_shots")
        os.makedirs(self.shot_dir)
        self.manager = KeyframeManager(self.data_dir)
        self.video = r"F:\videos\demo.mp4"

    def _touch(self, path):
        with open(path, "wb") as f:
            f.write(b"img")

    def test_cleanup_keeps_referenced_and_deletes_orphans(self):
        self.manager.add_keyframe(self.video, 13.9)
        self.manager.add_keyframe(self.video, 20.5)
        keep_original = keyframe_shot_path(self.video, 13.9, self.shot_dir)
        keep_edited = edited_keyframe_shot_path(self.video, 20.5, self.shot_dir)
        keep_png = keyframe_shot_path(self.video, 20.5, self.shot_dir, ".png")
        orphan_old_time = keyframe_shot_path(self.video, 99.0, self.shot_dir)
        orphan_other_video = keyframe_shot_path(r"F:\videos\other.mp4", 5.0, self.shot_dir)
        other_file = os.path.join(self.shot_dir, "notes.txt")
        for path in (keep_original, keep_edited, keep_png,
                     orphan_old_time, orphan_other_video, other_file):
            self._touch(path)

        removed = cleanup_orphan_shots(self.manager, self.shot_dir)

        self.assertEqual(removed, 2)
        self.assertTrue(os.path.exists(keep_original))
        self.assertTrue(os.path.exists(keep_edited))
        self.assertTrue(os.path.exists(keep_png))
        self.assertFalse(os.path.exists(orphan_old_time))
        self.assertFalse(os.path.exists(orphan_other_video))
        self.assertTrue(os.path.exists(other_file))

    def test_cleanup_skips_when_keyframes_json_corrupt(self):
        with open(os.path.join(self.data_dir, "keyframes.json"), "w", encoding="utf-8") as f:
            f.write("{broken")
        shot = os.path.join(self.shot_dir, "148bbaa511b5ade9_013900.jpg")
        self._touch(shot)
        manager = KeyframeManager(self.data_dir)

        removed = cleanup_orphan_shots(manager, self.shot_dir)

        self.assertEqual(removed, 0)
        self.assertTrue(os.path.exists(shot))

    def test_delete_keyframe_shots_removes_original_and_edited(self):
        original = keyframe_shot_path(self.video, 20.5, self.shot_dir)
        edited = edited_keyframe_shot_path(self.video, 20.5, self.shot_dir)
        other = keyframe_shot_path(self.video, 13.9, self.shot_dir)
        for path in (original, edited, other):
            self._touch(path)

        removed = delete_keyframe_shots(self.video, 20.5, self.shot_dir)

        self.assertEqual(removed, 2)
        self.assertFalse(os.path.exists(original))
        self.assertFalse(os.path.exists(edited))
        self.assertTrue(os.path.exists(other))

    def test_delete_keyframe_returns_removed_time(self):
        self.manager.add_keyframe(self.video, 10.0)
        removed = self.manager.delete_keyframe(self.video, 10.2)
        self.assertEqual(removed, 10.0)
        self.assertIsNone(self.manager.delete_keyframe(self.video, 10.2))


if __name__ == "__main__":
    unittest.main()
