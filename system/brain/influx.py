"""Tiny InfluxDB 1.x client (HTTP line protocol), no extra packages needed."""
import json
import logging
import math
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("influx")


def _esc_key(s) -> str:
    # measurement names, tag keys/values and field keys: escape commas, spaces, equals
    return str(s).replace("\\", "\\\\").replace(",", "\\,").replace(" ", "\\ ").replace("=", "\\=")


def _field_value(v):
    if isinstance(v, bool):
        return f"{float(v)}"  # store booleans as 0.0 / 1.0 so every field is a float
    if isinstance(v, (int, float)):
        if math.isnan(v) or math.isinf(v):
            return None
        return f"{float(v)}"
    text = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{text}"'


def to_line(measurement: str, fields: dict, tags: dict | None = None, ts_ms: int | None = None) -> str | None:
    parts = []
    for k, v in fields.items():
        if v is None:
            continue
        fv = _field_value(v)
        if fv is not None:
            parts.append(f"{_esc_key(k)}={fv}")
    if not parts:
        return None
    tag_str = "".join(f",{_esc_key(k)}={_esc_key(v)}" for k, v in sorted((tags or {}).items()) if v not in (None, ""))
    ts = ts_ms if ts_ms is not None else int(time.time() * 1000)
    return f"{_esc_key(measurement)}{tag_str} {','.join(parts)} {ts}"


class Influx:
    def __init__(self, url: str, db: str):
        self.url = url.rstrip("/")
        self.db = db

    def _post(self, path: str, params: dict, body: bytes | None = None, timeout: float = 5):
        qs = urllib.parse.urlencode(params)
        req = urllib.request.Request(f"{self.url}{path}?{qs}", data=body or b"", method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    def wait_ready(self, timeout: float = 60) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            try:
                self._post("/query", {"q": f'CREATE DATABASE "{self.db}"'})
                return True
            except (urllib.error.URLError, OSError):
                time.sleep(2)
        return False

    def write_lines(self, lines: list[str]) -> bool:
        lines = [ln for ln in lines if ln]
        if not lines:
            return True
        try:
            self._post("/write", {"db": self.db, "precision": "ms"}, "\n".join(lines).encode("utf-8"))
            return True
        except urllib.error.HTTPError as e:
            log.warning("Influx write failed (%s): %s", e.code, e.read()[:200])
        except (urllib.error.URLError, OSError) as e:
            log.warning("Influx not reachable: %s", e)
        return False

    def write(self, measurement: str, fields: dict, tags: dict | None = None, ts_ms: int | None = None) -> bool:
        return self.write_lines([to_line(measurement, fields, tags, ts_ms)])

    def query(self, q: str) -> dict:
        qs = urllib.parse.urlencode({"db": self.db, "q": q, "epoch": "ms"})
        with urllib.request.urlopen(f"{self.url}/query?{qs}", timeout=10) as r:
            return json.loads(r.read())
