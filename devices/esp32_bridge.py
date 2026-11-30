"""ESP32 -> Raspberry Pi USB bridge: forwards the ESP32's sensor lines to MQTT, and pump commands back.

The ESP32 runs devices/esp32_node/esp32_node.ino (USB mode, the default) and is plugged into the Pi
with a USB *data* cable. Nothing else to configure on the ESP32.

  ESP32 prints  {"temp":28.1,...}      -> publish plantify/sensor/node1
                PUMP ON / PUMP OFF     -> publish plantify/pump/state {"on": true/false}
                # text                 -> printed here (boot log, I2C scan)
  MQTT          plantify/cmd/pump {"on":true,"seconds":3}  -> write "PUMP 3" to the ESP32
  Status        plantify/status/node1  "online" / "offline"

On the Pi:   pip install paho-mqtt pyserial
             python3 esp32_bridge.py --monitor                  first: only print what the ESP32 sends
             python3 esp32_bridge.py --broker 192.168.1.10      then: forward to the server (laptop IP)
The serial port is found by itself (/dev/ttyACM0 or /dev/ttyUSB0); force one with --serial.
"Permission denied" on the port:  sudo usermod -aG dialout $USER   then log out and in again.
"""
import argparse
import glob
import json
import threading
import time

import serial

ap = argparse.ArgumentParser()
ap.add_argument("--broker", default="localhost", help="IP of the computer running docker compose")
ap.add_argument("--mqtt-port", type=int, default=1883)
ap.add_argument("--serial", default="", help="serial port, e.g. /dev/ttyACM0 (default: find it)")
ap.add_argument("--baud", type=int, default=115200)
ap.add_argument("--device", default="node1", help="device id used in plantify/sensor/<device>")
ap.add_argument("--monitor", action="store_true", help="no MQTT: only print what the ESP32 sends")
args = ap.parse_args()


def find_port():
    for pattern in ("/dev/serial/by-id/*", "/dev/ttyACM*", "/dev/ttyUSB*"):
        ports = sorted(glob.glob(pattern))
        if ports:
            return ports[0]
    from serial.tools import list_ports  # Windows / macOS
    usb = [p.device for p in list_ports.comports() if p.vid]
    return usb[0] if usb else None


def open_serial(port):
    s = serial.serial_for_url(port, args.baud, timeout=1, do_not_open=True)
    s.dtr = False  # keep DTR/RTS released so opening the port does not reset the ESP32
    s.rts = False
    s.open()
    return s


class Bridge:
    def __init__(self):
        self.ser = None
        self.lock = threading.Lock()
        self.online = None
        self.client = None
        self.topic_data = f"plantify/sensor/{args.device}"
        self.topic_status = f"plantify/status/{args.device}"
        if not args.monitor:
            self.start_mqtt()

    # ------------------------------------------------ MQTT side
    def start_mqtt(self):
        import paho.mqtt.client as mqtt
        cid = f"plantify-bridge-{args.device}"
        try:  # paho-mqtt 2.x
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
        except AttributeError:  # paho-mqtt 1.x (apt python3-paho-mqtt on older Raspberry Pi OS)
            self.client = mqtt.Client(client_id=cid)
        self.client.will_set(self.topic_status, "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_pump_command
        self.client.connect_async(args.broker, args.mqtt_port, 30)
        self.client.loop_start()

    def on_connect(self, c, userdata, flags, rc, props=None):
        print(f"MQTT connected to {args.broker}:{args.mqtt_port}")
        c.subscribe("plantify/cmd/pump", qos=1)
        if self.online is not None:
            c.publish(self.topic_status, "online" if self.online else "offline", qos=1, retain=True)

    def publish(self, topic, payload, qos=0, retain=False):
        if self.client:
            self.client.publish(topic, payload, qos=qos, retain=retain)

    def set_online(self, online):
        if online != self.online:
            self.online = online
            self.publish(self.topic_status, "online" if online else "offline", qos=1, retain=True)
            print(f"{args.device} {'online' if online else 'OFFLINE'}")

    def on_pump_command(self, c, userdata, msg):
        try:
            cmd = json.loads(msg.payload)
        except ValueError:
            return
        if not isinstance(cmd, dict):
            return
        seconds = float(cmd.get("seconds", 3)) if cmd.get("on") else 0
        print(f"pump command from server: {seconds:g} s  {cmd.get('reason', '')}")
        if not self.send(f"PUMP {seconds:g}"):
            print("  -> ESP32 not connected, command dropped")

    # ------------------------------------------------ serial side
    def send(self, text):
        with self.lock:
            if not self.ser:
                return False
            try:
                self.ser.write((text + "\n").encode())
                return True
            except (serial.SerialException, OSError):
                return False

    def handle(self, line):
        if line.startswith("{"):
            try:
                data = json.loads(line)
            except ValueError:
                print("bad line:", line)
                return False
            if not isinstance(data, dict):
                return False
            self.publish(self.topic_data, json.dumps(data))
            print(f"{time.strftime('%H:%M:%S')} {line}")
            return True
        if line.upper() in ("PUMP ON", "PUMP OFF"):
            on = line.upper() == "PUMP ON"
            self.publish("plantify/pump/state", json.dumps({"on": on}), qos=1)
            print(f"{time.strftime('%H:%M:%S')} PUMP {'ON' if on else 'OFF'}")
            return True
        if line:
            print("esp32:", line)
        return False

    def run(self):
        waiting_msg = False
        while True:
            port = args.serial or find_port()
            if not port:
                if not waiting_msg:
                    print("No ESP32 found - plug it into the Pi with a USB DATA cable (charge-only cables show nothing)")
                    waiting_msg = True
                self.set_online(False)
                time.sleep(3)
                continue
            waiting_msg = False
            ser = None
            try:
                ser = open_serial(port)
                print(f"Opened {port} @ {args.baud}")
                with self.lock:
                    self.ser = ser
                last_data = time.time()
                while True:
                    raw = ser.readline()
                    if raw and self.handle(raw.decode("utf-8", errors="replace").strip()):
                        last_data = time.time()
                        self.set_online(True)
                    elif time.time() - last_data > 30:
                        self.set_online(False)  # port open but the ESP32 is silent
            except (serial.SerialException, OSError) as e:
                print(f"Serial problem on {port}: {e}")
                self.set_online(False)
                with self.lock:
                    self.ser = None
                if ser:
                    try:
                        ser.close()
                    except Exception:
                        pass
                time.sleep(3)


def main():
    bridge = Bridge()
    try:
        bridge.run()
    except KeyboardInterrupt:
        bridge.send("PUMP 0")
        bridge.set_online(False)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
