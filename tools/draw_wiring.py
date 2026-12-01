"""Draws docs/wiring_esp32_pi.png - sensor node (ESP32-S3) + gateway (Raspberry Pi 5) wiring."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "wiring_esp32_pi.png")

fig, ax = plt.subplots(figsize=(20, 13.5), dpi=110)
ax.set_xlim(0, 20)
ax.set_ylim(-1.6, 12)
ax.axis("off")
PWR = {"3V3": "#d62728", "5V": "#ff7f0e", "GND": "#222222"}


def box(x0, y0, x1, y1, fc, ec="#333", lw=1.5, r=0.08):
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                                fc=fc, ec=ec, lw=lw))


def tag(x, y, text, color, size=8.5):
    ax.text(x, y, text, ha="left", va="center", fontsize=size, color="white", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc=color, ec="none"))


ax.text(10, 11.65, "Plantify wiring:  sensor node (ESP32-S3)  →  USB  →  gateway (Raspberry Pi 5)  →  Wi-Fi  →  laptop",
        ha="center", va="center", fontsize=17, fontweight="bold")
ax.text(10, 11.25, "Each platform has its own sensors (rubric items 3 and 4).   Red tag = 3V3,  orange = 5V,  black = GND.",
        ha="center", va="center", fontsize=11, color="#444")

# =============================================================== SENSOR NODE: ESP32-S3
HEADER = ["3V3", "3V3", "RST", "4", "5", "6", "7", "15", "16", "17", "18", "8", "3", "46", "9", "10", "11",
          "12", "13", "14", "5V", "GND"]
bx0, bx1, ytop, step = 6.9, 9.6, 10.0, 0.415
by = ytop - 21 * step - 0.8
pin_y = {}
box(bx0, by, bx1, ytop + 0.55, "#1b1b1b", ec="#000", lw=2)
ax.add_patch(Rectangle((bx0 + 0.5, ytop + 0.1), 1.7, 0.42, fc="#c9a227", ec="#8a6d10"))
ax.text((bx0 + bx1) / 2, ytop + 0.31, "ESP32-S3-N16R8", ha="center", va="center", fontsize=8, fontweight="bold")
used = {"3V3", "4", "5", "7", "10", "11", "5V", "GND"}
for i, name in enumerate(HEADER):
    y = ytop - i * step
    pin_y.setdefault(name, y)
    on = name in used
    ax.plot(bx0, y, "o", ms=8, mfc="#f2c200" if on else "#777", mec="#000")
    label = name if name in ("3V3", "5V", "GND", "RST") else f"GPIO{name}"
    ax.text(bx0 + 0.18, y, label, color="white" if on else "#888", fontsize=9, va="center",
            fontweight="bold" if on else "normal")
for name, note in (("3V3", "→ all 3V3"), ("5V", "→ relay + PIR"), ("GND", "→ all GND")):
    tag(bx0 + 1.05, pin_y[name], note, PWR[name])
ax.text((bx0 + bx1) / 2 + 0.7, 5.6, "SENSOR NODE\nESP32-S3", color="#bbb", fontsize=13, ha="center", va="center",
        rotation=90)
ax.text(bx0, by - 0.95, "ESP32 left pin header (antenna at top)", fontsize=9, color="#444")
for x, lab in ((bx0 + 0.6, "COM"), (bx0 + 1.8, "USB")):
    ax.add_patch(Rectangle((x, by - 0.12), 0.5, 0.22, fc="#aaa", ec="#333"))
    ax.text(x + 0.25, by + 0.22, lab, color="white", fontsize=8, ha="center", fontweight="bold")

MODULES = [  # name, colour, pins [(label, kind, target)]   kind: sig | pwr | none
    ("DHT11 (temp + humidity)", "#5aa9e6", [("+ / VCC", "pwr", "3V3"), ("DATA / S", "sig", "7"), ("− / GND", "pwr", "GND")]),
    ("Soil moisture board", "#b08a55", [("VCC", "pwr", "3V3"), ("GND", "pwr", "GND"), ("AO", "sig", "5"), ("DO", "none", "not used")]),
    ("LDR light module", "#8a6fc4", [("S", "sig", "4"), ("+", "pwr", "3V3"), ("−", "pwr", "GND")]),
    ("Relay SONGLE 5 V  (pump)", "#2f7fc1", [("S / IN", "sig", "10"), ("+", "pwr", "5V"), ("−", "pwr", "GND")]),
    ("PIR HC-SR501 (optional)", "#9aa0a6", [("VCC", "pwr", "5V"), ("OUT", "sig", "11"), ("GND", "pwr", "GND")]),
]
WIRE = {"4": "#8e44ad", "5": "#8b5a2b", "7": "#e0a800", "10": "#d62728", "11": "#7f7f7f"}
mx0, mx1, pstep, gap = 0.1, 3.0, 0.27, 0.25
y = 10.4
src = []
for name, col, pins in MODULES:
    h = 0.42 + len(pins) * pstep
    box(mx0, y - h, mx1, y, col, ec="#222")
    ax.text(mx0 + 0.12, y - 0.2, name, fontsize=9.5, fontweight="bold", color="white", va="center")
    for k, (lab, kind, target) in enumerate(pins):
        py = y - 0.47 - k * pstep
        ax.plot(mx1, py, "s", ms=6, mfc="#ddd", mec="#000")
        ax.text(mx1 - 0.1, py, lab, fontsize=8.5, ha="right", va="center", color="white")
        if kind == "pwr":
            tag(mx1 + 0.12, py, target, PWR[target])
        elif kind == "none":
            ax.text(mx1 + 0.12, py, target, fontsize=8, color="#888", va="center", style="italic")
        else:
            src.append((py, target, "PIR" in name))
    y -= h + gap
for idx, (sy, gpio, optional) in enumerate(sorted(src, key=lambda s: -s[0])):
    x = 4.1 + idx * 0.55
    dy = pin_y[gpio]
    ax.plot([mx1, x, x, bx0], [sy, sy, dy, dy], color=WIRE[gpio], lw=2.6,
            ls=(0, (4, 3)) if optional else "-", solid_capstyle="round")

box(0.1, -1.05, 4.6, 2.55, "#fff7e6", ec="#e0a800", lw=1.5)
ax.text(2.35, 2.25, "Pump side of the relay (screw terminals)", fontsize=10, fontweight="bold", ha="center", va="center")
ax.text(0.25, 0.65, "pump supply +  →  relay COM\nrelay NO       →  pump +\npump −         →  pump supply −\nNC: not used"
        "\nPump gets its OWN supply (battery /\npower bank), not the ESP32 or Pi!", fontsize=8.8, va="center",
        family="monospace")

# =============================================================== GATEWAY: Raspberry Pi 5
px0, px1, py0, py1 = 10.6, 15.0, 2.6, 8.9
box(px0, py0, px1, py1, "#c51a4a", ec="#7a0f2d", lw=2)
ax.text((px0 + px1) / 2, py1 - 0.4, "GATEWAY: Raspberry Pi 5", color="white", fontsize=14, fontweight="bold", ha="center")
ax.text((px0 + px1) / 2, py1 - 0.85, "IOT-TOI · 10.42.50.170", color="white", fontsize=9.5, ha="center")
PI_PINS = {1: "3V3", 2: "5V", 3: "GPIO2 SDA", 4: "5V", 5: "GPIO3 SCL", 6: "GND", 7: "GPIO4", 8: "GPIO14",
           9: "GND", 10: "GPIO15", 11: "GPIO17", 12: "GPIO18", 13: "GPIO27", 14: "GND", 15: "GPIO22",
           16: "GPIO23", 17: "3V3", 18: "GPIO24"}
PI_USED = {1: "#d62728", 3: "#2ca02c", 5: "#17becf", 9: "#222222", 13: "#1f77b4", 14: "#222222", 17: "#d62728"}
cx_odd, cx_even, ry0, rstep = 12.75, 13.15, py1 - 1.45, 0.42
for pin, lab in PI_PINS.items():
    row = (pin - 1) // 2
    x = cx_odd if pin % 2 else cx_even
    yy = ry0 - row * rstep
    col = PI_USED.get(pin)
    ax.plot(x, yy, "s" if pin == 1 else "o", ms=9, mfc=col or "#e8b4c2", mec="white" if col else "#a03",
            mew=1.5 if col else 0.8)
    txt = f"{lab}  {pin}" if pin % 2 else f"{pin}  {lab}"
    ax.text(x - 0.2 if pin % 2 else x + 0.2, yy, txt, ha="right" if pin % 2 else "left", va="center",
            fontsize=8.8, color="white", fontweight="bold" if col else "normal", alpha=1 if col else 0.65)
ax.text((px0 + px1) / 2, ry0 - 9 * rstep + 0.05, "40-pin header, pins 1-18\n(pin 1 = square, end away from USB ports)",
        color="white", fontsize=8.5, ha="center", va="center")
ax.text((px0 + px1) / 2, py0 + 0.35, "runs esp32_bridge.py + pi_gateway.py\n+ camera_publisher.py",
        color="white", fontsize=9, ha="center", va="center")

PI_MODULES = [
    ("MPU6050 (tilt)  I2C 0x68", "#4a6fd1", [("VCC", "pin 1 · 3V3", "#d62728"), ("GND", "pin 9 · GND", "#222222"),
                                             ("SCL", "pin 5 · GPIO3", "#17becf"), ("SDA", "pin 3 · GPIO2", "#2ca02c"),
                                             ("AD0", "GND (or leave open)", "#222222")]),
    ("Purple I2C module", "#9b3fa8", [("VDD", "pin 1 · 3V3", "#d62728"), ("SDA", "pin 3 · GPIO2", "#2ca02c"),
                                      ("GND", "pin 9 · GND", "#222222"), ("SCL", "pin 5 · GPIO3", "#17becf")]),
    ("Rain sensor MH-RD board", "#3c7dc4", [("VCC", "pin 17 · 3V3  (not 5V!)", "#d62728"), ("GND", "pin 14 · GND", "#222222"),
                                            ("DO", "pin 13 · GPIO27", "#1f77b4"), ("AO", "not used (Pi has no ADC)", None)]),
]
gx0, gx1 = 15.5, 19.9
y = 8.9
for name, col, pins in PI_MODULES:
    h = 0.42 + len(pins) * 0.3
    box(gx0, y - h, gx1, y, col, ec="#222")
    ax.text(gx0 + 0.12, y - 0.2, name, fontsize=9.5, fontweight="bold", color="white", va="center")
    for k, (lab, target, tc) in enumerate(pins):
        yy = y - 0.5 - k * 0.3
        ax.text(gx0 + 0.15, yy, lab, fontsize=8.8, color="white", va="center", fontweight="bold")
        ax.text(gx0 + 0.65, yy, "→", fontsize=9, color="white", va="center")
        if tc:
            tag(gx0 + 0.95, yy, target, tc)
        else:
            ax.text(gx0 + 0.95, yy, target, fontsize=8.5, color="#ddd", va="center", style="italic")
    y -= h + 0.25
ax.text(gx0, y - 0.05, "Both I2C boards share pins 1 / 3 / 5 / 9\n(check after wiring:  python3 pi_gateway.py --scan)",
        fontsize=9, color="#333", va="top")

box(gx0, 0.2, gx1, 1.9, "#eef6ee", ec="#2e7d32", lw=1.5)
ax.text(gx0 + 0.15, 1.05, "Pi Camera → Pi 5 CAM port (ribbon)\nTurn the Pi OFF before plugging.\nPi 5 needs the Pi 5 camera cable\n(one narrow end).",
        fontsize=9, va="center")

# laptop + links
box(px0, 9.55, px1, 10.85, "#2b5797", ec="#173562", lw=2)
ax.text((px0 + px1) / 2, 10.5, "Laptop server (Docker)", color="white", fontsize=13, fontweight="bold", ha="center")
ax.text((px0 + px1) / 2, 9.95, "Mosquitto · InfluxDB · Grafana · brain  ·  10.42.50.126", color="white", fontsize=8.8,
        ha="center", va="center")
ax.annotate("", xy=(11.3, 9.55), xytext=(11.3, py1), arrowprops=dict(arrowstyle="<->", lw=2.5, ls="--", color="#2b5797"))
ax.text(11.45, 9.22, "Wi-Fi hotspot · MQTT", fontsize=9, va="center", color="#173562", fontweight="bold")

ux = bx0 + 0.85
ax.plot([ux, ux, 11.4, 11.4], [by - 0.12, by - 0.55, by - 0.55, py0], color="#555", lw=4.5, solid_capstyle="round")
ax.text(9.9, 1.4, "USB-C DATA cable:\nESP32 'COM' port → any Pi USB port\n(powers the ESP32 too)",
        fontsize=9, ha="left", va="center", color="#222", bbox=dict(boxstyle="round,pad=0.3", fc="#f3f3f3", ec="#999"))

ax.text(4.9, -1.35, "Analog sensors (soil, LDR) stay on the ESP32: the Pi has no analog inputs.   "
        "\nDon't unplug the green USB stick on the Pi: it is the Pi's system drive.", fontsize=9.5, color="#333")

fig.savefig(OUT, bbox_inches="tight", facecolor="white")
print("saved", OUT)
