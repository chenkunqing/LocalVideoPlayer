"""工具函数"""

import hashlib
import os


def format_time(seconds):
    """秒数转为 H:MM:SS 或 M:SS 格式"""
    if seconds is None or seconds < 0:
        return "0:00"
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def file_key(path):
    """根据文件路径生成 16 位哈希键"""
    normalized = os.path.normpath(path)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def keyframe_shot_path(video_path, seek, shot_dir, ext=".jpg"):
    """按时间点生成稳定的关键帧截图路径"""
    return os.path.join(shot_dir, f"{file_key(video_path)}_{round(seek * 1000):06d}{ext}")


def edited_keyframe_shot_path(video_path, seek, shot_dir):
    """按时间点生成编辑后截图路径，与原始截图分离保存"""
    return os.path.join(shot_dir, f"{file_key(video_path)}_{round(seek * 1000):06d}_edited.jpg")


def keyframe_shot_prefix(video_path, seek):
    """截图文件名前缀：视频哈希_毫秒"""
    return f"{file_key(video_path)}_{round(seek * 1000):06d}"


def delete_keyframe_shots(video_path, seek, shot_dir):
    """删除单个关键帧对应的原图与编辑图，返回删除数量"""
    if not os.path.isdir(shot_dir):
        return 0
    prefix = keyframe_shot_prefix(video_path, seek)
    removed = 0
    for name in os.listdir(shot_dir):
        base, _ext = os.path.splitext(name)
        stem = base[:-7] if base.endswith("_edited") else base
        if stem == prefix:
            try:
                os.remove(os.path.join(shot_dir, name))
                removed += 1
            except OSError:
                pass
    return removed


_SHOT_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def cleanup_orphan_shots(keyframe_manager, shot_dir):
    """清理不再被任何关键帧引用的截图文件，返回删除数量"""
    if not os.path.isdir(shot_dir) or not getattr(keyframe_manager, "_load_ok", True):
        return 0
    keep = {
        keyframe_shot_prefix(video_path, time_pos)
        for video_path, time_pos in keyframe_manager.iter_keyframes()
    }
    removed = 0
    for name in os.listdir(shot_dir):
        base, ext = os.path.splitext(name)
        if ext.lower() not in _SHOT_EXTS:
            continue
        stem = base[:-7] if base.endswith("_edited") else base
        if stem in keep:
            continue
        try:
            os.remove(os.path.join(shot_dir, name))
            removed += 1
        except OSError:
            pass
    return removed
