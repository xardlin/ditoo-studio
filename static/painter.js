/* Multi-frame 16x16 pixel animator (1-12 frames, onion skin, live preview). */
function initPainter() {
  const cv = $("paintCanvas");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  const MAX_FRAMES = 12;
  const blankFrame = () => new Array(256).fill("#000000");

  let frames = [blankFrame()];
  let activeIdx = 0;
  let drawing = false;
  let color = "#ff80bd";
  let onionSkin = false;
  let playing = false;
  let playTimer = null;
  let playIdx = 0;

  const swatches = ["#ff80bd", "#ff4d6d", "#ff9e44", "#ffe066", "#7debd8", "#5cd6ff", "#9b87ff", "#ffffff", "#000000"];
  const palRow = $("paintPalette");
  if (palRow) {
    palRow.replaceChildren();
    swatches.forEach((c) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "swatch";
      b.style.background = c;
      b.onclick = () => { color = c; if ($("paintColor")) $("paintColor").value = c; };
      palRow.appendChild(b);
    });
  }

  const getDelayMs = () => {
    const el = $("paintDelay");
    return el ? Math.max(80, Math.min(500, Number(el.value) || 180)) : 180;
  };

  const stopPlay = () => {
    playing = false;
    if (playTimer) { clearInterval(playTimer); playTimer = null; }
    const btn = $("paintPlayBtn");
    if (btn) btn.textContent = "▶ Превью";
    redraw();
  };

  const redraw = () => {
    const idx = playing ? playIdx % frames.length : activeIdx;
    const cur = frames[idx] || blankFrame();
    drawMatrix(cv, cur);
    if (!playing && onionSkin && activeIdx > 0) {
      const prev = frames[activeIdx - 1];
      const cell = cv.width / 16;
      ctx.save();
      ctx.globalAlpha = 0.25;
      for (let i = 0; i < 256; i++) {
        if (prev[i] !== "#000000" && cur[i] === "#000000") {
          ctx.fillStyle = prev[i];
          ctx.fillRect((i % 16) * cell, Math.floor(i / 16) * cell, cell, cell);
        }
      }
      ctx.restore();
    }
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    for (let i = 0; i <= 16; i++) {
      const p = i * (cv.width / 16);
      ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, cv.height); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(cv.width, p); ctx.stroke();
    }
  };

  const renderStrip = () => {
    const strip = $("paintFramesStrip");
    const info = $("paintFrameCounter");
    if (info) info.textContent = `${activeIdx + 1} / ${frames.length}`;
    if (!strip) return;
    strip.replaceChildren();
    frames.forEach((fr, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "paint-frame-btn" + (idx === activeIdx ? " active" : "");
      btn.title = `Кадр ${idx + 1}`;
      btn.setAttribute("aria-label", `Кадр ${idx + 1}`);
      btn.setAttribute("aria-pressed", String(idx === activeIdx));
      const mini = document.createElement("canvas");
      mini.width = 32;
      mini.height = 32;
      drawMatrix(mini, fr);
      const num = document.createElement("span");
      num.textContent = String(idx + 1);
      btn.appendChild(mini);
      btn.appendChild(num);
      btn.onclick = () => {
        if (playing) stopPlay();
        activeIdx = idx;
        renderStrip();
        redraw();
      };
      strip.appendChild(btn);
    });
  };

  const paintAt = (e) => {
    if (playing) stopPlay();
    const rect = cv.getBoundingClientRect();
    const x = Math.floor(((e.clientX - rect.left) / rect.width) * 16);
    const y = Math.floor(((e.clientY - rect.top) / rect.height) * 16);
    if (x >= 0 && x < 16 && y >= 0 && y < 16) {
      frames[activeIdx][y * 16 + x] = color;
      redraw();
    }
  };

  cv.onpointerdown = (e) => { drawing = true; paintAt(e); };
  cv.onpointermove = (e) => { if (drawing) paintAt(e); };
  const stopDrawing = () => {
    if (drawing) {
      drawing = false;
      renderStrip();
    }
  };
  window.addEventListener("pointerup", stopDrawing);
  window.addEventListener("pointercancel", stopDrawing);

  if ($("paintColor")) $("paintColor").oninput = (e) => { color = e.target.value; };
  if ($("paintEraserBtn")) $("paintEraserBtn").onclick = () => { color = "#000000"; if ($("paintColor")) $("paintColor").value = "#000000"; };
  if ($("paintFillBtn")) $("paintFillBtn").onclick = () => { stopPlay(); frames[activeIdx].fill(color); renderStrip(); redraw(); };
  if ($("paintClearBtn")) $("paintClearBtn").onclick = () => { stopPlay(); frames[activeIdx].fill("#000000"); renderStrip(); redraw(); };

  if ($("paintAddFrameBtn")) {
    $("paintAddFrameBtn").onclick = () => {
      if (frames.length >= MAX_FRAMES) return toast(`Максимум ${MAX_FRAMES} кадров`);
      stopPlay();
      frames.splice(activeIdx + 1, 0, blankFrame());
      activeIdx += 1;
      renderStrip();
      redraw();
    };
  }
  if ($("paintDupFrameBtn")) {
    $("paintDupFrameBtn").onclick = () => {
      if (frames.length >= MAX_FRAMES) return toast(`Максимум ${MAX_FRAMES} кадров`);
      stopPlay();
      frames.splice(activeIdx + 1, 0, frames[activeIdx].slice());
      activeIdx += 1;
      renderStrip();
      redraw();
    };
  }
  if ($("paintDelFrameBtn")) {
    $("paintDelFrameBtn").onclick = () => {
      if (frames.length <= 1) {
        frames[0].fill("#000000");
        renderStrip();
        redraw();
        return;
      }
      stopPlay();
      frames.splice(activeIdx, 1);
      activeIdx = Math.min(activeIdx, frames.length - 1);
      renderStrip();
      redraw();
    };
  }
  if ($("paintOnionToggle")) {
    $("paintOnionToggle").onchange = (e) => {
      onionSkin = Boolean(e.target.checked);
      redraw();
    };
  }
  if ($("paintDelay")) {
    $("paintDelay").oninput = () => {
      if ($("paintDelayVal")) $("paintDelayVal").textContent = `${getDelayMs()} мс`;
      if (playing) {
        clearInterval(playTimer);
        playTimer = setInterval(() => { playIdx = (playIdx + 1) % frames.length; redraw(); }, getDelayMs());
      }
    };
  }
  if ($("paintPlayBtn")) {
    $("paintPlayBtn").onclick = () => {
      if (playing) {
        stopPlay();
        return;
      }
      if (frames.length < 2) return toast("Добавьте хотя бы 2 кадра для анимации");
      playing = true;
      playIdx = 0;
      $("paintPlayBtn").textContent = "⏹ Стоп";
      playTimer = setInterval(() => { playIdx = (playIdx + 1) % frames.length; redraw(); }, getDelayMs());
      redraw();
    };
  }

  let submitting = false;
  const submitPaint = async (save) => {
    if (submitting) return;
    submitting = true;
    const sendBtn = $("paintSendBtn");
    const saveBtn = $("paintSaveBtn");
    if (sendBtn) sendBtn.disabled = true;
    if (saveBtn) saveBtn.disabled = true;
    const snap = frames.map((f) => f.slice());
    const delayMs = getDelayMs();
    try {
      const payload = snap.length > 1
        ? { frames: snap, delay_ms: delayMs, save, name: $("paintName").value.trim() || "анимация" }
        : { pixels: snap[0], save, name: $("paintName").value.trim() || "рисунок" };
      const res = await api("/api/paint", { method: "POST", body: JSON.stringify(payload) });
      if (save && res.item) loadMedia();
      if (res && res.sent === false) {
        toast(save ? `Сохранено: ${res.item?.name || "рисунок"} (колонка не в сети)` : "Не удалось отправить рисунок");
        return;
      }
      setPreview(snap, snap.length > 1 ? delayMs : 500);
      $("activeLabel").textContent = "🎨 Мой рисунок";
      toast(save ? "Сохранено и показано на колонке!" : "Рисунок отправлен на колонку!");
    } catch (e) {
      toast(e.message || "Не удалось отправить рисунок");
    } finally {
      submitting = false;
      if (sendBtn) sendBtn.disabled = false;
      if (saveBtn) saveBtn.disabled = false;
    }
  };
  if ($("paintSendBtn")) $("paintSendBtn").onclick = () => submitPaint(false);
  if ($("paintSaveBtn")) $("paintSaveBtn").onclick = () => submitPaint(true);
  renderStrip();
  redraw();
}
