# Partnerweboldal (web-szolgáltatás)

Külön hostingon fut, a Discord-bottól függetlenül. A botot egy másik szolgáltatásban futtasd.

Indítófájl: `app.py`   Függőségek: `requirements.txt`

Környezeti változók:
- `ADMIN_PASSWORD` (min. 12 karakter)
- `BOT_BRIDGE_TOKEN`: ugyanaz legyen a bot szolgáltatásban
- `DATABASE_PATH`: perzisztens tárhelyen lévő útvonal, pl. `/var/data/partners.db`
- `LOG_LEVEL=INFO`

A `SERVER_PORT` változót a platform adja meg.
