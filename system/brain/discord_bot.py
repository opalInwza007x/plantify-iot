"""Discord bot with slash commands, so the plant can be checked from Discord at any time.

The webhook in alerts.py can only SEND messages. This bot also answers commands:
  /check   sensor values right now, pump, plant health, which devices are online
  /photo   take a photo now and post it with the OpenCV leaf-colour result
  /ai      take a photo now and ask Gemini about it (same as the "Ask AI" button)
  /water   run the pump now (same as the "Water now" button)

Setup: DISCORD_BOT_TOKEN in system/.env (see README "Discord bot"). Without a token the bot is off.
"""
import asyncio
import logging
import time

import config
import vision

log = logging.getLogger("bot")
logging.getLogger("discord").setLevel(logging.WARNING)

# field, label, unit, decimals
LABELS = (
    ("temp", "🌡️ Temperature", " °C", 1),
    ("humidity", "💧 Humidity", " %", 0),
    ("soil", "🪴 Soil moisture", " %", 0),
    ("light", "☀️ Light (LDR)", "", 0),
    ("lux", "☀️ Light", " lux", 0),
    ("tilt", "📐 Pot tilt", "°", 0),
    ("water_level", "🪣 Water tank", " %", 0),
)
STALE_AFTER = 30  # seconds without a message -> the device is shown as silent


def _clock(ts_ms: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(ts_ms / 1000))


def _ago(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} s ago"
    if seconds < 5400:
        return f"{seconds / 60:.0f} min ago"
    return f"{seconds / 3600:.1f} h ago"


def status_text(brain) -> tuple[str, bool]:
    """Text for /check. The second value is False when something needs attention."""
    now = time.time()
    with brain.lock:
        sensors = {d: (dict(s["values"]), now - s["ts"]) for d, s in brain.sensors.items()}
    devices = dict(brain.devices)
    if not sensors:
        return ("No sensor data yet.\nAre the ESP32 and the Raspberry Pi switched on and on the same hotspot "
                "as this laptop?"), False

    snap = brain.snapshot()
    ok = True
    lines = []
    for key, label, unit, dec in LABELS:
        if key not in snap:
            continue
        line = f"{label}: **{snap[key]:.{dec}f}{unit}**"
        if key == "soil":
            if config.SOIL_LOW <= 0:
                line += "  (auto-watering paused: SOIL_LOW=0 in .env)"
            elif snap[key] < config.SOIL_LOW:
                line += f"  ⚠️ dry (waters below {config.SOIL_LOW:.0f} %)"
                ok = False
            else:
                line += f"  (waters below {config.SOIL_LOW:.0f} %)"
        if key == "water_level":
            if snap[key] < config.WATER_LOW:
                line = f"{label}: **EMPTY**  ⚠️ refill the tank (auto-watering is skipped)"
                ok = False
            else:
                line = f"{label}: **has water**"
        if key == "temp" and snap[key] > config.TEMP_HIGH:
            line += "  ⚠️ too hot"
            ok = False
        lines.append(line)
    if "rain" in snap:
        lines.append(f"🌧️ Rain: **{'yes' if brain.raining(snap) else 'no'}**")

    pump = f"🚿 Pump: **{'ON' if brain.pump_on else 'OFF'}**"
    if brain.last_water_info:
        w = brain.last_water_info
        pump += f" · last watering {_clock(w['ts'])} ({w['reason']})"
    lines += ["", pump]

    v = brain.vision
    if v:
        health = "healthy" if v.get("cv_healthy") else v.get("cv_status", "?")
        lines.append(f"🍃 OpenCV: **{health}** (green {v.get('green_pct', 0):.0f} %, photo {_clock(v['ts'])})")
        if v.get("cv_healthy") is False:
            ok = False
        if "ai_status" in v:
            lines.append(f"🤖 Gemini: **{v['ai_status']}** - {v.get('ai_reason', '')} ({_clock(v['ai_ts'])})")
            if v.get("ai_healthy") is False:
                ok = False

    lines.append("")
    dev = []
    for name in sorted(set(devices) | set(sensors)):
        state = devices.get(name)
        if name in sensors:
            age = sensors[name][1]
            if age > STALE_AFTER:
                dev.append(f"{name} ⚠️ silent ({_ago(age)})")
                ok = False
                continue
            dev.append(f"{name} 🟢 ({_ago(age)})")
        elif state == "online":
            dev.append(f"{name} 🟢")
        else:
            dev.append(f"{name} 🔴 {state or ''}".rstrip())
            if name != "simulator":
                ok = False
    lines.append("📡 " + " · ".join(dev))
    return "\n".join(lines), ok


def _photo_files(discord):
    files = []
    for name, out in (("latest.jpg", "plant.jpg"), ("latest_mask.jpg", "opencv_mask.jpg")):
        path = config.DATA_DIR / name
        if path.exists():
            files.append(discord.File(path, filename=out))
    return files


async def _wait_for_photo(brain, since: float, need_ai: bool, timeout: float) -> dict | None:
    """Wait until the brain has processed a photo taken after `since` (and asked Gemini, if needed)."""
    end = time.time() + timeout
    while time.time() < end:
        v = brain.vision
        if v:
            ai_fresh = v.get("ai_ts", 0) / 1000 >= since
            photo_fresh = v["ts"] / 1000 >= since
            if need_ai and (ai_fresh or (photo_fresh and not brain.ai_requested)):
                return v
            if not need_ai and photo_fresh:
                return v
        await asyncio.sleep(0.5)
    return None


def _verdict(v: dict, with_ai: bool) -> str:
    cv = "healthy" if v.get("cv_healthy") else v.get("cv_status", "?")
    text = (f"🍃 OpenCV: **{cv}** - green {v.get('green_pct', 0):.0f} %, yellow {v.get('yellow_pct', 0):.0f} %, "
            f"brown {v.get('brown_pct', 0):.0f} % ({v.get('cv_ms', 0):.0f} ms)")
    if with_ai and "ai_status" in v:
        water = "yes" if v.get("ai_needs_water") else "no"
        text += (f"\n🤖 Gemini: **{v['ai_status']}** - {v.get('ai_reason', '')}\n"
                 f"Needs water: **{water}** ({v.get('ai_ms', 0) / 1000:.1f} s)")
    return text


def make_client(brain):
    import discord
    from discord import app_commands

    client = discord.Client(intents=discord.Intents.default())
    tree = app_commands.CommandTree(client)

    @tree.command(name="check", description="Sensor values right now, pump, plant health and devices")
    async def check(interaction: discord.Interaction):
        text, ok = status_text(brain)
        embed = discord.Embed(title="🌱 Plantify - right now", description=text,
                              color=0x73BF69 if ok else 0xFF9830)
        embed.set_footer(text=time.strftime("checked at %H:%M:%S"))
        await interaction.response.send_message(embed=embed)

    @tree.command(name="photo", description="Take a photo of the plant now (with the OpenCV leaf-colour check)")
    async def photo(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        since = time.time()
        brain.request_capture(f"Discord /photo ({interaction.user.display_name})", force=True)
        v = await _wait_for_photo(brain, since, need_ai=False, timeout=20)
        if v:
            await interaction.followup.send(f"📷 Photo {_clock(v['ts'])}\n{_verdict(v, False)}",
                                            files=_photo_files(discord))
        elif brain.vision:
            await interaction.followup.send(
                f"⚠️ The camera did not answer in 20 s (is plantify-camera running on the Pi?).\n"
                f"Last photo, {_clock(brain.vision['ts'])}:\n{_verdict(brain.vision, False)}",
                files=_photo_files(discord))
        else:
            await interaction.followup.send("⚠️ The camera did not answer and there is no photo yet.")

    @tree.command(name="ai", description="Take a photo now and ask Gemini if the plant is healthy")
    async def ai(interaction: discord.Interaction):
        if not vision.gemini_available():
            await interaction.response.send_message("Gemini is off (no GEMINI_API_KEY on the server).")
            return
        if brain.gemini_left(time.time()) <= 0:
            await interaction.response.send_message("Gemini's free quota for today is used up - "
                                                    "try /photo for the OpenCV check.")
            return
        await interaction.response.defer(thinking=True)
        since = time.time()
        brain.ai_requested = True
        brain.request_capture(f"Discord /ai ({interaction.user.display_name})", force=True)
        v = await _wait_for_photo(brain, since, need_ai=True, timeout=60)
        if v and v.get("ai_ts", 0) / 1000 >= since:
            await interaction.followup.send(f"📷 Photo {_clock(v['ts'])}\n{_verdict(v, True)}",
                                            files=_photo_files(discord))
        elif v:
            await interaction.followup.send(f"⚠️ Gemini did not answer (quota or network) - OpenCV only:\n"
                                            f"{_verdict(v, False)}", files=_photo_files(discord))
        else:
            await interaction.followup.send("⚠️ No new photo in 60 s - is plantify-camera running on the Pi?")

    @tree.command(name="water", description=f"Run the pump now ({config.PUMP_SECONDS:.0f} s)")
    async def water(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        since_ms = time.time() * 1000
        await asyncio.to_thread(brain.water, f"Discord /water ({interaction.user.display_name})", "discord", True)
        confirmed = False
        for _ in range(10):  # the ESP32 answers "PUMP ON" through the Pi bridge
            await asyncio.sleep(0.5)
            if any(e["ts"] >= since_ms and e["text"] == "Pump is ON" for e in list(brain.events)):
                confirmed = True
                break
        tail = ("✅ The ESP32 confirmed: pump ON." if confirmed else
                "⚠️ No answer from the ESP32 yet - is it plugged into the Pi and is plantify-bridge running?")
        await interaction.followup.send(f"💦 Watering for {config.PUMP_SECONDS:.0f} s.\n{tail}")

    async def sync(guild):
        tree.copy_global_to(guild=guild)
        await tree.sync(guild=guild)  # per server = the commands show up at once

    @client.event
    async def on_ready():
        for guild in client.guilds:
            try:
                await sync(guild)
            except Exception as e:
                log.warning("could not register commands in %s: %s", guild.name, e)
        log.info("Discord bot online as %s in %d server(s): /check /photo /ai /water",
                 client.user, len(client.guilds))

    @client.event
    async def on_guild_join(guild):
        await sync(guild)

    return client


def run(brain) -> None:
    """Runs in its own thread (started by brain.py)."""
    if not config.DISCORD_BOT_TOKEN:
        return
    try:
        import discord
    except ImportError:
        log.warning("DISCORD_BOT_TOKEN is set but discord.py is not installed (pip install discord.py)")
        return

    async def main():
        client = make_client(brain)
        async with client:
            await client.start(config.DISCORD_BOT_TOKEN)

    try:
        asyncio.run(main())
    except discord.LoginFailure:
        log.warning("Discord bot: DISCORD_BOT_TOKEN is wrong - reset it in the Discord Developer Portal")
    except Exception:
        log.exception("Discord bot stopped")
