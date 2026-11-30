"""Create a 40 s synthetic 'equipment panel' video to test the pipeline without real footage.

Contains: a display whose pressure value changes, an indicator LED (red -> green -> blinking
yellow -> off), a 'hand' moving onto the PUMP button, and a hard scene cut at 34 s.
Optional: --speech file.wav to use as the audio track.

    python scripts/make_sample_video.py data/sample_panel.mp4
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path


def font() -> str:
    cands = [r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf"]
    for c in cands:
        if Path(c).exists():
            # ffmpeg filter syntax needs ':' escaped (Windows drive letter)
            return c.replace("\\", "/").replace(":", "\\:")
    raise SystemExit("Không tìm thấy font để vẽ chữ.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default="data/sample_panel.mp4")
    ap.add_argument("--speech", help="optional wav/mp3 to use as audio")
    a = ap.parse_args()
    ff = shutil.which("ffmpeg") or "ffmpeg"
    f = font()
    dt = lambda text, x, y, size, color="white", en="1": (  # noqa: E731
        f"drawtext=fontfile='{f}':text='{text}':x={x}:y={y}:fontsize={size}:fontcolor={color}:enable='{en}'")
    vf = ",".join([
        "drawbox=x=80:y=100:w=620:h=260:color=0x101418:t=fill",
        dt("CHAMBER PRESSURE", 110, 130, 34, "0x9fd3ff"),
        dt("760 Torr", 110, 220, 72, "white", "lt(t,10)"),
        dt("5.2E-3 Torr", 110, 220, 72, "white", "between(t,10,20)"),
        dt("1.0E-5 Torr", 110, 220, 72, "0x7dff9a", "gte(t,20)"),
        "drawbox=x=120:y=450:w=200:h=90:color=0x2b6cb0:t=fill", dt("PUMP", 168, 475, 40),
        "drawbox=x=380:y=450:w=200:h=90:color=0x9b2c2c:t=fill", dt("VENT", 430, 475, 40),
        dt("READY", 880, 240, 28, "0xcccccc"),
        "drawbox=x=890:y=150:w=70:h=70:color=0xff2020:t=fill:enable='lt(t,12)'",
        "drawbox=x=890:y=150:w=70:h=70:color=0x20ff40:t=fill:enable='between(t,12,25)'",
        "drawbox=x=890:y=150:w=70:h=70:color=0xffd000:t=fill:enable='between(t,25,32)*lt(mod(t,0.8),0.4)'",
        "drawbox=x=890:y=150:w=70:h=70:color=0x303030:t=fill:enable='gte(t,32)+between(t,25,32)*gte(mod(t,0.8),0.4)'",
        # 'hand' moves in and presses PUMP between 5 and 8 s
        "drawbox=x='if(lt(t,6),700-500*(t-5),200)':y=380:w=140:h=260:color=0xd8b49a:t=fill:enable='between(t,5,8)'",
        # scene cut at 34 s: a different camera view
        "drawbox=x=0:y=0:w=iw:h=ih:color=0x3a4a3a:t=fill:enable='gte(t,34)'",
        dt("STANDBY", 480, 320, 80, "white", "gte(t,34)"),
    ])
    cmd = [ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x5a6068:s=1280x720:r=30:d=40"]
    if a.speech:
        cmd += ["-i", a.speech]
    else:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=220:sample_rate=16000:duration=40"]
    cmd += ["-vf", vf, "-map", "0:v", "-map", "1:a", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-af", "volume=0.05" if not a.speech else "anull", a.out]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    print("Đã tạo", os.path.abspath(a.out))


if __name__ == "__main__":
    main()
