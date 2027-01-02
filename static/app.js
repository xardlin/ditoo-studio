const $ = (id) => document.getElementById(id);

let previewFrames = [];
let previewDelay = 200;
let previewIdx = 0;
let previewTimer = null;
let previewSig = "";
let themesCache = [];

function toast(msg, ms = 2200) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, ms);
}

function sentOk(res, failMsg) {
  if (res && res.sent === false) {
    toast(failMsg || (lastBleStatus?.state === "connected" ? "Ошибка команды" : "Не подключено"));
    return false;
  }
  return true;
}

function drawMatrix(canvas, colors) {
  if (!canvas || !colors || colors.length < 256) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const cell = w / 16;
  const pad = Math.max(0.5, cell * 0.09);
  ctx.fillStyle = "#08060d";
  ctx.fillRect(0, 0, w, w);
  for (let i = 0; i < 256; i++) {
    const x = (i % 16) * cell;
    const y = Math.floor(i / 16) * cell;
    ctx.fillStyle = colors[i] || "#000";
    ctx.fillRect(x + pad, y + pad, cell - pad * 2, cell - pad * 2);
  }
}

function setPreview(frames, delayMs, precomputedSig = null) {
  previewFrames = frames || [];
  previewSig = precomputedSig !== null ? precomputedSig : JSON.stringify(previewFrames);
  previewDelay = Math.max(80, delayMs || 200);
  previewIdx = 0;
  clearInterval(previewTimer);
  previewTimer = null;
  if (previewFrames.length === 0) return;
  if (!document.hidden) drawMatrix($("previewCanvas"), previewFrames[0]);
  if (previewFrames.length > 1) {
    previewTimer = setInterval(() => {
      if (document.hidden) return;
      previewIdx = (previewIdx + 1) % previewFrames.length;
      drawMatrix($("previewCanvas"), previewFrames[previewIdx]);
    }, previewDelay);
  }
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && previewFrames.length > 0) {
    drawMatrix($("previewCanvas"), previewFrames[previewIdx % previewFrames.length]);
  }
});

const CSRF = document.querySelector('meta[name="ditoo-csrf"]')?.content || "";

async function api(url, opts = {}) {
  const baseHeaders = opts.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  if (CSRF) baseHeaders["X-Ditoo-Token"] = CSRF;
  const res = await fetch(url, {
    ...opts,
    headers: { ...baseHeaders, ...(opts.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

let currentCat = "all";
let themeQuery = "";
let favoriteThemes = new Set();
let favoriteSig = "";
let activeThemeId = "";
let lastActiveSig = "";

function describeActiveState(s) {
  const mode = s.active_mode || "";
  const id = s.active_id || "";
  if (mode === "theme") {
    const t = themesCache.find((item) => item.id === id);
    return t ? `${t.emoji} ${t.title}` : (id ? `Тема: ${id}` : "Живая тема");
  }
  if (mode === "theme_mix") return "🔀 Микс живых тем";
  if (mode === "favorites_mix") return "★ Микс избранного";
  if (mode === "now_playing") return "🎵 Сейчас играет";
  if (mode === "weather") return "🌤️ Сцена по погоде";
  if (mode === "playlist") return "▶ Плейлист";
  if (mode === "clock") return "🕰️ Часы";
  if (mode === "native_clock") return "🕰️ Встроенные часы";
  if (mode === "scoreboard") return id ? `🏆 Табло ${id}` : "🏆 Табло";
  if (mode === "text") return "✍️ Бегущая строка";
  if (mode === "media") return "🖼️ Свой GIF";
  if (mode === "paint") return "🎨 Мой рисунок";
  if (mode === "cloud") return "☁️ Родные гифки";
  if (mode === "custom_channel") return "🖼️ Мои слоты";
  if (mode === "slot") return id ? `💾 Слот памяти ${Number(id) + 1}` : "💾 Слот памяти";
  if (mode === "vj") return "🎬 VJ-эффект";
  if (mode === "off") return "🌙 Экран выкл";
  if (mode === "keep") return "Готово";
  return id || "Готово";
}

function syncScreenOffBtn(isOff) {
  const btn = $("screenOffBtn");
  if (!btn) return;
  btn.textContent = isOff ? "☀️ Экран вкл" : "🌙 Экран выкл";
  btn.classList.toggle("btn-accent", Boolean(isOff));
  btn.classList.toggle("btn-ghost", !isOff);
  btn.setAttribute("aria-pressed", String(Boolean(isOff)));
}

function syncThemeActiveCards() {
  document.querySelectorAll("#themesGrid .theme-card").forEach((el) => {
    el.classList.toggle("active", Boolean(activeThemeId) && el.dataset.id === activeThemeId);
  });
}

function updateFavButtonState(btn, theme) {
  const isFav = favoriteThemes.has(theme.id);
  btn.classList.toggle("is-fav", isFav);
  btn.textContent = isFav ? "★" : "☆";
  btn.setAttribute("aria-pressed", String(isFav));
  btn.setAttribute("aria-label", isFav ? `Убрать «${theme.title}» из избранного` : `Добавить «${theme.title}» в избранное`);
  btn.title = isFav ? "Убрать из избранного" : "В избранное";
}

function syncThemeFavoriteButtons() {
  document.querySelectorAll("#themesGrid .theme-fav-btn").forEach((btn) => {
    const t = themesCache.find((item) => item.id === btn.dataset.id);
    if (t) updateFavButtonState(btn, t);
  });
}

async function applyTheme(t) {
  try {
    const res = await api("/api/theme", { method: "POST", body: JSON.stringify({ id: t.id }) });
    if (!sentOk(res)) return;
    activeThemeId = t.id;
    lastActiveSig = `theme:${t.id}`;
    syncThemeActiveCards();
    $("activeLabel").textContent = `${t.emoji} ${t.title}`;
    setPreview(t.preview, t.delay_ms);
    toast(`Тема: ${t.title}`);
    refreshStatus();
  } catch (e) { toast(e.message); }
}

async function toggleThemeFavorite(t, btn) {
  btn.disabled = true;
  try {
    const res = await api("/api/themes/favorite", { method: "POST", body: JSON.stringify({ id: t.id }) });
    const favs = Array.isArray(res.favorites) ? res.favorites : [];
    favoriteThemes = new Set(favs);
    favoriteSig = [...favoriteThemes].sort().join(",");
    const nowFav = favoriteThemes.has(t.id);
    toast(nowFav ? `★ В избранном: ${t.title}` : `Убрано из избранного: ${t.title}`);
    if (currentCat === "fav") {
      renderThemesGrid();
    } else {
      updateFavButtonState(btn, t);
    }
  } catch (e) {
    toast(e.message);
  } finally {
    btn.disabled = false;
  }
}

function renderThemesGrid() {
  const grid = $("themesGrid");
  grid.replaceChildren();
  const q = themeQuery.trim().toLowerCase();
  const list = themesCache.filter((t) => {
    const catOk = currentCat === "all"
      ? true
      : currentCat === "fav"
        ? favoriteThemes.has(t.id)
        : t.category === currentCat;
    if (!catOk) return false;
    if (!q) return true;
    const hay = `${t.title || ""} ${t.id || ""} ${t.category || ""} ${t.emoji || ""}`.toLowerCase();
    return hay.includes(q);
  });
  const total = themesCache.length;
  const filtered = currentCat !== "all" || q.length > 0;
  if ($("themeCount")) $("themeCount").textContent = filtered ? `${list.length} / ${total}` : String(total);
  if (list.length === 0) {
    const empty = document.createElement("div");
    empty.className = "themes-empty";
    empty.textContent = currentCat === "fav" && !q
      ? "В избранном пока пусто — нажмите ☆ на любой теме"
      : "Темы не найдены — попробуйте другой запрос";
    grid.appendChild(empty);
    return;
  }
  for (const t of list) {
    const card = document.createElement("div");
    card.className = "theme-card";
    card.dataset.id = t.id;
    card.classList.toggle("active", Boolean(activeThemeId) && t.id === activeThemeId);

    const applyBtn = document.createElement("button");
    applyBtn.type = "button";
    applyBtn.className = "theme-apply";
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    drawMatrix(cv, t.thumb);
    const label = document.createElement("span");
    label.textContent = `${t.emoji} ${t.title}`;
    applyBtn.append(cv, label);
    applyBtn.onclick = () => applyTheme(t);

    const favBtn = document.createElement("button");
    favBtn.type = "button";
    favBtn.className = "theme-fav-btn";
    favBtn.dataset.id = t.id;
    updateFavButtonState(favBtn, t);
    favBtn.onclick = (e) => {
      e.stopPropagation();
      toggleThemeFavorite(t, favBtn);
    };

    card.append(applyBtn, favBtn);
    grid.appendChild(card);
  }
}

async function loadThemes() {
  const data = await api("/api/themes");
  themesCache = data.themes || [];
  renderThemesGrid();
  populateThemeSelects();
  renderOnboardingThemes();
}

let savedDiscoverMap = new Map();

async function loadMedia() {
  const data = await api("/api/media");
  const grid = $("mediaGrid");
  const items = data.items || [];
  savedDiscoverMap = new Map();
  for (const item of items) {
    if (item.source_key) savedDiscoverMap.set(String(item.source_key), String(item.id));
  }
  grid.replaceChildren();
  for (const item of items) {
    const card = document.createElement("div");
    card.className = "media-card";
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    drawMatrix(cv, item.thumb);
    const name = document.createElement("div");
    name.className = "media-name";
    name.textContent = `${item.name} (${item.frame_count}к)`;
    const actions = document.createElement("div");
    actions.className = "media-actions";

    const play = document.createElement("button");
    play.type = "button";
    play.className = "btn btn-soft";
    play.textContent = "▶";
    play.title = "Показать";
    play.setAttribute("aria-label", `Показать ${item.name}`);
    play.onclick = async () => {
      try {
        const res = await api(`/api/media/${item.id}/play`, { method: "POST" });
        if (!sentOk(res, "Не удалось показать GIF")) return;
        toast(`Показываю: ${item.name}`);
        refreshStatus();
      } catch (e) {
        toast(e.message || "Не удалось показать GIF");
      }
    };

    const pl = document.createElement("button");
    pl.type = "button";
    pl.className = item.in_playlist ? "btn btn-accent" : "btn btn-ghost";
    pl.textContent = item.in_playlist ? "★" : "☆";
    pl.title = item.in_playlist ? "Убрать из плейлиста" : "В плейлист";
    pl.setAttribute("aria-label", item.in_playlist ? `Убрать ${item.name} из плейлиста` : `Добавить ${item.name} в плейлист`);
    pl.onclick = async () => {
      try {
        await api(`/api/media/${item.id}/playlist`, { method: "POST", body: JSON.stringify({ in_playlist: !item.in_playlist }) });
        await loadMedia();
      } catch (e) {
        toast(e.message || "Не удалось обновить плейлист");
      }
    };

    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn btn-danger";
    del.textContent = "🗑";
    del.title = "Удалить";
    del.setAttribute("aria-label", `Удалить ${item.name}`);
    del.onclick = async () => {
      del.disabled = true;
      try {
        await api(`/api/media/${item.id}`, { method: "DELETE" });
        toast(`Удалено: ${item.name}`);
        await loadMedia();
        await refreshStatus();
      } catch (e) {
        toast(e.message || "Не удалось удалить GIF");
        del.disabled = false;
      }
    };

    actions.append(play, pl, del);
    card.append(cv, name, actions);
    grid.appendChild(card);
  }
  syncDiscoverSavedButtons();
  syncSurpriseBarAfterMediaLoad(items);
}

let initializedSettings = false;
let onboardingChecked = false;
let lastBleStatus = null;
const pendingSceneThemes = {};
const SLOT_LABELS = { morning: "Утро", day: "День", evening: "Вечер", night: "Ночь" };
const SCENE_SLOTS = ["morning", "day", "evening", "night"];

let statusReqSeq = 0;

async function refreshStatus() {
  const reqId = ++statusReqSeq;
  try {
    const st = await api("/api/status");
    if (reqId !== statusReqSeq) return;
    const pill = $("connPill");
    const ble = st.ble || {};
    lastBleStatus = ble;
    syncOnboardingBle();
    pill.className = "pill " + (ble.state === "connected" ? "pill-ok" : ble.state === "error" ? "pill-err" : "pill-wait");
    pill.title = ble.message || ble.device_name || "";
    $("connText").textContent = ble.state === "connected"
      ? `${ble.device_name || "DitooPro-Light"} (${ble.firmware ? "FW " + ble.firmware : "BLE"})`
      : (ble.message || "Не подключено");

    const w = st.weather || {};
    $("weatherBadge").textContent = w.ok && w.temp_c !== null
      ? `${w.city}: ${Math.round(w.temp_c)}°C, ${w.description}`
      : `${w.city || "Город"}: ${w.description || "нет данных"}`;

    if (st.preview && st.preview.length > 0) {
      const sig = JSON.stringify(st.preview);
      if (sig !== previewSig) setPreview(st.preview, st.preview_delay_ms, sig);
    }

    const s = st.settings || {};
    if (st.version) $("verBadge").textContent = `v${st.version}`;
    if ($("autostartToggle") && typeof st.autostart === "boolean") $("autostartToggle").checked = st.autostart;
    if (!initializedSettings) {
      $("brightnessRange").value = st.effective_brightness || s.brightness || 70;
      $("brightnessVal").textContent = `${$("brightnessRange").value}%`;
      if ($("volumeRange")) {
        $("volumeRange").value = s.volume ?? 8;
        if ($("volumeVal")) $("volumeVal").textContent = String($("volumeRange").value);
      }
      $("autoBright").checked = !!s.auto_brightness;
      $("dayBr").value = s.day_brightness ?? 75;
      $("eveBr").value = s.evening_brightness ?? 40;
      $("nightBr").value = s.night_brightness ?? 15;
      $("cityInput").value = s.city || "Петрозаводск";
      $("plInterval").value = s.playlist_interval_sec ?? 45;
      applyInitialNewSettings(s, st);
      initializedSettings = true;
    }

    syncTimeSlotUI(st.time_slot);
    syncNowPlayingUI(st.now_playing);
    syncNotificationsUI(st.notifications);
    syncSpecialTodayUI(st.special_today);
    if (!onboardingChecked && typeof s.onboarding_done === "boolean") {
      onboardingChecked = true;
      if (s.onboarding_done === false) openOnboardingWizard(1);
    }

    syncScreenOffBtn(s.active_mode === "off");
    activeThemeId = s.active_mode === "theme" ? (s.active_id || "") : "";
    const nextActiveSig = `${s.active_mode || ""}:${s.active_id || ""}`;
    const labelEl = $("activeLabel");
    if (labelEl && (labelEl.textContent === "Подключение…" || nextActiveSig !== lastActiveSig)) {
      lastActiveSig = nextActiveSig;
      labelEl.textContent = describeActiveState(s);
    }
    if (Array.isArray(s.favorite_themes)) {
      const nextSig = [...new Set(s.favorite_themes)].sort().join(",");
      if (nextSig !== favoriteSig) {
        favoriteSig = nextSig;
        favoriteThemes = new Set(s.favorite_themes);
        if (currentCat === "fav") {
          renderThemesGrid();
        } else {
          syncThemeFavoriteButtons();
        }
      }
    }
    syncThemeActiveCards();
  } catch (e) {
    if (reqId !== statusReqSeq) return;
    $("connPill").className = "pill pill-err";
    $("connText").textContent = "Сервер недоступен";
  }
}

function clampHour(val, fallback) {
  const n = Math.round(Number(val));
  if (!Number.isFinite(n)) return fallback;
  return Math.min(23, Math.max(0, n));
}

async function saveSettings() {
  try {
    const payload = {
      city: $("cityInput").value.trim() || "Петрозаводск",
      auto_brightness: $("autoBright").checked,
      day_brightness: Number($("dayBr").value),
      evening_brightness: Number($("eveBr").value),
      night_brightness: Number($("nightBr").value),
      playlist_interval_sec: Number($("plInterval").value),
      auto_scenes: Boolean($("autoScenesToggle")?.checked),
      morning_start: clampHour($("morningStart")?.value, 7),
      day_start: clampHour($("dayStart")?.value, 10),
      evening_start: clampHour($("eveningStart")?.value, 19),
      night_start: clampHour($("nightStart")?.value, 23),
      morning_mode: $("morningMode")?.value || "clock",
      day_mode: $("dayMode")?.value || "favorites_mix",
      evening_mode: $("eveningMode")?.value || "theme",
      night_mode: $("nightMode")?.value || "off",
      morning_theme_id: $("morningTheme")?.value || pendingSceneThemes.morning || "sakura",
      day_theme_id: $("dayTheme")?.value || pendingSceneThemes.day || "cat",
      evening_theme_id: $("eveningTheme")?.value || pendingSceneThemes.evening || "fireplace",
      night_theme_id: $("nightTheme")?.value || pendingSceneThemes.night || "starry",
      special_dates_enabled: Boolean($("specialDatesToggle")?.checked),
    };
    await api("/api/settings", { method: "POST", body: JSON.stringify(payload) });
    toast("Настройки сохранены");
    refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось сохранить настройки");
  }
}

async function uploadFile(file, opts = {}) {
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("play", opts.play === false ? "0" : "1");
  if (opts.speed !== undefined) fd.append("speed", String(opts.speed));
  if (opts.bg) fd.append("bg", String(opts.bg));
  if (opts.fit) fd.append("fit", String(opts.fit));
  if (opts.dither !== undefined) fd.append("dither", opts.dither ? "1" : "0");
  toast("Конвертирую в 16×16…");
  const res = await api("/api/media", { method: "POST", body: fd });
  toast(opts.play === false ? `Сохранено: ${res.item.name}` : `Загружено: ${res.item.name}`);
  await loadMedia();
  refreshStatus();
  return res;
}

function wireEvents() {
  let brTimer = null;
  $("brightnessRange").oninput = () => {
    const v = Number($("brightnessRange").value);
    $("brightnessVal").textContent = `${v}%`;
    clearTimeout(brTimer);
    brTimer = setTimeout(() => api("/api/controls", { method: "POST", body: JSON.stringify({ action: "brightness", value: v }) }).catch((e) => toast(e.message || "Ошибка яркости")), 140);
  };
  ["autoBright", "dayBr", "eveBr", "nightBr", "plInterval"].forEach((id) => {
    $(id).onchange = saveSettings;
  });
  $("saveCityBtn").onclick = saveSettings;
  $("sendTextBtn").onclick = async () => {
    const text = $("marqueeText").value.trim();
    if (!text) return toast("Введите текст");
    try {
      const res = await api("/api/text", { method: "POST", body: JSON.stringify({ text, color: $("marqueeColor").value }) });
      if (!sentOk(res, "Не удалось отправить текст")) return;
      $("activeLabel").textContent = `✍️ ${text}`;
      toast("Бегущая строка отправлена");
      refreshStatus();
    } catch (e) { toast(e.message || "Не удалось отправить текст"); }
  };
  $("nightlightBtn").onclick = async () => {
    try {
      const res = await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "nightlight", color: $("nightColor").value, brightness: Number($("brightnessRange").value) }) });
      if (sentOk(res, "Не удалось включить ночник")) toast("Включён ночник");
    } catch (e) { toast(e.message || "Не удалось включить ночник"); }
  };
  $("weatherSceneBtn").onclick = async () => {
    try {
      const res = await api("/api/weather", { method: "POST" });
      if (!sentOk(res, "Не удалось включить сцену по погоде")) return;
      $("activeLabel").textContent = "🌤️ Сцена по погоде";
      toast("Включена сцена по погоде");
      refreshStatus();
    } catch (e) { toast(e.message || "Не удалось включить сцену по погоде"); }
  };
  $("themeMixBtn").onclick = async () => {
    try {
      const res = await api("/api/themes/mix", { method: "POST" });
      if (!sentOk(res, "Не удалось запустить микс тем")) return;
      $("activeLabel").textContent = "🔀 Микс живых тем";
      toast("Микс всех живых тем запущен!");
      refreshStatus();
    } catch (e) { toast(e.message || "Не удалось запустить микс тем"); }
  };
  const themeSearch = $("themeSearch");
  if (themeSearch) {
    themeSearch.oninput = () => {
      themeQuery = themeSearch.value;
      renderThemesGrid();
    };
  }
  const randomBtn = $("randomThemeBtn");
  if (randomBtn) {
    randomBtn.onclick = () => {
      if (!themesCache.length) return toast("Темы ещё не загружены");
      const pool = themesCache.length > 1
        ? themesCache.filter((t) => t.id !== activeThemeId)
        : themesCache;
      const pick = pool[Math.floor(Math.random() * pool.length)];
      if (pick) applyTheme(pick);
    };
  }
  document.querySelectorAll("#themeTabs .tab-btn").forEach((btn) => {
    btn.onclick = () => {
      currentCat = btn.dataset.cat;
      document.querySelectorAll("#themeTabs .tab-btn").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      renderThemesGrid();
    };
  });
  $("startPlaylistBtn").onclick = async () => {
    try {
      await saveSettings();
      const res = await api("/api/playlist/start", { method: "POST" });
      if (!sentOk(res, "Не удалось запустить плейлист")) return;
      $("activeLabel").textContent = "▶ Плейлист";
      toast("Плейлист запущен");
      refreshStatus();
    } catch (e) { toast(e.message || "Не удалось запустить плейлист"); }
  };
  document.querySelectorAll("[data-action]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const action = btn.dataset.action;
        const res = await api("/api/controls", { method: "POST", body: JSON.stringify({ action, value: "next" }) });
        if (action === "screen_off") {
          const isOff = Boolean(res && res.screen_off);
          syncScreenOffBtn(isOff);
          if (sentOk(res, "Ошибка команды")) toast(isOff ? "Экран выключен" : "Экран включён");
        } else if (sentOk(res, "Ошибка команды")) {
          toast("Готово");
        }
        refreshStatus();
      } catch (e) { toast(e.message || "Ошибка команды"); }
    };
  });
  document.querySelectorAll("[data-viz]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const res = await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "visualizer", index: Number(btn.dataset.viz) }) });
        if (sentOk(res, "Ошибка эквалайзера")) toast("Эквалайзер включён");
      } catch (e) { toast(e.message || "Ошибка эквалайзера"); }
    };
  });
  document.querySelectorAll("[data-timer]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const m = Number(btn.dataset.timer);
        const res = await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "countdown", minutes: m, on: m > 0 }) });
        if (sentOk(res, "Ошибка таймера")) toast(m > 0 ? `Таймер на ${m} мин` : "Таймер остановлен");
      } catch (e) { toast(e.message || "Ошибка таймера"); }
    };
  });
  document.querySelectorAll("[data-clock]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const style = btn.dataset.clock;
        const res = await api("/api/clock", { method: "POST", body: JSON.stringify({ style, native_index: 0, color: "#ff99cc" }) });
        if (!sentOk(res, "Не удалось включить часы")) return;
        $("activeLabel").textContent = btn.textContent;
        toast(`Часы: ${btn.textContent}`);
        refreshStatus();
      } catch (e) { toast(e.message || "Не удалось включить часы"); }
    };
  });
  const dz = $("dropZone");
  const fileInput = $("fileInput");
  const photoBtn = $("photoPixelBtn");
  if (photoBtn && fileInput) {
    photoBtn.onclick = () => {
      pendingPhotoDither = true;
      fileInput.value = "";
      fileInput.click();
    };
  }
  if (fileInput) {
    fileInput.addEventListener("cancel", () => { pendingPhotoDither = false; });
    fileInput.onchange = (e) => {
      const file = e.target.files?.[0];
      const useDither = pendingPhotoDither;
      pendingPhotoDither = false;
      if (file) openMediaPreview(file, { dither: useDither });
      fileInput.value = "";
    };
  }
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => {
    e.preventDefault();
    dz.classList.remove("drag");
    const file = e.dataTransfer.files?.[0];
    if (file) openMediaPreview(file, { dither: false });
  };
}

async function checkUpdates(force = false) {
  try {
    const info = await api(`/api/update/check${force ? "?force=1" : ""}`);
    if (info.update_available) {
      $("updateBanner").hidden = false;
      $("updateTitle").textContent = `✨ Доступно обновление v${info.latest_version} (сейчас v${info.current_version})`;
      $("updateNotes").textContent = (info.notes || "Улучшения и исправления").slice(0, 260);
      $("updateStatus").textContent = `Есть v${info.latest_version}`;
    } else if (info.ok) {
      $("updateBanner").hidden = true;
      $("updateStatus").textContent = `У вас актуальная версия v${info.current_version}`;
    } else {
      $("updateStatus").textContent = info.error || "Проверка недоступна";
    }
    if (force) toast(info.update_available ? `Найдена v${info.latest_version}!` : (info.ok ? "Обновлений пока нет" : (info.error || "Нет связи с GitHub")));
  } catch (e) {
    $("updateStatus").textContent = "Ошибка проверки";
  }
}

async function applyUpdate() {
  $("applyUpdateBtn").disabled = true;
  $("applyUpdateBtn").textContent = "Обновляю…";
  try {
    const res = await api("/api/update/apply", { method: "POST" });
    const oldInst = res.old_instance_id || "";
    toast("Устанавливаю обновление, перезагрузка через несколько секунд…", 10000);
    let tries = 0;
    const poll = setInterval(async () => {
      tries += 1;
      try {
        const r = await fetch("/api/health", { cache: "no-store" });
        if (r.ok) {
          const data = await r.json();
          if (data.ready && (!oldInst || data.instance_id !== oldInst)) {
            clearInterval(poll);
            location.reload();
          }
        }
      } catch {}
      if (tries > 40) {
        clearInterval(poll);
        $("applyUpdateBtn").disabled = false;
        $("applyUpdateBtn").textContent = "Обновить";
        toast("Не дождался перезапуска — обновите страницу вручную");
      }
    }, 1000);
  } catch (e) {
    toast(e.message);
    $("applyUpdateBtn").disabled = false;
    $("applyUpdateBtn").textContent = "Обновить";
  }
}

async function fetchDiagnostics(download = false) {
  let res;
  try {
    res = await api("/api/diagnostics");
  } catch (e) {
    toast(e.message || "Не удалось получить диагностику");
    return;
  }
  const report = res.report || "";
  if (download) {
    const blob = new Blob([report], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ditoo-diagnostics-v${res.version || "1.0"}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("Отчёт сохранён — отправьте его в @Divolesyabot");
    return;
  }
  try {
    await navigator.clipboard.writeText(report);
    toast("Диагностика скопирована — вставьте в @Divolesyabot");
  } catch {
    toast("Не удалось скопировать — нажмите «Скачать отчёт»");
  }
}

function initHardware() {
  const games = [
    "Pixel Slot", "Pixel Dice", "Magic 8 Box", "Astro Battle", "Flappy Wings",
    "Pixel Snake", "Pixel Race", "Block Eliminator", "PixelFrog", "Gomoku",
    "Pixel Match", "Pixel Crush", "Pixel Fighter", "Pixel Bee", "Pixel Battle",
  ];
  const nc = $("nativeClockSel");
  if (nc) for (let i = 0; i <= 18; i++) nc.add(new Option(`Стиль #${i}`, String(i)));
  const vs = $("vizSel");
  if (vs) for (let i = 0; i <= 11; i++) vs.add(new Option(`Визуал #${i}`, String(i)));
  const vj = $("vjSel");
  if (vj) for (let i = 0; i <= 15; i++) vj.add(new Option(`VJ #${i}`, String(i)));
  const ss = $("sleepSoundSel");
  if (ss) {
    ss.add(new Option("Без звука", "0"));
    for (let i = 1; i <= 24; i++) ss.add(new Option(`Звук сна #${i}`, String(i)));
  }
  const gs = $("gameSel");
  if (gs) games.forEach((g, i) => gs.add(new Option(g, String(i + 1))));

  if ($("urlMediaBtn")) {
    $("urlMediaBtn").onclick = async () => {
      const url = $("urlMediaInput").value.trim();
      if (!url) return toast("Вставьте https:// ссылку");
      toast("Скачиваю и конвертирую…");
      try {
        const res = await api("/api/media/url", { method: "POST", body: JSON.stringify({ url, play: true }) });
        toast(`Добавлено: ${res.item.name}`);
        $("urlMediaInput").value = "";
        await loadMedia();
        refreshStatus();
      } catch (e) { toast(e.message); }
    };
  }
  document.querySelectorAll("[data-slot-show]").forEach((b) => {
    b.onclick = async () => {
      try {
        const res = await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "show", slot: Number(b.dataset.slotShow) }) });
        if (sentOk(res, "Не удалось открыть слот")) toast(`Показан слот ${Number(b.dataset.slotShow) + 1}`);
      } catch (e) { toast(e.message || "Не удалось открыть слот"); }
    };
  });
  document.querySelectorAll("[data-hw]").forEach((b) => {
    b.onclick = async () => {
      const kind = b.dataset.hw;
      try {
        const res = await api("/api/hardware", { method: "POST", body: JSON.stringify({ kind }) });
        if (!sentOk(res)) return;
        $("activeLabel").textContent = b.textContent;
        toast(kind === "cloud_channel" ? "Включены родные гифки колонки (Cloud)" : "Открыты твои слоты (Custom)");
        refreshStatus();
      } catch (e) { toast(e.message); }
    };
  });
  document.querySelectorAll("[data-slot-save]").forEach((b) => {
    b.onclick = async () => {
      const n = Number(b.dataset.slotSave) + 1;
      if (!confirm(`Перезаписать слот памяти ${n} на колонке? Старая гифка в этом слоте заменится.`)) return;
      toast("Сохраняю в память колонки…");
      try {
        const res = await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "save", slot: Number(b.dataset.slotSave) }) });
        if (sentOk(res)) toast(`Сохранено в слот ${n}!`);
      } catch (e) { toast(e.message); }
    };
  });
  const sendHw = (body, okMsg) => api("/api/hardware", { method: "POST", body: JSON.stringify(body) }).then((res) => { if (sentOk(res)) toast(okMsg); }).catch((e) => toast(e.message || "Ошибка команды"));
  if ($("nativeClockBtn")) $("nativeClockBtn").onclick = () => sendHw({ kind: "native_clock", index: Number(nc.value), color: "#ff99cc" }, `Встроенные часы #${nc.value}`);
  if ($("vizBtn")) $("vizBtn").onclick = () => sendHw({ kind: "visualizer", index: Number(vs.value) }, `Эквалайзер #${vs.value}`);
  if ($("vjBtn")) $("vjBtn").onclick = () => sendHw({ kind: "vj", index: Number(vj.value) }, `VJ #${vj.value}`);
  if ($("sleepStartBtn")) $("sleepStartBtn").onclick = () => sendHw({ kind: "sleep_aid", sound_mode: Number(ss.value), minutes: 30, on: true }, "Режим сна включён (30 мин)");
  if ($("sleepStopBtn")) $("sleepStopBtn").onclick = () => sendHw({ kind: "sleep_aid", sound_mode: 0, minutes: 30, on: false }, "Режим сна выключен");
  if ($("gameStartBtn")) $("gameStartBtn").onclick = () => sendHw({ kind: "game", id: Number(gs.value) }, `Игра: ${games[Number(gs.value) - 1]}`);
  if ($("gameExitBtn")) $("gameExitBtn").onclick = () => sendHw({ kind: "game", id: 0 }, "Выход из игры");
}

const DISCOVER_LIMIT = 18;
let discoverSource = "all";
let discoverSort = "popular";
let discoverAnimOnly = true;
let discoverCat = "all";
let discoverCatsSig = "";
let discoverQuery = "";
let discoverTotal = 0;
let discoverLoaded = 0;
let discoverOffline = false;
let discoverReqId = 0;
let discoverDebounce = null;

function discoverPlaceholder(src) {
  if (src === "divoom") return "cat, space, neon, anime, котик, космос…";
  if (src === "lametric") return "cat, game, heart, музыка, котик…";
  return "неон, космос, медуза, лоуфай, аквариум, уют…";
}

function syncDiscoverControls() {
  const showSort = discoverSource === "divoom";
  const showAnim = discoverSource === "pixel-frames" || discoverSource === "lametric";
  const controls = $("discoverControls");
  const sortSel = $("discoverSort");
  const animWrap = $("discoverAnimWrap");
  const animInput = $("discoverAnimOnly");
  const searchInput = $("discoverSearch");
  if (sortSel) {
    sortSel.hidden = !showSort;
    sortSel.value = discoverSort;
  }
  if (animWrap) animWrap.hidden = !showAnim;
  if (animInput) animInput.checked = discoverAnimOnly;
  if (controls) controls.hidden = !(showSort || showAnim);
  if (searchInput) searchInput.placeholder = discoverPlaceholder(discoverSource);
}

function syncDiscoverCatButtons() {
  document.querySelectorAll("#discoverCats .tab-btn").forEach((b) => {
    const active = (b.dataset.dcat || "all") === discoverCat;
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
}

function renderDiscoverCats(categories) {
  const wrap = $("discoverCats");
  if (!wrap || !Array.isArray(categories) || categories.length === 0) return;
  const ids = categories.map((c) => String(c && c.id != null ? c.id : ""));
  const sig = ids.join("|");
  if (!ids.includes(discoverCat)) {
    discoverCat = ids.includes("all") ? "all" : (ids[0] || "all");
  }
  if (sig === discoverCatsSig) {
    syncDiscoverCatButtons();
    return;
  }
  discoverCatsSig = sig;
  wrap.replaceChildren();
  for (const cat of categories) {
    const id = String(cat && cat.id != null ? cat.id : "");
    const chip = document.createElement("button");
    chip.type = "button";
    const active = id === discoverCat;
    chip.className = active ? "tab-btn active" : "tab-btn";
    chip.dataset.dcat = id;
    chip.setAttribute("aria-pressed", String(active));
    chip.textContent = String(cat && cat.label != null ? cat.label : id);
    chip.onclick = () => {
      discoverCat = id;
      syncDiscoverCatButtons();
      loadDiscover({ append: false });
    };
    wrap.appendChild(chip);
  }
}

function safePreviewUrl(url) {
  const raw = String(url || "").trim();
  if (!raw || /^\/[\\/]/.test(raw)) return "";
  if (!/^https?:\/\//i.test(raw) && !raw.startsWith("/")) return "";
  try {
    const parsed = new URL(raw, window.location.origin);
    if (parsed.origin === window.location.origin && (parsed.protocol === "http:" || parsed.protocol === "https:")) {
      return `${parsed.pathname}${parsed.search}${parsed.hash}`;
    }
    if (parsed.protocol === "https:") return parsed.href;
  } catch {}
  return "";
}

function formatDiscoverSource(src) {
  const s = String(src || "").toLowerCase();
  if (s === "divoom" || s.includes("divoom")) {
    return { label: "Divoom 16×16", isPixel: true, cls: "is-divoom" };
  }
  if (s === "lametric" || s.includes("lametric")) {
    return { label: "LaMetric 8×8", isPixel: true, cls: "is-lametric" };
  }
  if (s.includes("noto")) return { label: "Noto", isPixel: false, cls: "" };
  if (s.includes("pixel") || s.includes("moon") || s.includes("github") || s.includes("curated")) {
    return { label: "Pixel", isPixel: true, cls: "is-pixel" };
  }
  return { label: src ? String(src).slice(0, 12) : "GIF", isPixel: false, cls: "" };
}

function renderDiscoverStatus(text, isOffline = false) {
  const el = $("discoverStatus");
  if (!el) return;
  el.replaceChildren();
  const span = document.createElement("span");
  span.textContent = text;
  el.appendChild(span);
  if (isOffline) {
    const badge = document.createElement("span");
    badge.className = "offline-badge";
    badge.textContent = "офлайн-каталог";
    el.appendChild(badge);
  }
}

function setButtonsDisabled(btns, disabled) {
  const list = Array.isArray(btns) ? btns : (btns ? [btns] : []);
  for (const b of list) {
    if (b) b.disabled = disabled;
  }
}

function notifyDiscoverPlayResult(res, savedName) {
  if (res.sent !== false) {
    $("activeLabel").textContent = `✨ ${savedName}`;
    toast(`Показываю: ${savedName}`);
  } else if (res.superseded) {
    toast("Переключено на другую тему");
  } else if (res.ble_connected === false) {
    toast(`Сохранено: ${savedName} (колонка не в сети)`);
  } else {
    toast(`Ошибка отправки «${savedName}» на колонку — попробуйте ещё раз`);
  }
}

async function installDiscoverItem(item, play, btn, siblingBtns) {
  const origText = btn.textContent;
  btn.disabled = true;
  setButtonsDisabled(siblingBtns, true);
  btn.textContent = "…";
  try {
    const res = await api("/api/discover/install", {
      method: "POST",
      body: JSON.stringify({
        url: item.url,
        title: item.title || "GIF",
        source_key: item.id || "",
        divoom_id: item.divoom_id || "",
        play: Boolean(play),
      }),
    });
    const savedName = res.item?.name || item.title || "GIF";
    if (play) {
      notifyDiscoverPlayResult(res, savedName);
    } else {
      toast(`Сохранено в «Свои GIF»: ${savedName}`);
    }
    await loadMedia();
    await refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось загрузить GIF");
  } finally {
    btn.textContent = origText;
    btn.disabled = false;
    setButtonsDisabled(siblingBtns, false);
  }
}
function setDiscoverSecondaryBtn(btn, item, playBtn, tuneBtn) {
  const savedId = savedDiscoverMap.get(String(item.id || ""));
  const label = item.title || "GIF";
  const siblings = [playBtn, tuneBtn];
  if (savedId) {
    btn.className = "btn btn-danger discover-save";
    btn.textContent = "🗑";
    btn.title = "Удалить из «Свои GIF»";
    btn.setAttribute("aria-label", `Удалить ${label} из Свои GIF`);
    btn.onclick = () => deleteDiscoverItem(savedId, item, btn, siblings);
  } else {
    btn.className = "btn btn-soft discover-save";
    btn.textContent = "💾";
    btn.title = "Сохранить в «Свои GIF»";
    btn.setAttribute("aria-label", `Сохранить ${label} в Свои GIF`);
    btn.onclick = () => installDiscoverItem(item, false, btn, siblings);
  }
}

function syncDiscoverSavedButtons() {
  document.querySelectorAll("#discoverGrid .discover-card").forEach((card) => {
    const srcKey = card.dataset.sourceKey || "";
    const saveBtn = card.querySelector(".discover-save");
    const playBtn = card.querySelector(".discover-play");
    const tuneBtn = card.querySelector(".discover-tune");
    if (!srcKey || !saveBtn || !card._discoverItem) return;
    setDiscoverSecondaryBtn(saveBtn, card._discoverItem, playBtn, tuneBtn);
  });
}

async function deleteDiscoverItem(mediaId, item, btn, siblingBtns) {
  const origText = btn.textContent;
  btn.disabled = true;
  setButtonsDisabled(siblingBtns, true);
  btn.textContent = "…";
  try {
    await api(`/api/media/${encodeURIComponent(mediaId)}`, { method: "DELETE" });
    toast(`Удалено из «Свои GIF»: ${item.title || "GIF"}`);
    await loadMedia();
    await refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось удалить GIF");
    btn.textContent = origText;
  } finally {
    btn.disabled = false;
    setButtonsDisabled(siblingBtns, false);
  }
}

function withRetryParam(url, count) {
  if (!url || !url.startsWith("/api/discover/divoom_gif/")) return url;
  try {
    const parsed = new URL(url, window.location.origin);
    parsed.searchParams.set("_r", String(count));
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    const base = url.replace(/([?&])_r=\d+&?/, "$1").replace(/[?&]$/, "");
    return `${base}${base.includes("?") ? "&" : "?"}_r=${count}`;
  }
}

function createDiscoverCard(item) {
  const card = document.createElement("article");
  card.className = "discover-card";
  card.dataset.sourceKey = String(item.id || "");
  card._discoverItem = item;

  const preview = document.createElement("div");
  preview.className = "discover-preview";
  const primaryUrl = safePreviewUrl(item.thumb_url || item.url);
  const fallbackUrl = safePreviewUrl(item.url);
  const srcInfo = formatDiscoverSource(item.source);
  const titleText = item.title || "GIF";

  const fbWrap = document.createElement("div");
  fbWrap.className = "discover-fallback-wrap";
  fbWrap.hidden = true;
  const fb = document.createElement("span");
  fb.className = "discover-fallback";
  fb.setAttribute("aria-hidden", "true");
  fb.textContent = "✨";
  fbWrap.appendChild(fb);
  preview.appendChild(fbWrap);

  if (primaryUrl) {
    let triedFallbackUrl = false;
    let retryCount = 0;
    const img = document.createElement("img");
    if (srcInfo.isPixel) img.className = "is-pixel";
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 72;
    img.height = 72;
    img.referrerPolicy = "no-referrer";
    img.alt = titleText;

    const retryBtn = document.createElement("button");
    retryBtn.type = "button";
    retryBtn.className = "discover-retry-btn";
    retryBtn.textContent = "↻";
    retryBtn.title = "Повторить загрузку";
    retryBtn.setAttribute("aria-label", `Повторить загрузку превью ${titleText}`);
    fbWrap.appendChild(retryBtn);

    const startLoad = (src, forceReload = false) => {
      fbWrap.hidden = true;
      img.hidden = false;
      img.classList.remove("is-loaded");
      preview.classList.add("is-loading");
      if (forceReload && !src.startsWith("/api/discover/divoom_gif/")) {
        img.removeAttribute("src");
        void img.offsetWidth;
      }
      img.src = src;
    };

    img.onload = () => {
      preview.classList.remove("is-loading");
      img.hidden = false;
      img.classList.add("is-loaded");
      fbWrap.hidden = true;
    };
    img.onerror = () => {
      if (!triedFallbackUrl && fallbackUrl && fallbackUrl !== primaryUrl) {
        triedFallbackUrl = true;
        startLoad(fallbackUrl, false);
        return;
      }
      img.hidden = true;
      img.classList.remove("is-loaded");
      preview.classList.remove("is-loading");
      fbWrap.hidden = false;
    };
    retryBtn.onclick = () => {
      retryCount += 1;
      triedFallbackUrl = false;
      startLoad(withRetryParam(primaryUrl, retryCount), true);
    };

    preview.appendChild(img);
    startLoad(primaryUrl, false);
  } else {
    fbWrap.hidden = false;
  }

  const title = document.createElement("div");
  title.className = "discover-title";
  title.textContent = item.title || "GIF";

  const meta = document.createElement("div");
  meta.className = "discover-meta";
  const badge = document.createElement("span");
  badge.className = srcInfo.cls ? `discover-source ${srcInfo.cls}` : "discover-source";
  badge.textContent = srcInfo.label;
  meta.appendChild(badge);
  const likesNum = Number(item.likes || 0);
  if (likesNum > 0) {
    const likes = document.createElement("span");
    likes.className = "discover-likes";
    likes.textContent = `♥ ${likesNum}`;
    likes.setAttribute("aria-label", `Лайков: ${likesNum}`);
    meta.appendChild(likes);
  }

  const actions = document.createElement("div");
  actions.className = "discover-actions";

  const playBtn = document.createElement("button");
  playBtn.type = "button";
  playBtn.className = "btn btn-accent discover-play";
  playBtn.textContent = "▶ Показать";
  playBtn.setAttribute("aria-label", `Показать ${item.title || "GIF"} на колонке`);

  const tuneBtn = document.createElement("button");
  tuneBtn.type = "button";
  tuneBtn.className = "btn btn-soft discover-tune";
  tuneBtn.textContent = "⚙";
  tuneBtn.title = "Настроить 16×16";
  tuneBtn.setAttribute("aria-label", `Настроить ${item.title || "GIF"}`);
  tuneBtn.onclick = () => openDiscoverPreview(item);

  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  setDiscoverSecondaryBtn(saveBtn, item, playBtn, tuneBtn);

  playBtn.onclick = () => installDiscoverItem(item, true, playBtn, [tuneBtn, saveBtn]);

  actions.append(playBtn, tuneBtn, saveBtn);
  card.append(preview, title, meta, actions);
  return card;
}

async function loadDiscover({ append = false } = {}) {
  const grid = $("discoverGrid");
  const moreBtn = $("discoverMoreBtn");
  if (!grid) return;
  const reqId = ++discoverReqId;
  const offset = append ? discoverLoaded : 0;
  if (moreBtn) {
    moreBtn.disabled = true;
    if (!append) moreBtn.hidden = true;
  }
  renderDiscoverStatus(append ? "Подгружаю ещё…" : "Загрузка каталога…", false);
  const supportsAnim = discoverSource === "pixel-frames" || discoverSource === "lametric";
  const params = new URLSearchParams({
    q: discoverQuery.trim(),
    cat: discoverCat,
    source: discoverSource,
    sort: discoverSort,
    animated_only: supportsAnim && discoverAnimOnly ? "1" : "0",
    offset: String(offset),
    limit: String(DISCOVER_LIMIT),
  });
  try {
    const data = await api(`/api/discover?${params.toString()}`);
    if (reqId !== discoverReqId) return;
    if (Array.isArray(data.categories) && data.categories.length > 0) {
      renderDiscoverCats(data.categories);
    }
    const items = Array.isArray(data.items) ? data.items : [];
    discoverTotal = Number(data.total || 0);
    discoverOffline = Boolean(data.offline);
    if (!append) {
      grid.replaceChildren();
      discoverLoaded = 0;
    }
    const baseOffset = typeof data.offset === "number" ? data.offset : offset;
    for (const item of items) grid.appendChild(createDiscoverCard(item));
    discoverLoaded = baseOffset + items.length;
    if (discoverLoaded === 0) {
      const empty = document.createElement("div");
      empty.className = "discover-empty";
      empty.textContent = "Ничего не найдено — попробуйте другое слово или категорию";
      grid.appendChild(empty);
      renderDiscoverStatus("Найдено: 0", discoverOffline);
    } else {
      renderDiscoverStatus(`Найдено: ${discoverTotal} · показано ${discoverLoaded}`, discoverOffline);
    }
    if (moreBtn) {
      moreBtn.hidden = discoverLoaded >= discoverTotal || items.length === 0;
      moreBtn.disabled = false;
    }
  } catch (e) {
    if (reqId !== discoverReqId) return;
    if (!append) {
      grid.replaceChildren();
      const empty = document.createElement("div");
      empty.className = "discover-empty";
      empty.textContent = "Каталог временно недоступен — можно вставить https:// ссылку ниже";
      grid.appendChild(empty);
    }
    renderDiscoverStatus(`Ошибка: ${e.message || "нет связи"}`, false);
    if (moreBtn) {
      moreBtn.disabled = false;
      moreBtn.hidden = discoverLoaded >= discoverTotal;
    }
  }
}

let surpriseHistory = [];
let surpriseCurrent = null;
let surpriseBusy = false;

function setSurpriseControlsDisabled(disabled) {
  ["discoverSurpriseBtn", "discoverSurpriseAgainBtn", "discoverSurpriseTuneBtn", "discoverSurpriseDelBtn"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = disabled;
  });
}

function hideSurpriseBar() {
  surpriseCurrent = null;
  const bar = $("discoverSurpriseBar");
  if (bar) bar.hidden = true;
}

function syncSurpriseBarAfterMediaLoad(items) {
  if (!surpriseCurrent) return;
  const srcKey = String(surpriseCurrent.item?.id || "");
  if (srcKey && savedDiscoverMap.has(srcKey)) {
    surpriseCurrent.mediaId = savedDiscoverMap.get(srcKey);
    return;
  }
  if (surpriseCurrent.mediaId && !items.some((it) => String(it.id) === String(surpriseCurrent.mediaId))) {
    hideSurpriseBar();
  }
}

function renderSurpriseBar(item, savedName, mediaId) {
  const bar = $("discoverSurpriseBar");
  if (!bar) return;
  surpriseCurrent = { item, mediaId: mediaId || "" };
  const titleEl = $("discoverSurpriseTitle");
  if (titleEl) titleEl.textContent = savedName || item.title || "GIF";
  const thumb = $("discoverSurpriseThumb");
  const fb = $("discoverSurpriseFallback");
  const thumbUrl = safePreviewUrl(item.thumb_url || item.url);
  const fallbackThumbUrl = safePreviewUrl(item.url);
  if (thumb && fb) {
    let triedThumbFallback = false;
    thumb.onerror = () => {
      if (!triedThumbFallback && fallbackThumbUrl && fallbackThumbUrl !== thumbUrl) {
        triedThumbFallback = true;
        thumb.src = fallbackThumbUrl;
        return;
      }
      thumb.hidden = true;
      fb.hidden = false;
    };
    thumb.onload = () => { thumb.hidden = false; fb.hidden = true; };
    if (thumbUrl) {
      thumb.alt = savedName || item.title || "GIF";
      thumb.hidden = false;
      fb.hidden = true;
      thumb.src = thumbUrl;
    } else {
      thumb.hidden = true;
      fb.hidden = false;
    }
  }
  const delBtn = $("discoverSurpriseDelBtn");
  if (delBtn) {
    delBtn.hidden = !surpriseCurrent.mediaId;
    delBtn.setAttribute("aria-label", `Удалить ${savedName || item.title || "GIF"} из Свои GIF`);
  }
  const tuneBtn = $("discoverSurpriseTuneBtn");
  if (tuneBtn) tuneBtn.setAttribute("aria-label", `Настроить ${savedName || item.title || "GIF"}`);
  bar.hidden = false;
}

async function rollDiscoverSurprise() {
  if (surpriseBusy) return;
  surpriseBusy = true;
  setSurpriseControlsDisabled(true);
  try {
    const qs = surpriseHistory.length ? `?exclude=${encodeURIComponent(surpriseHistory.join(","))}` : "";
    const picked = await api(`/api/discover/surprise${qs}`);
    const item = picked?.item;
    if (!item || !item.url) {
      toast("Подборка временно пуста");
      return;
    }
    const id = String(item.id || "");
    if (id) {
      surpriseHistory = surpriseHistory.filter((x) => x !== id);
      surpriseHistory.push(id);
      if (surpriseHistory.length > 10) surpriseHistory = surpriseHistory.slice(-10);
    }
    const res = await api("/api/discover/install", {
      method: "POST",
      body: JSON.stringify({
        url: item.url,
        title: item.title || "GIF",
        source_key: id,
        divoom_id: item.divoom_id || "",
        play: true,
      }),
    });
    const savedName = res.item?.name || item.title || "GIF";
    renderSurpriseBar(item, savedName, res.item?.id || "");
    notifyDiscoverPlayResult(res, savedName);
    await loadMedia();
    await refreshStatus();
  } catch (e) {
    toast(e.message || "Не удалось выбрать случайный шедевр");
  } finally {
    surpriseBusy = false;
    setSurpriseControlsDisabled(false);
    if ($("discoverSurpriseDelBtn") && surpriseCurrent && !surpriseCurrent.mediaId) {
      $("discoverSurpriseDelBtn").hidden = true;
    }
  }
}

function initDiscoverSurprise() {
  if ($("discoverSurpriseBtn")) $("discoverSurpriseBtn").onclick = () => rollDiscoverSurprise();
  if ($("discoverSurpriseAgainBtn")) $("discoverSurpriseAgainBtn").onclick = () => rollDiscoverSurprise();
  if ($("discoverSurpriseTuneBtn")) {
    $("discoverSurpriseTuneBtn").onclick = () => {
      if (surpriseCurrent?.item) openDiscoverPreview(surpriseCurrent.item);
    };
  }
  if ($("discoverSurpriseDelBtn")) {
    $("discoverSurpriseDelBtn").onclick = async () => {
      if (surpriseBusy || !surpriseCurrent?.mediaId) return;
      const targetId = surpriseCurrent.mediaId;
      const targetName = surpriseCurrent.item?.title || "GIF";
      surpriseBusy = true;
      setSurpriseControlsDisabled(true);
      try {
        await api(`/api/media/${encodeURIComponent(targetId)}`, { method: "DELETE" });
        toast(`Удалено из «Свои GIF»: ${targetName}`);
        hideSurpriseBar();
        await loadMedia();
        await refreshStatus();
      } catch (e) {
        toast(e.message || "Не удалось удалить GIF");
      } finally {
        surpriseBusy = false;
        setSurpriseControlsDisabled(false);
      }
    };
  }
}

function initDiscover() {
  const input = $("discoverSearch");
  const btn = $("discoverBtn");
  const moreBtn = $("discoverMoreBtn");
  const sortSel = $("discoverSort");
  const animInput = $("discoverAnimOnly");
  const runSearch = () => {
    clearTimeout(discoverDebounce);
    discoverQuery = input ? input.value : "";
    loadDiscover({ append: false });
  };
  if (input) {
    input.oninput = () => {
      clearTimeout(discoverDebounce);
      discoverDebounce = setTimeout(() => {
        discoverQuery = input.value;
        loadDiscover({ append: false });
      }, 300);
    };
    input.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runSearch();
      }
    };
  }
  if (btn) btn.onclick = runSearch;
  if (moreBtn) moreBtn.onclick = () => loadDiscover({ append: true });
  if (sortSel) {
    sortSel.onchange = () => {
      discoverSort = sortSel.value === "latest" ? "latest" : "popular";
      loadDiscover({ append: false });
    };
  }
  if (animInput) {
    animInput.onchange = () => {
      discoverAnimOnly = Boolean(animInput.checked);
      loadDiscover({ append: false });
    };
  }
  document.querySelectorAll("#discoverSources .tab-btn").forEach((tab) => {
    tab.onclick = () => {
      const nextSource = tab.dataset.dsource || "all";
      if (nextSource === discoverSource) return;
      clearTimeout(discoverDebounce);
      if (input) discoverQuery = input.value;
      discoverSource = nextSource;
      discoverCat = nextSource === "lametric" ? "Popular" : "all";
      document.querySelectorAll("#discoverSources .tab-btn").forEach((b) => {
        const active = b === tab;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
      syncDiscoverControls();
      loadDiscover({ append: false });
    };
  });
  const initChips = [...document.querySelectorAll("#discoverCats .tab-btn")];
  discoverCatsSig = initChips.map((b) => String(b.dataset.dcat || "all")).join("|");
  initChips.forEach((chip) => {
    chip.onclick = () => {
      discoverCat = chip.dataset.dcat || "all";
      syncDiscoverCatButtons();
      loadDiscover({ append: false });
    };
  });
  syncDiscoverControls();
  initDiscoverSurprise();
}

let pendingPhotoDither = false;
let mpCurrentFile = null;
let mpCurrentDiscover = null;
let mpSessionId = 0;
let mpFrames = [];
let mpDelays = [];
let mpFrameIdx = 0;
let mpAnimTimer = null;
let mpFetchTimer = null;
let mpAbort = null;

function initDialogFallbacks() {
  if (typeof HTMLDialogElement !== "undefined" && !("closedBy" in HTMLDialogElement.prototype)) {
    document.querySelectorAll('dialog[closedby="any"]').forEach((dlg) => {
      let downOutside = false;
      const isOutside = (e) => {
        const r = dlg.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      dlg.addEventListener("pointerdown", (e) => { downOutside = e.target === dlg && isOutside(e); });
      dlg.addEventListener("pointerup", (e) => {
        if (downOutside && e.target === dlg && isOutside(e)) dlg.close("dismiss");
        downOutside = false;
      });
    });
  }
  document.querySelectorAll("dialog").forEach((dlg) => {
    dlg.addEventListener("close", () => {
      void dlg.returnValue;
      dlg.returnValue = "";
    });
  });
}

function stopMpAnimation() {
  clearTimeout(mpAnimTimer);
  mpAnimTimer = null;
}

function playMpAnimation(frames, delays) {
  stopMpAnimation();
  mpFrames = Array.isArray(frames) ? frames : [];
  mpDelays = Array.isArray(delays) ? delays : [];
  mpFrameIdx = 0;
  const cv = $("mpCanvas");
  if (!cv || !mpFrames.length) return;
  const tick = () => {
    if (!mpFrames.length) return;
    drawMatrix(cv, mpFrames[mpFrameIdx]);
    if (mpFrames.length > 1) {
      const delay = Math.max(40, Number(mpDelays[mpFrameIdx]) || 180);
      mpFrameIdx = (mpFrameIdx + 1) % mpFrames.length;
      mpAnimTimer = setTimeout(tick, delay);
    }
  };
  tick();
}

function resetMediaPreviewControls(dither = false) {
  if ($("mpSpeed")) $("mpSpeed").value = "1";
  if ($("mpSpeedVal")) $("mpSpeedVal").textContent = "1.0×";
  if ($("mpBg")) $("mpBg").value = "black";
  if ($("mpFit")) $("mpFit").value = "contain";
  if ($("mpDither")) $("mpDither").checked = Boolean(dither);
  if ($("mpError")) { $("mpError").hidden = true; $("mpError").textContent = ""; }
  if ($("mpMeta")) $("mpMeta").textContent = "Готовлю превью 16×16…";
  const cv = $("mpCanvas");
  if (cv) cv.getContext("2d").clearRect(0, 0, cv.width, cv.height);
}

function openMediaPreview(file, opts = {}) {
  const dlg = $("mediaPreviewDialog");
  if (!dlg || typeof dlg.showModal !== "function") {
    uploadFile(file, { play: true, dither: Boolean(opts.dither) }).catch((e) => toast(e.message));
    return;
  }
  mpSessionId += 1;
  mpCurrentDiscover = null;
  mpCurrentFile = file;
  if ($("mediaPreviewTitle")) $("mediaPreviewTitle").textContent = "Предпросмотр 16×16";
  resetMediaPreviewControls(Boolean(opts.dither));
  if (!dlg.open) dlg.showModal();
  requestMediaPreview(true);
}

function openDiscoverPreview(item) {
  if (!item || !item.url) {
    toast("Нет ссылки на GIF для настройки");
    return;
  }
  const dlg = $("mediaPreviewDialog");
  if (!dlg || typeof dlg.showModal !== "function") {
    toast("Браузер не поддерживает диалог настройки");
    return;
  }
  mpSessionId += 1;
  mpCurrentFile = null;
  mpCurrentDiscover = {
    url: item.url,
    divoom_id: item.divoom_id || "",
    title: item.title || "GIF",
    id: item.id || "",
  };
  if ($("mediaPreviewTitle")) {
    $("mediaPreviewTitle").textContent = `Настройка 16×16 — ${mpCurrentDiscover.title}`;
  }
  resetMediaPreviewControls(false);
  if (!dlg.open) dlg.showModal();
  requestMediaPreview(true);
}

function getMediaPreviewOptions() {
  return {
    speed: Number($("mpSpeed")?.value || 1),
    bg: $("mpBg")?.value || "black",
    fit: $("mpFit")?.value || "contain",
    dither: Boolean($("mpDither")?.checked),
  };
}

function requestMediaPreview(immediate = false) {
  clearTimeout(mpFetchTimer);
  const run = async () => {
    const file = mpCurrentFile;
    const disc = mpCurrentDiscover;
    if (!file && !disc) return;
    if (mpAbort) mpAbort.abort();
    const ctrl = new AbortController();
    mpAbort = ctrl;
    const opts = getMediaPreviewOptions();
    if ($("mpError")) $("mpError").hidden = true;
    try {
      let data;
      if (disc) {
        data = await api("/api/discover/preview", {
          method: "POST",
          body: JSON.stringify({
            url: disc.url,
            divoom_id: disc.divoom_id || "",
            speed: opts.speed,
            bg: opts.bg,
            fit: opts.fit,
            dither: opts.dither,
          }),
          signal: ctrl.signal,
        });
      } else {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("speed", String(opts.speed));
        fd.append("bg", opts.bg);
        fd.append("fit", opts.fit);
        fd.append("dither", opts.dither ? "1" : "0");
        data = await api("/api/media/preview", { method: "POST", body: fd, signal: ctrl.signal });
      }
      if (ctrl !== mpAbort) return;
      const frames = Array.isArray(data.frames) ? data.frames : [];
      playMpAnimation(frames, data.delays_ms);
      const fc = Number(data.frame_count || frames.length || 0);
      const orig = Number(data.original_frame_count || fc);
      const kb = (Number(data.byte_size || 0) / 1024).toFixed(1);
      const maxKb = (Number(data.max_bytes || 14000) / 1024).toFixed(0);
      const extra = orig > fc ? ` (из ${orig})` : "";
      if ($("mpMeta")) $("mpMeta").textContent = `${fc} кадров${extra} · ${kb} КБ / ${maxKb} КБ`;
    } catch (e) {
      if (e.name === "AbortError" || ctrl !== mpAbort) return;
      if ($("mpMeta")) $("mpMeta").textContent = "Превью недоступно";
      if ($("mpError")) {
        $("mpError").textContent = e.message || "Не удалось построить превью — можно всё равно нажать «Сохранить».";
        $("mpError").hidden = false;
      }
    }
  };
  if (immediate) run();
  else mpFetchTimer = setTimeout(run, 150);
}

function initMediaPreview() {
  const dlg = $("mediaPreviewDialog");
  if (!dlg) return;
  const onChange = () => {
    if ($("mpSpeedVal") && $("mpSpeed")) $("mpSpeedVal").textContent = `${Number($("mpSpeed").value).toFixed(1)}×`;
    requestMediaPreview(false);
  };
  if ($("mpSpeed")) $("mpSpeed").oninput = onChange;
  ["mpBg", "mpFit", "mpDither"].forEach((id) => { if ($(id)) $(id).onchange = onChange; });
  const doSave = async (play) => {
    if (!mpCurrentFile && !mpCurrentDiscover) return;
    const mySession = mpSessionId;
    const opts = { ...getMediaPreviewOptions(), play };
    const saveBtn = $("mpSaveBtn");
    const playBtn = $("mpSavePlayBtn");
    if (saveBtn) saveBtn.disabled = true;
    if (playBtn) playBtn.disabled = true;
    try {
      if (mpCurrentDiscover) {
        const item = mpCurrentDiscover;
        const res = await api("/api/discover/install", {
          method: "POST",
          body: JSON.stringify({
            url: item.url,
            divoom_id: item.divoom_id || "",
            title: item.title || "GIF",
            source_key: item.id || "",
            play: Boolean(play),
            replace: true,
            speed: opts.speed,
            bg: opts.bg,
            fit: opts.fit,
            dither: opts.dither,
          }),
        });
        const savedName = res.item?.name || item.title || "GIF";
        if (play) {
          notifyDiscoverPlayResult(res, savedName);
        } else {
          toast(`Сохранено в «Свои GIF»: ${savedName}`);
        }
        await loadMedia();
        await refreshStatus();
      } else {
        await uploadFile(mpCurrentFile, opts);
      }
      if (mySession === mpSessionId) dlg.close("saved");
    } catch (e) {
      toast(e.message || "Не удалось сохранить файл");
      if ($("mpError")) { $("mpError").textContent = e.message || "Ошибка сохранения"; $("mpError").hidden = false; }
    } finally {
      if (saveBtn) saveBtn.disabled = false;
      if (playBtn) playBtn.disabled = false;
    }
  };
  if ($("mpSaveBtn")) $("mpSaveBtn").onclick = () => doSave(false);
  if ($("mpSavePlayBtn")) $("mpSavePlayBtn").onclick = () => doSave(true);
  dlg.addEventListener("close", () => {
    clearTimeout(mpFetchTimer);
    if (mpAbort) { mpAbort.abort(); mpAbort = null; }
    stopMpAnimation();
    mpCurrentFile = null;
    mpCurrentDiscover = null;
  });
}

let obStep = 1;

function syncOnboardingBle() {
  const dot = $("obBleDot");
  const txt = $("obBleText");
  if (!dot || !txt || !lastBleStatus) return;
  const st = lastBleStatus.state;
  dot.className = "ob-dot" + (st === "connected" ? " is-ok" : st === "error" ? " is-err" : "");
  txt.textContent = st === "connected"
    ? `Колонка подключена: ${lastBleStatus.device_name || "DitooPro-Light"}`
    : (lastBleStatus.message || "Ищу колонку…");
}

function renderOnboardingThemes() {
  const grid = $("obThemesGrid");
  if (!grid || !themesCache.length) return;
  grid.replaceChildren();
  const preferred = ["sakura", "cat", "heart", "fire", "moon", "star", "cozy", "rain", "sailor", "sparkle"];
  const picked = [];
  for (const key of preferred) {
    const found = themesCache.find((t) => !picked.includes(t) && `${t.id} ${t.title}`.toLowerCase().includes(key));
    if (found) picked.push(found);
    if (picked.length >= 8) break;
  }
  for (const t of themesCache) {
    if (picked.length >= 8) break;
    if (!picked.includes(t)) picked.push(t);
  }
  for (const t of picked) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ob-theme-btn" + (activeThemeId === t.id ? " active" : "");
    const cv = document.createElement("canvas");
    cv.width = 52; cv.height = 52;
    drawMatrix(cv, t.thumb);
    const label = document.createElement("span");
    label.textContent = `${t.emoji} ${t.title}`;
    btn.append(cv, label);
    btn.onclick = async () => {
      await applyTheme(t);
      grid.querySelectorAll(".ob-theme-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    };
    grid.appendChild(btn);
  }
}

function setOnboardingStep(step) {
  obStep = Math.min(3, Math.max(1, step));
  if ($("obStepIndicator")) $("obStepIndicator").textContent = `${obStep} / 3`;
  if ($("obStep1")) $("obStep1").hidden = obStep !== 1;
  if ($("obStep2")) $("obStep2").hidden = obStep !== 2;
  if ($("obStep3")) $("obStep3").hidden = obStep !== 3;
  if ($("obBackBtn")) $("obBackBtn").hidden = obStep === 1;
  if ($("obNextBtn")) $("obNextBtn").hidden = obStep === 3;
  if ($("obFinishBtn")) $("obFinishBtn").hidden = obStep !== 3;
  if (obStep === 1) syncOnboardingBle();
  if (obStep === 3) renderOnboardingThemes();
}

function openOnboardingWizard(step = 1) {
  const dlg = $("onboardingDialog");
  if (!dlg || typeof dlg.showModal !== "function") return;
  if ($("obAutostart") && $("autostartToggle")) $("obAutostart").checked = $("autostartToggle").checked;
  setOnboardingStep(step);
  if (!dlg.open) dlg.showModal();
}

function initOnboarding() {
  const dlg = $("onboardingDialog");
  if (!dlg) return;
  if ($("openOnboardingBtn")) $("openOnboardingBtn").onclick = () => openOnboardingWizard(1);
  if ($("obBackBtn")) $("obBackBtn").onclick = () => setOnboardingStep(obStep - 1);
  if ($("obNextBtn")) $("obNextBtn").onclick = () => setOnboardingStep(obStep + 1);
  if ($("obReconnectBtn")) {
    $("obReconnectBtn").onclick = async () => {
      try {
        await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "reconnect" }) });
        toast("Проверяю связь с колонкой…");
        setTimeout(refreshStatus, 800);
      } catch (e) { toast(e.message || "Не удалось переподключить"); }
    };
  }
  if ($("obAutostart")) {
    $("obAutostart").onchange = async (e) => {
      const checked = e.target.checked;
      try {
        const res = await api("/api/autostart", { method: "POST", body: JSON.stringify({ enabled: checked }) });
        if ($("autostartToggle")) $("autostartToggle").checked = Boolean(res.autostart);
        toast(res.autostart ? "Автозапуск включён" : "Автозапуск выключен");
      } catch (err) {
        toast(err.message || "Не удалось изменить автозапуск");
        e.target.checked = !checked;
      }
    };
  }
  if ($("obFinishBtn")) {
    $("obFinishBtn").onclick = async () => {
      const auto = Boolean($("obAutostart")?.checked);
      try {
        await api("/api/onboarding/complete", { method: "POST", body: JSON.stringify({ autostart: auto }) });
        if ($("autostartToggle")) $("autostartToggle").checked = auto;
        toast("Готово! Приятного использования ✨");
      } catch (e) {
        toast(e.message || "Мастер закрыт");
      } finally {
        dlg.close("done");
      }
    };
  }
}

function populateThemeSelects() {
  const selIds = ["morningTheme", "dayTheme", "eveningTheme", "nightTheme", "dateTheme"];
  for (const id of selIds) {
    const sel = $(id);
    if (!sel) continue;
    const isDate = id === "dateTheme";
    const slot = isDate ? "" : id.replace("Theme", "");
    const keep = sel.value || (slot ? pendingSceneThemes[slot] : "") || "";
    sel.replaceChildren();
    if (isDate) sel.add(new Option("Любая тёплая тема", ""));
    for (const t of themesCache) {
      sel.add(new Option(`${t.emoji} ${t.title}`, t.id));
    }
    if (keep && [...sel.options].some((o) => o.value === keep)) sel.value = keep;
  }
}

function syncSceneThemeVisibility() {
  for (const slot of SCENE_SLOTS) {
    const modeSel = $(`${slot}Mode`);
    const themeSel = $(`${slot}Theme`);
    if (modeSel && themeSel) themeSel.hidden = modeSel.value !== "theme";
  }
}

function applyInitialNewSettings(s, st) {
  if ($("autoScenesToggle")) $("autoScenesToggle").checked = Boolean(s.auto_scenes);
  const defaults = { morning: [7, "clock", "sakura"], day: [10, "favorites_mix", "cat"], evening: [19, "theme", "fireplace"], night: [23, "off", "starry"] };
  for (const slot of SCENE_SLOTS) {
    const [h, m, tid] = defaults[slot];
    if ($(`${slot}Start`)) $(`${slot}Start`).value = s[`${slot}_start`] ?? h;
    if ($(`${slot}Mode`)) $(`${slot}Mode`).value = s[`${slot}_mode`] || m;
    const themeVal = s[`${slot}_theme_id`] || tid;
    pendingSceneThemes[slot] = themeVal;
    const tSel = $(`${slot}Theme`);
    if (tSel && [...tSel.options].some((o) => o.value === themeVal)) tSel.value = themeVal;
  }
  syncSceneThemeVisibility();
  if ($("npToggle")) $("npToggle").checked = Boolean(s.now_playing_enabled);
  if ($("notifToggle")) $("notifToggle").checked = Boolean(s.notifications_enabled);
  if ($("npCover")) $("npCover").checked = s.now_playing_show_cover !== false;
  if ($("npText")) $("npText").checked = s.now_playing_scroll_text !== false;
  if ($("specialDatesToggle")) $("specialDatesToggle").checked = s.special_dates_enabled !== false;
  if ($("obAutostart") && typeof st.autostart === "boolean") $("obAutostart").checked = st.autostart;
}

function syncTimeSlotUI(slot) {
  const badge = $("timeSlotBadge");
  if (badge) {
    if (slot && SLOT_LABELS[slot]) {
      badge.textContent = SLOT_LABELS[slot];
      badge.hidden = false;
    } else {
      badge.hidden = true;
    }
  }
  document.querySelectorAll(".scene-row[data-slot]").forEach((row) => {
    row.classList.toggle("is-current", Boolean(slot) && row.dataset.slot === slot);
  });
}

function syncNowPlayingUI(np) {
  const badge = $("npStatus");
  if (!badge) return;
  if (!np) {
    badge.className = "np-status";
    badge.textContent = "Пауза / ожидание";
    return;
  }
  if (np.available === false) {
    badge.className = "np-status is-unavail";
    badge.textContent = "Недоступно на этой системе";
    return;
  }
  if (np.active && (np.artist || np.title)) {
    badge.className = "np-status is-active";
    badge.textContent = np.artist && np.title ? `${np.artist} — ${np.title}` : (np.title || np.artist);
    return;
  }
  badge.className = "np-status";
  badge.textContent = "Пауза / ожидание";
}

function initAutoScenes() {
  if ($("autoScenesToggle")) $("autoScenesToggle").onchange = saveSettings;
  for (const slot of SCENE_SLOTS) {
    const startEl = $(`${slot}Start`);
    const modeEl = $(`${slot}Mode`);
    const themeEl = $(`${slot}Theme`);
    if (startEl) startEl.onchange = saveSettings;
    if (modeEl) {
      modeEl.onchange = () => {
        syncSceneThemeVisibility();
        saveSettings();
      };
    }
    if (themeEl) {
      themeEl.onchange = () => {
        pendingSceneThemes[slot] = themeEl.value;
        saveSettings();
      };
    }
  }
}

function initNowPlaying() {
  const push = async () => {
    try {
      const res = await api("/api/now_playing/toggle", {
        method: "POST",
        body: JSON.stringify({
          enabled: Boolean($("npToggle")?.checked),
          show_cover: Boolean($("npCover")?.checked),
          scroll_text: Boolean($("npText")?.checked),
        }),
      });
      if (res.now_playing) syncNowPlayingUI(res.now_playing);
      toast($("npToggle")?.checked ? "Показ треков Windows включён" : "Показ треков Windows выключен");
      refreshStatus();
    } catch (e) {
      toast(e.message || "Режим «Сейчас играет» пока недоступен");
    }
  };
  ["npToggle", "npCover", "npText"].forEach((id) => {
    if ($(id)) $(id).onchange = push;
  });
}

let specialTodayMmdd = "";

function syncSpecialTodayUI(special) {
  const badge = $("specialTodayBadge");
  specialTodayMmdd = special?.mmdd || "";
  if (!badge) return;
  if (special && special.title) {
    badge.textContent = `🎉 Сегодня: ${special.title}`;
    badge.hidden = false;
  } else {
    badge.hidden = true;
    badge.textContent = "";
  }
}

async function loadDates() {
  const list = $("datesList");
  if (!list) return;
  try {
    const data = await api("/api/dates");
    const items = Array.isArray(data.dates) ? data.dates : (Array.isArray(data.items) ? data.items : []);
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "date-empty";
      empty.textContent = "Пока нет сохранённых дат — добавьте свою ниже.";
      list.appendChild(empty);
      return;
    }
    for (const d of items) {
      const row = document.createElement("div");
      row.className = "date-item" + (specialTodayMmdd && d.mmdd === specialTodayMmdd ? " is-today" : "");
      const main = document.createElement("div");
      main.className = "date-main";
      const mmdd = document.createElement("span");
      mmdd.className = "date-mmdd";
      mmdd.textContent = d.mmdd || "";
      const title = document.createElement("strong");
      title.textContent = d.title || "Особая дата";
      main.append(mmdd, title);
      if (d.greeting) {
        const gr = document.createElement("span");
        gr.className = "date-greeting";
        gr.textContent = `· ${d.greeting}`;
        main.appendChild(gr);
      }
      row.appendChild(main);
      if (d.builtin) {
        const pill = document.createElement("span");
        pill.className = "date-builtin";
        pill.textContent = "праздник";
        row.appendChild(pill);
      } else {
        const del = document.createElement("button");
        del.type = "button";
        del.className = "btn btn-danger date-del-btn";
        del.textContent = "🗑";
        del.setAttribute("aria-label", `Удалить дату ${d.title || d.mmdd}`);
        del.onclick = async () => {
          del.disabled = true;
          try {
            await api(`/api/dates/${encodeURIComponent(d.id)}`, { method: "DELETE" });
            toast(`Удалено: ${d.title || d.mmdd}`);
            await loadDates();
            refreshStatus();
          } catch (e) {
            toast(e.message || "Не удалось удалить дату");
            del.disabled = false;
          }
        };
        row.appendChild(del);
      }
      list.appendChild(row);
    }
  } catch {
    list.replaceChildren();
    const empty = document.createElement("div");
    empty.className = "date-empty";
    empty.textContent = "Список дат скоро появится после обновления сервера.";
    list.appendChild(empty);
  }
}

function initDates() {
  if ($("specialDatesToggle")) $("specialDatesToggle").onchange = saveSettings;
  if ($("warmTodayBtn")) {
    $("warmTodayBtn").onclick = async () => {
      try {
        const res = await api("/api/dates/warm_today", { method: "POST" });
        if (!sentOk(res, "Тема дня пока недоступна")) return;
        const label = res.theme?.title || res.title || res.theme_id || "Тёплая тема дня";
        $("activeLabel").textContent = `✨ ${label}`;
        toast(`Тема дня: ${label}`);
        refreshStatus();
      } catch (e) {
        toast(e.message || "Тема дня пока недоступна");
      }
    };
  }
  const form = $("dateAddForm");
  if (form) {
    form.onsubmit = async (e) => {
      e.preventDefault();
      const mmdd = ($("dateMmdd")?.value || "").trim();
      const title = ($("dateTitle")?.value || "").trim();
      const greeting = ($("dateGreeting")?.value || "").trim();
      const theme_id = $("dateTheme")?.value || "";
      if (!/^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/.test(mmdd)) {
        return toast("Введите дату в формате ММ-ДД, например 03-08");
      }
      if (!title) return toast("Введите название события");
      try {
        await api("/api/dates", { method: "POST", body: JSON.stringify({ mmdd, title, greeting, theme_id }) });
        if ($("dateMmdd")) $("dateMmdd").value = "";
        if ($("dateTitle")) $("dateTitle").value = "";
        if ($("dateGreeting")) $("dateGreeting").value = "";
        toast(`Добавлена дата: ${mmdd} · ${title}`);
        await loadDates();
        refreshStatus();
      } catch (err) {
        toast(err.message || "Не удалось добавить дату");
      }
    };
  }
}

function syncNotificationsUI(notif) {
  const badge = $("notifStatus");
  if (!badge) return;
  if (!notif) { badge.textContent = "Выкл"; return; }
  const map = {
    unavailable: "Недоступно",
    disabled: "Выкл",
    permission_needed: "Нужен доступ",
    active: "Активно",
    error: "Ошибка",
    idle: "Ожидание",
  };
  badge.textContent = map[notif.status] || "Выкл";
}

function initV19Extras() {
  if ($("volumeRange")) {
    $("volumeRange").oninput = (e) => {
      if ($("volumeVal")) $("volumeVal").textContent = e.target.value;
    };
    $("volumeRange").onchange = async (e) => {
      try {
        const res = await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "volume", value: Number(e.target.value) }) });
        if (sentOk(res)) toast(`Громкость: ${e.target.value}/15`);
      } catch (err) { toast(err.message); }
    };
  }
  if ($("notifToggle")) {
    $("notifToggle").onchange = async (e) => {
      try {
        await api("/api/settings", { method: "POST", body: JSON.stringify({ notifications_enabled: e.target.checked }) });
        toast(e.target.checked ? "Показ уведомлений Windows включён" : "Уведомления Windows выключены");
        refreshStatus();
      } catch (err) {
        toast(err.message);
        e.target.checked = !e.target.checked;
      }
    };
  }
  const sendScore = async (left, right) => {
    try {
      const res = await api("/api/scoreboard", { method: "POST", body: JSON.stringify({ left, right }) });
      if (!sentOk(res)) return;
      if ($("scoreLeft")) $("scoreLeft").value = String(left);
      if ($("scoreRight")) $("scoreRight").value = String(right);
      refreshStatus();
    } catch (err) { toast(err.message); }
  };
  if ($("scoreSendBtn")) {
    $("scoreSendBtn").onclick = () => sendScore(Number($("scoreLeft")?.value || 0), Number($("scoreRight")?.value || 0));
  }
  if ($("scoreResetBtn")) $("scoreResetBtn").onclick = () => sendScore(0, 0);
  if ($("alertSendBtn")) {
    $("alertSendBtn").onclick = async () => {
      const text = ($("alertTextInput")?.value || "").trim();
      if (!text) return toast("Введите текст оповещения");
      const icon = $("alertIconSel")?.value || "bell";
      try {
        const res = await api("/api/alert", { method: "POST", body: JSON.stringify({ text, icon, duration_sec: 10 }) });
        if (sentOk(res)) toast("Оповещение отправлено на 10 сек");
      } catch (err) { toast(err.message); }
    };
  }
}

(async () => {
  initDialogFallbacks();
  wireEvents();
  initMediaPreview();
  initOnboarding();
  initAutoScenes();
  initNowPlaying();
  initV19Extras();
  initDates();
  initPainter();
  initHardware();
  initDiscover();
  $("checkUpdateBtn").onclick = () => checkUpdates(true);
  $("applyUpdateBtn").onclick = applyUpdate;
  $("copyDiagBtn").onclick = () => fetchDiagnostics(false);
  $("downloadDiagBtn").onclick = () => fetchDiagnostics(true);
  if ($("autostartToggle")) {
    $("autostartToggle").onchange = async (e) => {
      try {
        const res = await api("/api/autostart", { method: "POST", body: JSON.stringify({ enabled: e.target.checked }) });
        if ($("obAutostart")) $("obAutostart").checked = Boolean(res.autostart);
        toast(res.autostart ? "Автозапуск с Windows включён!" : "Автозапуск выключен");
      } catch (err) {
        toast(err.message);
        e.target.checked = !e.target.checked;
      }
    };
  }
  try { await loadThemes(); } catch (e) { console.error("loadThemes failed:", e); }
  try { await loadMedia(); } catch (e) { console.error("loadMedia failed:", e); }
  await refreshStatus();
  loadDates();
  loadDiscover({ append: false });
  checkUpdates(false);
  setInterval(refreshStatus, 3000);
})();
