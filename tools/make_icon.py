"""Draws the Game Sound Lab icon (assets/game_sound_lab.png + .ico): amber headphones around a game
controller, with sound bars above it, on a violet-to-indigo tile. Drawn at 2048 px, then scaled down.
    .venv\\Scripts\\python.exe tools\\make_icon.py
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 2048
ASSETS = Path(__file__).resolve().parent.parent / "assets"


def gradient(size, top, bottom, angle_mix=0.35):
    """Vertical gradient with a little diagonal tilt, RGBA."""
    h, w = size[1], size[0]
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]
    t = np.clip(y * (1 - angle_mix) + x * angle_mix, 0, 1)[..., None]
    rgb = np.array(top, float) * (1 - t) + np.array(bottom, float) * t
    alpha = np.full((h, w, 1), 255.0)
    return Image.fromarray(np.concatenate([rgb, alpha], axis=2).astype(np.uint8), "RGBA")


def fill(mask, top, bottom, mix=0.0):
    layer = gradient(mask.size, top, bottom, mix)
    layer.putalpha(mask)
    return layer


def shadow(mask, offset=(0, 40), blur=50, strength=150):
    sh = Image.new("L", mask.size, 0)
    sh.paste(mask, offset)
    sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: v * strength // 255)
    layer = Image.new("RGBA", mask.size, (8, 6, 30, 255))
    layer.putalpha(sh)
    return layer


def rounded(box, radius):
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=radius, fill=255)
    return m


icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))

# tile with a soft light in the top-left corner
tile = rounded((40, 40, S - 40, S - 40), 440)
icon.alpha_composite(fill(tile, (124, 77, 255), (24, 26, 92), 0.45))
glow = Image.new("L", (S, S), 0)
ImageDraw.Draw(glow).ellipse((-500, -600, 1300, 1000), fill=110)
glow = ImageChops.multiply(glow.filter(ImageFilter.GaussianBlur(220)), tile)
icon.alpha_composite(fill(glow, (190, 160, 255), (190, 160, 255)))

# headphones: band + ear cups
band = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(band)
d.arc((330, 300, S - 330, S - 300 + 420), start=190, end=350, fill=255, width=150)
for cx, cy in ((362, 1015), (S - 362, 1015)):  # round the band's ends
    d.ellipse((cx - 75, cy - 75, cx + 75, cy + 75), fill=255)
cups = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(cups)
d.rounded_rectangle((230, 930, 560, 1530), radius=160, fill=255)
d.rounded_rectangle((S - 560, 930, S - 230, 1530), radius=160, fill=255)
phones = ImageChops.lighter(band, cups)
icon.alpha_composite(shadow(phones, (0, 50), 60, 170))
icon.alpha_composite(fill(phones, (255, 214, 102), (255, 112, 48), 0.15))
pads = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(pads)
d.rounded_rectangle((470, 1000, 600, 1460), radius=65, fill=255)
d.rounded_rectangle((S - 600, 1000, S - 470, 1460), radius=65, fill=255)
icon.alpha_composite(fill(pads, (70, 34, 120), (40, 20, 80)))
shine = Image.new("L", (S, S), 0)
ImageDraw.Draw(shine).rounded_rectangle((280, 990, 330, 1300), radius=25, fill=150)
ImageDraw.Draw(shine).rounded_rectangle((S - 330 - 150, 990, S - 280 - 150, 1300), radius=25, fill=0)
icon.alpha_composite(fill(shine.filter(ImageFilter.GaussianBlur(8)), (255, 245, 210), (255, 245, 210)))

# sound bars above the controller
bars = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(bars)
heights = [150, 260, 360, 260, 150]
for i, h in enumerate(heights):
    cx = S // 2 + (i - 2) * 125
    d.rounded_rectangle((cx - 42, 860 - h // 2, cx + 42, 860 + h // 2), radius=42, fill=255)
icon.alpha_composite(shadow(bars, (0, 25), 30, 120))
icon.alpha_composite(fill(bars, (125, 245, 255), (40, 180, 255)))

# game controller
pad = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(pad)
d.rounded_rectangle((640, 1130, S - 640, 1470), radius=170, fill=255)
d.ellipse((610, 1250, 900, 1640), fill=255)   # left grip
d.ellipse((S - 900, 1250, S - 610, 1640), fill=255)  # right grip
icon.alpha_composite(shadow(pad, (0, 45), 50, 170))
icon.alpha_composite(fill(pad, (255, 255, 255), (214, 220, 245)))
dpad = Image.new("L", (S, S), 0)
d = ImageDraw.Draw(dpad)
d.rounded_rectangle((770, 1260, 930, 1320), radius=22, fill=255)
d.rounded_rectangle((820, 1210, 880, 1370), radius=22, fill=255)
icon.alpha_composite(fill(dpad, (52, 40, 140), (30, 24, 90)))
for (cx, cy), color in (((1180, 1240), (255, 92, 138)), ((1270, 1330), (60, 210, 140)),
                        ((1090, 1330), (255, 196, 64)), ((1180, 1420), (90, 160, 255))):
    b = Image.new("L", (S, S), 0)
    ImageDraw.Draw(b).ellipse((cx - 42, cy - 42, cx + 42, cy + 42), fill=255)
    icon.alpha_composite(fill(b, color, tuple(max(0, c - 50) for c in color)))

ASSETS.mkdir(exist_ok=True)
big = icon.resize((1024, 1024), Image.LANCZOS)
big.resize((512, 512), Image.LANCZOS).save(ASSETS / "game_sound_lab.png")
big.save(ASSETS / "game_sound_lab.ico",
         sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

# splash picture the built exe shows while it unpacks (the exe writes "Starting..." at the bottom left)
from PIL import ImageFont  # noqa: E402

W, H = 560, 300
splash = gradient((W, H), (60, 34, 150), (16, 18, 60), 0.5).convert("RGB")
splash.paste(big.resize((170, 170), Image.LANCZOS), (34, 50), big.resize((170, 170), Image.LANCZOS))
fonts = Path("C:/Windows/Fonts")


def font(name, size):
    try:
        return ImageFont.truetype(str(fonts / name), size)
    except OSError:
        return ImageFont.load_default()


d = ImageDraw.Draw(splash)
d.text((228, 92), "Game Sound Lab", font=font("segoeuib.ttf", 38), fill=(255, 255, 255))
d.text((230, 146), "Sounds and music made for your game", font=font("segoeui.ttf", 18), fill=(200, 196, 240))
d.rounded_rectangle((230, 190, 300, 196), radius=3, fill=(255, 176, 72))
splash.save(ASSETS / "splash.png")
print("icon and splash saved:", ASSETS)
