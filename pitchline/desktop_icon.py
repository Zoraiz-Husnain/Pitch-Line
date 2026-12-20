"""Generate the flat tactics-room PitchLine Windows application icon."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

DEFAULT_ICON_PATH = Path(__file__).resolve().parent / "assets" / "pitchline.ico"
ICON_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def ensure_desktop_icon(output_path: str | Path = DEFAULT_ICON_PATH) -> Path:
    """Create a crisp multi-resolution PitchLine .ico matching the flat pitch-line mark."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Flat surface tile with subtle border (no gradients or glossy highlights)
    margin = 14
    radius = 42
    draw.rounded_rectangle(
        [(margin, margin), (size - margin, size - margin)],
        radius=radius,
        fill="#FAFCFA",
        outline="#D9E2DC",
        width=6,
    )

    # Outer pitch touchline frame
    pad = 44
    draw.rectangle(
        [(pad, pad), (size - pad, size - pad)],
        outline="#176B4D",
        width=8,
    )

    # Pitch halfway line and center circle
    mid_x = size // 2
    mid_y = size // 2
    draw.line([(mid_x, pad), (mid_x, size - pad)], fill="#176B4D", width=7)
    r = 28
    draw.ellipse([(mid_x - r, mid_y - r), (mid_x + r, mid_y + r)], outline="#176B4D", width=7)

    # Tracking trajectory polyline in dark graphite with green ball/track marker
    points = [(66, 174), (112, 144), (154, 158), (192, 92)]
    draw.line(points, fill="#17231E", width=11, joint="curve")
    for px, py in points[:-1]:
        draw.ellipse([(px - 7, py - 7), (px + 7, py + 7)], fill="#17231E")
    ex, ey = points[-1]
    draw.ellipse([(ex - 13, ey - 13), (ex + 13, ey + 13)], fill="#176B4D", outline="#FAFCFA", width=3)

    img.save(target, format="ICO", sizes=ICON_SIZES)
    return target


if __name__ == "__main__":
    created = ensure_desktop_icon()
    print(f"Generated icon: {created}")
