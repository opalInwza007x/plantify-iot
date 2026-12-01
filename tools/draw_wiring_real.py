"""Beginner wiring guides that look like the real hardware.

docs/wiring_esp32_real.png  - the team's real ESP32-S3 photo with numbered markers on the exact pins
docs/wiring_pi_real.png     - Raspberry Pi 5 seen from above + big pin 1-18 close-up

The ESP32 photo is taken from the friend's Smart_Plantify_Presentation.pptx (ppt/media/image2.jpeg);
pass another path with --photo. Pin rows in that photo were measured: first pin y=448 px, pitch 28.3 px, x=427 px.
"""
import argparse
import os
import zipfile
from io import BytesIO

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument("--pptx", default=os.path.expanduser(r"~\Downloads\Smart_Plantify_Presentation.pptx"))
ap.add_argument("--photo", default="", help="ESP32 photo (default: image2.jpeg inside --pptx)")
args = ap.parse_args()

COL = {"red": "#e02424", "black": "#1f1f1f", "orange": "#f08c00", "yellow": "#e6b800", "brown": "#8b5a2b",
       "purple": "#8e44ad", "green": "#2f9e44", "gray": "#868e96", "cyan": "#1098ad", "blue": "#1c7ed6"}


def canvas(w, h):
    fig = plt.figure(figsize=(w / 100, h / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.axis("off")
    return fig, ax


def badge(ax, x, y, n, color, r=17, fs=14):
    ax.add_patch(Circle((x, y), r, fc=color, ec="white", lw=2, zorder=6))
    ax.text(x, y + 1, str(n), ha="center", va="center", color="white", fontsize=fs, fontweight="bold", zorder=7)


def rbox(ax, x0, y0, w, h, fc, ec="none", lw=1.5, r=10, z=1):
    ax.add_patch(FancyBboxPatch((x0, y0), w, h, boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec, lw=lw,
                                zorder=z))


# =========================================================================== ESP32 (real photo)
def esp32():
    if args.photo:
        photo = Image.open(args.photo)
    else:
        with zipfile.ZipFile(args.pptx) as z:
            photo = Image.open(BytesIO(z.read("ppt/media/image2.jpeg")))
    cx0, cy0, cx1, cy1, s = 330, 395, 800, 1075, 1.45
    crop = photo.convert("RGB").crop((cx0, cy0, cx1, cy1))
    W, H = 1600, 1290
    fig, ax = canvas(W, H)
    px0, py0 = 860, 205
    ax.imshow(crop, extent=(px0, px0 + (cx1 - cx0) * s, py0 + (cy1 - cy0) * s, py0), zorder=0)

    def pin(i):  # i = 1..22 on the LEFT header, counted from the antenna end
        return px0 + (427 - cx0) * s, py0 + (448 + (i - 1) * 28.3 - cy0) * s

    ax.text(40, 50, "ESP32-S3: where to plug each wire", fontsize=30, fontweight="bold", va="center")
    ax.text(40, 100, "Real photo of your board. Every wire goes on the LEFT side (antenna at the top).\n"
            "Find the number printed next to the pin, then plug the wire into the breadboard hole in the SAME ROW.",
            fontsize=14.5, va="center", color="#333", linespacing=1.5)

    rows = [  # (n, pin index, colour, pin name, text)
        (1, 1, "red", "3V3", "→  one wire to the breadboard RED (+) rail"),
        (2, 4, "purple", "GPIO4", "←  LDR light module  S"),
        (3, 5, "brown", "GPIO5", "←  Soil moisture board  AO"),
        (4, 7, "yellow", "GPIO7", "←  DHT11  DATA  (may be printed S or OUT)"),
        (5, 16, "green", "GPIO10", "←  Relay  S  /  IN"),
        (6, 17, "gray", "GPIO11", "←  PIR  OUT   (optional, skip if no PIR)"),
        (7, 21, "orange", "5Vin", "→  Relay  +   (direct wire, NOT the red rail)"),
        (8, 22, "black", "GND", "→  one wire to the breadboard BLUE (−) rail"),
    ]
    for n, i, c, name, text in rows:
        x, y = pin(i)
        ax.plot([795, x - 14], [y, y], color=COL[c], lw=4, solid_capstyle="round", zorder=3)
        ax.add_patch(Circle((x, y), 14, fc="none", ec=COL[c], lw=4, zorder=5))
        ax.add_patch(Circle((x, y), 17, fc="none", ec="white", lw=1.5, zorder=4))
        rbox(ax, 30, y - 19, 765, 38, "#f8f9fa", ec=COL[c], lw=2, r=8, z=2)
        badge(ax, 52, y, n, COL[c], r=15, fs=13)
        ax.text(78, y + 1, name, fontsize=15, fontweight="bold", va="center", color=COL[c] if c != "yellow" else "#a68500")
        ax.text(170, y + 1, text, fontsize=14, va="center", color="#212529")
        ax.text(x + 22, y + 1, f"pin {i}", fontsize=10, va="center", color="white", fontweight="bold", zorder=6,
                bbox=dict(boxstyle="round,pad=0.15", fc=COL[c], ec="none", alpha=0.85))

    ax.annotate("antenna end (top)", xy=(px0 + 330, py0 + 15), xytext=(px0 + 420, py0 - 30), fontsize=12,
                color="#333", arrowprops=dict(arrowstyle="->", color="#333", lw=1.5))
    # rails box
    rbox(ax, 30, 560, 765, 250, "#fff4e6", ec=COL["orange"], lw=2, r=12)
    ax.text(50, 590, "Then connect the sensors' power to the rails", fontsize=16, fontweight="bold", va="center")
    ax.text(50, 625, "RED (+) rail  ←  DHT11 +,  Soil VCC,  LDR +", fontsize=14.5, va="center", color=COL["red"],
            fontweight="bold")
    ax.text(50, 662, "BLUE (−) rail  ←  DHT11 −,  Soil GND,  LDR −,  Relay −", fontsize=14.5, va="center",
            color=COL["black"], fontweight="bold")
    ax.text(50, 712, "Use male–male jumper wires on the breadboard.\n"
            "The rails are 3.3 V: the relay + gets its own wire from 5Vin (7).\n"
            "Rain sensor, MPU6050 and the purple board go to the Raspberry Pi.", fontsize=12.5, va="center",
            color="#495057", linespacing=1.5)
    rbox(ax, 30, 1180, 765, 80, "#e7f5ff", ec=COL["blue"], lw=2, r=12)
    ax.text(50, 1220, "USB-C cable from the ESP32 to the Pi: keep it in the same port as now\n"
            "(it is the right one: the Pi already reads the ESP32 through it).", fontsize=13, va="center",
            color="#1864ab", linespacing=1.5)
    out = os.path.join(ROOT, "docs", "wiring_esp32_real.png")
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    print("saved", out)


# =========================================================================== Raspberry Pi 5 (drawn from above)
def pi():
    W, H = 1600, 1040
    fig, ax = canvas(W, H)
    ax.text(40, 50, "Raspberry Pi 5: where to plug each wire", fontsize=30, fontweight="bold", va="center")
    ax.text(40, 100, "Turn the Pi OFF first. Hold it so the USB ports are on the RIGHT: the pins are the long double row "
            "at the top.\nPin 1 is the LEFT end of the row closer to the middle of the board.   "
            "Don't unplug the green USB stick (it is the Pi's system drive).", fontsize=14.5,
            va="center", color="#333", linespacing=1.5)

    # --- board seen from above
    bx, by, bw, bh = 40, 170, 700, 470
    rbox(ax, bx, by, bw, bh, "#1e7a46", ec="#0f4d2b", lw=3, r=24)
    for hx, hy in ((bx + 22, by + 22), (bx + bw - 22, by + 22), (bx + 22, by + bh - 22), (bx + bw - 22, by + bh - 22)):
        ax.add_patch(Circle((hx, hy), 11, fc="white", ec="#0f4d2b", lw=2))
    hx0, step = bx + 75, 27
    ax.add_patch(Rectangle((hx0 - 16, by + 12), 19 * step + 32, 62, fc="#111", ec="#000", zorder=2))
    for k in range(20):
        for row, yy in ((0, by + 28), (1, by + 58)):
            ax.add_patch(Rectangle((hx0 + k * step - 6, yy - 6), 12, 12, fc="#d4a72c", ec="#8a6d10", zorder=3))
    ax.add_patch(Rectangle((hx0 - 20, by + 8), 8 * step + 40, 70, fc="none", ec="#ff2d55", lw=3.5, zorder=4))
    ax.add_patch(Circle((hx0, by + 58), 12, fc="none", ec="white", lw=3, zorder=5))
    ax.annotate("pin 1", xy=(hx0, by + 70), xytext=(hx0 + 30, by + 140), color="white", fontsize=14,
                fontweight="bold", arrowprops=dict(arrowstyle="->", color="white", lw=2))
    for k, (yy, hh) in enumerate(((by + 30, 120), (by + 175, 120), (by + 320, 125))):
        ax.add_patch(Rectangle((bx + bw - 60, yy), 95, hh, fc="#ced4da", ec="#495057", lw=2, zorder=2))
    ax.text(bx + bw - 12, by + bh + 22, "USB ports", fontsize=13, fontweight="bold", va="center", ha="center")
    ax.add_patch(Rectangle((bx + 250, by + 170), 210, 210, fc="#adb5bd", ec="#495057", lw=2))
    ax.add_patch(Circle((bx + 355, by + 275), 80, fc="#343a40", ec="#212529", lw=2))
    ax.text(bx + 355, by + 400, "fan", color="white", ha="center", fontsize=12)
    ax.plot([hx0 - 20 + 8 * step + 40, 830], [by + 8, 205], color="#ff2d55", lw=2, ls="--")
    ax.plot([hx0 - 20 + 8 * step + 40, 830], [by + 78, 560], color="#ff2d55", lw=2, ls="--")

    # --- close-up of pins 1-18 (same orientation: even pins on the outer/top row)
    zx0, zy0, zw, zh = 830, 205, 740, 355
    rbox(ax, zx0, zy0, zw, zh, "#111", ec="#ff2d55", lw=3, r=14)
    names = {1: "3V3", 2: "5V", 3: "SDA", 4: "5V", 5: "SCL", 6: "GND", 7: "GPIO4", 8: "TX", 9: "GND", 10: "RX",
             11: "GPIO17", 12: "GPIO18", 13: "GPIO27", 14: "GND", 15: "GPIO22", 16: "GPIO23", 17: "3V3", 18: "GPIO24"}
    used = {1: (1, "red"), 3: (2, "green"), 5: (3, "cyan"), 9: (4, "black"), 17: (5, "red"), 14: (6, "black"),
            13: (7, "blue")}
    colx = lambda k: zx0 + 60 + k * 77
    for p in range(1, 19):
        k, outer = (p - 1) // 2, p % 2 == 0
        x, y = colx(k), zy0 + (125 if outer else 235)
        u = used.get(p)
        ax.add_patch(Rectangle((x - 17, y - 17), 34, 34, fc="#d4a72c" if not u else COL[u[1]] if u[1] != "black" else "#f8f9fa",
                               ec="white" if u else "#8a6d10", lw=3 if u else 1, zorder=3))
        ty = y - 52 if outer else y + 52
        ax.text(x, ty, f"{p}\n{names[p]}" if outer else f"{names[p]}\n{p}", ha="center", va="center",
                fontsize=12 if u else 10.5, color="white" if u else "#adb5bd", fontweight="bold" if u else "normal",
                linespacing=1.2)
        if u:
            badge(ax, x + 22, y - 20 if outer else y + 20, u[0], COL[u[1]] if u[1] != "black" else "#495057", r=13, fs=12)
    ax.text(zx0 + zw / 2, zy0 + 180, "↑ board edge row (even pins)        ↓ inner row (odd pins)", ha="center",
            va="center", color="#ced4da", fontsize=11)

    # --- what goes where
    def group(x0, y0, w, h, title, color, lines, note):
        rbox(ax, x0, y0, w, h, "#f8f9fa", ec=COL[color], lw=2.5, r=12)
        ax.text(x0 + 20, y0 + 32, title, fontsize=17, fontweight="bold", va="center", color=COL[color])
        for j, (n, c, txt) in enumerate(lines):
            yy = y0 + 80 + j * 44
            badge(ax, x0 + 36, yy, n, COL[c] if c != "black" else "#495057", r=15, fs=13)
            ax.text(x0 + 62, yy + 1, txt, fontsize=14.5, va="center")
        ax.text(x0 + 20, y0 + h - 48, note, fontsize=12, va="center", color="#495057", linespacing=1.45)

    group(40, 690, 760, 320, "A.  MPU6050 + purple I2C board  (together)", "green", [
        (1, "red", "VCC / VDD   →   pin 1   (3V3)"),
        (2, "green", "SDA            →   pin 3"),
        (3, "cyan", "SCL            →   pin 5"),
        (4, "black", "GND            →   pin 9   (MPU6050 AD0 → GND too)"),
    ], "Both boards need the SAME 4 pins: put them on a small breadboard,\n"
       "join VCC-VDD, GND-GND, SDA-SDA, SCL-SCL in the same rows,\nthen run 4 wires from those rows to the Pi.")
    group(830, 690, 740, 320, "B.  Rain sensor board  (the small blue one)", "blue", [
        (5, "red", "VCC   →   pin 17   (3V3,  NOT 5V!)"),
        (6, "black", "GND   →   pin 14"),
        (7, "blue", "DO     →   pin 13   (AO: leave empty)"),
    ], "The plate with the stripes plugs into the other side of this board.\n"
       "Pi pins stick up: use FEMALE–female jumper wires\n(or female–male into the breadboard).")
    out = os.path.join(ROOT, "docs", "wiring_pi_real.png")
    fig.savefig(out, facecolor="white")
    plt.close(fig)
    print("saved", out)


esp32()
pi()
