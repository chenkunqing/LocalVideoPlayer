import os
import sys
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(PROJECT_ROOT, "src"))

from text_import import parse_clock, parse_pasted_text


class TextImportTests(unittest.TestCase):
    def test_parse_pasted_text_takes_first_time_and_note(self):
        text = """0:05 左右——展示两块布准备对折
0:12 左右——对折熨烫
0:18 左右——画中心线、画 0.5cm 辅助线
0:25-0:30——两块布重叠、车缝
0:35-0:40——花色布劈开、对准车缝线
0:45-0:50——底布两侧向内折、包住花色边
0:55-1:00——沿花色布边缘 0.1cm 车明线"""

        frames = parse_pasted_text(text)

        self.assertEqual([frame["time"] for frame in frames], [5, 12, 18, 25, 35, 45, 55])
        self.assertEqual(frames[0]["note"], "展示两块布准备对折")
        self.assertEqual(frames[3]["note"], "两块布重叠、车缝")
        self.assertEqual(frames[6]["note"], "沿花色布边缘 0.1cm 车明线")

    def test_parse_clock_formats(self):
        self.assertEqual(parse_clock("0:05"), 5.0)
        self.assertEqual(parse_clock("1:00"), 60.0)
        self.assertEqual(parse_clock("1:02:03"), 3723.0)
        self.assertEqual(parse_clock("90"), 90.0)
        self.assertIsNone(parse_clock("abc"))

    def test_parse_pasted_text_ignores_invalid_lines(self):
        frames = parse_pasted_text("这是标题\n\n1:30\n不是时间的一行")

        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0]["time"], 90.0)
        self.assertEqual(frames[0]["note"], "")


if __name__ == "__main__":
    unittest.main()
