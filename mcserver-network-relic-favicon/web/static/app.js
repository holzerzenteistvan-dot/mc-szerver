(() => {
  window.__mcPartnerAppStarted = false;
  const BUILD_VERSION = "20261206-v23-authoritative-categories";
  const CATEGORY_ROUTES = {
    kitpvp: "/kitpvp",
    kingdoms: "/kingdoms",
    smp: "/smp",
    minigames: "/minigames",
    oneblock: "/oneblock",
    skypvp: "/skypvp",
    duels: "/duels",
    other: "/egyeb",
  };

  const PAGE_THEMES = {
    home: {
      key: "home", theme: "home", code: "MC / HU", visual: "JÁTÉKMÓD",
      kicker: "MCSERVER NETWORK┃HU / SZERVERKÖZÖSSÉGEK", top: "Magyar Minecraft-szerverek", bottom: "egy helyen.",
      description: "Böngéssz magyar Minecraft-szerverek között. Szűrj játékmód szerint, olvasd el a bemutatkozásokat, majd lépj be a kiválasztott közösség Discordjára.",
      listingKicker: "MCSERVER NETWORK┃HU / SZERVERKERESŐ", listingTitle: "A magyar", listingTail: "közösségek",
      listingDescription: "Szerverek egy helyen, kereshetően és játékmód szerint rendezve.", empty: "Jelenleg nincs megjeleníthető partner.",
    },
    kitpvp: {
      key: "kitpvp", theme: "kitpvp", code: "MC / 001", visual: "JÁTÉKMÓD",
      kicker: "MCSERVER NETWORK┃HU / KITPVP ARÉNA", top: "KitPvP", bottom: "szerverek.",
      description: "KitPvP szervereket keresel? Nézd át a listát, hasonlítsd össze a közösségeket, majd nyisd meg a kiválasztott szerver Discordját.",
      listingKicker: "PARTNEREK / KITPVP", listingTitle: "KitPvP", listingTail: "szerverek",
      listingDescription: "A KitPvP kategóriába sorolt magyar szerverek.", empty: "Most még nincs KitPvP partner a listában.",
    },
    kingdoms: {
      key: "kingdoms", theme: "kingdoms", code: "MC / 002", visual: "JÁTÉKMÓD",
      kicker: "MCSERVER NETWORK┃HU / KIRÁLYSÁGOK", top: "Kingdoms", bottom: "szerverek.",
      description: "Kingdoms szervereket keresel? Itt találod a kategóriába sorolt magyar közösségeket és a hozzájuk tartozó Discord-meghívókat.",
      listingKicker: "PARTNEREK / KINGDOMS", listingTitle: "Kingdoms", listingTail: "birodalmak", listingDescription: "Kingdoms szerverek és a hozzájuk tartozó közösségek.", empty: "Most még nincs Kingdoms partner a listában.",
    },
    smp: {
      key: "smp", theme: "smp", code: "MC / 003", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / SMP KÖZÖSSÉGEK",
      top: "SMP", bottom: "szerverek.", description: "SMP szerverek, ahol a túlélés és a közös építkezés áll a középpontban. Nézd meg a közösségek saját bemutatkozását.",
      listingKicker: "PARTNEREK / SMP", listingTitle: "SMP", listingTail: "közösségek", listingDescription: "SMP szerverek, túlélővilágok és közös építkezés.", empty: "Most még nincs SMP partner a listában.",
    },
    minigames: {
      key: "minigames", theme: "minigames", code: "MC / 004", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / MINIGAMES",
      top: "Minigames", bottom: "szerverek.", description: "Minigames közösségeket gyűjtöttünk ide. Válassz szervert, és a részletekért nyisd meg a hozzá tartozó Discordot.",
      listingKicker: "PARTNEREK / MINIGAMES", listingTitle: "Minigames", listingTail: "szerverek", listingDescription: "Minigames szerverek és többféle játéklehetőség.", empty: "Most még nincs Minigames partner a listában.",
    },
    oneblock: {
      key: "oneblock", theme: "oneblock", code: "MC / 005", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / ONEBLOCK",
      top: "OneBlock", bottom: "szerverek.", description: "OneBlock szerverek egy helyen. Nézd meg, mely közösségek tartoznak ehhez a játékmódhoz.",
      listingKicker: "PARTNEREK / ONEBLOCK", listingTitle: "OneBlock", listingTail: "világok", listingDescription: "OneBlock szerverek, egyetlen blokkból induló fejlődéssel.", empty: "Most még nincs OneBlock partner a listában.",
    },
    skypvp: {
      key: "skypvp", theme: "skypvp", code: "MC / 006", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / SKY PVP",
      top: "SkyPvP", bottom: "szerverek.", description: "SkyPvP közösségeket keresel? Böngészd át a magyar szervereket, és csatlakozz a kiválasztott Discordhoz.",
      listingKicker: "PARTNEREK / SKY PVP", listingTitle: "SkyPvP", listingTail: "szerverek", listingDescription: "SkyPvP szerverek a kategóriába sorolt közösségektől.", empty: "Most még nincs SkyPvP partner a listában.",
    },
    duels: {
      key: "duels", theme: "duels", code: "MC / 007", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / PÁRBAJ ARÉNA",
      top: "Duels", bottom: "szerverek.", description: "Duels szerverek és párbajközösségek. A listában megtalálod a bemutatkozásokat és az elérhető meghívókat.",
      listingKicker: "PARTNEREK / DUELS", listingTitle: "Duels", listingTail: "arénák", listingDescription: "Duels szerverek és párbajra épülő játékmódok.", empty: "Most még nincs Duels partner a listában.",
    },
    other: {
      key: "other", theme: "other", code: "MC / 008", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / TOVÁBBI VILÁGOK",
      top: "Egyéb", bottom: "szerverek.", description: "Ebbe a kategóriába azok a közösségek kerülnek, amelyek más játékmódhoz nem sorolhatók egyértelműen.",
      listingKicker: "PARTNEREK / EGYÉB JÁTÉKMÓDOK", listingTitle: "Egyéb", listingTail: "közösségek", listingDescription: "Azok a közösségek, amelyek másik kategóriába nem illenek.", empty: "Most még nincs további partner a listában.",
    },
    all: {
      key: "all", theme: "all", code: "MC / 000", visual: "JÁTÉKMÓD", kicker: "MCSERVER NETWORK┃HU / SZERVERLISTA",
      top: "Összes", bottom: "partner szerver.", description: "A teljes partnerlista. Keress név vagy leírás alapján, rendezd a találatokat, és szűkíts játékmód szerint.",
      listingKicker: "MCSERVER NETWORK┃HU / ÖSSZES SZERVER", listingTitle: "Összes", listingTail: "partner", listingDescription: "Minden közösség egy helyen, kategóriák szerint rendezve.", empty: "Még nincs megjeleníthető partner.",
    },
  };

  const bootstrapElement = document.getElementById("initial-page-data");
  let bootstrap = {};
  try { bootstrap = bootstrapElement ? JSON.parse(bootstrapElement.textContent || "{}") : {}; } catch (error) { console.error("Szerveroldali kezdőadat hibás JSON:", error); }
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  const pathSlug = path === "/" || path === "/partnerek" ? "all" : path === "/bemutatkozas" ? "home" : path === "/egyeb" ? "other" : path.slice(1);
  const slug = document.body.dataset.page || bootstrap.page || pathSlug;
  const page = PAGE_THEMES[slug] || PAGE_THEMES.home;
  const CAT_COLORS = { kitpvp: "#c08b5e", kingdoms: "#b98257", smp: "#cb9b6b", minigames: "#a97950", oneblock: "#d0a779", skypvp: "#b18a67", duels: "#bd8055", other: "#9c704d" };
  const DEFAULT_CATEGORIES = [
    { key: "kitpvp", name: "KitPvP", emoji: "", color: CAT_COLORS.kitpvp, count: 0 },
    { key: "kingdoms", name: "Kingdoms", emoji: "", color: CAT_COLORS.kingdoms, count: 0 },
    { key: "smp", name: "SMP", emoji: "", color: CAT_COLORS.smp, count: 0 },
    { key: "minigames", name: "Minigames", emoji: "", color: CAT_COLORS.minigames, count: 0 },
    { key: "oneblock", name: "OneBlock", emoji: "", color: CAT_COLORS.oneblock, count: 0 },
    { key: "skypvp", name: "SkyPvP", emoji: "", color: CAT_COLORS.skypvp, count: 0 },
    { key: "duels", name: "Duels", emoji: "", color: CAT_COLORS.duels, count: 0 },
    { key: "other", name: "Egyéb", emoji: "", color: CAT_COLORS.other, count: 0 },
  ];
  const state = {
    partners: Array.isArray(bootstrap.partners) ? bootstrap.partners : [],
    categories: Array.isArray(bootstrap.categories) && bootstrap.categories.length ? bootstrap.categories : DEFAULT_CATEGORIES.map((item) => ({ ...item })),
    query: "", sort: "newest", loading: false, requestInFlight: false,
  };

  const $ = (id) => document.getElementById(id);
  const contentArea = $("content-area");
  const searchInput = $("search-input");
  const sortSelect = $("sort-select");
  const statusMessage = $("status-message");

  function node(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  function partnerCategories(partner) {
    const known = new Set(state.categories.map((item) => item.key));
    const values = Array.isArray(partner.categories) ? partner.categories : [partner.category];
    const unique = [...new Set(values.map((value) => String(value || "").trim().toLowerCase()))]
      .filter((key) => key && known.has(key));
    return unique.length ? unique : [known.has(partner.category) ? partner.category : "other"];
  }

  function visiblePartnerTags(partner) {
    const categoryNames = new Set([
      "kitpvp", "opkitpvp", "pvp", "kingdom", "kingdoms", "kiralysag", "faction", "factions",
      "smp", "survival", "tulelo", "vanilla", "minigame", "minigames", "bedwars", "skywars",
      "oneblock", "skyblock", "skypvp", "duel", "duels", "practice", "1v1", "other", "egyeb",
    ]);
    const generic = new Set([
      "minecraft", "szerver", "server", "community", "kozosseg", "kozossegi", "event", "events",
      "esemeny", "esemenyek", "online", "active", "aktiv", "network", "discord", "plugin", "plugins",
      "pluginos", "partner",
    ]);
    const normalize = (value) => String(value || "").toLocaleLowerCase("hu")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "");
    const categories = new Set(partnerCategories(partner).map(normalize));
    partnerCategories(partner).forEach((key) => categories.add(normalize(categoryFor(key).name)));
    return [...new Set((Array.isArray(partner.tags) ? partner.tags : [])
      .map((tag) => String(tag || "").trim())
      .filter((tag) => {
        const key = normalize(tag);
        return key && !generic.has(key) && !categoryNames.has(key) && !categories.has(key);
      }))].slice(0, 3);
  }

  function categoryFor(key) {
    const found = state.categories.find((category) => category.key === key) || { key, name: key, emoji: "", color: "#cfb594" };
    return { ...found, color: CAT_COLORS[key] || found.color };
  }

  function safeInviteUrl(value) {
    if (typeof value !== "string") return null;
    try {
      const url = new URL(value);
      if (url.protocol !== "https:" || !["discord.gg", "www.discord.gg", "discord.com", "www.discord.com"].includes(url.hostname.toLowerCase())) return null;
      if (!/^\/(?:invite\/)?[A-Za-z0-9-]+\/?$/.test(url.pathname)) return null;
      return url.href;
    } catch (_error) { return null; }
  }

  function safeWebsiteUrl(value) {
    try {
      const url = new URL(String(value || ""));
      return url.protocol === "https:" ? url.href : "";
    } catch (_) {
      return "";
    }
  }

  function cleanCardDescription(value) {
    const text = String(value || "").replace(/\s+/g, " ").trim();
    if (!text) return "";
    const metadataLabels = /támogatott\s+verzió|szerver\s+ip|ip[-\s]?címe|szerver\s+állapota?|játékosok?(?:\s+száma)?|játékmód|supported\s+version|server\s+status|players?\s+online/giu;
    const matches = text.match(metadataLabels) || [];
    if (matches.length >= 2 || (matches.length >= 1 && text.split(/\s+/).length <= 8)) return "";
    if (text.length > 320 && matches.length) return "";
    return text.slice(0, 320);
  }

  function addServerFact(container, label, value, kind = "") {
    const clean = String(value || "").trim();
    if (!clean) return;
    const row = node("div", `server-fact${kind ? ` server-fact--${kind}` : ""}`);
    row.append(node("span", "server-fact-label", label));
    const valueClass = kind === "status" ? `server-fact-value server-fact-value--${statusClass(clean)}` : "server-fact-value";
    row.append(node("strong", valueClass, clean));
    container.append(row);
  }

  function statusClass(value) {
    const normalized = String(value || "").toLocaleLowerCase("hu");
    if (normalized.includes("karbantart") || normalized.includes("maintenance")) return "maintenance";
    if (normalized.includes("offline") || normalized.includes("zárva") || normalized.includes("zarva")) return "offline";
    if (normalized.includes("online") || normalized.includes("nyitva")) return "online";
    return "neutral";
  }

  function safeIconUrl(value) {
    if (typeof value !== "string") return null;
    try {
      const url = new URL(value);
      return url.protocol === "https:" && url.hostname === "cdn.discordapp.com" && url.pathname.startsWith("/icons/") ? url.href : null;
    } catch (_error) { return null; }
  }

  function showToast(message) {
    statusMessage.textContent = message;
    statusMessage.hidden = false;
    window.clearTimeout(showToast.timeout);
    showToast.timeout = window.setTimeout(() => { statusMessage.hidden = true; }, 2800);
  }

  async function fetchJson(url, timeoutMs = 18000) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error(`${url} | HTTP ${response.status}`);
      return await response.json();
    } catch (error) {
      if (error.name === "AbortError") throw new Error(`${url} | a kérés időtúllépés miatt leállt (${timeoutMs / 1000} mp).`);
      throw error;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function setupPage() {
    const isHome = page.key === "home";
    document.body.dataset.page = page.key;
    $("home-landing").hidden = !isHome;
    $("hero-section").hidden = isHome;
    document.querySelector(".metrics-strip").hidden = isHome;
    document.querySelector(".mode-explorer").hidden = isHome;
    $("servers").hidden = isHome;
    document.querySelector(".network-cta").hidden = isHome;
    const hero = $("hero-section");
    hero.dataset.theme = page.theme;
    $("hero-kicker").textContent = page.kicker;
    const title = $("hero-title");
    title.replaceChildren(document.createTextNode(page.top));
    title.append(document.createElement("br"));
    const accent = node("em", "", page.bottom);
    title.append(accent);
    $("hero-description").textContent = page.description;
    $("visual-label-text").textContent = page.visual;
    $("hero-page-code").textContent = page.code;
    if ($("scene-category-label")) $("scene-category-label").textContent = page.listingTitle + " · " + page.listingTail;
    if ($("hero-bottom-code")) $("hero-bottom-code").textContent = page.code;
    $("listing-kicker").textContent = page.listingKicker;
    $("listing-title").replaceChildren(document.createTextNode(page.listingTitle + " "));
    $("listing-title").append(node("span", "", page.listingTail));
    $("listing-description").textContent = page.listingDescription;
    document.title = page.key === "home"
      ? "MCSERVER NETWORK┃HU | Magyar Minecraft-szerverek"
      : `${page.listingTitle} ${page.listingTail} | MCSERVER NETWORK┃HU`;
    document.querySelector('meta[name="description"]').setAttribute("content", page.description);
    document.querySelector('meta[property="og:title"]').setAttribute("content", document.title);
    document.querySelector('meta[property="og:description"]').setAttribute("content", page.description);
    document.querySelectorAll("[data-nav]").forEach((link) => {
      link.classList.toggle("is-active", link.dataset.nav === page.key);
    });
    document.querySelectorAll(".ribbon-link").forEach((link) => {
      link.classList.toggle("is-current", link.getAttribute("href") === window.location.pathname);
    });
    if (page.key === "all") $("hero-primary-action").setAttribute("href", "#servers");
    $("year-now").textContent = String(new Date().getFullYear());
  }

  function visiblePartners() {
    const needle = state.query.trim().toLocaleLowerCase("hu");
    const selected = state.partners.filter((partner) => {
      if (!needle) return true;
      return [
        partner.name, partner.description, partner.minecraft_version, partner.minecraft_players,
        partner.server_status, partner.server_address, partner.platform,
        ...(partner.tags || []), ...partnerCategories(partner).map((key) => categoryFor(key).name),
      ].filter(Boolean).join(" ").toLocaleLowerCase("hu").includes(needle);
    });
    if (state.sort === "name") selected.sort((a, b) => a.name.localeCompare(b.name, "hu"));
    else if (state.sort === "members") selected.sort((a, b) => (b.member_count || 0) - (a.member_count || 0));
    else selected.sort((a, b) => String(b.created_at || "").localeCompare(String(a.created_at || "")));
    return selected;
  }

  function createPartnerCard(partner) {
    const card = node("article", "server-card");
    card.dataset.cat = partnerCategories(partner)[0] || "other";
    card.style.setProperty("--card-order", String(Math.max(0, state.partners.indexOf(partner))));

    const top = node("div", "server-card-top");
    const logo = node("div", "server-logo");
    const iconUrl = safeIconUrl(partner.icon_url);
    if (iconUrl) {
      const image = node("img");
      image.src = iconUrl;
      image.alt = `${partner.name || "Szerver"} Discord-ikonja`;
      image.loading = "lazy";
      image.referrerPolicy = "no-referrer";
      image.addEventListener("error", () => {
        logo.replaceChildren(node("span", "", (partner.name || "?").slice(0, 1).toLocaleUpperCase("hu")));
      }, { once: true });
      logo.append(image);
    } else {
      logo.append(node("span", "", (partner.name || "?").slice(0, 1).toLocaleUpperCase("hu")));
    }

    const nameGroup = node("div", "server-name-group");
    nameGroup.append(node("h3", "server-name", partner.name || "Ismeretlen közösség"));
    nameGroup.append(node("span", "server-type", "KÖZÖSSÉGI ADATLAP"));
    top.append(logo, nameGroup);
    const partnerMark = node("span", "server-mark", "");
    partnerMark.title = "Partnerközösség";
    partnerMark.setAttribute("aria-label", "Partnerközösség");
    top.append(partnerMark);
    card.append(top);

    const description = cleanCardDescription(partner.description);
    if (description) card.append(node("p", "server-description", description));

    const facts = node("div", "server-facts");
    addServerFact(facts, "Minecraft-játékosok", partner.minecraft_players, "players");
    addServerFact(facts, "Szerver állapota", partner.server_status, "status");
    addServerFact(facts, "Minecraft-verzió", partner.minecraft_version, "version");
    addServerFact(facts, "Platform", partner.platform, "platform");
    addServerFact(facts, "Szervercím", partner.server_address, "address");
    const website = safeWebsiteUrl(partner.website_url);
    if (website) {
      const row = node("div", "server-fact server-fact--website");
      row.append(node("span", "server-fact-label", "Weboldal"));
      const link = node("a", "server-fact-value server-fact-link", "Megnyitás ↗");
      link.href = website;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      row.append(link);
      facts.append(row);
    }
    if (facts.childElementCount) card.append(facts);
    card.setAttribute("data-reveal", "up");
    card.setAttribute("aria-label", `${partner.name || "Minecraft közösség"} partneradatlap`);

    const categories = node("div", "server-categories");
    const categoryKeys = partnerCategories(partner);
    if (categoryKeys.length) categories.append(node("span", "server-categories-label", "Játékmód"));
    categoryKeys.forEach((key) => {
      const category = categoryFor(key);
      categories.append(node("span", "server-category-tag", category.name));
    });
    if (categories.childElementCount) card.append(categories);

    const tags = node("div", "server-keywords");
    visiblePartnerTags(partner).forEach((tag) => {
      const cleanTag = String(tag || "").trim();
      if (cleanTag) tags.append(node("span", "server-keyword", cleanTag));
    });
    if (tags.childElementCount) card.append(tags);

    if (partner.status === "expired_link") {
      card.append(node("div", "server-warning", "A Discord-meghívó jelenleg nem érvényes."));
    }

    const footer = node("div", "server-card-footer");
    const metrics = node("div", "player-metrics");
    const discordMembers = node("span", "discord-members");
    discordMembers.title = "A Discord által közölt, hozzávetőleges taglétszám.";
    discordMembers.append(document.createTextNode("Discord-tagok "));
    discordMembers.append(node("strong", "", formatNumber(partner.member_count)));
    const online = node("span", "online-count");
    online.title = "A Discord által közölt, hozzávetőleges online jelenléti adat.";
    online.append(node("i", "online-indicator"));
    online.append(document.createTextNode(`${formatNumber(partner.online_count)} online a Discordon`));
    metrics.append(discordMembers, online);
    footer.append(metrics);

    const invite = safeInviteUrl(partner.invite_url);
    if (invite) {
      const join = node("a", "join-server-button", "Megnézem a Discordot");
      join.href = invite;
      join.target = "_blank";
      join.rel = "noopener noreferrer";
      join.append(node("span", "", "↗"));
      join.setAttribute("aria-label", `${partner.name || "A közösség"} Discord-szerverének megnyitása`);
      footer.append(join);
    } else {
      footer.append(node("span", "invite-unavailable", "Meghívó nem elérhető"));
    }
    card.append(footer);
    return card;
  }

  function formatNumber(value) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "nincs adat";
    return new Intl.NumberFormat("hu-HU", { maximumFractionDigits: 0 }).format(Number(value));
  }

  function renderHomeSpotlights() {
    const grid = $("home-spotlight-grid");
    if (!grid) return;
    grid.replaceChildren();
    const newest = visiblePartners().slice(0, 3);
    if (!newest.length) {
      grid.append(node("div", "spotlight-placeholder", "Jelenleg nincs megjeleníthető partnerközösség."));
      return;
    }
    newest.forEach((partner) => grid.append(createPartnerCard(partner)));
  }

  function renderPartners() {
    contentArea.replaceChildren();
    const partners = visiblePartners();
    $("result-count").textContent = `${formatNumber(partners.length)} ${partners.length === 1 ? "partner szerver" : "partner szerver"}`;
    if (!partners.length) {
      const empty = node("div", "empty-directory");
      empty.append(node("h3", "", page.empty));
      empty.append(node("p", "", state.query ? "Próbálj más keresőkifejezést vagy töröld a szűrőt." : "Amint új partnerhirdetés érkezik, itt fog megjelenni."));
      contentArea.append(empty);
      return;
    }

    if (page.key === "all") {
      const visibleIds = new Set(partners.map((partner) => partner.id));
      state.categories.forEach((category) => {
        const group = partners.filter((partner) => partnerCategories(partner).includes(category.key));
        if (!group.length) return;
        const section = node("section", "directory-category-group");
        section.dataset.cat = category.key;
        const heading = node("div", "directory-category-heading");
        const badge = node("span", "category-heading-emoji", (category.name || "?").slice(0, 1).toLocaleUpperCase("hu"));
        badge.style.setProperty("--category-color", category.color || "#8993a4");
        const titleWrap = node("div", "");
        titleWrap.append(node("h3", "", category.name));
        titleWrap.append(node("p", "", `${group.length} megjelenés ebben a kategóriában`));
        heading.append(badge, titleWrap);
        section.append(heading);
        const grid = node("div", "partner-grid");
        group.forEach((partner) => grid.append(createPartnerCard(partner)));
        section.append(grid);
        contentArea.append(section);
      });
      // Keep any partner with an unrecognized category visible instead of silently omitting it.
      const knownKeys = new Set(state.categories.map((category) => category.key));
      const unmatched = partners.filter((partner) => !partnerCategories(partner).some((key) => knownKeys.has(key)));
      if (unmatched.length) {
        const grid = node("div", "partner-grid");
        unmatched.forEach((partner) => grid.append(createPartnerCard(partner)));
        contentArea.append(grid);
      }
      if (!visibleIds.size) contentArea.append(node("p", "empty-directory", page.empty));
    } else {
      const grid = node("div", "partner-grid");
      partners.forEach((partner) => grid.append(createPartnerCard(partner)));
      contentArea.append(grid);
    }
  }

  function renderModeCounts() {
    state.categories.forEach((category) => {
      const route = CATEGORY_ROUTES[category.key] || "/egyeb";
      const links = document.querySelectorAll(`.mode-card[href="${route}"]`);
      links.forEach((link) => {
        const count = node("span", "mode-count", `${formatNumber(category.count || 0)} szerver`);
        const existing = link.querySelector(".mode-count");
        if (existing) existing.replaceWith(count);
        else link.querySelector(".mode-arrow")?.before(count);
      });
    });
  }

  async function loadData({ silent = false, notify = false } = {}) {
    if (state.requestInFlight) return false;
    state.requestInFlight = true;
    state.loading = true;
    if (!silent && !state.partners.length && page.key !== "home" && !bootstrapElement) {
      contentArea.setAttribute("aria-busy", "true");
      contentArea.replaceChildren(node("div", "skeleton-card"), node("div", "skeleton-card"), node("div", "skeleton-card"));
      $("result-count").textContent = "Partnerek betöltése…";
    }

    try {
      const params = new URLSearchParams({ sort: state.sort });
      if (page.key !== "all" && page.key !== "home") params.set("category", page.key);

      // Render server cards as soon as the essential partner endpoint responds.
      // A slow statistics or site-config request must never keep the page skeleton visible.
      const partnerData = await fetchJson(`/api/partners?${params}`, 9000);
      state.partners = Array.isArray(partnerData) ? partnerData : [];
      if (!state.categories.length) state.categories = DEFAULT_CATEGORIES.map((item) => ({ ...item }));
      if (page.key !== "home") renderPartners();
      else renderHomeSpotlights();
      contentArea.setAttribute("aria-busy", "false");

      const [categoryResult, statsResult, siteResult] = await Promise.allSettled([
        fetchJson("/api/categories", 5000),
        fetchJson("/api/stats", 5000),
        fetchJson("/api/site", 5000),
      ]);
      const categoryData = categoryResult.status === "fulfilled" && Array.isArray(categoryResult.value)
        ? categoryResult.value : DEFAULT_CATEGORIES.map((item) => ({ ...item }));
      const stats = statsResult.status === "fulfilled"
        ? statsResult.value : { total: state.partners.length, categories: categoryData };
      const site = siteResult.status === "fulfilled" ? siteResult.value : {};

      state.categories = categoryData;
      const communityName = site.community_name || "MCSERVER NETWORK┃HU";
      $("brand-title").textContent = communityName;
      $("footer-community-name").textContent = communityName;
      $("metric-total").textContent = formatNumber(page.key === "all" ? stats.total : state.partners.length);
      $("metric-categories").textContent = String(state.categories.length).padStart(2, "0");
      if ($("home-total-partners")) $("home-total-partners").textContent = formatNumber(stats.total);
      if ($("home-total-categories")) $("home-total-categories").textContent = String(state.categories.length).padStart(2, "0");
      document.querySelector('meta[property="og:site_name"]').setAttribute("content", communityName);
      renderModeCounts();
      if (page.key !== "home") renderPartners();
      else renderHomeSpotlights();

      const auxiliaryFailed = [categoryResult, statsResult, siteResult].some((item) => item.status !== "fulfilled");
      if (auxiliaryFailed && notify) showToast("A szerverlista betöltődött, de egy kiegészítő adat most nem érhető el.");
      else if (notify && !auxiliaryFailed) showToast("A partnerlista frissült.");
      return true;
    } catch (error) {
      contentArea.setAttribute("aria-busy", "false");
      if (state.partners.length) {
        if (notify) showToast("A frissítés nem sikerült, a korábbi adatok láthatók.");
        return false;
      }
      const panel = node("div", "empty-directory error-directory");
      panel.append(node("div", "empty-glyph", "!"));
      panel.append(node("h3", "", "Nem sikerült betölteni a szervereket"));
      panel.append(node("p", "", error.message || "Ellenőrizd a kapcsolatot, majd próbáld újra."));
      const retry = node("button", "button button-primary", "Újrapróbálás");
      retry.type = "button";
      retry.addEventListener("click", () => loadData());
      panel.append(retry);
      contentArea.replaceChildren(panel);
      $("result-count").textContent = "A partnerlista nem érhető el";
    } finally {
      state.loading = false;
      state.requestInFlight = false;
      window.__mcPartnerAppReady = true;
    }
  }

  searchInput.addEventListener("input", () => { state.query = searchInput.value; if (page.key !== "home") renderPartners(); });
  sortSelect.addEventListener("change", () => { state.sort = sortSelect.value; if (page.key !== "home") loadData(); });
  $("refresh-button").addEventListener("click", () => loadData({ silent: true, notify: true }));
  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
      if (page.key !== "home") { event.preventDefault(); searchInput.focus(); }
    }
  });

  try {
    setupPage();
    window.__mcPartnerAppStarted = true;
    if (page.key !== "home") {
      if (state.partners.length || bootstrapElement) renderPartners();
      contentArea.setAttribute("aria-busy", "false");
    } else {
      renderHomeSpotlights();
    }
    if (bootstrap.stats) {
      $("metric-total").textContent = formatNumber(page.key === "all" ? bootstrap.stats.total : state.partners.length);
      $("metric-categories").textContent = String(state.categories.length).padStart(2, "0");
      if ($("home-total-partners")) $("home-total-partners").textContent = formatNumber(bootstrap.stats.total);
      if ($("home-total-categories")) $("home-total-categories").textContent = String(state.categories.length).padStart(2, "0");
      renderModeCounts();
    }
    window.__mcPartnerAppReady = Boolean(bootstrapElement);
    loadData();
    window.setInterval(() => {
      if (!document.hidden) loadData({ silent: true });
    }, 60_000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) loadData({ silent: true });
    });
  } catch (error) {
    console.error("MCSERVER frontend inicializálási hiba:", error);
    contentArea.setAttribute("aria-busy", "false");
    contentArea.replaceChildren();
    const panel = node("div", "empty-directory error-directory");
    panel.append(node("div", "empty-glyph", "!"));
    panel.append(node("h3", "", "Nem sikerült elindítani a megjelenítőt"));
    panel.append(node("p", "", String(error && error.message ? error.message : error)));
    contentArea.append(panel);
    $("result-count").textContent = "Megjelenítési hiba";
    window.__mcPartnerAppStarted = true;
    window.__mcPartnerAppReady = false;
  }
})();
