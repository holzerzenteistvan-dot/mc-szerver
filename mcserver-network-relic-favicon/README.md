# MCSERVER NETWORK: weboldal és Discord-bot

## Indítás

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    cp .env.example .env
    .venv/bin/python start.py

A `.env` fájlban az `ADMIN_PASSWORD` (legalább 12 karakter) kötelező. `DISCORD_TOKEN` nélkül csak a weboldal indul.

Egy gépen a `BOT_BRIDGE_TOKEN` és a `BOT_BRIDGE_URL` üresen maradhat.

## Külön tárhelyen

Web: `python app.py`. Bot: `python run_bot.py`. Mindkét helyen ugyanaz a `BOT_BRIDGE_TOKEN` kell, a botnál pedig a `BOT_BRIDGE_URL` a weboldal címe.

## Adatok

- `data/partners.db`: weboldal
- `data/bot.db`: bot (útvonala: `BOT_DATABASE_PATH`)

## Admin hozzáférés

A `/admin` útvonal bejelentkezés előtt kizárólag a belépőoldalt küldi ki. A kezelőfelület külön, nem publikus mappában van; a szerver csak érvényes admin-munkamenet sütivel szolgálja ki. A statikus `/static` útvonalon keresztül nem tölthető le.
