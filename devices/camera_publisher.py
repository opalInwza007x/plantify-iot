"""Camera -> MQTT. Runs on the Raspberry Pi (Pi Camera), a PC (webcam) or pulls photos from an ESP32-CAM.

Publishes  plantify/camera/image    JPEG bytes, every --interval seconds
Listens    plantify/cmd/camera      {"capture": true}  -> take a photo right now (motion / dashboard button)
Status     plantify/status/camera   "online" / "offline" (last will)

  python camera_publisher.py --broker 192.168.1.10                     # Pi Camera (falls back to webcam 0)
  python camera_publisher.py --broker localhost --source 0             # laptop webcam
  python camera_publisher.py --broker localhost --source http://192.168.1.50/capture   # ESP32-CAM snapshot URL

The camera code is the same as Lab 4 (Picamera2 first, OpenCV webcam otherwise).
The Pi Camera path encodes the JPEG with Picamera2 itself, so OpenCV is only needed for a webcam.
"""
import argparse
import io
import json
import os
import threading
import time
import urllib.request

import paho.mqtt.client as mqtt

ap = argparse.ArgumentParser()
ap.add_argument("--broker", default="localhost", help="IP of the computer running docker compose")
ap.add_argument("--port", type=int, default=1883)
ap.add_argument("--source", default="auto", help="auto | webcam index (0) | http URL of a JPEG snapshot")
ap.add_argument("--interval", type=float, default=30, help="seconds between photos")
ap.add_argument("--width", type=int, default=1280)
ap.add_argument("--height", type=int, default=720)
ap.add_argument("--quality", type=int, default=85, help="JPEG quality")
args = ap.parse_args()


def open_camera():
    """Returns a function that gives one photo as JPEG bytes."""
    src = args.source
    if src.startswith("http"):
        def grab_url():
            with urllib.request.urlopen(src, timeout=10) as r:
                data = r.read()
            if not data.startswith(b"\xff\xd8"):
                raise RuntimeError("snapshot URL did not return a JPEG")
            return data
        print(f"Camera: snapshot URL {src}")
        return grab_url

    if src == "auto":
        try:
            from picamera2 import Picamera2
            if Picamera2.global_camera_info():
                cam = Picamera2()
                cam.configure(cam.create_still_configuration(main={"size": (args.width, args.height)}))
                cam.options["quality"] = args.quality
                cam.start()
                time.sleep(2)  # warm-up / auto exposure
                try:
                    cam.set_controls({"AfMode": 2})  # continuous autofocus on Camera Module 3
                except Exception:
                    pass
                print("Camera: Pi Camera (Picamera2)")

                def grab_picam():
                    buf = io.BytesIO()
                    cam.capture_file(buf, format="jpeg")
                    return buf.getvalue()
                return grab_picam
            print("Picamera2 found no Pi Camera; trying webcam 0")
        except ImportError:
            pass
        src = "0"

    import cv2  # only the webcam path needs OpenCV
    cap = cv2.VideoCapture(int(src), cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY)
    if not cap.isOpened():
        raise SystemExit(f"Could not open webcam {src}")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    for _ in range(5):  # let auto exposure settle
        cap.read()

    def grab_webcam():
        for _ in range(2):  # drop a buffered (old) frame
            cap.grab()
        ok, frame = cap.read()
        if not ok:
            raise RuntimeError("webcam read failed")
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, args.quality])
        if not ok:
            raise RuntimeError("JPEG encode failed")
        return jpg.tobytes()
    print(f"Camera: webcam {src}")
    return grab_webcam


capture_now = threading.Event()


def on_connect(client, userdata, flags, rc, props=None):
    client.subscribe("plantify/cmd/camera", qos=1)
    client.publish("plantify/status/camera", "online", qos=1, retain=True)
    print(f"Connected to MQTT {args.broker}:{args.port}")


def on_message(client, userdata, msg):
    try:
        if json.loads(msg.payload or b"{}").get("capture"):
            capture_now.set()
    except (ValueError, AttributeError):
        capture_now.set()


def main():
    grab = open_camera()
    cid = f"plantify-camera-{os.getpid()}"
    try:  # paho-mqtt 2.x
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cid)
    except AttributeError:  # paho-mqtt 1.x
        client = mqtt.Client(client_id=cid)
    client.will_set("plantify/status/camera", "offline", qos=1, retain=True)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(args.broker, args.port, 30)
    client.loop_start()
    try:
        while True:
            try:
                jpg = grab()
                if client.is_connected():
                    client.publish("plantify/camera/image", jpg, qos=0)
                    print(f"{time.strftime('%H:%M:%S')} photo sent ({len(jpg) // 1024} KB)")
            except Exception as e:
                print("camera error:", e)
            capture_now.wait(args.interval)
            capture_now.clear()
    except KeyboardInterrupt:
        client.publish("plantify/status/camera", "offline", qos=1, retain=True)
        time.sleep(0.3)


if __name__ == "__main__":
    main()
