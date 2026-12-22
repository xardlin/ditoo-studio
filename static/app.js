const $ = (id) => document.getElementById(id);

let previewFrames = [];
let previewDelay = 200;
let previewIdx = 0;
let previewTimer = null;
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

async function loadThemes() {
  const data = await api("/api/themes");
  themesCache = data.themes || [];
  const grid = $("themesGrid");
  grid.innerHTML = "";
  for (const t of themesCache) {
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

    if (st.preview && st.preview.length > 0 && st.preview.length !== previewFrames.length) {
      setPreview(st.preview, st.preview_delay_ms);
    }

    const s = st.settings || {};
    if (st.version) $("verBadge").textContent = `v${st.version}`;
    if (!initializedSettings) {
      $("brightnessRange").value = st.effective_brightness || s.brightness || 70;
      $("brightnessVal").textContent = `${$("brightnessRange").value}%`;
      $("autoBright").checked = !!s.auto_brightness;
      $("dayBr").value = s.day_brightness ?? 75;
      $("eveBr").value = s.evening_brightness ?? 40;
      $("nightBr").value = s.night_brightness ?? 15;
      $("cityInput").value = s.city || "Москва";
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
      city: $("cityInput").value.trim() || "Москва",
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
    await api("/api/update/apply", { method: "POST" });
    toast("Устанавливаю обновление, перезагрузка через несколько секунд…", 8000);
    const poll = setInterval(async () => {
      try {
        const r = await fetch("/api/health");
        if (r.ok) {
          clearInterval(poll);
          location.reload();
        }
      } catch {}
    }, 1200);
  } catch (e) {
    toast(e.message);
    $("applyUpdateBtn").disabled = false;
    $("applyUpdateBtn").textContent = "Обновить";
  }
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

(async () => {
  wireEvents();
  $("checkUpdateBtn").onclick = () => checkUpdates(true);
  $("applyUpdateBtn").onclick = applyUpdate;
  $("copyDiagBtn").onclick = () => fetchDiagnostics(false);
  $("downloadDiagBtn").onclick = () => fetchDiagnostics(true);
  await loadThemes();
  await loadMedia();
  await refreshStatus();
  checkUpdates(false);
  setInterval(refreshStatus, 3000);
})();
