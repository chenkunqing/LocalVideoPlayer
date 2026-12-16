"""粘贴文本解析 — 把时间列表转成关键帧时间点与备注"""

import re

_LINE_PATTERN = re.compile(
    r"^\s*(?:\d+[.、)]\s*)?(\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?|\d+(?:\.\d+)?)"
)
_RANGE_PREFIX = re.compile(r"^\s*[-~～至到]\s*\d+(?::\d{1,2}){0,2}")
_MODIFIER = re.compile(r"^\s*(?:左右|大约|约|附近|前后)\s*")
_SEPARATOR = re.compile(r"^\s*(?:——|—|--|：|:|\s+-\s+|,)\s*")


def parse_clock(text):
    """把 0:05 / 1:02:03 / 90 转成秒数，非法输入返回 None"""
    parts = text.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return None
    return None


def _extract_note(rest):
    text = _RANGE_PREFIX.sub("", rest, count=1)
    text = _MODIFIER.sub("", text, count=1)
    text = _SEPARATOR.sub("", text, count=1)
    return text.strip()


def parse_pasted_text(text):
    """解析粘贴的列表，每条取行首第一个时间点作为截图时间"""
    frames = []
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _LINE_PATTERN.match(line)
        if not match:
            continue
        time_pos = parse_clock(match.group(1))
        if time_pos is None:
            continue
        frames.append({
            "time": round(time_pos, 3),
            "note": _extract_note(line[match.end():]),
        })
    return frames
