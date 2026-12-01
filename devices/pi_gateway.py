"""Raspberry Pi gateway sensors: reads the sensors wired to the Pi's own pins and sends them to MQTT.

Publishes  plantify/sensor/gateway   {"rain": 0, "tilt": 1.3, "aht_temp": 29.1, ...}  every 5 s (at once when rain/motion changes)
Status     plantify/status/gateway   "online" / "offline" (last will)
Pump       only if RELAY_PIN is set: listens plantify/cmd/pump, publishes plantify/pump/state.
           In the current build the relay is on the ESP32 (esp32_bridge.py forwards pump commands), so RELAY_PIN = None.

Wiring on the Pi 40-pin header (current plan):
  MPU6050 + purple I2C module:  VCC -> pin 1 (3V3)   GND -> pin 9   SDA -> pin 3 (GPIO2)   SCL -> pin 5 (GPIO3)
  Rain sensor board:            VCC -> pin 17 (3V3!) GND -> pin 14  DO  -> pin 13 (GPIO27)   (AO not used: the Pi has no ADC)
  Water level sensor (tank):    +   -> pin 1 (3V3!)  -   -> pin 9   S   -> pin 11 (GPIO17)   (read as 0/1: 1 = touches water)

On the Pi:   python3 pi_gateway.py --broker 192.168.1.10      (needs: paho-mqtt gpiozero smbus2, I2C enabled)
             python3 pi_gateway.py --scan                       only list the I2C addresses that answer
On a laptop: python pi_gateway.py --mock                        (fake values, to test the MQTT side)

>>> HARDWARE TEAM: edit only the SENSORS list and RELAY settings below. <<<
Sensors that are not wired yet are retried every 30 s, so you can plug them in while this runs.
"""
import argparse
import json
import math
import os
import random
import threading
import time

# ---------------------------------------------------------------- EDIT HERE
# kind: "digital" (rain DO, PIR, any 0/1 module) | "mpu6050" (I2C tilt) | "aht20" (I2C temp+humidity)
#       | "bh1750" (I2C light) | "ads1115" (I2C ADC for analog sensors) | "dht" (DHT11/DHT22)
# digital options: "pull": "up" | "down" (what the pin reads when nothing is connected), "invert": True = LOW means 1
SENSORS = [
    {"name": "rain", "kind": "digital", "pin": 27, "pull": "up", "invert": True},  # rain board DO: LOW = wet
    {"name": "tank_water", "kind": "digital", "pin": 17, "pull": "down"},          # water level S: HIGH = in water
    {"name": "tilt", "kind": "mpu6050", "address": 0x68},                         # degrees moved from start position
    {"name": "aht", "kind": "aht20", "address": 0x38},                            # purple module, if it is an AHT20
    # {"name": "motion", "kind": "digital", "pin": 22, "pull": "down"},           # HC-SR501 PIR: HIGH = motion
    # {"name": "lux", "kind": "bh1750", "address": 0x23},                         # BH1750 light sensor
    # {"name": "soil_raw", "kind": "ads1115", "address": 0x48, "channel": 0},     # analog probe via ADS1115
]
RELAY_PIN = None           # None = pump relay is on the ESP32. Set e.g. 22 to drive a relay from the Pi instead.
RELAY_ACTIVE_HIGH = False  # most blue 1-channel relay modules switch ON when IN is LOW -> False
MAX_PUMP_SECONDS = 20      # safety limit
# ---------------------------------------------------------------- end of settings

ap = argparse.ArgumentParser()
ap.add_argument("--broker", default="localhost", help="IP of the computer running docker compose")
ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--device", default="gateway", help="device id used in the topic plantify/sensor/<device>")
ap.add_argument("--interval", type=float, default=5)
ap.add_argument("--mock", action="store_true", help="no GPIO/I2C: random values, relay only printed")
ap.add_argument("--scan", action="store_true", help="print the I2C addresses that answer, then exit")
args = ap.parse_args()


# ---------------------------------------------------------------- sensor drivers
def i2c_bus():
    from smbus2 import SMBus
    return SMBus(1)  # GPIO2 = SDA, GPIO3 = SCL


def i2c_scan():
    bus, found = i2c_bus(), []
    for addr in range(0x03, 0x78):
        try:
            bus.read_byte(addr)
            found.append(addr)
        except OSError:
            pass
    return found


class Digital:
    def __init__(self, cfg):
        from gpiozero import DigitalInputDevice
        pull = cfg.get("pull")
        if pull in ("up", "down"):
            self.dev = DigitalInputDevice(cfg["pin"], pull_up=(pull == "up"))
        else:
            self.dev = DigitalInputDevice(cfg["pin"], pull_up=None, active_state=True)
        self.invert = cfg.get("invert", False)
        self.name = cfg["name"]

    def read(self):
        level = int(self.dev.pin.state)  # raw pin level, 1 = HIGH
        return {self.name: 1 - level if self.invert else level}


class MPU6050:
    """Tilt = degrees between the current orientation and the one at start (pot knocked over -> big number)."""

    def __init__(self, cfg):
        self.bus, self.addr, self.name = i2c_bus(), cfg.get("address", 0x68), cfg["name"]
        self.bus.write_byte_data(self.addr, 0x6B, 0x00)  # PWR_MGMT_1: wake up
        time.sleep(0.1)
        self.base = self.accel()

    def accel(self):
        d = self.bus.read_i2c_block_data(self.addr, 0x3B, 6)
        vals = [(d[i] << 8) | d[i + 1] for i in (0, 2, 4)]
        return [v - 65536 if v > 32767 else v for v in vals]

    def read(self):
        a, b = self.accel(), self.base
        na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
        if na < 1 or nb < 1:
            return {}
        c = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b)) / (na * nb)))
        return {self.name: round(math.degrees(math.acos(c)), 1)}


class AHT20:
    def __init__(self, cfg):
        self.bus, self.addr = i2c_bus(), cfg.get("address", 0x38)
        self.bus.read_byte(self.addr)  # raises if nothing answers
        self.bus.write_i2c_block_data(self.addr, 0xBE, [0x08, 0x00])  # calibrate / init
        time.sleep(0.02)

    def read(self):
        from smbus2 import i2c_msg
        self.bus.write_i2c_block_data(self.addr, 0xAC, [0x33, 0x00])  # trigger measurement
        time.sleep(0.08)
        msg = i2c_msg.read(self.addr, 6)
        self.bus.i2c_rdwr(msg)
        b = list(msg)
        if b[0] & 0x80:  # still busy
            return {}
        rh = (b[1] << 12) | (b[2] << 4) | (b[3] >> 4)
        rt = ((b[3] & 0x0F) << 16) | (b[4] << 8) | b[5]
        return {"aht_temp": round(rt * 200 / 1048576 - 50, 1), "aht_humidity": round(rh * 100 / 1048576, 1)}


class BH1750:
    def __init__(self, cfg):
        self.bus, self.addr, self.name = i2c_bus(), cfg.get("address", 0x23), cfg["name"]
        self.bus.write_byte(self.addr, 0x01)  # power on
        self.bus.write_byte(self.addr, 0x10)  # continuous high-resolution mode (1 lx, 120 ms)
        time.sleep(0.2)

    def read(self):
        from smbus2 import i2c_msg
        msg = i2c_msg.read(self.addr, 2)
        self.bus.i2c_rdwr(msg)
        hi, lo = list(msg)
        return {self.name: round(((hi << 8) | lo) / 1.2, 1)}


class ADS1115:
    def __init__(self, cfg):
        self.bus, self.addr = i2c_bus(), cfg.get("address", 0x48)
        self.ch, self.name = cfg.get("channel", 0), cfg["name"]
        self.bus.read_byte(self.addr)

    def read(self):
        # single-shot, AINx vs GND, +-4.096 V range, 128 samples/s, comparator off
        config = 0x8000 | ((4 + self.ch) << 12) | (1 << 9) | (1 << 8) | (4 << 5) | 0x03
        self.bus.write_i2c_block_data(self.addr, 0x01, [config >> 8, config & 0xFF])
        time.sleep(0.01)
        hi, lo = self.bus.read_i2c_block_data(self.addr, 0x00, 2)
        raw = (hi << 8) | lo
        return {self.name: raw - 65536 if raw > 0x7FFF else raw}


class DHT:
    def __init__(self, cfg):
        import adafruit_dht
        import board
        pin = getattr(board, f"D{cfg['pin']}")
        self.dev = adafruit_dht.DHT22(pin) if cfg.get("model", "DHT22") == "DHT22" else adafruit_dht.DHT11(pin)

    def read(self):
        try:
            t, h = self.dev.temperature, self.dev.humidity
        except RuntimeError:  # DHT reads fail often; just skip this round
            return {}
        out = {}
        if t is not None:
            out["temp"] = round(t, 1)
        if h is not None:
            out["humidity"] = round(h, 1)
        return out


class Mock:
    def __init__(self, cfg):
        self.cfg = cfg

    def read(self):
        n, kind = self.cfg["name"], self.cfg["kind"]
        if kind == "digital":
            return {n: int(random.random() < 0.1)}
        if kind == "mpu6050":
            return {n: round(random.uniform(0, 3), 1)}
        if kind == "aht20":
            return {"aht_temp": round(random.uniform(27, 31), 1), "aht_humidity": round(random.uniform(60, 75), 1)}
        if kind == "bh1750":
            return {n: round(random.uniform(150, 600), 1)}
        if kind == "dht":
            return {"temp": round(random.uniform(27, 31), 1), "humidity": round(random.uniform(60, 75), 1)}
        return {n: random.randint(9000, 20000)}


DRIVERS = {"digital": Digital, "mpu6050": MPU6050, "aht20": AHT20, "bh1750": BH1750, "ads1115": ADS1115, "dht": DHT}


class SensorSet:
    """Starts every sensor in SENSORS; the ones that fail (not wired yet) are retried every 30 s."""

    def __init__(self):
        self.ready, self.missing, self.last_try = [], list(SENSORS), 0.0
        self.retry(force=True)

    def retry(self, force=False):
        if not self.missing or (not force and time.time() - self.last_try < 30):
            return
        self.last_try, still_missing = time.time(), []
        for cfg in self.missing:
            try:
                self.ready.append(Mock(cfg) if args.mock else DRIVERS[cfg["kind"]](cfg))
                print(f"sensor ready: {cfg['name']} ({cfg['kind']})")
            except Exception as e:  # a missing sensor must not stop the others
                if force:
                    print(f"sensor {cfg['name']} ({cfg['kind']}) not found yet ({e}) - retrying every 30 s")
                still_missing.append(cfg)
        self.missing = still_missing

    def read(self):
        self.retry()
        values = {}
        for s in self.ready:
            try:
                values.update(s.read())
            except Exception as e:
                print("read error:", e)
        return values


# ---------------------------------------------------------------- relay / pump (only when RELAY_PIN is set)
class Pump:
    def __init__(self, client):
        self.client = client
        self.timer = None
        self.lock = threading.Lock()
        self.relay = None
        if not args.mock:
            from gpiozero import OutputDevice
            self.relay = OutputDevice(RELAY_PIN, active_high=RELAY_ACTIVE_HIGH, initial_value=False)

    def _set(self, on: bool):
        if self.relay:
            self.relay.on() if on else self.relay.off()
        self.client.publish("plantify/pump/state", json.dumps({"on": on}), qos=1)
        print(f"{time.strftime('%H:%M:%S')} PUMP {'ON' if on else 'OFF'}")

    def run(self, seconds: float):
        seconds = max(0.5, min(MAX_PUMP_SECONDS, seconds))
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self._set(True)
            self.timer = threading.Timer(seconds, self.stop)
            self.timer.start()

    def stop(self):
        with self.lock:
            self._set(False)
            self.timer = None


# ---------------------------------------------------------------- main
def main():
    if args.scan:
        found = i2c_scan()
        print("I2C addresses:", " ".join(f"0x{a:02X}" for a in found) or "none (check wiring / sudo raspi-config -> I2C)")
        print("Known: 0x68/0x69 MPU6050, 0x38 AHT20/AHT21, 0x23/0x5C BH1750, 0x76/0x77 BMP280/BME280, 0x44 SHT3x, 0x40 HTU21D/Si7021")
        return

    import paho.mqtt.client as mqtt
    cid = f"plantify-{args.device}-{os.getpid()}"
    try:  # paho-mqtt 2.x
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    except AttributeError:  # paho-mqtt 1.x
        client = mqtt.Client(client_id=cid)
    client.will_set(f"plantify/status/{args.device}", "offline", qos=1, retain=True)
    pump = Pump(client) if RELAY_PIN is not None else None

    def on_connect(c, userdata, flags, rc, props=None):
        if pump:
            c.subscribe("plantify/cmd/pump", qos=1)
        c.publish(f"plantify/status/{args.device}", "online", qos=1, retain=True)
        print(f"Connected to MQTT {args.broker}:{args.port}")

    def on_message(c, userdata, msg):
        try:
            cmd = json.loads(msg.payload)
        except ValueError:
            return
        if not isinstance(cmd, dict):
            return
        if cmd.get("on"):
            print(f"pump command: {cmd.get('seconds', 3)} s - {cmd.get('reason', '')}")
            pump.run(float(cmd.get("seconds", 3)))
        else:
            pump.stop()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(args.broker, args.port, 30)
    client.loop_start()

    if not args.mock:
        try:
            print("I2C addresses:", " ".join(f"0x{a:02X}" for a in i2c_scan()) or "none")
        except Exception as e:
            print("I2C not available:", e)
    sensors = SensorSet()
    last_sent, last_events = 0.0, {}
    try:
        while True:
            values = sensors.read()
            events = {k: values[k] for k in ("motion", "rain", "tank_water") if k in values}
            changed = events != last_events
            if values and (time.time() - last_sent >= args.interval or changed):
                client.publish(f"plantify/sensor/{args.device}", json.dumps(values))
                print(f"{time.strftime('%H:%M:%S')} sent {values}")
                last_sent, last_events = time.time(), events
            time.sleep(0.5)
    except KeyboardInterrupt:
        if pump:
            pump.stop()
        client.publish(f"plantify/status/{args.device}", "offline", qos=1, retain=True)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
