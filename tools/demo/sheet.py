"""Stills at the moments that matter, on one sheet, to look at before encoding.

python tools/demo/sheet.py <folder>        # needs Pillow; writes sheet.jpg, and still-<name>.jpg in full size
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image

take = Path(sys.argv[1])
data = json.loads((take / "frames.json").read_text())
frames, waits, stills = data["frames"], data["marks"], data["stills"]
print(
    "frame sizes:",
    {Image.open(take / "frames" / f["file"]).size for f in frames[::40]},
    "| waits:",
    [round(m["to"] - m["from"], 1) for m in waits],
)


def frame_at(t: float) -> Path:
    return take / "frames" / max((f for f in frames if f["t"] <= t), key=lambda f: f["t"])["file"]


for name, t in stills.items():
    Image.open(frame_at(t)).crop((0, 0, 1920, 1080)).save(take / f"still-{name}.jpg", quality=90)
picks = [frames[0]["t"] + 2.5] + [m["to"] + 2.4 for m in waits] + list(stills.values()) + [frames[-1]["t"] - 1.0]
picks.sort()
columns = 4
sheet = Image.new("RGB", (columns * 640, -(-len(picks) // columns) * 360), "white")
for i, t in enumerate(picks):
    sheet.paste(Image.open(frame_at(t)).crop((0, 0, 1920, 1080)).resize((640, 360)), ((i % columns) * 640, (i // columns) * 360))
sheet.save(take / "sheet.jpg", quality=88)
print(len(picks), "stills")
