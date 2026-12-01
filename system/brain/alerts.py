"""Send alerts to Discord, Telegram or LINE - whichever is configured in .env."""
import json
import logging
import threading
import time
import urllib.parse
import urllib.request

import config

log = logging.getLogger("alerts")
_last: dict[str, float] = {}
_lock = threading.Lock()


def channels() -> list[str]:
    out = []
    if config.DISCORD_WEBHOOK_URL:
        out.append("discord")
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        out.append("telegram")
    if config.LINE_CHANNEL_ACCESS_TOKEN:
        out.append("line")
    return out


def gate(key: str, cooldown: float | None = None) -> bool:
    """True if an alert with this key may fire now (not fired within the cooldown)."""
    cooldown = config.ALERT_COOLDOWN if cooldown is None else cooldown
    now = time.time()
    with _lock:
        if now - _last.get(key, 0) < cooldown:
            return False
        _last[key] = now
        return True


def _post_json(url: str, payload: dict, headers: dict | None = None) -> None:
    # Discord's Cloudflare blocks Python's default User-Agent (HTTP 403, error 1010), so send our own.
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "Plantify/1.0",
                                          **(headers or {})})
    urllib.request.urlopen(req, timeout=10).read()


def _send_now(text: str) -> None:
    for ch in channels():
        try:
            if ch == "discord":
                _post_json(config.DISCORD_WEBHOOK_URL, {"content": text[:1900]})
            elif ch == "telegram":
                url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
                data = urllib.parse.urlencode({"chat_id": config.TELEGRAM_CHAT_ID, "text": text}).encode()
                urllib.request.urlopen(url, data=data, timeout=10).read()
            elif ch == "line":
                auth = {"Authorization": f"Bearer {config.LINE_CHANNEL_ACCESS_TOKEN}"}
                msg = {"messages": [{"type": "text", "text": text[:4900]}]}
                if config.LINE_TO_USER_ID:
                    _post_json("https://api.line.me/v2/bot/message/push", {"to": config.LINE_TO_USER_ID, **msg}, auth)
                else:
                    _post_json("https://api.line.me/v2/bot/message/broadcast", msg, auth)
            log.info("alert sent via %s", ch)
        except Exception as e:  # a notification problem must never stop the brain
            log.warning("alert via %s failed: %s", ch, e)


def send(text: str) -> None:
    """Send in the background so MQTT handling is never blocked by a slow HTTP call."""
    if channels():
        threading.Thread(target=_send_now, args=(text,), daemon=True).start()
