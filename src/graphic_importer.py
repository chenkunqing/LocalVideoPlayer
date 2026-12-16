"""图文说明书 HTML 导入 — 还原截图与备注"""

import base64
import binascii
import json
import os
import re

from html.parser import HTMLParser

from utils import keyframe_shot_path

_MIME_EXT = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}


class _ManualParser(HTMLParser):
    """提取表格行中的时间、截图和备注"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self.manifest_text = ""
        self._manifest = []
        self._in_manifest = False
        self._row = None
        self._cell_class = ""
        self._in_caption = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("id") == "graphic-manifest":
            self._in_manifest = True
            self._manifest = []
            return
        if tag == "tr" and self._row is None:
            self._row = {
                "time_attr": attrs.get("data-time", ""),
                "caption": "",
                "image_uri": "",
                "note": "",
            }
            return
        if tag == "td" and self._row is not None:
            self._cell_class = attrs.get("class", "")
            return
        if tag == "img" and self._row is not None:
            self._row["image_uri"] = attrs.get("src", "")
            return
        if tag == "figcaption" and self._row is not None:
            self._in_caption = True
            return
        if tag == "br" and self._row is not None and "note-cell" in self._cell_class:
            self._row["note"] += "\n"

    def handle_data(self, data):
        if self._in_manifest:
            self._manifest.append(data)
            return
        if self._row is None:
            return
        if self._in_caption:
            self._row["caption"] += data
        elif "note-cell" in self._cell_class:
            self._row["note"] += data

    def handle_endtag(self, tag):
        if tag == "script" and self._in_manifest:
            self.manifest_text = "".join(self._manifest)
            self._in_manifest = False
            return
        if tag == "figcaption":
            self._in_caption = False
            return
        if tag == "td":
            self._cell_class = ""
            return
        if tag == "tr" and self._row is not None:
            if self._row["image_uri"] or self._row["caption"] or self._row["note"]:
                self.rows.append(self._row)
            self._row = None


def _parse_time(text: str):
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    match = re.search(r"(?:(\d+):)?(\d{1,2}):(\d{2})", text)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    return float(hours * 3600 + minutes * 60 + seconds)


def _decode_image(uri: str):
    if not uri.startswith("data:"):
        return None, None
    header, _, payload = uri.partition(",")
    if not payload:
        return None, None
    mime = header[5:].split(";", 1)[0].lower()
    try:
        data = base64.b64decode(payload)
    except (binascii.Error, ValueError):
        return None, None
    return data, _MIME_EXT.get(mime, ".jpg")


def import_html_manual(html_text: str, video_path: str, shot_dir: str) -> list[dict]:
    """解析导出的 HTML，还原为按时间排序的图文帧列表"""
    parser = _ManualParser()
    parser.feed(html_text)
    parser.close()

    manifest_frames = []
    if parser.manifest_text:
        try:
            manifest = json.loads(parser.manifest_text)
            manifest_frames = manifest.get("frames", [])
        except (json.JSONDecodeError, AttributeError):
            manifest_frames = []

    frames = []
    for index, row in enumerate(parser.rows):
        time_pos = _parse_time(row["time_attr"]) or _parse_time(row["caption"])
        if time_pos is None and index < len(manifest_frames):
            time_pos = _parse_time(str(manifest_frames[index].get("time", "")))
        if time_pos is None:
            continue

        note = row["note"].strip()
        if note == "暂无备注":
            note = ""
        if index < len(manifest_frames):
            note = str(manifest_frames[index].get("note", note))

        image_data, ext = _decode_image(row["image_uri"])
        image_path = None
        if image_data:
            os.makedirs(shot_dir, exist_ok=True)
            image_path = keyframe_shot_path(video_path, time_pos, shot_dir, ext)
            with open(image_path, "wb") as f:
                f.write(image_data)

        frames.append({
            "time": round(time_pos, 3),
            "note": note,
            "image_path": image_path,
        })

    unique = {frame["time"]: frame for frame in frames}
    return [unique[time] for time in sorted(unique)]
