(() => {
  const $ = (id) => document.getElementById(id);
  const loginScreen = $("login-screen");
  const app = $("admin-app");
  const loginForm = $("login-form");
  const loginMessage = $("login-message");
  const partnerBody = $("partner-table-body");
  const categoryEditor = $("category-editor");
  const failedList = $("failed-list");
  const expiredList = $("expired-list");
  const pendingAiList = $("pending-ai-list");
  const state = { categories: [], partners: [], issues: { failed: [], pending_ai: [], expired: [] }, stats: null, section: "dashboard" };
  const SECTION_NAMES = { dashboard: "Áttekintés", partners: "Partnerek", categories: "Kategóriák", issues: "Hibaközpont", settings: "Beállítások" };

  function element(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  async function api(path, options = {}) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch(`/api/admin/${path}`, {
        credentials: "same-origin",
        cache: "no-store",
        signal: controller.signal,
        ...options,
        headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...(options.headers || {}) },
      });
      let payload = {};
      try { payload = await response.json(); } catch (_error) { payload = {}; }
      if (!response.ok) throw new Error(payload.detail || `A művelet nem sikerült (${response.status}).`);
      return payload;
    } catch (error) {
      if (error && error.name === "AbortError") throw new Error("A kérés 15 másodperc után időtúllépés miatt leállt.");
      throw error;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  async function publicJson(path, timeoutMs = 15000) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(path, {
        credentials: "same-origin",
        cache: "no-store",
        signal: controller.signal,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || `A lekérés nem sikerült (${response.status}).`);
      return payload;
    } catch (error) {
      if (error && error.name === "AbortError") throw new Error("Az adatlekérés időtúllépés miatt leállt.");
      throw error;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function setMessage(id, message, error = false) {
    const target = $(id);
    if (!target) return;
    target.textContent = message;
    target.classList.toggle("error", error);
  }

  function formatNumber(value) {
    return new Intl.NumberFormat("hu-HU").format(Number(value || 0));
  }

  function categoryFor(key) {
    return state.categories.find((category) => category.key === key) || { key, name: key, emoji: "✧", color: "#8993a4" };
  }

  function partnerCategories(partner) {
    if (Array.isArray(partner.categories) && partner.categories.length) return partner.categories;
    return partner.category ? [partner.category] : ["other"];
  }

  function statusInfo(status, linkStatus) {
    if (status === "hidden") return ["Rejtett", "status-pill hidden-status"];
    if (status === "deleted") return ["Törölt", "status-pill deleted-status"];
    if (status === "expired_link" || linkStatus === "expired") return ["Lejárt link", "status-pill expired-status"];
    return ["Aktív", "status-pill"];
  }

  function showSection(section, updateHash = true) {
    if (!SECTION_NAMES[section]) section = "dashboard";
    state.section = section;
    document.querySelectorAll("[data-panel]").forEach((panel) => panel.classList.toggle("is-active", panel.dataset.panel === section));
    document.querySelectorAll("[data-section]").forEach((button) => button.classList.toggle("is-active", button.dataset.section === section));
    $("breadcrumb-current").textContent = SECTION_NAMES[section];
    if (updateHash && location.hash !== `#${section}`) history.replaceState(null, "", `#${section}`);
  }

  function renderStats() {
    const stats = state.stats || { total: 0, expired: 0, failed_messages: 0, categories: [] };
    const values = [stats.total, state.categories.length, stats.expired, stats.failed_messages];
    const captions = ["Nyilvános szerverek", "Beállított játékmódok", "Ellenőrzést igényel", "Ellenőrzendő üzenetek"];
    const cards = $("admin-stat-grid");
    cards.replaceChildren();
    ["ÖSSZES PARTNER", "KATEGÓRIÁK", "LEJÁRT LINK", "FELDOLGOZÁSI HIBÁK"].forEach((label, index) => {
      const card = element("div", "admin-stat-card");
      card.append(element("span", "admin-stat-label", label));
      card.append(element("strong", "admin-stat-value", formatNumber(values[index])));
      card.append(element("span", "admin-stat-foot", captions[index]));
      cards.append(card);
    });

    const bars = $("admin-category-bars");
    bars.replaceChildren();
    const max = Math.max(1, ...state.categories.map((category) => Number(category.count || 0)));
    state.categories.forEach((category) => {
      const row = element("div", "admin-category-bar");
      row.append(element("span", "admin-category-name", `${category.emoji} ${category.name}`));
      const track = element("div", "admin-category-track");
      const fill = element("div", "admin-category-fill");
      fill.style.width = `${Math.max(2, (Number(category.count || 0) / max) * 100)}%`;
      fill.style.setProperty("--bar-color", category.color || "#e8ad45");
      track.append(fill);
      row.append(track, element("span", "admin-category-value", formatNumber(category.count)));
      bars.append(row);
    });
    if (!state.categories.length) bars.append(element("div", "admin-empty", "Nincsenek kategóriák."));
  }

  function makeCategoryChecks(partner) {
    const container = element("div", "admin-category-checks");
    const selected = new Set(partnerCategories(partner));
    state.categories.forEach((category) => {
      const label = element("label", "admin-category-check");
      const input = element("input");
      input.type = "checkbox";
      input.value = category.key;
      input.checked = selected.has(category.key);
      input.setAttribute("aria-label", `${category.name} kategória`);
      label.append(input, document.createTextNode(`${category.emoji} ${category.name}`));
      container.append(label);
    });
    return container;
  }

  function renderPartners() {
    partnerBody.replaceChildren();
    const query = $("partner-search").value.trim().toLocaleLowerCase("hu");
    const statusFilter = $("partner-status-filter").value;
    const filtered = state.partners.filter((partner) => {
      if (statusFilter !== "all" && partner.status !== statusFilter) return false;
      return !query || [partner.name, partner.description, ...(partner.tags || [])].join(" ").toLocaleLowerCase("hu").includes(query);
    });
    if (!filtered.length) {
      const row = element("tr");
      const cell = element("td", "admin-empty", "Nincs a szűrésnek megfelelő partner.");
      cell.colSpan = 5;
      row.append(cell);
      partnerBody.append(row);
      return;
    }

    filtered.forEach((partner) => {
      const row = element("tr");
      const serverCell = element("td");
      const partnerInfo = element("div", "admin-partner-cell");
      const icon = element("div", "admin-partner-icon");
      if (typeof partner.icon_url === "string" && partner.icon_url.startsWith("https://cdn.discordapp.com/icons/")) {
        const image = element("img");
        image.src = partner.icon_url;
        image.alt = "";
        image.loading = "lazy";
        image.addEventListener("error", () => { icon.textContent = (partner.name || "?").slice(0, 1).toUpperCase(); });
        icon.append(image);
      } else icon.textContent = (partner.name || "?").slice(0, 1).toUpperCase();
      const names = element("div");
      names.append(element("strong", "", partner.name || "Ismeretlen szerver"));
      names.append(element("small", "", `ID #${partner.id} · ${formatNumber(partner.member_count)} tag`));
      partnerInfo.append(icon, names);
      serverCell.append(partnerInfo);
      row.append(serverCell);

      const editCell = element("td");
      const fields = element("div");
      fields.style.display = "grid";
      fields.style.gap = "5px";
      const nameInput = element("input", "admin-inline-input");
      nameInput.value = partner.name || "";
      nameInput.maxLength = 100;
      nameInput.setAttribute("aria-label", `${partner.name} szerver neve`);
      const descriptionInput = element("textarea", "admin-inline-input");
      descriptionInput.value = partner.description || "";
      descriptionInput.maxLength = 1200;
      descriptionInput.rows = 2;
      descriptionInput.setAttribute("aria-label", `${partner.name} leírása`);
      fields.append(nameInput, descriptionInput);
      editCell.append(fields);
      row.append(editCell);

      const categoryCell = element("td");
      const categoryChecks = makeCategoryChecks(partner);
      categoryCell.append(categoryChecks);
      row.append(categoryCell);

      const stateCell = element("td");
      const [label, className] = statusInfo(partner.status, partner.link_status);
      stateCell.append(element("span", className, label));
      row.append(stateCell);

      const actionsCell = element("td");
      const actions = element("div", "admin-row-actions");
      if (partner.status !== "deleted") {
        const save = element("button", "admin-button", "Mentés");
        save.type = "button";
        save.addEventListener("click", async () => {
          const selected = Array.from(categoryChecks.querySelectorAll("input:checked")).map((input) => input.value);
          if (!selected.length) { setMessage("partner-message", "Legalább egy kategóriát válassz.", true); return; }
          if (!nameInput.value.trim()) { setMessage("partner-message", "A szerver neve nem lehet üres.", true); return; }
          save.disabled = true;
          try {
            const updated = await api(`partners/${partner.id}`, {
              method: "PATCH",
              body: JSON.stringify({ name: nameInput.value.trim(), description: descriptionInput.value.trim(), categories: selected }),
            });
            Object.assign(partner, updated);
            setMessage("partner-message", `${partner.name} adatai és kategóriái elmentve.`);
            renderPartners();
            renderStats();
          } catch (error) { setMessage("partner-message", error.message, true); }
          finally { save.disabled = false; }
        });
        actions.append(save);
        const toggle = element("button", "admin-button neutral", partner.status === "hidden" ? "Mutat" : "Elrejt");
        toggle.type = "button";
        toggle.addEventListener("click", async () => {
          try {
            const updated = await api(`partners/${partner.id}`, { method: "PATCH", body: JSON.stringify({ status: partner.status === "hidden" ? "active" : "hidden" }) });
            Object.assign(partner, updated);
            renderPartners();
            renderStats();
            setMessage("partner-message", "A szerver láthatósága frissült.");
          } catch (error) { setMessage("partner-message", error.message, true); }
        });
        actions.append(toggle);
        const remove = element("button", "admin-button danger", "Törlés");
        remove.type = "button";
        remove.addEventListener("click", async () => {
          if (!window.confirm(`Biztosan törlöd a(z) ${partner.name} partnert a nyilvános listából?`)) return;
          try {
            await api(`partners/${partner.id}`, { method: "DELETE" });
            partner.status = "deleted";
            renderPartners();
            renderStats();
            setMessage("partner-message", "A partner törölve lett a nyilvános listából.");
          } catch (error) { setMessage("partner-message", error.message, true); }
        });
        actions.append(remove);
      }
      actionsCell.append(actions);
      row.append(actionsCell);
      partnerBody.append(row);
    });
  }

  function renderCategories() {
    categoryEditor.replaceChildren();
    state.categories.forEach((category) => {
      const card = element("div", "admin-category-card");
      const heading = element("div", "admin-category-card-head");
      const label = element("strong", "", `${category.emoji} ${category.name}`);
      const count = element("small", "", `${formatNumber(category.count)} partner`);
      heading.append(label, count);
      card.append(heading);

      const fields = element("div", "admin-fields-row");
      const nameField = element("div", "admin-field");
      nameField.append(element("label", "", "MEGNEVEZÉS"));
      const nameInput = element("input"); nameInput.value = category.name; nameInput.maxLength = 60;
      nameField.append(nameInput);
      const emojiField = element("div", "admin-field");
      emojiField.append(element("label", "", "IKON"));
      const emojiInput = element("input"); emojiInput.value = category.emoji; emojiInput.maxLength = 8;
      emojiField.append(emojiInput);
      const colorField = element("div", "admin-field");
      colorField.append(element("label", "", "SZÍN"));
      const colorInput = element("input"); colorInput.type = "color"; colorInput.value = /^#[0-9a-f]{6}$/i.test(category.color) ? category.color : "#8993a4";
      colorField.append(colorInput);
      fields.append(nameField, emojiField, colorField);
      card.append(fields);
      const actions = element("div", "admin-category-actions");
      const save = element("button", "admin-button", "Mentés");
      save.type = "button";
      save.addEventListener("click", async () => {
        try {
          await api(`categories/${encodeURIComponent(category.key)}`, { method: "PATCH", body: JSON.stringify({ name: nameInput.value, emoji: emojiInput.value, color: colorInput.value }) });
          setMessage("category-message", `${category.key} kategória frissült.`);
          await loadAll();
          showSection("categories", false);
        } catch (error) { setMessage("category-message", error.message, true); }
      });
      const remove = element("button", "admin-button danger", "Törlés");
      remove.type = "button";
      remove.disabled = category.key === "other";
      remove.addEventListener("click", async () => {
        if (!window.confirm(`Biztosan törlöd a(z) ${category.name} kategóriát?`)) return;
        try {
          await api(`categories/${encodeURIComponent(category.key)}`, { method: "DELETE" });
          setMessage("category-message", "A kategória törölve lett.");
          await loadAll();
          showSection("categories", false);
        } catch (error) { setMessage("category-message", error.message, true); }
      });
      actions.append(save, remove);
      card.append(actions);
      categoryEditor.append(card);
    });
    if (!state.categories.length) categoryEditor.append(element("div", "admin-empty", "Nincsenek kategóriák."));
  }

  function renderIssues() {
    failedList.replaceChildren();
    if (!state.issues.failed.length) failedList.append(element("div", "admin-empty", "Nincs feldolgozási hiba."));
    state.issues.failed.forEach((issue) => {
      const card = element("article", "admin-issue");
      card.append(element("strong", "", `Üzenet #${issue.message_id} · csatorna ${issue.channel_id}`));
      card.append(element("p", "", issue.reason || "Ismeretlen feldolgozási hiba"));
      failedList.append(card);
    });
    expiredList.replaceChildren();
    if (!state.issues.expired.length) expiredList.append(element("div", "admin-empty", "Nincs lejárt meghívó."));
    state.issues.expired.forEach((partner) => {
      const card = element("article", "admin-issue");
      card.append(element("strong", "", `${partner.name} · #${partner.id}`));
      card.append(element("p", "", `Kategóriák: ${partnerCategories(partner).map((key) => `${categoryFor(key).emoji} ${categoryFor(key).name}`).join(", ")} · Meghívókód: ${partner.invite_code || "—"}`));
      expiredList.append(card);
    });

    pendingAiList.replaceChildren();
    if (!state.issues.pending_ai.length) pendingAiList.append(element("div", "admin-empty", "Nincs AI-újrapróbálásra váró üzenet."));
    state.issues.pending_ai.forEach((message) => {
      const card = element("article", "admin-issue");
      card.append(element("strong", "", `Üzenet #${message.message_id} · csatorna ${message.channel_id}`));
      card.append(element("p", "", message.reason || "A partner mentve; az AI később újrapróbálja."));
      const retryAt = message.next_retry_at ? new Date(message.next_retry_at).toLocaleString("hu-HU") : "Hamarosan";
      card.append(element("small", "", `${message.attempts || 0} AI-próbálkozás · következő próbálkozás: ${retryAt}`));
      pendingAiList.append(card);
    });
  }

  function renderSyncStatus(sync) {
    const labels = {
      idle: "Nincs folyamatban lévő szinkron",
      queued: "Várakozás a Discord botra / előző feladatra",
      running: "Discord-előzmények feldolgozása folyamatban",
      completed: "A szinkron sikeresen befejeződött",
      completed_with_pending_ai: "A szerverek mentve; néhány AI-elemzés újrapróbálásra vár",
      completed_with_errors: "A szinkron hibákkal fejeződött be",
      failed: "A szinkron hibával leállt",
      interrupted: "A szinkron megszakadt",
    };
    const status = sync.status || "idle";
    const pill = $("sync-status-pill");
    const text = $("sync-status-text");
    const details = $("sync-status-details");
    const fill = $("sync-progress-fill");
    if (!pill || !text || !details || !fill) return;
    pill.textContent = status === "running" ? "FUT" : status === "queued" ? "SORBAN ÁLL" : status === "completed" ? "KÉSZ" : status === "completed_with_pending_ai" ? "MENTVE · AI VÁRÓLISTA" : status === "completed_with_errors" || status === "failed" ? "FIGYELMET IGÉNYEL" : "ÁLLAPOT";
    pill.className = `status-pill ${status === "failed" || status === "completed_with_errors" ? "expired-status" : status === "queued" ? "hidden-status" : ""}`;
    text.textContent = labels[status] || status;
    const scanned = Number(sync.scanned || 0);
    const processed = Number(sync.processed || 0);
    const created = Number(sync.created || 0);
    const failed = Number(sync.failed || 0);
    const pendingAi = Number(sync.pending_ai || sync.deferred || 0);
    fill.style.width = status === "running" ? "100%" : (["completed", "completed_with_errors", "completed_with_pending_ai"].includes(status) ? "100%" : "0%");
    fill.classList.toggle("is-running", status === "running");
    let botState;
    if (sync.bridge_enabled) {
      if (!sync.bridge_transport_online) {
        botState = sync.bridge_last_seen_at
          ? "Botgép: offline · az utolsó életjel lejárt"
          : "Botgép: még nem kapcsolódott a webhez";
      } else if (sync.bridge_discord_connected) {
        const age = Number(sync.bridge_last_seen_seconds_ago);
        const heartbeatAge = Number.isFinite(age) ? ` · életjel ${formatNumber(Math.round(age))} mp` : "";
        botState = `Discord bot: ONLINE${sync.bridge_bot_user ? ` (${sync.bridge_bot_user})` : ""}${heartbeatAge}`;
      } else {
        botState = "Botgép: online · Discord-kapcsolat megszakadt / kapcsolódik";
      }
    } else {
      botState = sync.bot_online
        ? "Discord bot: online"
        : sync.bot_last_heartbeat
          ? "Discord bot: offline vagy nem elérhető"
          : "Discord bot: még nem jelentkezett be";
    }
    const bridgeQueue = sync.bridge_pending_commands ? ` · ${sync.bridge_pending_commands} webes feladat vár a botra` : "";
    const bridgeSystemStatus = $("bridge-system-status");
    if (bridgeSystemStatus) {
      if (sync.bridge_enabled) {
        bridgeSystemStatus.textContent = sync.bridge_transport_online
          ? (sync.bridge_discord_connected ? "Kapcsolat aktív · a helyi bot szinkronizál" : "A botgép elérhető · a Discord-kapcsolat nem aktív")
          : "A helyi bot HTTPS-kapcsolatára vár";
      } else {
        bridgeSystemStatus.textContent = sync.bot_online
          ? "Helyi botkapcsolat aktív"
          : "A bot még nem küldött életjelet";
      }
    }
    const cleanupStatus = $("source-cleanup-status");
    const cleanupAt = sync.source_cleanup_last_at
      ? new Date(sync.source_cleanup_last_at).toLocaleString("hu-HU")
      : "az első teljes ellenőrzésre vár";
    const cleanupRemoved = Number(sync.source_cleanup_last_removed || 0);
    const cleanupChannels = Number(sync.source_cleanup_last_checked_channels || 0);
    const cleanupFailed = Number(sync.source_cleanup_last_failed_channels || 0);
    if (cleanupStatus) {
      cleanupStatus.textContent = sync.source_cleanup_last_at
        ? `${cleanupRemoved} törölt hirdetés eltávolítva · ${cleanupChannels} csatorna ellenőrizve${cleanupFailed ? ` · ${cleanupFailed} csatorna kihagyva` : ""} · ${cleanupAt}`
        : "Az első Discord-ellenőrzés még nem futott le.";
      cleanupStatus.dataset.state = cleanupFailed ? "warning" : (sync.source_cleanup_last_at ? "ready" : "waiting");
    }
    details.textContent = `${botState} · ${scanned} üzenet átvizsgálva · ${processed} feldolgozva · ${created} új partner · ${failed} hiba · ${pendingAi} AI-újrapróbálásra vár${sync.current_channel_id ? ` · Csatorna: ${sync.current_channel_id}` : ""}${bridgeQueue}${sync.message ? ` — ${sync.message}` : ""}`;
  }

  async function loadSyncStatus() {
    try {
      const status = await api("sync-status");
      renderSyncStatus(status);
    } catch (error) {
      const details = $("sync-status-details");
      if (details) details.textContent = `A szinkron állapota most nem kérdezhető le: ${error.message}`;
    }
  }

  async function loadAll() {
    const [categories, partners, issues, settings, stats, sync] = await Promise.all([
      publicJson("/api/categories"),
      api("partners"), api("failed"), api("settings"),
      publicJson("/api/stats"),
      api("sync-status"),
    ]);
    state.categories = categories;
    state.partners = partners;
    state.issues = issues;
    state.stats = stats;
    renderSyncStatus(sync);
    $("show-expired").checked = settings.show_expired_links;
    renderStats();
    renderPartners();
    renderCategories();
    renderIssues();
  }

  async function requestResync(messageId = "resync-message") {
    try {
      await api("resync", { method: "POST" });
      setMessage(messageId, "A kérés rögzítve. A bot átveszi, vagy sorba állítja, ha már fut másik szinkron.");
      await loadSyncStatus();
    } catch (error) { setMessage(messageId, error.message, true); }
  }

  async function enterApp() {
    try {
      await loadAll();
      loginScreen.hidden = true;
      app.hidden = false;
      const requested = location.hash.replace(/^#/, "");
      showSection(SECTION_NAMES[requested] ? requested : "dashboard", false);
    } catch (error) {
      app.hidden = true;
      loginScreen.hidden = false;
      setMessage("login-message", error.message, true);
    }
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    setMessage("login-message", "Belépés ellenőrzése…");
    try {
      const response = await fetch("/api/admin/login", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: $("admin-password").value }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || "Sikertelen belépés.");
      $("admin-password").value = "";
      await enterApp();
    } catch (error) { setMessage("login-message", error.message, true); }
  });

  document.querySelectorAll("[data-section]").forEach((button) => button.addEventListener("click", () => showSection(button.dataset.section)));
  document.querySelectorAll("[data-jump]").forEach((button) => button.addEventListener("click", () => showSection(button.dataset.jump)));
  $("logout-button").addEventListener("click", async () => {
    try { await api("logout", { method: "POST" }); } catch (_error) { /* Session may already have expired. */ }
    app.hidden = true;
    loginScreen.hidden = false;
    setMessage("login-message", "Sikeresen kijelentkeztél.");
  });

  $("dashboard-refresh").addEventListener("click", async () => {
    try { await loadAll(); setMessage("dashboard-message", "Az adatok frissültek."); }
    catch (error) { setMessage("dashboard-message", error.message, true); }
  });
  $("partners-reload").addEventListener("click", async () => {
    try { await loadAll(); setMessage("partner-message", "A partnerlista frissült."); }
    catch (error) { setMessage("partner-message", error.message, true); }
  });
  $("issues-reload").addEventListener("click", async () => {
    try { await loadAll(); showSection("issues", false); }
    catch (error) { setMessage("category-message", error.message, true); }
  });
  $("partner-search").addEventListener("input", renderPartners);
  $("partner-status-filter").addEventListener("change", renderPartners);
  $("quick-resync").addEventListener("click", () => requestResync("dashboard-message"));
  $("settings-resync").addEventListener("click", () => requestResync("resync-message"));
  $("show-expired").addEventListener("change", async (event) => {
    try {
      await api("settings", { method: "PATCH", body: JSON.stringify({ show_expired_links: event.target.checked }) });
      setMessage("settings-message", "A lejárt meghívók megjelenítési beállítása elmentve.");
      await loadAll();
      showSection("settings", false);
    } catch (error) { setMessage("settings-message", error.message, true); }
  });

  $("category-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      key: $("category-key").value.trim().toLowerCase(),
      name: $("category-name").value.trim(),
      emoji: $("category-emoji").value.trim() || "📁",
      color: $("category-color").value,
      sort_order: 100,
    };
    try {
      await api("categories", { method: "POST", body: JSON.stringify(payload) });
      event.target.reset();
      $("category-emoji").value = "📁";
      $("category-color").value = "#8993a4";
      setMessage("category-message", "Az új kategória létrejött.");
      await loadAll();
      showSection("categories", false);
    } catch (error) { setMessage("category-message", error.message, true); }
  });

  window.addEventListener("hashchange", () => {
    const requested = location.hash.replace(/^#/, "");
    if (SECTION_NAMES[requested]) showSection(requested, false);
  });
  enterApp();
  let statusRefreshInFlight = false;
  const refreshAdminStatus = async () => {
    if (document.hidden || app.hidden || statusRefreshInFlight) return;
    statusRefreshInFlight = true;
    try { await loadSyncStatus(); } finally { statusRefreshInFlight = false; }
  };
  window.setInterval(refreshAdminStatus, 10000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) refreshAdminStatus();
  });
})();
