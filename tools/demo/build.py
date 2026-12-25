"""Turn a take into an mp4: real timing everywhere except while the model is thinking, which is cut to a moment.

python tools/demo/build.py <folder> <film.mp4>        # needs imageio-ffmpeg
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

KEEP = 1.4  # seconds of waiting left in for each question

take, out = Path(sys.argv[1]), Path(sys.argv[2])
data = json.loads((take / "frames.json").read_text())
frames, waits = data["frames"], [m for m in data["marks"] if m["to"] - m["from"] > KEEP]


def on_film(a: float, b: float) -> float:
    """Length of the stretch a..b on the film, with each wait shrunk to KEEP seconds."""
    length = b - a
    for m in waits:
        shared = max(0.0, min(b, m["to"]) - max(a, m["from"]))
        length -= shared * (1 - KEEP / (m["to"] - m["from"]))
    return length


lines, total = ["ffconcat version 1.0"], 0.0
for this, following in zip(frames, frames[1:], strict=False):
    span = on_film(this["t"], following["t"])
    if span > 0:
        lines += [f"file '{(take / 'frames' / this['file']).resolve()}'", f"duration {span:.4f}"]
        total += span
lines.append(f"file '{(take / 'frames' / frames[-1]['file']).resolve()}'")
(take / "list.txt").write_text("\n".join(lines) + "\n")
waited = sum(m["to"] - m["from"] for m in waits)
print(f"recorded {frames[-1]['t'] - frames[0]['t']:.1f}s, film {total:.1f}s; waits cut from {waited:.1f}s to {KEEP * len(waits):.1f}s")
out.parent.mkdir(parents=True, exist_ok=True)
picture = "fps=30,crop=1920:1080:0:0,scale=1920:1080:in_color_matrix=bt601:out_color_matrix=bt709:in_range=pc:out_range=tv,format=yuv420p"
subprocess.run(
    [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(take / "list.txt"),
     "-t", f"{total:.3f}",  # the list ends by naming the last frame again, which would otherwise hold it twice as long
     "-vf", picture, "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
     "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", "-an", str(out)],
    check=True,
)  # fmt: skip
print(out, f"{out.stat().st_size / 1e6:.1f} MB")
