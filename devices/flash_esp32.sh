#!/bin/bash
# Flash the Plantify firmware (esp32_node/firmware/*.bin, built from esp32_node.ino) onto the ESP32-S3
# plugged into this Pi by USB, then restart the bridge.     Usage:  sudo bash flash_esp32.sh [port]
set -e
cd "$(dirname "$0")"
PORT=${1:-$(ls /dev/serial/by-id/* /dev/ttyACM* /dev/ttyUSB* 2>/dev/null | head -1)}
if [ -z "$PORT" ]; then echo "No ESP32 found - plug it in with a USB DATA cable"; exit 1; fi
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"

# the bridge holds the serial port: stop it while flashing
MODE=none
if systemctl is-active --quiet plantify-bridge; then
  $SUDO systemctl stop plantify-bridge; MODE=service
elif [ -f bridge.pid ] && grep -q esp32_bridge "/proc/$(cat bridge.pid)/cmdline" 2>/dev/null; then
  kill "$(cat bridge.pid)"; sleep 1; MODE=nohup
fi

ESPTOOL=$(command -v esptool || command -v esptool.py)
# --no-stub: Debian's esptool package ships without the flasher stub, so the ESP32 ROM loader is used
"$ESPTOOL" --chip esp32s3 --port "$PORT" --baud 460800 --no-stub write_flash -u \
  0x0 esp32_node/firmware/bootloader.bin 0x8000 esp32_node/firmware/partitions.bin \
  0xe000 esp32_node/firmware/boot_app0.bin 0x10000 esp32_node/firmware/app.bin

if [ "$MODE" = service ] || systemctl is-enabled --quiet plantify-bridge 2>/dev/null; then
  $SUDO systemctl start plantify-bridge
  echo "Flashed. Bridge restarted - logs:  journalctl -u plantify-bridge -f"
else
  . ./plantify.env 2>/dev/null || true
  nohup python3 -u esp32_bridge.py --broker "${BROKER:-10.42.50.126}" > bridge.log 2>&1 < /dev/null &
  echo $! > bridge.pid
  echo "Flashed. Bridge restarted - logs:  tail -f bridge.log"
fi
