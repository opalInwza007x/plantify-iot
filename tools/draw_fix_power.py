"""How to power the sensors (breadboard rails) -> docs/fix_power.png"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "fix_power.png")
W, H = 1800, 1180
fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(H, 0)
ax.axis("off")
C = {"red": "#e03131", "black": "#212529", "yellow": "#f2c200", "brown": "#8b5a2b", "purple": "#9c36b5",
     "green": "#2f9e44", "cyan": "#1098ad", "jumper": "#f59f00"}


def rr(x0, y0, x1, y1, fc, ec="#333", lw=1.5, r=10, z=1):
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc, ec=ec, lw=lw, zorder=z))


def t(x, y, s, size=14, color="#111", weight="normal", ha="center", va="center", z=9):
    ax.text(x, y, s, fontsize=size, color=color, fontweight=weight, ha=ha, va=va, zorder=z)


def wire(pts, c, lw=5, z=5):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=C[c], lw=lw, zorder=z, solid_capstyle="round", solid_joinstyle="round")


def holes(x0, x1, y, step=22, gap=None):
    for x in range(int(x0), int(x1), step):
        if gap and gap[0] <= x <= gap[1]:
            continue
        ax.add_patch(Rectangle((x - 4, y - 4), 8, 8, fc="#adb5bd", ec="none", zorder=2))


def breadboard(x0, y0, x1, gap=None, label=""):
    """rails at y0+30 (+) and y0+60 (-), terminal area below"""
    rr(x0, y0, x1, y0 + 330, "#f8f9fa", ec="#ced4da", lw=2)
    for yy, c in ((y0 + 18, "red"), (y0 + 72, "black")):
        if gap:
            ax.plot([x0 + 15, gap[0] - 6], [yy, yy], color=C[c], lw=2.5, zorder=2)
            ax.plot([gap[1] + 6, x1 - 15], [yy, yy], color=C[c], lw=2.5, zorder=2)
        else:
            ax.plot([x0 + 15, x1 - 15], [yy, yy], color=C[c], lw=2.5, zorder=2)
    holes(x0 + 25, x1 - 15, y0 + 34, gap=gap)
    holes(x0 + 25, x1 - 15, y0 + 56, gap=gap)
    t(x0 + 8, y0 + 34, "+", 16, C["red"], "bold", ha="left")
    t(x0 + 8, y0 + 56, "−", 16, C["black"], "bold", ha="left")
    for r in range(5):
        holes(x0 + 25, x1 - 15, y0 + 120 + r * 22)
    for r in range(5):
        holes(x0 + 25, x1 - 15, y0 + 245 + r * 18)


t(W / 2, 42, "How to fix: give every sensor power (3.3 V + GND)", 28, weight="bold")
t(W / 2, 88, "A sensor without power reads 0 or nothing. Every sensor needs 2 power wires: + to the RED rail, − to the BLUE rail.",
  16, "#444")

# ============================================================ how a breadboard works (top-left mini)
t(60, 140, "How a breadboard works", 17, weight="bold", ha="left")
breadboard(60, 160, 620, gap=(330, 360))
ax.add_patch(Rectangle((60 + 25 + 22 * 4 - 9, 160 + 110), 18, 112, fc="none", ec=C["green"], lw=3, zorder=6))
t(340, 515, "5 holes in one short column = connected", 13, C["green"], "bold")
ax.add_patch(Rectangle((80, 160 + 25), 245, 42, fc="none", ec=C["red"], lw=3, zorder=6))
t(340, 545, "long + / − rails = connected  (some have a GAP in the middle!)", 11.5, C["red"], "bold")
for yy in (178, 232):
    ax.plot([322, 368], [yy, yy], color=C["jumper"], lw=6, zorder=7, solid_capstyle="round")
t(340, 590, "gap? → add a short jumper across it (on the + AND the − rail)", 13, "#e8590c", "bold")

# ============================================================ ESP32 side
t(700, 140, "ESP32 breadboard", 20, weight="bold", ha="left")
breadboard(700, 160, 1180)
rr(1040, 270, 1170, 470, "#1b1b1b", ec="#000", z=3)
t(1105, 300, "ESP32", 13, "white", "bold")
for name, yy in (("3V3", 340), ("GPIO4", 370), ("GPIO5", 395), ("GPIO7", 420), ("GND", 450)):
    ax.add_patch(Rectangle((1036, yy - 5), 10, 10, fc="#d9a520", ec="#7a5c00", zorder=4))
    t(1052, yy, name, 9, "white", ha="left", z=5)
wire([(1041, 340), (1010, 340), (1010, 194), (990, 194)], "red")          # 3V3 -> + rail
wire([(1041, 450), (1000, 450), (1000, 216), (980, 216)], "black")        # GND -> - rail
ax.add_patch(Circle((990, 194), 7, fc=C["red"], ec="white", zorder=6))
ax.add_patch(Circle((980, 216), 7, fc=C["black"], ec="white", zorder=6))
sensors = [("DHT11", 760, "#4dabf7", "yellow", 370), ("Soil", 850, "#1864ab", "brown", 395),
           ("LDR", 940, "#212529", "purple", 420)]
for name, x, col, sc, gy in sensors:
    rr(x - 38, 560, x + 38, 640, col, ec="#111", z=3)
    t(x, 600, name, 11, "white", "bold", z=4)
    wire([(x - 20, 560), (x - 20, 194)], "red", lw=4)
    ax.add_patch(Circle((x - 20, 194), 6, fc=C["red"], ec="white", zorder=6))
    wire([(x, 560), (x, 216)], "black", lw=4)
    ax.add_patch(Circle((x, 216), 6, fc=C["black"], ec="white", zorder=6))
    wire([(x + 20, 560), (x + 20, 540), (1020, 540), (1020, gy), (1036, gy)], sc, lw=3.5)
t(700, 690, "①  ESP32 3V3 → RED rail", 13.5, weight="bold", ha="left")
t(700, 718, "②  ESP32 GND → BLUE rail", 13.5, weight="bold", ha="left")
t(700, 746, "③  sensors: + → RED,  − → BLUE,  signal → GPIO", 13.5, weight="bold", ha="left")

# ============================================================ Pi side
t(1240, 140, "Raspberry Pi: the 2 I2C boards", 20, weight="bold", ha="left")
breadboard(1240, 160, 1760)
for name, x0, col, pins in (("MPU6050", 1290, "#1971c2", ["VCC", "GND", "SCL", "SDA", "AD0"]),
                            ("Purple", 1560, "#9c36b5", ["VDD", "SDA", "GND", "SCL"])):
    rr(x0 - 10, 560, x0 + len(pins) * 36 + 4, 640, col, ec="#111", z=3)
    t(x0 + len(pins) * 18, 622, name, 12, "white", "bold", z=4)
    for k, p in enumerate(pins):
        px = x0 + 12 + k * 36
        t(px, 578, p, 8.5, "white", z=5)
        if p in ("VCC", "VDD"):
            wire([(px, 560), (px, 194)], "red", lw=4)
            ax.add_patch(Circle((px, 194), 6, fc=C["red"], ec="white", zorder=6))
        elif p in ("GND", "AD0"):
            wire([(px, 560), (px, 216)], "black", lw=4)
            ax.add_patch(Circle((px, 216), 6, fc=C["black"], ec="white", zorder=6))
        elif p == "SDA":
            wire([(px, 560), (px, 500)], "green", lw=4)
        elif p == "SCL":
            wire([(px, 560), (px, 470)], "cyan", lw=4)
wire([(1290 + 12 + 3 * 36, 500), (1560 + 12 + 1 * 36, 500)], "green", lw=4)
wire([(1290 + 12 + 2 * 36, 470), (1560 + 12 + 3 * 36, 470)], "cyan", lw=4)
rr(1250, 700, 1760, 790, "#2b8a3e", ec="#1b5e20", z=3)
t(1748, 722, "Pi pins", 12, "white", "bold", ha="right", z=4)
pi_pins = [("1 · 3V3", "red", 1300), ("9 · GND", "black", 1420), ("3 · SDA", "green", 1540), ("5 · SCL", "cyan", 1660)]
for lab, c, x in pi_pins:
    ax.add_patch(Rectangle((x - 9, 748), 18, 18, fc="#d9a520", ec="#7a5c00", zorder=4))
    t(x, 778, lab, 11, "white", "bold", z=5)
wire([(1300, 748), (1300, 680), (1262, 680), (1262, 194)], "red", lw=4)
wire([(1420, 748), (1420, 690), (1272, 690), (1272, 216)], "black", lw=4)
wire([(1540, 748), (1540, 500)], "green", lw=4)
wire([(1660, 748), (1660, 470)], "cyan", lw=4)
t(1245, 818, "④  Pi pin 1 → RED rail,  pin 9 → BLUE rail", 12, weight="bold", ha="left")
t(1245, 846, "⑤  both boards: VCC → RED,  GND (and AD0) → BLUE", 12, weight="bold", ha="left")
t(1245, 874, "⑥  SDA ↔ SDA, SCL ↔ SCL;  SDA → pin 3, SCL → pin 5", 12, weight="bold", ha="left")

# ============================================================ test box
rr(60, 900, 1760, 1150, "#fff9db", ec="#f59f00", lw=2.5)
t(90, 935, "Quick test after fixing (I can see the values live):", 17, weight="bold", ha="left")
tests = ["LDR: cover it with your hand → the number must change",
         "DHT11: temperature + humidity appear (about 25-35 °C)",
         "Soil: probe in the air → high number; in a glass of water → low number",
         "Rain: a few water drops on the plate → rain = 1",
         "MPU6050: tilt the board → tilt goes up;  purple board: temperature appears on the Pi"]
for k, s in enumerate(tests):
    t(110, 980 + k * 33, "•  " + s, 14.5, ha="left")

fig.savefig(OUT, facecolor="white")
print("saved", OUT)
