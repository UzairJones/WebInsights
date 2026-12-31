"""Makes webinsights.ico and the installer's picture from the two drawings in this folder. It needs Google Chrome, which draws them.

    .venv\\Scripts\\python packaging\\icon.py
"""
import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ICON = HERE.parent / "webinsights" / "webinsights.ico"
# The full icon has too much detail for less than 64 pixels
SIZES = {"icon-small.svg": (16, 20, 24, 32, 40, 48), "icon.svg": (64, 96, 128, 256)}


def draw(name: str, size: int, margin: int = 0) -> bytes:
    page.set_content(f"<style>body {{ margin: {margin}px }} svg {{ display: block; width: {size - 2 * margin}px; height: {size - 2 * margin}px }}</style>"
                     + (HERE / name).read_text(encoding="utf-8"))
    return page.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": size, "height": size})


with sync_playwright() as playwright:
    page = playwright.chromium.launch(channel="chrome").new_page(viewport={"width": 256, "height": 256})
    pictures = [(size, draw(name, size)) for name, sizes in SIZES.items() for size in sizes]
    (HERE / "installer.png").write_bytes(draw("icon-small.svg", 174, margin=20))     # three times the size it has at 100%

directory, start = struct.pack("<HHH", 0, 1, len(pictures)), 6 + 16 * len(pictures)
for size, png in pictures:
    directory += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), start)     # 0 stands for 256
    start += len(png)
ICON.write_bytes(directory + b"".join(png for _, png in pictures))
print(f"{ICON.name}: {', '.join(str(size) for size, _ in pictures)} pixels")
