"""Close-up of the pump circuit -> docs/wiring_pump.png (pump 2 wires + battery 2 wires + relay screw terminals)."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "wiring_pump.png")
W, H = 1600, 1000
fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(H, 0)
ax.axis("off")
RED, BLK = "#e03131", "#212529"


def rr(x0, y0, x1, y1, fc, ec="#111", lw=2, r=12, z=2):
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc, ec=ec, lw=lw, zorder=z))


def t(x, y, s, size=16, color="#111", weight="normal", ha="center", va="center", z=9):
    ax.text(x, y, s, fontsize=size, color=color, fontweight=weight, ha=ha, va=va, zorder=z)


def wire(pts, c, lw=7):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=c, lw=lw, zorder=3, solid_joinstyle="round", solid_capstyle="round")


t(W / 2, 45, "Pump wiring: 2 wires from the pump + 2 wires from the battery", size=28, weight="bold")
t(W / 2, 92, "The relay is a switch in the RED wire. The BLACK wires just join together.", size=17, color="#444")

# relay module (big, terminals on the left)
rr(620, 230, 980, 600, "#1c4f9c")
rr(700, 270, 940, 520, "#339af0", ec="#1864ab", r=8, z=3)
t(820, 380, "SONGLE", size=18, color="white", weight="bold")
t(820, 415, "relay", size=14, color="white")
TERM = {"NO": 300, "COM": 415, "NC": 530}
for lab, yy in TERM.items():
    ax.add_patch(Rectangle((585, yy - 45), 70, 90, fc="#1c7ed6", ec="#0b4f8a", lw=2, zorder=4))
    ax.add_patch(Circle((620, yy), 22, fc="#ced4da", ec="#495057", lw=2, zorder=5))
    ax.plot([606, 634], [yy, yy], color="#495057", lw=3, zorder=6)
    t(700, yy, lab, size=20, color="white", weight="bold")
t(620, 615, "screw terminals\n(loosen screw → put wire in → tighten)", size=12, color="#444", va="top")
# relay control pins (unchanged)
for k, (lab, c) in enumerate((("S", "#2f9e44"), ("+", "#f08c00"), ("−", BLK))):
    yy = 330 + k * 90
    ax.add_patch(Rectangle((975, yy - 8), 30, 16, fc="#d9a520", ec="#7a5c00", zorder=4))
    wire([(1005, yy), (1080, yy)], c, lw=5)
    t(1060, yy - 22, lab, size=14, weight="bold")
t(1240, 420, "these 3 stay as before:\nS → ESP32 GPIO10\n+ → ESP32 5Vin\n− → GND rail", size=14, color="#495057",
  ha="center")

# battery / power bank (left)
rr(60, 700, 460, 830, BLK, r=10)
for k in range(4):
    rr(80 + k * 92, 718, 160 + k * 92, 812, "#20c997", ec="#087f5b", r=8, z=3)
t(60, 870, "Battery 4×AA  (or power bank + cut USB cable)", size=15, weight="bold", ha="left")
t(42, 708, "+", size=24, color=RED, weight="bold")
t(42, 822, "−", size=24, color=BLK, weight="bold")

# pump (right)
rr(1130, 700, 1430, 830, "#f1f3f5", ec="#868e96", r=40)
ax.add_patch(Rectangle((1250, 650, ), 40, 52, fc="#f1f3f5", ec="#868e96", lw=2, zorder=1))
t(1280, 765, "PUMP", size=20, color="#495057", weight="bold")
t(1280, 870, "Pump (in water!)", size=15, weight="bold")

# wires
wire([(60, 735), (25, 735), (25, 415), (620, 415)], RED)                 # battery + -> COM
wire([(620, 300), (520, 300), (520, 190), (1090, 190), (1090, 735), (1130, 735)], RED)   # NO -> pump +
wire([(60, 795), (25, 795), (25, 930), (1110, 930), (1110, 795), (1130, 795)], BLK)     # pump - -> battery -
ax.add_patch(Circle((560, 930), 16, fc="#ffd43b", ec="#495057", lw=2, zorder=6))
t(560, 965, "twist the two black wires together + tape (or same breadboard row)", size=13, color="#495057")

# numbered steps
steps = [("1", RED, "Battery RED  →  relay COM  (middle screw)"),
         ("2", RED, "Pump RED  →  relay NO"),
         ("3", BLK, "Pump BLACK  →  Battery BLACK  (join them)"),
         ("4", "#868e96", "NC  →  nothing")]
for k, (n, c, s) in enumerate(steps):
    yy = 700 + k * 44
    ax.add_patch(Circle((520, yy), 17, fc=c, ec="white", lw=2, zorder=6))
    t(520, yy + 1, n, size=14, color="white", weight="bold")
    t(550, yy, s, size=15, ha="left", weight="bold" if k < 3 else "normal")
t(300, 520, "Pump ON when relay is OFF?\n→ pump red is on NC:\nmove it to the other\nside screw.", size=13, color="#c92a2a")
fig.savefig(OUT, facecolor="white")
print("saved", OUT)
