#!/bin/bash
# Installs the Plantify services so they start at boot and restart if they crash.
#   sudo bash ~/plantify/systemd/install_services.sh        (laptop IP: ~/plantify/plantify.env)
# Logs:    journalctl -u plantify-bridge -f      (or plantify-gateway / plantify-camera)
# Stop:    sudo systemctl stop plantify-bridge plantify-gateway plantify-camera
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
USER_NAME="$(stat -c %U "$DIR")"
for svc in bridge gateway camera; do
  sed -e "s|__DIR__|$DIR|g" -e "s|__USER__|$USER_NAME|g" "$DIR/systemd/plantify-$svc.service" > "/etc/systemd/system/plantify-$svc.service"
done
systemctl daemon-reload
systemctl enable plantify-bridge plantify-gateway plantify-camera
systemctl restart plantify-bridge plantify-gateway plantify-camera
systemctl is-active plantify-bridge plantify-gateway plantify-camera || true
