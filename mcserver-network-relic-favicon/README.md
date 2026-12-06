# MCSERVER NETWORK┃HU – Minecraft partnerhálózat

Automatikus Minecraft Discord-partnerkatalógus. A bot a beállított Discord-csatornák teljes előzményét és az új hirdetéseket feldolgozza, a Groq AI kinyeri a partner adatait, kategóriát választ, ellenőrzi a Discord-meghívókat, majd SQLite-adatbázisba menti az eredményt. A FastAPI magyar nyelvű weboldalon jeleníti meg a partnereket.

## Tartalom

- Python 3.11 vagy újabb
- `discord.py` 2.x a Discord bothoz
- Groq Python SDK az AI-adatkinyeréshez
- FastAPI + Uvicorn a weboldalhoz és JSON API-hoz
- SQLite adatbázis: `data/partners.db`
- HTML, CSS és vanilla JavaScript; nincs frontend buildlépés

A webkiszolgáló és a Discord bot külön folyamatban fut. Egygépes telepítésnél a `bash run.sh` mindkettőt elindítja és közös WAL módú SQLite-adatbázist használ. Külön gépes telepítésnél a Render Bridge HTTPS-en szinkronizálja a helyi bot adatbázisának partner-pillanatképét a Render webszolgáltatásával, és kétirányú adminfeladat-sort biztosít; ehhez a 12. fejezet beállításait kell követni.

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

A képen látható `#partnerek` csatornát is hozzáadhatod a `PARTNER_CHANNEL_IDS` mezőhöz. Ehhez nem kell kategóriát rögzíteni: a bot az explicit `JÁTÉKMÓD` mezőt, majd az egyértelmű szerverleírást használja. Az AI kategóriajavaslata önmagában nem elég a besoroláshoz. Ha a `#partnerek` csatorna csak egy kategóriaelválasztó, nem pedig tényleges üzenetcsatorna, ne add hozzá.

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

Az AI kizárólag az adatbázisban szereplő kategóriakulcsok közül adhat javaslatot, de a végleges besorolást nem az AI dönti el. A bot először a hirdetés `JÁTÉKMÓD` mezőjét ellenőrzi; ez felülírja a csatorna kategóriáját. Ha nincs ilyen mező, az explicit csatorna-ID-hozzárendelés vagy az egyértelmű kategóriacsatorna-név a következő forrás. Általános szövegből csak akkor választ kategóriát, ha a hirdetés tényleges Minecraft-szervert ír le, és pontosan egy játékmód azonosítható. Pluginfejlesztő, pluginstúdió, tárhelyszolgáltató vagy általános Discord-közösség nem kerül SMP/Kingdoms/KitPvP kategóriába pusztán azért, mert ilyen pluginokat vagy funkciókat említ. Több kategória csak explicit, több játékmódot felsoroló `JÁTÉKMÓD` mezőből kerül a partnerhez.

A kategorizálás minden új verziója egyszeri történeti újrafeldolgozást indíthat. A bot következő indulásakor újraolvassa a figyelt Discord-csatornákat, eltávolítja az adott üzenethez korábban rögzített automatikus kategóriákat, majd a szigorúbb szabályokkal újra felveszi őket. A kézzel, admin által beállított kategóriahivatkozásokat ez nem törli.

## 7. Működés és adminisztráció

### Discord parancsok

A parancsok használatához a felhasználónak rendelkeznie kell valamelyik `ADMIN_ROLE_IDS` szerepkörrel.

- `/partner szinkron` – újra beolvassa és újrafeldolgozza a figyelt csatornák teljes előzményét, beleértve a már korábban feldolgozott hirdetéseket is.
- `/partner kategoria` – partner kategóriájának kézi módosítása. A kézzel módosított mezőt az AI később nem írja felül.
- `/partner elrejtes` és `/partner megjelenites` – a partner weboldali láthatóságának módosítása.
- `/partner lista` – partnerek listája kategóriánként.
- `/partner statisztika` – kategóriánkénti darabszám, lejárt meghívók és feldolgozási hibák.
- `/partner kategoria_hozzaad`, `/partner kategoria_atnevez`, `/partner kategoria_torles` – kategóriák kezelése.

### Webes adminfelület

A `/admin` oldalon az `ADMIN_PASSWORD` jelszóval jelentkezhetsz be. Innen módosíthatod a partner kategóriáját és láthatóságát, törölhetsz partnert, szerkesztheted a kategóriákat, áttekintheted a hibás feldolgozásokat és a lejárt meghívókat, illetve kérhetsz újraszinkronizálást.

Egygépes futtatásnál az adminfelületen indított szinkronkérést a bot a helyi adatbázis-beállításból veszi át. Külön gépes Bridge-telepítésnél a kérés hitelesített Render Bridge-feladatként kerül sorba, és a helyi bot a következő lekérdezéskor átveszi.

### Üzenetek feldolgozása

- Induláskor a bot a `PARTNER_CHANNEL_IDS` minden csatornájának teljes előzményét végigolvassa, időrendben.
- Új üzeneteket és szerkesztéseket élőben követ; az egyedi és tömeges törlési Gateway-eseményeket is feldolgozza.
- A webes hirdetés eltávolításáról nem a Groq AI dönt: a bot közvetlenül a Discord API-val ellenőrzi a forrásüzenet meglétét. Ha a bot nem futott egy hirdetés törlésekor, indulás után és ezt követően hatóránként ellenőrzi az adatbázisban nyilvántartott forrásüzeneteket. A rendszer csak a Discord által egyértelműen nem található üzenet forráskapcsolatát törli; hozzáférési, hálózati vagy rate-limit hiba esetén megtartja a bizonytalan rekordot és később újra próbálkozik.
- A teljes `/partner szinkron` a csatornaelőzmények feldolgozása közben szintén összeveti a korábban ismert hirdetéseket a ténylegesen megtalált üzenetekkel. A törlés csak a teljes előzmény sikeres beolvasása után történik, így egy megszakadt vagy jogosultság nélküli olvasás nem okozhat tömeges téves törlést.
- Egy partner csak akkor kerül le a weboldalról, ha az összes hozzá tartozó Discord-hirdetés eltűnt. Ha másik figyelt csatornában vagy üzenetben még van aktív forrása, a partner megmarad. Ha a törlés éppen AI-feldolgozás közben érkezik, a törlési esemény a folyamat végén is érvényesül, ezért egy későn visszaérkező AI-válasz nem hozhatja vissza a törölt kártyát.
- Külön gépes Render Bridge esetén a törölt állapot is átkerül a Render adatbázisába; a webes kézi elrejtés nem tarthat életben olyan kártyát, amelynek az utolsó Discord-forrása törlődött.
- A szöveg mellett az embed címét, leírását, mezőit és láblécét is feldolgozza.
- A Groq AI egy üzenetből akár több partnert is kinyerhet; a JSON-választ validálja és szükség esetén újrakéri.
- A meghívólinkeket reguláris kifejezés keresi ki, majd a nyilvános Discord Invite API ellenőrzi őket. A lekérdezések között alapértelmezés szerint legalább 1,25 másodperc telik el; 429 esetén a resolver a teljes `Retry-After` időt tiszteletben tartja, és globális várakozást alkalmaz. A sikeres eredmény 15 percig, a nem található meghívó 5 percig gyorsítótárazódik.
- A szerverazonosító vagy a meghívókód alapján deduplikál. Egy partner több forrásüzenethez is kapcsolódhat.
- A taglétszám és online létszám frissítése hetente történik.
- Törölt forrásüzenet esetén a partner csak akkor kerül le a nyilvános listáról, ha nincs másik forrásüzenete.

A `source_message_id` nem egyedi oszlop, mert egyetlen üzenet több külön partnerhirdetést is tartalmazhat. A forráskapcsolatokat a `partner_sources` kapcsolótábla kezeli, a `processed_messages.message_id` pedig egyedi. A botnak minden figyelt hirdetési csatornában `View Channel` és `Read Message History` jogosultság szükséges a törölt hirdetések biztonságos felismeréséhez.

A bot egyszerre legfeljebb egy Groq-hívást futtat, tokenenkénti gördülő 60 másodperces keretet követ, és két kérés között legalább 30 másodpercet vár. A Discord meghívók lekérdezési ütemét a `DISCORD_INVITE_MIN_INTERVAL_SECONDS` változó szabályozza; alapértéke 1.25 másodperc. A `#kitpvp`, `#kingdoms`, `#smp`, `#minigames`, `#oneblock`, `#skypvp`, `#duels` és `#egyeb` csatornáknál a csatorna adja az első kategóriát; a hirdetés szövegéből további játékmódok is hozzáadhatók. A `#partnerek` általános csatorna AI-besorolást használ. Ha az AI 429-et vagy más átmeneti hibát ad, a bot a megtalált összes Discord-meghívót helyi kategorizálással menti, és későbbi AI-újrapróbálásra sorolja. Egy kihagyott vagy az AI által nem visszaadott meghívót külön tartalék feldolgozás ment, így az üzenet nem vész el pusztán a kvótakorlát miatt.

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
| Rossz kategóriába kerül a partner | Ellenőrizd a `JÁTÉKMÓD` mezőt és a `PARTNER_CHANNEL_CATEGORY_MAP` értékét. A `JÁTÉKMÓD` mező az elsődleges; az AI önálló kategóriatalálata nem kerül automatikusan a partnerhez. Futtasd a `/partner szinkron` parancsot a korábbi hirdetések újraosztályozásához. |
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

## 11. Weboldali útvonalak és kezelőfelület

- `/` és `/partnerek` – teljes partnerkatalógus, kereséssel, rendezéssel és kategóriákkal.
- `/bemutatkozas` – a MCSERVER NETWORK┃HU bemutatkozó oldala.
- `/jatekmodok` – játékmódválasztó.
- `/kitpvp`, `/kingdoms`, `/smp`, `/minigames`, `/oneblock`, `/skypvp`, `/duels`, `/egyeb` – a kiválasztott kategória szűrt szerverlistája.
- `/admin` – adminisztrációs konzol.
- `/health` – buildazonosító, adatbázis-statisztika és bot–web kapcsolat állapota.

A weboldal jelenlegi témája a sötét eszpresszóbarna, bronz és réz Minecraft-voxel látvány. A Pixelify Sans a címsorokat, az Inter a hosszabb szövegeket, a Roboto Mono a számokat jeleníti meg, így a statisztikák továbbra is jól olvashatók.

## 12. Külön gépen futó Discord-bot és Render weboldal

A bot maradhat a saját gépeden, a weboldal pedig Renderen. A két rész a `BOT_BRIDGE_URL` és `BOT_BRIDGE_TOKEN` beállítással, hitelesített HTTPS-kapcsolaton kommunikál. Nem szükséges nyilvános portot nyitni az otthoni gépen.

A Render Web Service környezeti változói:

```env
RUN_DISCORD_BOT=false
DATABASE_PATH=/var/data/partners.db
BOT_BRIDGE_TOKEN=AZ_ERŐS_KÖZÖS_KULCS
ADMIN_PASSWORD=EGYEDI_ERŐS_JELSZÓ
```

A helyi bot `.env` fájljában:

```env
BOT_BRIDGE_URL=https://A-RENDER-SZOLGALTATASOD.onrender.com
BOT_BRIDGE_TOKEN=AZ_UGYANAZ_AZ_ERŐS_KÖZÖS_KULCS
BOT_BRIDGE_INTERVAL=15
DISCORD_INVITE_MIN_INTERVAL_SECONDS=1.25
```

A kulcsot ne tedd GitHubra, ne írd be a frontendkódba, és ne küldd el nyilvános üzenetben. A Render és a bot közötti kulcsnak karakterre pontosan egyeznie kell.

A helyi gépen a bot önálló indítása:

```bash
./run-bot.sh
```

Render Start Command:

```bash
bash run.sh
```

A Render oldalon a bot állapota az utolsó sikeres heartbeat alapján jelenik meg. Ha a helyi gép leáll vagy elmegy az internet, a bot OFFLINE-ra vált, a weboldal ettől függetlenül elérhető marad, a webes adminfeladatok pedig sorban várakoznak a bot visszatérésére.

## 13. Minőség, biztonság és hibakeresés

- A weboldal HTML- és API-válaszai nem kerülnek gyorsítótárba; a verziózott CSS/JS fájlok hosszú ideig cache-elhetők, mert a lekérdezési verzió minden kiadáskor frissül.
- A statikus fájlokat a FastAPI gzip tömörítéssel szolgálja ki, és a válaszok alapvető böngészővédelmi fejléceket kapnak.
- Az admin API-kérések 15 másodperces időkorlátot használnak. A státuszlekérdezés rejtett böngészőfülön szünetel, és 10 másodpercenként frissül, ha a felület látható.
- A nyilvános partnerlista automatikus frissítése nem dob ismétlődő toast üzeneteket; csak a felhasználó által indított frissítés jelez vissza.
- Az AI-összefoglaló legfeljebb 140 karakteres, és nem találhat ki játékosszámot, Minecraft-verziót, pluginokat, uptime-ot, rangrendszert, gazdaságot, crossplayt vagy más, a hirdetésben nem szereplő funkciót.
- A hirdetésből kiolvasott Minecraft-játékosszám, szerverállapot, Minecraft-verzió, IP/cím, platform és weboldal külön adatmezőként jelenik meg a partnerkártyán; az adatcímkék nem kerülhetnek a leírás mezőbe.
- A kategorizálás az explicit `JÁTÉKMÓD` mezőből és a figyelt Discord-csatorna kategóriájából indul, az AI kategóriája csak kiegészítő javaslat.
- Új adatkinyerési prompt telepítésekor a bot a korábbi forrásüzeneteket egyszer újrafeldolgozásra sorolja, hogy a régi adatlapok is megkapják a strukturált mezőket.
- A Discord taglétszám és online jelenlét csak Discord-adatként jeleníthető meg, nem Minecraft-játékosszámként.

Fejlesztői tesztfüggőségek telepítése és ellenőrzés a projekt gyökeréből:

```bash
python -m pip install -r requirements-dev.txt
python -m compileall -q bot core web tests
node --check web/static/app.js
node --check web/static/admin.js
pytest -q
```
