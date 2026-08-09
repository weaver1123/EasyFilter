"""内置音效试听：程序化合成短提示音（零捆绑游戏素材）。

按音效 ID 生成不同频率/时长的正弦音，写入临时 wav 供试听播放。
"""

from __future__ import annotations

import io
import math
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 22050


def synth_wav_bytes(sound_id: int, volume: int = 100) -> bytes:
    """生成一个短提示音的 wav 字节。volume 0-300（游戏音量）。"""
    freq = 300 + (sound_id % 8) * 110 + (sound_id // 8) * 40
    ms = 120 if sound_id <= 40 else 220
    gain = max(0.0, min(1.0, volume / 300.0)) * 0.9
    n = int(SAMPLE_RATE * ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for i in range(n):
            env = 1.0 - i / n  # 衰减避免爆音
            val = int(32767 * gain * math.sin(2 * math.pi * freq * i / SAMPLE_RATE) * env)
            frames += struct.pack("<h", val)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def ensure_tone_file(path: Path, sound_id: int, volume: int = 100) -> Path:
    """把合成音效写入指定路径（供试听播放）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(synth_wav_bytes(sound_id, volume))
    return path
