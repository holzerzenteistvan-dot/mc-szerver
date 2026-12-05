# MCSERVER NETWORK┃HU – Minecraft partnerhálózat

Automatikus Minecraft Discord-partnerkatalógus. A bot a beállított Discord-csatornák teljes előzményét és az új hirdetéseket feldolgozza, a Groq AI kinyeri a partner adatait, kategóriát választ, ellenőrzi a Discord-meghívókat, majd SQLite-adatbázisba menti az eredményt. A FastAPI magyar nyelvű weboldalon jeleníti meg a partnereket.

## Tartalom

- Python 3.11 vagy újabb
- `discord.py` 2.x a Discord bothoz
- Groq Python SDK az AI-adatkinyeréshez
- FastAPI + Uvicorn a weboldalhoz és JSON API-hoz
- SQLite adatbázis: `data/partners.db`
- HTML, CSS és vanilla JavaScript; nincs frontend buildlépés

A webkiszolgáló és a Discord bot külön folyamatban fut. Egygépes telepítésnél a `bash run.sh` mindkettőt elindítja és közös WAL módú SQLite-adatbázist használ. Külön gépes telepítésnél a V15 Render Bridge HTTPS-en szinkronizálja a helyi bot adatbázisának partner-pillanatképét a Render webszolgáltatásával, és kétirányú adminfeladat-sort biztosít; ehhez a 13. fejezet beállításait kell követni.

## 1. Discord alkalmazás és bot létrehozása

1. Nyisd meg a [Discord Developer Portalt](https://discord.com/developers/applications), majd válaszd a **New Application** lehetőséget.
2. Adj nevet az alkalmazásnak, majd az **Bot** oldalon válaszd az **Add Bot** lehetőséget.
3. Másold ki a bot tokenjét. Ezt a `.env` fájl `DISCORD_TOKEN` mezőjébe illeszd be. A tokent soha ne oszd meg, és ne töltsd fel GitHubra.
4. A Bot oldalon, a **Privileged Gateway Intents** résznél kapcsold be a **Message Content Intent** kapcsolót.
5. A botnak minden figyelt csatornában legalább ezekre a jogosultságokra van szüksége:
   - View Channels – csatorna megtekintése
   - Read Message History – üzenetelőzmények olvasása
6. Az OAuth2 → URL Generator oldalon jelöld be a `bot` és `applications.commands` scope-ot, majd a bot jogosultságainál a `View Channels` és `Read Message History` értékeket.
7. Nyisd meg a generált meghívólinket, és add hozzá a botot a szerveredhez.

## 2. Szerver-, csatorna- és szerepkör-azonosítók

1. Discordban nyisd meg a **Felhasználói beállítások → Speciális** részt, és kapcsold be a **Fejlesztői módot**.
2. A szerver nevén jobb gombbal kattintva válaszd az **Azonosító másolása** lehetőséget. Ez lesz a `GUILD_ID`.
3. Minden feldolgozandó csatornán jobb gombbal kattintva válaszd az **Azonosító másolása** lehetőséget.
4. A `PARTNER_CHANNEL_IDS` mezőbe az összes figyelt csatornaazonosítót írd be, vesszővel elválasztva.
5. Az adminisztrátori szerepkörök azonosítóit az `ADMIN_ROLE_IDS` mezőbe másold be, szintén vesszővel elválasztva.

### Ajánlott csatornák és webes kategóriák

A projekt az általad küldött képek alapján az alábbi nyolc kategóriával indul:

| Discord-csatorna | Kategóriakulcs | Weboldali név |
|---|---|---|
| `#kitpvp` | `kitpvp` | ⚡ KitPvP |
| `#kingdoms` | `kingdoms` | 👑 Kingdoms |
| `#smp` | `smp` | 👥 SMP |
| `#minigames` | `minigames` | 🎮 Minigames |
| `#oneblock` | `oneblock` | 🌍 OneBlock |
| `#skypvp` | `skypvp` | ☁️ SkyPvP |
| `#duels` | `duels` | ⚔️ Duels |
| `#egyéb` | `other` | 🪽 Egyéb |

A bot a csatornanevek alapján automatikusan felismeri ezeket a kategóriákat, az ékezetes `egyéb` nevet is. A `PARTNER_CHANNEL_CATEGORY_MAP` opcionális változóval kézzel is megadhatod a csatornaazonosító és kategóriakulcs párosítását, ha a csatorna neve eltér a fentiektől.

A képen látható `#partnerek` csatornát is hozzáadhatod a `PARTNER_CHANNEL_IDS` mezőhöz. Ehhez nem kell kategóriát rögzíteni: ezen a csatornán az AI a hirdetés szövege alapján választ a nyolc kategória közül. Ha a `#partnerek` csatorna csak egy kategóriaelválasztó, nem pedig tényleges üzenetcsatorna, ne add hozzá.

Példa a `.env` fájlban (az alábbi értékek csak szemléltető helyőrzők, cseréld a saját Discord-azonosítóidra):

```env
GUILD_ID=SAJAT_SZERVER_ID
PARTNER_CHANNEL_IDS=KITPVP_ID,KINGDOMS_ID,SMP_ID,MINIGAMES_ID,ONEBLOCK_ID,SKYPVP_ID,DUELS_ID,EGYEB_ID,PARTNEREK_ID
PARTNER_CHANNEL_CATEGORY_MAP=KITPVP_ID:kitpvp,KINGDOMS_ID:kingdoms,SMP_ID:smp,MINIGAMES_ID:minigames,ONEBLOCK_ID:oneblock,SKYPVP_ID:skypvp,DUELS_ID:duels,EGYEB_ID:other
ADMIN_ROLE_IDS=ADMIN_SZEREPKOR_ID
```

A `PARTNER_CHANNEL_IDS` mezőbe valódi, csak számjegyekből álló Discord ID-kat írj. A fenti `KITPVP_ID` és hasonló szövegek nem használható tényleges konfigurációként.

## 3. Groq API-kulcs létrehozása

1. Nyisd meg a [Groq API Keys](https://console.groq.com/keys) oldalt, jelentkezz be, majd hozz létre egy új API-kulcsot.
2. Másold a kulcsot a `.env` fájl `GROQ_API_KEY` mezőjébe.
3. A projekt alapértelmezett modellje: `openai/gpt-oss-20b`. A `GROQ_MODEL` mezőben módosítható.
4. A Groq API OpenAI-kompatibilis chat completions felületet használ, a Groq Python SDK pedig közvetlenül kommunikál a szolgáltatással.

Példa:

```env
GROQ_API_KEY=gsk_ide_kerul_a_sajat_kulcsod
GROQ_MODEL=openai/gpt-oss-20b
GROQ_MIN_INTERVAL_SECONDS=35
GROQ_TPM_BUDGET=4500
GROQ_MAX_COMPLETION_TOKENS=320
```

**Ingyenes használat:** a Groq Free csomag korlátozott, modellenkénti kérés- és tokenkvótákat alkalmaz. A dokumentációban a `openai/gpt-oss-20b` modellhez 30 kérés/perc, 1000 kérés/nap, 8000 token/perc és 200 000 token/nap szerepel a Free csomag táblázatában. A pontos, fiókodra érvényes értékeket a Groq Console Limits oldalán ellenőrizd. A kvóta kimerülésekor a bot 429-es választ kaphat; a rövid ideiglenes korlátokat újrapróbálja, a napi keret kimerülésekor viszont a feldolgozás későbbi újraszinkronizálást igényelhet.

A projekt a Groq token/perc keretéhez igazított várakozást használ, egy időben csak egy AI-kérést futtat. A régebbi `.env`-ben található kisebb `GROQ_MIN_INTERVAL_SECONDS` értéket is biztonságos minimumra korlátozza. Az AI minden figyelt partnercsatornán rövid, természetes magyar összefoglalót készít; a dedikált csatorna kategóriája ettől függetlenül megmarad, és a hirdetésben ténylegesen szereplő további játékmódok is hozzáadódnak. A Groq 429 hiba esetén a partner meghívója és csatornakategóriája AI nélkül is mentésre kerül, az AI-összefoglaló pedig későbbi próbálkozásra vár. A korábbi nyers Discord-formázást tartalmazó üzeneteket az új összefoglaló-verzió egyszer újra feldolgozásra sorba állítja.

A partnerkártyák leírását az AI nem az eredeti Discord-szöveg bemásolásával készíti. Egy rövid, legfeljebb 140 karakteres magyar összefoglalót ír, és kihagyja az egyéni Discord-emojikódokat, markdown-jelöléseket, pingeket, csatornaazonosítókat, díszítő sorokat, meghívólinkeket és szerver-IP adatokat. Az API és a szerveroldali első kirajzolás is megtisztítja a régi leírásokat, így a korábbi hirdetések sem jelennek meg nyers Discord-formázással.

Ha a Groq 429-es hibát ad, a bot nem dobja el az üzenetet: elmenti a Discord-meghívót és a helyi kategóriákat, majd `needs_ai` állapotba teszi. A szinkron tovább tud haladni, az AI-újrapróbálás pedig egyesével, a kvóta visszaállása után történik. Az admin áttekintő mutatja a későbbi AI-elemzésre váró üzenetek számát.

A Groq hivatalos leírásai:

- [Elérhető modellek](https://console.groq.com/docs/models)
- [Kérés- és tokenkorlátok](https://console.groq.com/docs/rate-limits)
- [JSON és strukturált válaszok](https://console.groq.com/docs/structured-outputs)

## 4. Telepítés és indítás – Linux

A projekt gyökérkönyvtárában futtasd:

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Nyisd meg a `.env` fájlt, és töltsd ki legalább ezeket:

- `DISCORD_TOKEN`
- `GUILD_ID`
- `PARTNER_CHANNEL_IDS`
- `ADMIN_ROLE_IDS`
- `GROQ_API_KEY`
- `GROQ_MODEL` – hagyd `openai/gpt-oss-20b` értéken, ha nem szeretnél másik modellt használni
- `ADMIN_PASSWORD` – legalább 12 karakteres, egyedi jelszó

Ezután indítsd el mindkét folyamatot:

```bash
chmod +x run.sh
./run.sh
```

A weboldal alapértelmezés szerint a `http://127.0.0.1:8000` címen érhető el. Az adminfelület: `http://127.0.0.1:8000/admin`.

Külön terminálból is indíthatod a két folyamatot:

```bash
source .venv/bin/activate
python -m uvicorn web.app:app --host 0.0.0.0 --port 8000
```

```bash
source .venv/bin/activate
python -m bot.main
```

## 5. Telepítés és indítás – Windows

PowerShellben, a projekt gyökérkönyvtárában:

```powershell
py -3.11 --version
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Ha a PowerShell nem engedi a virtuális környezet aktiválását:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Töltsd ki a `.env` fájlt, majd indítsd:

```powershell
.\run.bat
```

A `run.bat` két külön parancssori ablakban elindítja a webkiszolgálót és a Discord botot. A weboldal címe: `http://127.0.0.1:8000`.

## 6. Kategóriák testreszabása

A `config/categories.json` tartalmazza a nyolc alapértelmezett kategóriát. Minden kategóriának az alábbi mezői vannak:

- `key`: stabil angol azonosító
- `name`: a weboldalon megjelenő név
- `emoji`: kategóriaemodzsi
- `color`: hatjegyű hex szín
- `sort_order`: megjelenítési sorrend

Kategóriákat a `/admin` oldalon is kezelhetsz: átírhatod a magyar megjelenített nevet, az emodzsit és a színt, valamint új kategóriát hozhatsz létre vagy üres kategóriát törölhetsz. Discordon az adminisztrátorok az alábbi parancsokat használhatják:

- `/partner kategoria_hozzaad`
- `/partner kategoria_atnevez`
- `/partner kategoria_torles`
- `/partner kategoria`

Az AI kizárólag az adatbázisban szereplő kategóriakulcsok közül választhat. A csatorna neve vagy `PARTNER_CHANNEL_CATEGORY_MAP` értéke kategóriajavaslatként szolgál; a hirdetés egyértelmű tartalma felülírhatja ezt.

## 7. Működés és adminisztráció

### Discord parancsok

A parancsok használatához a felhasználónak rendelkeznie kell valamelyik `ADMIN_ROLE_IDS` szerepkörrel.

- `/partner szinkron` – újra beolvassa a figyelt csatornák teljes előzményét; a már sikeresen feldolgozott üzeneteket kihagyja.
- `/partner kategoria` – partner kategóriájának kézi módosítása. A kézzel módosított mezőt az AI később nem írja felül.
- `/partner elrejtes` és `/partner megjelenites` – a partner weboldali láthatóságának módosítása.
- `/partner lista` – partnerek listája kategóriánként.
- `/partner statisztika` – kategóriánkénti darabszám, lejárt meghívók és feldolgozási hibák.
- `/partner kategoria_hozzaad`, `/partner kategoria_atnevez`, `/partner kategoria_torles` – kategóriák kezelése.

### Webes adminfelület

A `/admin` oldalon az `ADMIN_PASSWORD` jelszóval jelentkezhetsz be. Innen módosíthatod a partner kategóriáját és láthatóságát, törölhetsz partnert, szerkesztheted a kategóriákat, áttekintheted a hibás feldolgozásokat és a lejárt meghívókat, illetve kérhetsz újraszinkronizálást.

Egygépes futtatásnál az adminfelületen indított szinkronkérést a bot a helyi adatbázis-beállításból veszi át. Külön gépes V15-telepítésnél a kérés hitelesített Render Bridge-feladatként kerül sorba, és a helyi bot a következő lekérdezéskor átveszi.

### Üzenetek feldolgozása

- Induláskor a bot a `PARTNER_CHANNEL_IDS` minden csatornájának teljes előzményét végigolvassa, időrendben.
- Új üzeneteket, szerkesztéseket és törléseket élőben követ.
- A szöveg mellett az embed címét, leírását, mezőit és láblécét is feldolgozza.
- A Groq AI egy üzenetből akár több partnert is kinyerhet; a JSON-választ validálja és szükség esetén újrakéri.
- A meghívólinkeket reguláris kifejezés keresi ki, majd a nyilvános Discord Invite API ellenőrzi őket.
- A szerverazonosító vagy a meghívókód alapján deduplikál. Egy partner több forrásüzenethez is kapcsolódhat.
- A taglétszám és online létszám frissítése hetente történik.
- Törölt forrásüzenet esetén a partner csak akkor kerül le a nyilvános listáról, ha nincs másik forrásüzenete.

A `source_message_id` nem egyedi oszlop, mert egyetlen üzenet több külön partnerhirdetést is tartalmazhat. A forráskapcsolatokat a `partner_sources` kapcsolótábla kezeli, a `processed_messages.message_id` pedig egyedi.

A bot egyszerre legfeljebb egy Groq-hívást futtat, tokenenkénti gördülő 60 másodperces keretet követ, és két kérés között legalább 30 másodpercet vár. A `#kitpvp`, `#kingdoms`, `#smp`, `#minigames`, `#oneblock`, `#skypvp`, `#duels` és `#egyeb` csatornáknál a csatorna adja az első kategóriát; a hirdetés szövegéből további játékmódok is hozzáadhatók. A `#partnerek` általános csatorna AI-besorolást használ. Ha az AI 429-et vagy más átmeneti hibát ad, a bot a megtalált összes Discord-meghívót helyi kategorizálással menti, és későbbi AI-újrapróbálásra sorolja. Egy kihagyott vagy az AI által nem visszaadott meghívót külön tartalék feldolgozás ment, így az üzenet nem vész el pusztán a kvótakorlát miatt.

### Adatbázis és naplók

- SQLite adatbázis: `data/partners.db`
- Naplók: `logs/partner-site.log`, naponta rotálva, az utolsó 14 nap megőrzésével
- A napló JSON-formátumú, és nem menti el a Discord-tokeneket, Groq API-kulcsokat, adminjelszót vagy a teljes partnerhirdetések szövegét.
- A `data/` és a `.env` a `.gitignore` fájlban szerepel.

### VPS és systemd

Éles szerveren hozz létre külön, nem root felhasználót a programhoz, telepítsd a projektet, készíts `.env` fájlt, majd használd például az alábbi két systemd unitot. Az útvonalakat és a `User` értékét módosítsd a saját szervered szerint.

`/etc/systemd/system/partner-web.service`:

```ini
[Unit]
Description=Discord Partnerlista weboldal
After=network.target

[Service]
Type=simple
User=partnerbot
WorkingDirectory=/opt/partner-site
EnvironmentFile=/opt/partner-site/.env
ExecStart=/opt/partner-site/.venv/bin/python -m uvicorn web.app:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/partner-bot.service`:

```ini
[Unit]
Description=Discord Partnerlista bot
After=network.target

[Service]
Type=simple
User=partnerbot
WorkingDirectory=/opt/partner-site
EnvironmentFile=/opt/partner-site/.env
ExecStart=/opt/partner-site/.venv/bin/python -m bot.main
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Aktiválás:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now partner-web partner-bot
sudo systemctl status partner-web partner-bot
journalctl -u partner-web -f
journalctl -u partner-bot -f
```

### HTTPS fordított proxy Caddyvel

A webalkalmazást ne tedd ki közvetlenül internetre TLS nélkül. A Caddy automatikusan intézi a tanúsítványt, ha a DNS és a tűzfal megfelelően van beállítva.

```caddy
partnerek.pelda.hu {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8000
}
```

A `partnerek.pelda.hu` helyére a saját domained kerüljön. A 80-as és 443-as TCP portnak elérhetőnek kell lennie a Caddy számára. A FastAPI csak a localhoston figyeljen, a Caddy továbbítsa a HTTPS-forgalmat a 8000-es portra.

### Docker

A projekt nem tartalmaz előre elkészített Dockerfile-t. Konténerben a Python 3.11+ alapú image-be telepítsd a `requirements.txt` függőségeit, csatold be a projektet és a `.env` fájlt, valamint egy tartós kötetet a `data/` könyvtárhoz. A web és a bot külön konténerben fusson, közös `data/` kötettel.

## 8. Biztonsági megjegyzések

- Ne commitold a `.env` fájlt, és ne oszd meg a tokeneket vagy jelszavakat.
- Az adminjelszó legyen hosszú, egyedi, legalább 12 karakteres.
- Admin végpontok sütis munkamenettel vagy Bearer tokennel védettek; a belépési próbálkozások IP-címenként korlátozottak.
- Az admin sütik HttpOnly és SameSite=Strict tulajdonságúak; HTTPS-en Secure jelölést kapnak.
- A weboldal a dinamikus felhasználói szövegeket DOM `textContent` használatával jeleníti meg, nem `innerHTML`-lel.
- Csatlakozási linkként kizárólag HTTPS-es Discord meghívók jelenhetnek meg.
- A web API nem engedélyez CORS-hozzáférést külső domaineknek.

## 9. Gyakori hibák és megoldások

| Hiba | Megoldás |
|---|---|
| A bot nem látja az üzenetek szövegét | A Developer Portal Bot oldalán kapcsold be a Message Content Intentet, és ellenőrizd a kódban is. |
| A bot nem olvassa a csatornát | Ellenőrizd a `PARTNER_CHANNEL_IDS` értékét és a View Channels, Read Message History jogosultságokat. |
| Rossz kategóriába kerül a partner | Ellenőrizd a csatorna nevét vagy add meg a `PARTNER_CHANNEL_CATEGORY_MAP` értékét. Az AI a hirdetés tartalmával felülbírálhatja a csatornajavaslatot. |
| A `/partner` parancs nem jelenik meg | Ellenőrizd a `GUILD_ID` értékét, az `applications.commands` scope-ot, majd indítsd újra a botot. |
| A Groq API 401 hibát ad | Ellenőrizd a `GROQ_API_KEY` értékét, és hogy nem vontad-e vissza a kulcsot. |
| A Groq API 404 hibát ad a modellre | Ellenőrizd a `GROQ_MODEL` értékét és a modell elérhetőségét a Groq Console-ban. |
| A Groq API 429 hibát ad | Túllépted az aktuális kérés- vagy tokenkorlátot. Várj a kvóta visszaállásáig; a pontos limitek a Groq Console Limits oldalán láthatók. |
| Nem jelenik meg partner | A hirdetésben tényleges Discord-meghívónak kell lennie. Nézd meg az adminfelület Feldolgozási hibák részét. |
| A meghívó lejártként jelenik meg | Ellenőrizd a meghívót Discordban. Az érvénytelen meghívó `expired_link` állapotot kap. |
| Az admin belépés 429 hibát ad | Túl sok sikertelen próbálkozás történt; várj 15 percet, majd ellenőrizd az `ADMIN_PASSWORD` értékét. |
| A weboldal nem indul a 8000-es porton | Állíts másik szabad portot a `WEB_PORT` változóban, majd indítsd újra. |

## 10. Pontos indítási parancsok

Linux:

```bash
cd partner-site
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
nano .env
./run.sh
```

Windows PowerShell:

```powershell
cd partner-site
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
.\run.bat
```

Elérési címek:

- Weboldal: `http://127.0.0.1:8000`
- Adminfelület: `http://127.0.0.1:8000/admin`
- Állapotellenőrzés: `http://127.0.0.1:8000/health`

Az SQLite-adatbázis automatikusan létrejön a `data/partners.db` útvonalon.

## Több kategória egy szerverhez

Egy Discord-szerver több játékmódkategóriában is szerepelhet. Például egy SMP + OneBlock + Duels szerver mindhárom kategóriaoldalon megjelenik, miközben az adatbázisban csak egy partnerrekordja van. A bot az adott partnerhirdetés csatornájának kategóriáját is hozzáadja az AI által felismert kategóriákhoz. Az adminfelületen a kategóriamezőben több elem is kijelölhető (Ctrl/Cmd+kattintással).

A kategóriakapcsolatokat a `partner_category_links` tábla tárolja. Üzenetszerkesztéskor csak az adott üzenetből származó AI-kategóriakapcsolatok frissülnek; más csatornákból származó kategóriák megmaradnak. A korábbi adatbázis frissítésekor az egyszer már sikeresen feldolgozott üzenetek automatikusan újrafeldolgozható állapotba kerülnek, hogy a régi partnerek több kategóriája is felismerhető legyen. Ez a migráció csak egyszer fut le.

## 11. Tematikus weboldalak és admin konzol

A weboldal minden Minecraft játékmódhoz külön, saját tematikus oldalt biztosít. A főoldal alapértelmezés szerint a KitPvP oldalra mutat.

- `/` és `/kitpvp` – KitPvP aréna és partnerlista
- `/kingdoms` – Kingdoms birodalmak
- `/smp` – túlélő közösségek
- `/minigames` – minijáték szerverek
- `/oneblock` – OneBlock világok
- `/skypvp` – SkyPvP szerverek
- `/duels` – párbaj arénák
- `/egyeb` – további közösségek
- `/partnerek` – teljes partnerkatalógus, kategóriák szerint rendezve
- `/admin` – adminisztrációs konzol

A játékmód-oldalak külön színvilágot, témához illő szöveget és kategóriaszűrt szerverlistát használnak. A teljes katalógusban ugyanaz a szerver több kategóriában is megjelenhet, miközben az adatbázisban egyetlen partnerrekord marad.

Az admin konzol külön menüpontokra bontja az áttekintést, partnerkezelést, kategóriákat, hibaközpontot és beállításokat. Egy partner neve, leírása és több kategóriája is egyetlen szerkesztési művelettel módosítható. A kategóriaválasztás nem kizárólagos: ugyanahhoz a szerverhez több játékmód is hozzárendelhető.

### Fish shell használata

Ha KDE Dolphin terminálban Fish shellt használsz, a virtuális környezetet így aktiváld:

```fish
source .venv/bin/activate.fish
```

Ezután a függőségek telepítése és az indítás ugyanaz:

```fish
python -m pip install -r requirements.txt
./run.sh
```

## 11. Főoldal és külön játékmód-oldalak

A gyökér útvonal (`/`) egy információs kezdőlap: bemutatja a MCSERVER NETWORK┃HU közösségetot, a mágikus relikvia grafikát, az összes játékmódot, a hálózati statisztikákat és a csatlakozás menetét. A kezdőlapon szándékosan nem jelennek meg partnerkártyák.

A partnerkatalógusok külön útvonalakon érhetők el:

- `/kitpvp`
- `/kingdoms`
- `/smp`
- `/minigames`
- `/oneblock`
- `/skypvp`
- `/duels`
- `/egyeb`
- `/partnerek` – minden partner kategóriák szerint rendezve

A feltöltött pixel-art relikvia a `web/static/assets/magic-relic.webp` fájlban található. A kép átlátszó hátterű, ezért a sötét, arany és türkiz témával együtt jelenik meg.

## 12. Több kategória és forráscsatornák összevonása

Egy Discord-szervernek több kategóriája is lehet. Például, ha ugyanaz a szerver szerepel a `#kitpvp`, `#kingdoms` és `#duels` csatornában, akkor egyetlen adatbázisrekord marad, de mindhárom kategóriaoldalon megjelenik.

A kategóriák forrásai összeadódnak:

1. A dedikált Discord-csatorna neve vagy a `PARTNER_CHANNEL_CATEGORY_MAP` beállítás hozzáadja az adott csatorna kategóriáját.
2. A Claude helyett használt Groq AI további, a hirdetésben ténylegesen alátámasztott játékmódokat is megadhat.
3. Az egyértelmű játékmód-kulcsszavak külön ellenőrzése további kategóriákat adhat hozzá.
4. Egy üzenet szerkesztése vagy törlése csak az adott forrásüzenet kategóriakapcsolatát módosítja. Más Discord-csatornából származó kategória nem tűnik el.
5. Az adminban kézzel beállított kategóriák kiegészítik a Discord-forrásokból gyűjtött kategóriákat, nem törlik azokat.

A `PARTNER_CHANNEL_CATEGORY_MAP` kézi beállítása akkor ajánlott, ha egy csatorna neve nem tartalmazza egyértelműen a játékmód nevét. Formátuma:

```env
PARTNER_CHANNEL_CATEGORY_MAP=KITPVP_CSATORNA_ID:kitpvp,KINGDOMS_CSATORNA_ID:kingdoms,SMP_CSATORNA_ID:smp
```

A helyőrzőket a saját Discord-csatornaazonosítóidra kell cserélni. A `#partnerek` általános csatornához ne adj meg fix kategóriát; azon az AI és a hirdetés tartalma határozza meg a kategóriákat.

A kategorizálás új verziója adatbázis-migrációs verziót használ. Amikor a projekt új kategóriafeldolgozási verzióra frissül, a korábban sikeresen feldolgozott üzenetek egyszer `needs_reprocess` állapotot kapnak, így a bot az új logika szerint is feldolgozza őket. Ez nem törli a partnereket vagy a kézi beállításokat.

A Discord `/partner szinkron` parancs és az adminfelület újraszinkronizálása a teljes csatornaelőzményt újraelemzi. Ez több Groq API-kérést használhat, ezért a Free csomag korlátait vedd figyelembe.


## MCSERVER NETWORK┃HU főoldal

A főoldal az MCSERVER NETWORK┃HU bemutatkozó oldala. A közösség által megadott bemutatkozó alapján ismerteti a magyar Minecraft-szerverek keresését, a szervertulajdonosi partnerkedést, az eredeti Minecraft nyereményjátékokat, valamint a médiás, moderátor és Partner Manager csapatlehetőségeket. A főoldalon nincsenek partnerkártyák; a szerverek külön a Szerverek / játékmód oldalak alatt érhetők el.

A Discord csatlakozási link: https://discord.gg/f5eT5TxYK3.


## Javítás: betöltés és újraszinkronizálás

- A webes szerverlista a `/api/partners` választ azonnal megjeleníti; a statisztika és kategóriaszámok betöltési hibája nem tartja végtelenül a kártyák helyén a skeletonokat. Ha a JavaScript nem indul el vagy futási hibát kap, az oldal hibaüzenetet jelenít meg az üres helyett.
- Az adminisztrációs szinkronkérés külön háttérfeladatként indul, így a bot közben tovább frissíti az online állapotát és fogadja az újabb kéréseket. A kérés 5 másodperces ciklusban kerül átvételre.
- Sikeresen befejezett előzmény-szinkront Discord újracsatlakozáskor nem indítunk elölről. Megszakadt vagy sorban álló feladat újraindításkor folytatódik.
- Groq 429 kvótakorlát alatt a bot helyi kategorizálást használ, ezért a forráscsatorna kategóriája és a hirdetésben egyértelműen szereplő játékmódok AI nélkül is megmaradnak. A megtalált, de AI által ki nem emelt invite-linkek külön tartalék rekordként is mentésre kerülnek.
- Az adatbázis JSON-válaszaiban a belső kézi felülírási mezők JSON-kompatibilis listaként szerepelnek; így a szerveroldali kártyák és a kliens API sem akad el a `set` típus szerializálásán.
- Az előzmény-újrafeldolgozás állapota tartósan mentődik; a megszakadt feldolgozások és a korábbi 429-hibák újrapróbálásra kerülnek. A szinkron a Discord-előzmény beolvasását akkor is befejezheti, ha néhány általános üzenet AI-elemzése még várólistán van.
- A `#partnerek` általános csatornánál, ha AI-korlát vagy üres AI-válasz miatt nincs besorolás, a meghívót tartalmazó hirdetés tartalmából kategóriákat keresünk, ennek hiányában az `Egyéb` kategóriába tesszük.

## Megjelenés – kerek, modern barna téma

A webes felület egységes, lekerekített kártyákat, lágy árnyékokat, finom bronz-arany kiemeléseket és sötét kávébarna alapot használ. A Minecraft-hangulat a színvilágban és a kis relikvia-illusztrációban jelenik meg; a navigáció, a kártyák, a gombok és az adminfelület nem pixelrácsos vagy kockás keretezésű. Az egyes játékmód-oldalak külön kiemelőszínt tartanak meg.

## Jogi oldalak és adatvédelem

A weboldal a következő nyilvános tájékoztató oldalakat tartalmazza:

- `/eula` – felhasználási feltételek (a weboldal használati szabályzata)
- `/adatkezeles` – adatkezelési tájékoztató a Discord-forrásokról, az AI-feldolgozásról, az adatmegőrzésről és az érintetti jogokról
- `/sutik` – sütitájékoztató; a jelenlegi rendszer csak a szükséges admin munkamenet-sütit használja
- `/impresszum` – üzemeltetői és tárhelyszolgáltatói adatok
- ismeretlen útvonalakhoz saját magyar 404 oldal
- `/robots.txt` és `/sitemap.xml` a keresőrobotok számára

### Jogi oldalak konfigurációja

A jogi oldalak működéséhez nincs szükség külön `LEGAL_*` környezeti változókra. Az Impresszum a közösségi Discord-kapcsolatot jeleníti meg, és nem kér üzemeltetői vagy tárhelyszolgáltatói adatokat a `.env` fájlból.

A jogi szövegek tájékoztató jellegű minták, nem ügyvédi tanácsok és nem minősülnek egyedi jogi szakvéleménynek. A közzététel előtt ellenőrizd, hogy a weboldal tényleges működéséhez és üzemeltetőjéhez milyen kötelező tájékoztatások szükségesek. A szoftver jelenleg nem törli automatikusan időalapon a feldolgozási metaadatokat; ezt az adatkezelési oldal is jelzi.


## V13 Render-telepítés ellenőrzése

A V13 build azonosítója: `2026.12.05-v13-minecraft-font-and-discord-backoff`. A Render naplójának induláskor ezt kell kiírnia: `MCSERVER NETWORK┃HU | RELEASE: ...`. A `https://<saját-domain>/health` JSON-válaszában a `build` mező ugyanezt az azonosítót mutatja.

Ha továbbra is a régi, rövid újraindítási üzenet jelenik meg, akkor a Render még a V11 `run.sh` fájlt futtatja, tehát nem a V13 kiadásból deployol. A V13 teljes ZIP-et a GitHubhoz kapcsolt forrásprojektbe kell commitolni, majd a Render szolgáltatáson a legfrissebb commitot deployolni. A Render Start Command változatlanul `bash run.sh`.

A V13 a Discord 429-es választ a `Retry-After` fejléc vagy a válasz `retry_after` mezője alapján kezeli. Ha ezek hiányoznak, legalább 5 percet vár, majd fokozatosan növeli a várakozást. A `run.sh` felügyelője is legalább 5 percet vár váratlan botkilépés után; hibás tokennél (78-as kilépési kód) nem próbálkozik újra automatikusan.


## 13. Külön gépen futó Discord-bot és Render weboldal összekötése (V15)

A V15-től a weboldal futhat a Renderen, a Discord-bot pedig egy külön otthoni Linux gépen. A két rész nem közös SQLite-fájlt használ: a bot hitelesített HTTPS-hídon keresztül küldi át az állapotot és a partner-pillanatképet a Render API-nak, a webes adminfeladatokat pedig ugyaninnen veszi át.

### Render – webszolgáltatás

A Render web service Start Command értéke marad:

```bash
bash run.sh
```

A Render Environment változói:

```env
RUN_DISCORD_BOT=false
BOT_BRIDGE_TOKEN=<egy-hosszu-veletlen-titok>
DATABASE_PATH=/var/data/partners.db
```

A `BOT_BRIDGE_TOKEN` legyen legalább 32 véletlen bájt hexadecimális formában. Linuxon létrehozható például:

```bash
openssl rand -hex 32
```

Ugyanazt a teljes értéket kell megadni a Renderen és a helyi bot `.env` fájljában. A titkot ne commitold GitHubra, ne tedd HTML/JavaScript fájlba, és ne küldd el nyilvános csatornára.

### Helyi Linux gép – csak a Discord-bot

A projekt legfrissebb verzióját használd, és a meglévő `.env` fájlodban tartsd meg a Discord- és Groq-beállításokat. Add hozzá:

```env
BOT_BRIDGE_URL=https://mcserver-h4dv.onrender.com
BOT_BRIDGE_TOKEN=<ugyanaz-a-titok-mint-a-Render-en>
BOT_BRIDGE_INTERVAL=15
```

A botot a weboldal nélkül indítsd:

```bash
chmod +x run-bot.sh
./run-bot.sh
```

A `run-bot.sh` csak a Discord-botot indítja el. A gépnek és az internetkapcsolatnak működnie kell, különben a Render adminfelülete offline állapotot jelez. A bot a helyi adatbázisából 15 másodpercenként küld heartbeat-et, kategória- és partner-pillanatképet, továbbá átveszi a webes adminból érkező feladatokat.

### Kétirányú működés

- **Bot → Render:** Discord-kapcsolati állapot, felhasználó/szerver adatok, szinkronállapot, kategóriák, partnerek, AI-várólista és hibák.
- **Render → bot:** teljes előzmény-újraszinkronizálás, meghívófrissítés, partneradat-módosítások és kategóriamódosítások.
- Az adminfelület a bot valódi Discord-kapcsolatát és a legutóbbi heartbeat-et mutatja. A botgép HTTP-elérhetősége önmagában nem jelenti azt, hogy a Discord Gateway is csatlakozott.
- A Renderen a partneradatokat tartalmazó SQLite-adatbázis a weboldal adatbázisa; a bot teljes partner-pillanatképe rendszeresen ebbe szinkronizálódik. A Render Disk maradjon csatlakoztatva a `/var/data` útvonalon.
- A webes admin módosításai parancsként kerülnek a sorba. Ha a bot éppen offline, a feladat megvárja a következő kapcsolódást.

### Ellenőrzés

A Renderen nyisd meg a `/health` útvonalat. A `build` mezőben `2026.12.05-v15-home-bot-web-bridge` látható, amikor a V15 fut. A `bridge_enabled` értéke `true` kell legyen. Ha a helyi bot csatlakozott, a `bot_transport_online` és `discord_connected` is `true` lesz.

A bot naplójában ezt keresd: `render_bridge_started`, majd `render_bridge_heartbeat`. Hitelesítési hiba esetén ellenőrizd a két `BOT_BRIDGE_TOKEN` érték pontos egyezését.
