"""Fritzing-style wiring picture (realistic parts + coloured wires) -> docs/wiring_breadboard.png

Same pins as everywhere else:
  ESP32-S3: DHT11 DATA->GPIO4, soil AO->GPIO5, LDR S->GPIO7, relay S->GPIO10, relay +->5Vin, VCCs->3V3, GNDs->GND
  Pi 5:     MPU6050 + purple I2C -> pins 1 (3V3) / 3 (SDA) / 5 (SCL) / 9 (GND), MPU AD0->GND,
            rain board VCC->17 (3V3), GND->14, DO->13 (GPIO27), camera -> CAM port, ESP32 -> USB.
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "wiring_breadboard.png")
W, H = 2300, 1560
fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, W)
ax.set_ylim(H, 0)
ax.axis("off")

C = {"red": "#e03131", "black": "#212529", "orange": "#f08c00", "yellow": "#f2c200", "brown": "#8b5a2b",
     "purple": "#9c36b5", "green": "#2f9e44", "cyan": "#1098ad", "blue": "#1971c2", "gray": "#868e96"}
GOLD = "#d9a520"


def rr(x0, y0, x1, y1, fc, ec="#111", lw=1.5, r=8, z=2):
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc, ec=ec, lw=lw, zorder=z))


def rect(x0, y0, x1, y1, fc, ec="#111", lw=1, z=2):
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec, lw=lw, zorder=z))


def pin(x, y, z=4):
    rect(x - 5, y - 5, x + 5, y + 5, GOLD, ec="#7a5c00", lw=0.8, z=z)


def txt(x, y, s, size=11, color="#111", ha="center", va="center", weight="normal", z=9, rot=0):
    ax.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, fontweight=weight, zorder=z, rotation=rot)


def title(x, y, s):
    txt(x, y, s, size=15, weight="bold")


def wire(points, color, lw=3.6, z=5, dashed=False):
    xs, ys = zip(*points)
    ax.plot(xs, ys, color=C[color], lw=lw, zorder=z, solid_joinstyle="round", solid_capstyle="round",
            ls=(0, (6, 4)) if dashed else "-")


def dot(x, y, color, z=6):
    ax.add_patch(Circle((x, y), 6, fc=C[color], ec="white", lw=1.2, zorder=z))


txt(W / 2, 40, "Plantify wiring  -  ESP32-S3 (sensor node)  +  Raspberry Pi 5 (gateway)", size=26, weight="bold")
txt(W / 2, 80, "Dots = wires joined (use the breadboard rails or a small breadboard).  Wires that cross without a dot are "
    "NOT connected.", size=13.5, color="#444")

# =============================================================================== ESP32-S3 DevKit
EX0, EX1, EY0, EY1 = 640, 800, 300, 1030
LP, RP = 652, 788
HEADER = ["3V3", "3V3", "RST", "4", "5", "6", "7", "15", "16", "17", "18", "8", "3", "46", "9", "10", "11",
          "12", "13", "14", "5Vin", "GND"]
py = lambda i: 370 + (i - 1) * 28  # left pin i (1..22), counted from the antenna end
rr(EX0, EY0, EX1, EY1, "#1b1b1b", ec="#000", lw=2, r=10)
rect(700, 312, 778, 448, "#c9ccd1", ec="#6c757d", lw=1.5, z=3)
txt(739, 365, "ESP32-S3", size=10, weight="bold", z=4)
txt(739, 388, "N16R8", size=9, color="#444", z=4)
rect(690, 470, 750, 520, "#343a40", ec="#000", z=3)
for bxx in (690, 735):
    rect(bxx, 560, bxx + 24, 584, "#adb5bd", ec="#495057", z=3)
    ax.add_patch(Circle((bxx + 12, 572), 7, fc="#212529", zorder=4))
ax.add_patch(Circle((720, 640), 12, fc="#f1f3f5", ec="#adb5bd", zorder=3))
for i, name in enumerate(HEADER, start=1):
    pin(LP, py(i))
    pin(RP, py(i))
    txt(LP + 12, py(i), name, size=7.5, color="#f8f9fa", ha="left", z=4)
for xx, lab in ((672, "COM"), (734, "USB")):
    rect(xx, EY1 - 14, xx + 34, EY1 + 8, "#ced4da", ec="#495057", lw=1.2, z=3)
    txt(xx + 17, EY1 - 26, lab, size=8, color="white", weight="bold", z=4)
title(720, 275, "ESP32-S3")

# =============================================================================== left side parts (pins at x=470)
MX = 470
# --- DHT11
rr(360, 160, MX, 330, "#1c4f9c")
rr(232, 172, 362, 318, "#4dabf7", ec="#1864ab", r=6, z=3)
for gy in range(186, 310, 14):
    for gx in range(244, 352, 18):
        rect(gx, gy, gx + 11, gy + 6, "#1864ab", ec="none", z=4)
DHT = {"+": 205, "DATA": 245, "−": 285}
for k, yy in DHT.items():
    pin(MX, yy)
    txt(MX - 10, yy, k, size=9, color="white", ha="right", weight="bold", z=4)
title(300, 145, "DHT11")
# --- soil moisture: probe + comparator board
for yy in (528, 578):
    ax.add_patch(Polygon([(70, yy - 9), (230, yy - 9), (230, yy + 9), (70, yy + 9), (50, yy)], closed=True,
                         fc="#dee2e6", ec="#868e96", lw=1.2, zorder=3))
rr(225, 505, 290, 600, "#c92a2a", r=5, z=3)
pin(290, 540)
pin(290, 570)
rr(330, 470, MX, 640, "#1864ab")
rect(352, 490, 386, 524, "#4dabf7", ec="#1864ab", z=3)
txt(369, 507, "+", size=14, color="#1864ab", weight="bold", z=4)
rect(400, 560, 440, 590, "#212529", ec="#000", z=3)
pin(330, 540)
pin(330, 570)
wire([(290, 540), (330, 540)], "gray", lw=3)
wire([(290, 570), (330, 570)], "black", lw=3)
SOIL = {"VCC": 495, "GND": 525, "DO": 555, "AO": 585}
for k, yy in SOIL.items():
    pin(MX, yy)
    txt(MX - 10, yy, k, size=8.5, color="white", ha="right", weight="bold", z=4)
title(260, 455, "Soil moisture sensor")
# --- LDR module
rr(360, 690, MX, 790, "#212529")
ax.add_patch(Circle((330, 740), 22, fc="#e8a33d", ec="#a8641a", lw=1.5, zorder=3))
ax.plot([316, 322, 328, 334, 340, 344], [730, 750, 730, 750, 730, 750], color="#7a3e00", lw=2, zorder=4)
LDR = {"S": 710, "+": 740, "−": 770}
for k, yy in LDR.items():
    pin(MX, yy)
    txt(MX - 10, yy, k, size=9, color="white", ha="right", weight="bold", z=4)
title(400, 672, "LDR light module")
# --- relay module
rr(300, 840, MX, 1000, "#1c4f9c")
rr(330, 858, 440, 975, "#339af0", ec="#1864ab", r=4, z=3)
txt(385, 905, "SONGLE", size=9, color="white", weight="bold", z=4)
txt(385, 925, "SRD-05VDC", size=7.5, color="white", z=4)
for yy, lab in ((870, "NO"), (915, "COM"), (960, "NC")):
    rect(282, yy - 15, 312, yy + 15, "#1c7ed6", ec="#0b4f8a", z=3)
    ax.add_patch(Circle((297, yy), 7, fc="#adb5bd", ec="#495057", zorder=4))
    txt(276, yy, lab, size=8.5, ha="right", weight="bold", z=4)
REL = {"S": 880, "+": 920, "−": 960}
for k, yy in REL.items():
    pin(MX, yy)
    txt(MX - 10, yy, k, size=9, color="white", ha="right", weight="bold", z=4)
title(385, 822, "Relay module")
# --- pump + battery
rr(40, 1010, 190, 1110, "#f1f3f5", ec="#868e96", r=20)
rect(85, 985, 105, 1012, "#f1f3f5", ec="#868e96", z=1)
txt(115, 1060, "PUMP", size=11, color="#495057", weight="bold", z=4)
title(115, 1135, "Water pump")
rr(250, 1060, 470, 1145, "#212529", r=6)
for k in range(4):
    rr(262 + k * 51, 1072, 306 + k * 51, 1133, "#20c997", ec="#087f5b", r=5, z=3)
txt(360, 1167, "Battery 4×AA / power bank (pump only)", size=11, weight="bold")
# pump circuit
wire([(250, 1085), (232, 1085), (232, 915), (297, 915)], "red")           # battery + -> COM
wire([(297, 870), (205, 870), (205, 1030), (190, 1030)], "red")           # NO -> pump +
wire([(190, 1080), (215, 1080), (215, 1120), (250, 1120)], "black")       # pump - -> battery -

# --- ESP32 wiring
B33, BGND = 500, 515                       # 3V3 bus and GND bus (= breadboard rails)
wire([(B33, 205), (B33, 740)], "red")
wire([(B33, 370), (LP, py(1))], "red")
dot(B33, 370, "red")
for yy in (DHT["+"], SOIL["VCC"], LDR["+"]):
    wire([(MX, yy), (B33, yy)], "red")
    dot(B33, yy, "red")
wire([(BGND, 285), (BGND, 960), (BGND, py(22)), (LP, py(22))], "black")
for yy in (DHT["−"], SOIL["GND"], LDR["−"], REL["−"]):
    wire([(MX, yy), (BGND, yy)], "black")
    dot(BGND, yy, "black")
wire([(MX, DHT["DATA"]), (560, DHT["DATA"]), (560, py(4)), (LP, py(4))], "yellow")
wire([(MX, SOIL["AO"]), (540, SOIL["AO"]), (540, py(5)), (LP, py(5))], "brown")
wire([(MX, LDR["S"]), (580, LDR["S"]), (580, py(7)), (LP, py(7))], "purple")
wire([(MX, REL["S"]), (600, REL["S"]), (600, py(16)), (LP, py(16))], "green")
wire([(MX, REL["+"]), (620, REL["+"]), (620, py(21)), (LP, py(21))], "orange")
for i, c in ((1, "red"), (4, "yellow"), (5, "brown"), (7, "purple"), (16, "green"), (21, "orange"), (22, "black")):
    ax.add_patch(Circle((LP, py(i)), 8, fc="none", ec=C[c], lw=2.5, zorder=6))

# =============================================================================== Raspberry Pi 5
PX0, PX1, PY0, PY1 = 1300, 1990, 760, 1230
rr(PX0, PY0, PX1, PY1, "#2b8a3e", ec="#1b5e20", lw=2.5, r=22, z=1)
for hx, hy in ((PX0 + 22, PY0 + 22), (PX1 - 22, PY0 + 22), (PX0 + 22, PY1 - 22), (PX1 - 22, PY1 - 22)):
    ax.add_patch(Circle((hx, hy), 10, fc="white", ec="#1b5e20", lw=1.5, zorder=2))
PIN_X = lambda k: 1370 + k * 25            # k = 0..19  (pins 2k+1 inner row, 2k+2 outer row)
OUT_Y, IN_Y = 792, 818
rect(1355, 778, 1855, 832, "#111", ec="#000", z=2)
for k in range(20):
    pin(PIN_X(k), OUT_Y)
    pin(PIN_X(k), IN_Y)
for yy0, yy1 in ((790, 900), (920, 1030), (1055, 1200)):
    rect(PX1 - 40, yy0, PX1 + 50, yy1, "#ced4da", ec="#495057", lw=1.5, z=3)
txt(PX1 + 5, 1215, "USB ports", size=10, weight="bold")
rect(1580, 950, 1770, 1140, "#adb5bd", ec="#495057", lw=1.5)
ax.add_patch(Circle((1675, 1045), 72, fc="#343a40", ec="#212529", lw=1.5, zorder=3))
txt(1675, 1045, "fan", size=10, color="white", z=4)
rect(1420, 1192, 1500, 1212, "#f8f9fa", ec="#495057", z=3)
txt(1460, 1180, "CAM", size=8.5, color="white", weight="bold", z=4)
for xx in (1330, 1385):
    rect(xx, PY1 - 12, xx + 34, PY1 + 6, "#ced4da", ec="#495057", z=3)
txt(1445, 935, "Raspberry Pi 5", size=17, color="white", weight="bold")
txt(1355, 1140, "green USB stick\n= system drive\n(don't unplug)", size=9, color="white", ha="left", z=4)

# pin number tags for the used pins
for k, row, num in ((0, "in", 1), (1, "in", 3), (2, "in", 5), (4, "in", 9), (6, "in", 13), (8, "in", 17),
                    (6, "out", 14)):
    yy = 839 if row == "in" else 771
    txt(PIN_X(k) - (14 if row == "out" else 0), yy, str(num), size=8, color="white" if row == "in" else "#111", weight="bold", z=9)

# --- MPU6050
rr(880, 280, 1080, 445, "#1971c2", ec="#0b4f8a")
rect(950, 320, 1000, 370, "#212529", ec="#000", z=3)
txt(980, 400, "MPU-6050", size=9, color="white", weight="bold", z=4)
MPU = ["VCC", "GND", "SCL", "SDA", "XDA", "XCL", "AD0", "INT"]
mpu_x = {n: 895 + j * 24 for j, n in enumerate(MPU)}
for n, xx in mpu_x.items():
    pin(xx, 455)
    txt(xx, 432, n, size=6.5, color="white", rot=90, z=4)
title(980, 262, "MPU6050")
# --- purple I2C module
rr(1120, 300, 1240, 425, "#9c36b5", ec="#5f1a73")
rect(1160, 330, 1200, 360, "#212529", ec="#000", z=3)
PUR = ["VDD", "SDA", "GND", "SCL"]
pur_x = {n: 1135 + j * 30 for j, n in enumerate(PUR)}
for n, xx in pur_x.items():
    pin(xx, 435)
    txt(xx, 405, n, size=7.5, color="white", rot=90, z=4)
title(1180, 282, "Purple I2C board")
# --- rain sensor: plate + comparator board
rr(1850, 160, 2150, 470, "#212529", ec="#000", r=6)
for k in range(9):
    yy = 185 + k * 31
    ax.plot([1875, 2125], [yy, yy], color="#ced4da", lw=4, zorder=3)
ax.plot([2125, 2125], [185, 433], color="#ced4da", lw=4, zorder=3)
rr(1640, 300, 1790, 450, "#1864ab")
rect(1660, 320, 1694, 354, "#4dabf7", ec="#1864ab", z=3)
txt(1677, 337, "+", size=14, color="#1864ab", weight="bold", z=4)
pin(1790, 340)
pin(1790, 370)
wire([(1790, 340), (1850, 340)], "gray", lw=3)
wire([(1790, 370), (1850, 370)], "black", lw=3)
RAIN = ["VCC", "GND", "DO", "AO"]
rain_x = {n: 1660 + j * 35 for j, n in enumerate(RAIN)}
for n, xx in rain_x.items():
    pin(xx, 465)
    txt(xx, 432, n, size=8, color="white", rot=90, z=4)
title(1890, 140, "Rain sensor (plate + board)")
# --- camera
rr(1400, 1290, 1530, 1405, "#2b8a3e", ec="#1b5e20", r=6)
rect(1440, 1320, 1490, 1370, "#212529", ec="#000", z=3)
ax.add_patch(Circle((1465, 1345), 14, fc="#495057", ec="#868e96", lw=1.5, zorder=4))
ax.add_patch(Polygon([(1440, 1290), (1490, 1290), (1490, 1212), (1440, 1212)], closed=True, fc="#d9a066",
                     ec="#a5683a", lw=1, zorder=2))
txt(1600, 1350, "Pi Camera\n(ribbon → CAM)", size=12, weight="bold", ha="left")

# --- Pi wiring: I2C group (buses = small breadboard rows), wires to inner pins come from the board side
BUS = {"VCC": (520, "red", 1298, 0, 848), "SDA": (545, "green", 1286, 1, 862),
       "SCL": (570, "cyan", 1274, 2, 876), "GND": (595, "black", 1262, 4, 890)}
src = {"VCC": [mpu_x["VCC"], pur_x["VDD"]], "SDA": [mpu_x["SDA"], pur_x["SDA"]],
       "SCL": [mpu_x["SCL"], pur_x["SCL"]], "GND": [mpu_x["GND"], pur_x["GND"], mpu_x["AD0"]]}
for name, (by, col, lane, k, under) in BUS.items():
    xs = src[name]
    for xx in xs:
        top = 455 if xx < 1100 else 435
        wire([(xx, top), (xx, by)], col)
        dot(xx, by, col)
    wire([(min(xs), by), (lane, by), (lane, under), (PIN_X(k), under), (PIN_X(k), IN_Y)], col)
    ax.add_patch(Circle((PIN_X(k), IN_Y), 8, fc="none", ec=C[col], lw=2.5, zorder=6))
# rain board -> 17 (3V3), 14 (GND), 13 (GPIO27)
wire([(rain_x["VCC"], 465), (rain_x["VCC"], 680), (1880, 680), (1880, 848), (PIN_X(8), 848), (PIN_X(8), IN_Y)], "red")
wire([(rain_x["DO"], 465), (rain_x["DO"], 660), (1895, 660), (1895, 862), (PIN_X(6), 862), (PIN_X(6), IN_Y)], "blue")
wire([(rain_x["GND"], 465), (rain_x["GND"], 740), (PIN_X(6), 740), (PIN_X(6), OUT_Y)], "black")
for k, yy, c in ((8, IN_Y, "red"), (6, IN_Y, "blue"), (6, OUT_Y, "black")):
    ax.add_patch(Circle((PIN_X(k), yy), 8, fc="none", ec=C[c], lw=2.5, zorder=6))

# --- USB cable ESP32 (COM) -> Pi USB
ax.plot([689, 689, 2090, 2090, PX1 + 50], [EY1 + 8, 1470, 1470, 975, 975], color="#495057", lw=8, zorder=1,
        solid_joinstyle="round", solid_capstyle="round")
txt(1200, 1435, "USB-C data cable:  ESP32 'COM' port  →  Pi USB port   (data + power for the ESP32)", size=13,
    weight="bold", color="#343a40")
txt(2190, 860, "Wi-Fi\n↓\nlaptop\nserver\n(MQTT)", size=12, color="#1864ab", weight="bold")

# --- legend
lx, ly = 40, 1230
rr(lx, ly, lx + 600, ly + 200, "#f8f9fa", ec="#ced4da", r=10, z=1)
legend = [("red", "3.3 V  (VCC / + / VDD)"), ("orange", "5 V  (relay + only)"), ("black", "GND  (− )"),
          ("yellow", "DHT11 data → GPIO4"), ("brown", "soil AO → GPIO5"), ("purple", "LDR S → GPIO7"),
          ("green", "relay S → GPIO10  /  I2C SDA"), ("cyan", "I2C SCL"), ("blue", "rain DO → Pi GPIO27")]
for j, (c, s) in enumerate(legend):
    cx, cy = lx + 20 + (j // 5) * 300, ly + 30 + (j % 5) * 34
    ax.plot([cx, cx + 40], [cy, cy], color=C[c], lw=5, zorder=3)
    txt(cx + 52, cy, s, size=11, ha="left")

fig.savefig(OUT, facecolor="white")
print("saved", OUT)
