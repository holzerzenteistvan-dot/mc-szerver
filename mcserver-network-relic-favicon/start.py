import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


def main() -> int:
    load_dotenv(ROOT / ".env")
    env = dict(os.environ)
    port = env.get("SERVER_PORT") or env.get("PORT") or "8000"
    env["BOT_BRIDGE_TOKEN"] = env.get("BOT_BRIDGE_TOKEN") or secrets.token_hex(32)
    env["BOT_BRIDGE_URL"] = env.get("BOT_BRIDGE_URL") or f"http://127.0.0.1:{port}"
    bot_env = {**env, "DATABASE_PATH": env.get("BOT_DATABASE_PATH") or str(ROOT / "data" / "bot.db")}

    web = subprocess.Popen([sys.executable, "app.py"], cwd=ROOT, env=env)
    bot = None
    try:
        time.sleep(3)
        if env.get("DISCORD_TOKEN"):
            bot = subprocess.Popen([sys.executable, "run_bot.py"], cwd=ROOT, env=bot_env)
        else:
            print("Nincs DISCORD_TOKEN a .env fájlban: csak a weboldal indult el.", flush=True)
        while web.poll() is None:
            if bot and bot.poll() is not None:
                print(f"A bot leállt (kód: {bot.returncode}). A weboldal tovább fut.", flush=True)
                bot = None
            time.sleep(1)
        return web.returncode
    except KeyboardInterrupt:
        return 0
    finally:
        for process in (bot, web):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
