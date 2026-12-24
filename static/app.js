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

function setPreview(frames, delayMs) {
  previewFrames = frames || [];
  previewSig = JSON.stringify(previewFrames);
  previewDelay = Math.max(80, delayMs || 200);
  previewIdx = 0;
  clearInterval(previewTimer);
  if (previewFrames.length === 0) return;
  drawMatrix($("previewCanvas"), previewFrames[0]);
  if (previewFrames.length > 1) {
    previewTimer = setInterval(() => {
      previewIdx = (previewIdx + 1) % previewFrames.length;
      drawMatrix($("previewCanvas"), previewFrames[previewIdx]);
    }, previewDelay);
  }
}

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

function renderThemesGrid() {
  const grid = $("themesGrid");
  grid.innerHTML = "";
  const list = themesCache.filter((t) => currentCat === "all" || t.category === currentCat);
  if ($("themeCount")) $("themeCount").textContent = String(themesCache.length);
  for (const t of list) {
    const btn = document.createElement("button");
    btn.className = "theme-card";
    btn.dataset.id = t.id;
    const cv = document.createElement("canvas");
    cv.width = 64; cv.height = 64;
    drawMatrix(cv, t.thumb);
    const label = document.createElement("span");
    label.textContent = `${t.emoji} ${t.title}`;
    btn.append(cv, label);
    btn.onclick = async () => {
      try {
        await api("/api/theme", { method: "POST", body: JSON.stringify({ id: t.id }) });
        $("activeLabel").textContent = `${t.emoji} ${t.title}`;
        setPreview(t.preview, t.delay_ms);
        toast(`Тема: ${t.title}`);
        refreshStatus();
      } catch (e) { toast(e.message); }
    };
    grid.appendChild(btn);
  }
}

async function loadThemes() {
  const data = await api("/api/themes");
  themesCache = data.themes || [];
  renderThemesGrid();
}

async function loadMedia() {
  const data = await api("/api/media");
  const grid = $("mediaGrid");
  grid.innerHTML = "";
  for (const item of data.items || []) {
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
    play.className = "btn btn-soft";
    play.textContent = "▶";
    play.title = "Показать";
    play.onclick = async () => {
      await api(`/api/media/${item.id}/play`, { method: "POST" });
      toast(`Показываю: ${item.name}`);
      refreshStatus();
    };

    const pl = document.createElement("button");
    pl.className = item.in_playlist ? "btn btn-accent" : "btn btn-ghost";
    pl.textContent = item.in_playlist ? "★" : "☆";
    pl.title = "В плейлист";
    pl.onclick = async () => {
      await api(`/api/media/${item.id}/playlist`, { method: "POST", body: JSON.stringify({ in_playlist: !item.in_playlist }) });
      loadMedia();
    };

    const del = document.createElement("button");
    del.className = "btn btn-ghost";
    del.textContent = "✕";
    del.title = "Удалить";
    del.onclick = async () => {
      await api(`/api/media/${item.id}`, { method: "DELETE" });
      loadMedia();
    };

    actions.append(play, pl, del);
    card.append(cv, name, actions);
    grid.appendChild(card);
  }
}

let initializedSettings = false;
async function refreshStatus() {
  try {
    const st = await api("/api/status");
    const pill = $("connPill");
    const ble = st.ble || {};
    pill.className = "pill " + (ble.state === "connected" ? "pill-ok" : ble.state === "error" ? "pill-err" : "pill-wait");
    $("connText").textContent = ble.state === "connected"
      ? `Подключено (${ble.firmware ? "FW " + ble.firmware : "BLE"})`
      : (ble.message || "Не подключено");

    const w = st.weather || {};
    $("weatherBadge").textContent = w.ok && w.temp_c !== null
      ? `${w.city}: ${Math.round(w.temp_c)}°C, ${w.description}`
      : `${w.city || "Город"}: ${w.description || "нет данных"}`;

    if (st.preview && st.preview.length > 0) {
      const sig = JSON.stringify(st.preview);
      if (sig !== previewSig) {
        previewSig = sig;
        setPreview(st.preview, st.preview_delay_ms);
      }
    }

    const s = st.settings || {};
    if (st.version) $("verBadge").textContent = `v${st.version}`;
    if ($("autostartToggle") && typeof st.autostart === "boolean") $("autostartToggle").checked = st.autostart;
    if (!initializedSettings) {
      $("brightnessRange").value = st.effective_brightness || s.brightness || 70;
      $("brightnessVal").textContent = `${$("brightnessRange").value}%`;
      $("autoBright").checked = !!s.auto_brightness;
      $("dayBr").value = s.day_brightness ?? 75;
      $("eveBr").value = s.evening_brightness ?? 40;
      $("nightBr").value = s.night_brightness ?? 15;
      $("cityInput").value = s.city || "Петрозаводск";
      $("plInterval").value = s.playlist_interval_sec ?? 45;
      initializedSettings = true;
    }

    document.querySelectorAll(".theme-card").forEach((el) => {
      el.classList.toggle("active", s.active_mode === "theme" && el.dataset.id === s.active_id);
    });
  } catch (e) {
    $("connPill").className = "pill pill-err";
    $("connText").textContent = "Сервер недоступен";
  }
}

async function saveSettings() {
  await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      city: $("cityInput").value.trim() || "Петрозаводск",
      auto_brightness: $("autoBright").checked,
      day_brightness: Number($("dayBr").value),
      evening_brightness: Number($("eveBr").value),
      night_brightness: Number($("nightBr").value),
      playlist_interval_sec: Number($("plInterval").value),
    }),
  });
  toast("Настройки сохранены");
  refreshStatus();
}

async function uploadFile(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  fd.append("play", "1");
  toast("Конвертирую в 16×16…");
  try {
    const res = await api("/api/media", { method: "POST", body: fd });
    toast(`Загружено: ${res.item.name}`);
    await loadMedia();
    refreshStatus();
  } catch (e) { toast(e.message); }
}

function wireEvents() {
  let brTimer = null;
  $("brightnessRange").oninput = () => {
    const v = Number($("brightnessRange").value);
    $("brightnessVal").textContent = `${v}%`;
    clearTimeout(brTimer);
    brTimer = setTimeout(() => api("/api/controls", { method: "POST", body: JSON.stringify({ action: "brightness", value: v }) }), 140);
  };
  ["autoBright", "dayBr", "eveBr", "nightBr", "plInterval"].forEach((id) => {
    $(id).onchange = saveSettings;
  });
  $("saveCityBtn").onclick = saveSettings;
  $("sendTextBtn").onclick = async () => {
    const text = $("marqueeText").value.trim();
    if (!text) return toast("Введите текст");
    await api("/api/text", { method: "POST", body: JSON.stringify({ text, color: $("marqueeColor").value }) });
    $("activeLabel").textContent = `✍️ ${text}`;
    toast("Бегущая строка отправлена");
    refreshStatus();
  };
  $("nightlightBtn").onclick = async () => {
    await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "nightlight", color: $("nightColor").value, brightness: Number($("brightnessRange").value) }) });
    toast("Включён ночник");
  };
  $("weatherSceneBtn").onclick = async () => {
    await api("/api/weather", { method: "POST" });
    $("activeLabel").textContent = "🌤️ Сцена по погоде";
    toast("Включена сцена по погоде");
    refreshStatus();
  };
  $("themeMixBtn").onclick = async () => {
    await api("/api/themes/mix", { method: "POST" });
    $("activeLabel").textContent = "🔀 Микс живых тем";
    toast("Микс всех живых тем запущен!");
    refreshStatus();
  };
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.onclick = () => {
      currentCat = btn.dataset.cat;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderThemesGrid();
    };
  });
  $("startPlaylistBtn").onclick = async () => {
    await saveSettings();
    await api("/api/playlist/start", { method: "POST" });
    $("activeLabel").textContent = "▶ Плейлист";
    toast("Плейлист запущен");
    refreshStatus();
  };
  document.querySelectorAll("[data-action]").forEach((btn) => {
    btn.onclick = async () => {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: btn.dataset.action, value: "next" }) });
      toast("Готово");
      refreshStatus();
    };
  });
  document.querySelectorAll("[data-viz]").forEach((btn) => {
    btn.onclick = async () => {
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "visualizer", index: Number(btn.dataset.viz) }) });
      toast("Эквалайзер включён");
    };
  });
  document.querySelectorAll("[data-timer]").forEach((btn) => {
    btn.onclick = async () => {
      const m = Number(btn.dataset.timer);
      await api("/api/controls", { method: "POST", body: JSON.stringify({ action: "countdown", minutes: m, on: m > 0 }) });
      toast(m > 0 ? `Таймер на ${m} мин` : "Таймер остановлен");
    };
  });
  document.querySelectorAll("[data-clock]").forEach((btn) => {
    btn.onclick = async () => {
      const style = btn.dataset.clock;
      await api("/api/clock", { method: "POST", body: JSON.stringify({ style, native_index: 0, color: "#ff99cc" }) });
      $("activeLabel").textContent = btn.textContent;
      toast(`Часы: ${btn.textContent}`);
      refreshStatus();
    };
  });
  const dz = $("dropZone");
  $("fileInput").onchange = (e) => uploadFile(e.target.files[0]);
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("drag"); };
  dz.ondragleave = () => dz.classList.remove("drag");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("drag"); uploadFile(e.dataTransfer.files[0]); };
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
        toast("Не дождался перезапуска — обновите страницу вручную");
      }
    }, 1000);
  } catch (e) {
    toast(e.message);
    $("applyUpdateBtn").disabled = false;
    $("applyUpdateBtn").textContent = "Обновить";
  }
}

function initPainter() {
  const cv = $("paintCanvas");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  const px = new Array(256).fill("#000000");
  let drawing = false;
  let color = "#ff80bd";
  const swatches = ["#ff80bd", "#ff4d6d", "#ff9e44", "#ffe066", "#7debd8", "#5cd6ff", "#9b87ff", "#ffffff", "#000000"];
  const palRow = $("paintPalette");
  swatches.forEach((c) => {
    const b = document.createElement("button");
    b.className = "swatch";
    b.style.background = c;
    b.onclick = () => { color = c; $("paintColor").value = c; };
    palRow.appendChild(b);
  });
  const redraw = () => {
    drawMatrix(cv, px);
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    for (let i = 0; i <= 16; i++) {
      const p = i * (cv.width / 16);
      ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, cv.height); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(cv.width, p); ctx.stroke();
    }
  };
  const paintAt = (e) => {
    const rect = cv.getBoundingClientRect();
    const x = Math.floor(((e.clientX - rect.left) / rect.width) * 16);
    const y = Math.floor(((e.clientY - rect.top) / rect.height) * 16);
    if (x >= 0 && x < 16 && y >= 0 && y < 16) {
      px[y * 16 + x] = color;
      redraw();
    }
  };
  cv.onpointerdown = (e) => { drawing = true; paintAt(e); };
  cv.onpointermove = (e) => { if (drawing) paintAt(e); };
  window.addEventListener("pointerup", () => { drawing = false; });
  $("paintColor").oninput = (e) => { color = e.target.value; };
  $("paintEraserBtn").onclick = () => { color = "#000000"; $("paintColor").value = "#000000"; };
  $("paintFillBtn").onclick = () => { px.fill(color); redraw(); };
  $("paintClearBtn").onclick = () => { px.fill("#000000"); redraw(); };
  const submitPaint = async (save) => {
    const res = await api("/api/paint", { method: "POST", body: JSON.stringify({ pixels: px, save, name: $("paintName").value.trim() || "рисунок" }) });
    setPreview([px.slice()], 500);
    $("activeLabel").textContent = "🎨 Мой рисунок";
    toast(save ? "Сохранено и показано на колонке!" : "Рисунок отправлен на колонку!");
    if (save && res.item) loadMedia();
  };
  $("paintSendBtn").onclick = () => submitPaint(false);
  $("paintSaveBtn").onclick = () => submitPaint(true);
  redraw();
}

async function fetchDiagnostics(download = false) {
  const res = await api("/api/diagnostics");
  const report = res.report || "";
  if (download) {
    const blob = new Blob([report], { type: "text/plain;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `ditoo-diagnostics-v${res.version || "1.0"}.txt`;
    a.click();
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
      await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "show", slot: Number(b.dataset.slotShow) }) });
      toast(`Показан слот ${Number(b.dataset.slotShow) + 1}`);
    };
  });
  document.querySelectorAll("[data-hw]").forEach((b) => {
    b.onclick = async () => {
      const kind = b.dataset.hw;
      try {
        await api("/api/hardware", { method: "POST", body: JSON.stringify({ kind }) });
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
        await api("/api/slot", { method: "POST", body: JSON.stringify({ op: "save", slot: Number(b.dataset.slotSave) }) });
        toast(`Сохранено в слот ${n}!`);
      } catch (e) { toast(e.message); }
    };
  });
  if ($("nativeClockBtn")) $("nativeClockBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "native_clock", index: Number(nc.value), color: "#ff99cc" }) }).then(() => toast(`Встроенные часы #${nc.value}`));
  if ($("vizBtn")) $("vizBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "visualizer", index: Number(vs.value) }) }).then(() => toast(`Эквалайзер #${vs.value}`));
  if ($("vjBtn")) $("vjBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "vj", index: Number(vj.value) }) }).then(() => toast(`VJ #${vj.value}`));
  if ($("sleepStartBtn")) $("sleepStartBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "sleep_aid", sound_mode: Number(ss.value), minutes: 30, on: true }) }).then(() => toast("Режим сна включён (30 мин)"));
  if ($("sleepStopBtn")) $("sleepStopBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "sleep_aid", sound_mode: 0, minutes: 30, on: false }) }).then(() => toast("Режим сна выключен"));
  if ($("gameStartBtn")) $("gameStartBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "game", id: Number(gs.value) }) }).then(() => toast(`Игра: ${games[Number(gs.value) - 1]}`));
  if ($("gameExitBtn")) $("gameExitBtn").onclick = () => api("/api/hardware", { method: "POST", body: JSON.stringify({ kind: "game", id: 0 }) }).then(() => toast("Выход из игры"));
}

(async () => {
  wireEvents();
  initPainter();
  initHardware();
  $("checkUpdateBtn").onclick = () => checkUpdates(true);
  $("applyUpdateBtn").onclick = applyUpdate;
  $("copyDiagBtn").onclick = () => fetchDiagnostics(false);
  $("downloadDiagBtn").onclick = () => fetchDiagnostics(true);
  if ($("autostartToggle")) {
    $("autostartToggle").onchange = async (e) => {
      try {
        const res = await api("/api/autostart", { method: "POST", body: JSON.stringify({ enabled: e.target.checked }) });
        toast(res.autostart ? "Автозапуск с Windows включён!" : "Автозапуск выключен");
      } catch (err) {
        toast(err.message);
        e.target.checked = !e.target.checked;
      }
    };
  }
  await loadThemes();
  await loadMedia();
  await refreshStatus();
  checkUpdates(false);
  setInterval(refreshStatus, 3000);
})();
