"""Delete all stored data (InfluxDB) - run this once before the real demo so the
dashboard only shows real hardware data, not simulator data.

  python tools/reset_data.py
"""
import urllib.parse
import urllib.request

INFLUX = "http://localhost:8086"
if input("Delete ALL data in InfluxDB database 'plantify'? type yes: ").strip().lower() != "yes":
    raise SystemExit("cancelled")
for q in ('DROP DATABASE "plantify"', 'CREATE DATABASE "plantify"'):
    urllib.request.urlopen(urllib.request.Request(f"{INFLUX}/query?" + urllib.parse.urlencode({"q": q}), data=b"", method="POST")).read()
print("InfluxDB is empty now. Saved camera captures are kept (docker volume brain-data).")
