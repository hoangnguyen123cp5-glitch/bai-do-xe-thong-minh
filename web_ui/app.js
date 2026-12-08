(() => {
  const SLOT_COORDS = {
    3: { x: 34,  y: 58,  w: 174, h: 94, side: "A" }, // A3
    2: { x: 34,  y: 168, w: 174, h: 94, side: "A" }, // A2
    1: { x: 34,  y: 278, w: 174, h: 94, side: "A" }, // A1
    6: { x: 352, y: 58,  w: 174, h: 94, side: "B" }, // B3
    5: { x: 352, y: 168, w: 174, h: 94, side: "B" }, // B2
    4: { x: 352, y: 278, w: 174, h: 94, side: "B" }, // B1
  };

  const STATE_BADGES = {
    RESERVED:       ["Đã giữ ô", "badge-blue"],
    OPENING:        ["Đang mở vào", "badge-blue"],
    PASSED_GATE:    ["Đang vào ô", "badge-green"],
    PARKED:         ["Đang đỗ", "badge-blue"],
    EXIT_OPENING:   ["Đang mở ra", "badge-amber"],
    EXITED:         ["Đã ra", "badge-subtle"],
    CANCELLED:      ["Đã hủy", "badge-subtle"],
    CHECK_REQUIRED: ["CẦN KIỂM TRA", "badge-amber"],
  };

  let lastState = null;
  let lastFrameSeq = -1;
  let lastDetectedPlate = "";
  let currentFilter = "all";
  let toastTimer = null;

  const $ = (id) => document.getElementById(id);

  async function postJson(url, body = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return res.json();
  }

  function showToast(message, isWarn = false) {
    const el = $("actionToast");
    el.textContent = message;
    el.classList.remove("hidden", "warn");
    if (isWarn) el.classList.add("warn");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), 4500);
  }

  function escHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function carSilhouetteSvg(x, y, fill) {
    return `
      <g transform="translate(${x}, ${y})" opacity="0.9">
        <rect x="0" y="4" width="44" height="24" rx="7" fill="${fill}" />
        <rect x="10" y="7" width="22" height="18" rx="4" fill="#0f172a" opacity="0.55" />
        <rect x="4" y="1" width="9" height="4" rx="1.5" fill="#0f172a" />
        <rect x="31" y="1" width="9" height="4" rx="1.5" fill="#0f172a" />
        <rect x="4" y="27" width="9" height="4" rx="1.5" fill="#0f172a" />
        <rect x="31" y="27" width="9" height="4" rx="1.5" fill="#0f172a" />
      </g>
    `;
  }

  function renderSvgMap(state) {
    const slotsLayer = $("svgSlotsLayer");
    const routeLayer = $("svgRouteLayer");
    const arm = $("svgBarrierArm");

    const g1 = state.gates["1"];
    const gateOpenAngle = g1 && (g1.gate_state === 2 || g1.gate_state === 3) ? -72 : 0;
    arm.setAttribute("transform", `translate(224, 390) rotate(${gateOpenAngle})`);

    let slotsHtml = "";
    for (const s of state.slots) {
      const box = SLOT_COORDS[s.slot_id];
      if (!box) continue;

      let fill = "rgba(16, 185, 129, 0.08)";
      let stroke = "#10b981";
      let dash = "7 5";
      let titleColor = "#ecfdf5";
      let subColor = "#6ee7b7";
      let carColor = null;

      if (s.status === "reserved") {
        fill = "rgba(59, 130, 246, 0.22)";
        stroke = "#38bdf8";
        dash = "";
        titleColor = "#e0f2fe";
        subColor = "#7dd3fc";
        carColor = "#38bdf8";
      } else if (s.status === "occupied") {
        fill = "rgba(71, 85, 105, 0.42)";
        stroke = "#64748b";
        dash = "";
        titleColor = "#f8fafc";
        subColor = "#cbd5e1";
        carColor = "#94a3b8";
      } else if (s.status === "anomaly" || s.status === "check" || s.status === "invalid") {
        fill = "rgba(245, 158, 11, 0.2)";
        stroke = "#f59e0b";
        dash = s.status === "invalid" ? "5 4" : "";
        titleColor = "#fef3c7";
        subColor = "#fcd34d";
        carColor = s.occupied ? "#f59e0b" : null;
      }

      const subText = s.plate
        ? `${s.label}: ${s.plate}`
        : s.label;
      const extraText = s.rfid ? `RFID ${s.rfid}` : (s.status === "free" ? "Sẵn sàng cấp ô" : "");

      slotsHtml += `
        <g class="svg-slot-group" data-slot-id="${s.slot_id}">
          <rect class="slot-box" x="${box.x}" y="${box.y}" width="${box.w}" height="${box.h}" rx="11"
                fill="${fill}" stroke="${stroke}" stroke-width="${s.status === "reserved" ? 3 : 2}"
                ${dash ? `stroke-dasharray="${dash}"` : ""} />
          <text x="${box.x + 14}" y="${box.y + 32}" fill="${titleColor}" font-size="22" font-weight="800">${s.name}</text>
          <text x="${box.x + 14}" y="${box.y + 56}" fill="${subColor}" font-size="12" font-weight="700">${escHtml(subText)}</text>
          ${extraText ? `<text x="${box.x + 14}" y="${box.y + 76}" fill="#94a3b8" font-size="10.5" font-family="Consolas,monospace">${escHtml(extraText)}</text>` : ""}
          ${carColor ? carSilhouetteSvg(box.x + box.w - 58, box.y + 14, carColor) : ""}
        </g>
      `;
    }
    slotsLayer.innerHTML = slotsHtml;

    // Gắn sự kiện click trực tiếp vào từng ô trên SVG ở chế độ TEST
    if (state.is_simulated) {
      slotsLayer.querySelectorAll(".svg-slot-group").forEach((g) => {
        const sid = Number(g.dataset.slotId);
        g.addEventListener("click", () => {
          postJson("/api/sim/slot-toggle", { slot_id: sid, kind: "occupied" }).then(pollState);
        });
        g.addEventListener("contextmenu", (ev) => {
          ev.preventDefault();
          postJson("/api/sim/slot-toggle", { slot_id: sid, kind: "valid" }).then(pollState);
        });
      });
    }

    // Vẽ đường dẫn phát sáng động khi cổng vào đang mở / chỉ dẫn ô
    if (state.guided_slot && SLOT_COORDS[state.guided_slot]) {
      const target = SLOT_COORDS[state.guided_slot];
      const cy = target.y + target.h / 2;
      const isLeft = target.side === "A";
      const turnX = isLeft ? 256 : 304;
      const endX = isLeft ? target.x + target.w - 4 : target.x + 4;
      const d = `M 280 404 V ${cy + 22} Q 280 ${cy} ${turnX} ${cy} H ${endX}`;
      routeLayer.innerHTML = `
        <path d="${d}" class="route-path-glow" filter="url(#blueGlow)" marker-end="url(#routeArrow)"
              opacity="${state.guided_opening ? 0.55 : 1}" />
      `;
    } else {
      routeLayer.innerHTML = "";
    }
  }

  function renderGateCard(prefix, gate) {
    const badge = $(`${prefix}StateBadge`);
    badge.textContent = gate.gate_state_name;
    badge.className = "badge";
    if (!gate.online || gate.gate_state === 5) badge.classList.add("badge-rose");
    else if (gate.gate_state === 3) badge.classList.add("badge-green");
    else if (gate.gate_state === 2 || gate.gate_state === 4) badge.classList.add("badge-amber");
    else badge.classList.add("badge-subtle");

    $(`${prefix}Led1`).textContent = gate.led_line1 || "—";
    $(`${prefix}Led2`).textContent = gate.led_line2 || "";
    $(`${prefix}RfidChip`).textContent = gate.rfid_uid ? `RFID#${gate.rfid_seq}: ${gate.rfid_uid}` : "RFID: —";

    const chk = gate.needs_check ? " • [CHỜ KIỂM TRA]" : "";
    $(`${prefix}Regs`).textContent =
      `ACK=${gate.ack_seq} (${gate.result_name}) | ACTIVE=${gate.active_visit} | PASSED=${gate.last_passed_visit}${chk}`;

    $(`${prefix}Sensors`).querySelectorAll(".sp").forEach((pill) => {
      const bit = Number(pill.dataset.bit);
      const on = Boolean(gate.gate_inputs & bit);
      pill.classList.remove("on", "danger");
      if (on) pill.classList.add(bit === 2 ? "danger" : "on");
    });
  }

  function renderVisits(state) {
    const tbody = $("visitsTbody");
    const rows = state.visits.filter((v) => {
      if (currentFilter === "active") return v.direction === "IN" && ["RESERVED", "OPENING", "PASSED_GATE", "PARKED", "CHECK_REQUIRED"].includes(v.state);
      if (currentFilter === "check") return v.state === "CHECK_REQUIRED";
      return true;
    });

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:#64748b;padding:18px;">Chưa có lượt xe phù hợp bộ lọc.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows.map((v) => {
      const [stLabel, stCls] = STATE_BADGES[v.state] || [v.state, "badge-subtle"];
      const dirBadge = v.direction === "IN"
        ? `<span class="badge badge-blue">VÀO</span>`
        : `<span class="badge badge-green">RA</span>`;
      const times = `${v.entry_time} / ${v.parked_at} / ${v.exit_time}`;

      let actions = "";
      if (v.direction === "IN" && v.state === "PARKED") {
        actions += `<button class="btn btn-xs btn-teal" data-quick-exit="${escHtml(v.plate)}">Cho ra</button>`;
      }
      if (v.direction === "IN" && ["RESERVED", "OPENING", "PASSED_GATE", "CHECK_REQUIRED"].includes(v.state)) {
        actions += `<button class="btn btn-xs btn-ghost" data-confirm-id="${v.visit_id}" data-slot="${escHtml(v.slot_name !== "—" ? v.slot_name : "A1")}">Xác nhận ô</button>`;
        actions += `<button class="btn btn-xs btn-danger-soft" data-cancel-id="${v.visit_id}">Hủy</button>`;
      }

      return `
        <tr>
          <td class="mono">#${v.visit_id}</td>
          <td>${dirBadge}</td>
          <td class="mono"><strong>${escHtml(v.plate)}</strong></td>
          <td class="mono" style="color:#fde68a;">${escHtml(v.rfid_uid || "—")}</td>
          <td class="mono"><strong>${escHtml(v.slot_name)}</strong></td>
          <td><span class="badge ${stCls}">${stLabel}</span></td>
          <td class="mono" style="font-size:11px;color:#94a3b8;">${times}</td>
          <td><div class="row-actions">${actions || "—"}</div></td>
        </tr>
      `;
    }).join("");

    tbody.querySelectorAll("[data-quick-exit]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const plate = btn.dataset.quickExit;
        $("inpPlate").value = plate;
        const r = await postJson("/api/exit", { plate });
        showToast(r.message || "Đã gửi lệnh mở cổng ra", !r.ok);
        pollState();
      });
    });

    tbody.querySelectorAll("[data-confirm-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const vid = Number(btn.dataset.confirmId);
        const chosen = window.prompt("Nhập tên ô thực tế xe đang đỗ (A1, A2, A3, B1, B2, B3):", btn.dataset.slot || "B2");
        if (!chosen) return;
        const r = await postJson("/api/visit/confirm-slot", { visit_id: vid, slot_name: chosen.trim().toUpperCase() });
        if (!r.ok) showToast(r.message || "Lỗi xác nhận ô", true);
        pollState();
      });
    });

    tbody.querySelectorAll("[data-cancel-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const vid = Number(btn.dataset.cancelId);
        await postJson("/api/visit/cancel", { visit_id: vid });
        pollState();
      });
    });
  }

  function renderLogs(logs) {
    const box = $("logConsole");
    const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.innerHTML = logs.map((item) => `
      <div class="log-entry">
        <span class="log-time">[${escHtml(item.time)}]</span>
        <span class="log-${escHtml(item.level || "info")}">${escHtml(item.text)}</span>
      </div>
    `).join("");
    if (nearBottom) box.scrollTop = box.scrollHeight;
  }

  function applyState(state) {
    lastState = state;
    $("busLabel").textContent = `${state.bus_label} · Nguồn ô: ${state.slot_mode === "software" ? "Phần mềm Pi 3B" : "Cảm biến 6 ô"}`;

    const availBox = $("kpiAvailableBox");
    availBox.classList.remove("kpi-emerald", "kpi-warn", "kpi-danger");
    if (state.available_count === 65535) {
      $("kpiAvailable").textContent = "CHỜ KT";
      availBox.classList.add("kpi-warn");
    } else {
      $("kpiAvailable").textContent = `${state.available_count} / 6`;
      availBox.classList.add(state.available_count === 0 ? "kpi-danger" : "kpi-emerald");
    }
    $("kpiOccupied").textContent = `${state.occupied_count + state.reserved_count} xe`;

    $("btnAuthEither").classList.toggle("active", state.auth_mode === "either");
    $("btnAuthCombined").classList.toggle("active", state.auth_mode === "combined");

    $("simCard").classList.toggle("hidden", !state.is_simulated);
    $("mapHint").textContent = state.is_simulated
      ? "Mẹo TEST: Click chuột trái vào ô để bật/tắt Có xe · Chuột phải để giả lập Lỗi cảm biến"
      : "Hiển thị trực tiếp trạng thái 6 ô và lộ trình dẫn xe trên Raspberry Pi 3B";

    if (state.is_simulated) {
      $("chkAutoGate").checked = state.sim.auto_gate;
      $("chkAutoPark").checked = state.sim.auto_park;
      $("btnToggleU1Link").textContent = state.sim.u1_online ? "Ngắt RS-485 #01" : "Nối lại RS-485 #01";
    }

    // Cập nhật Camera & OCR
    const cam = state.camera;
    $("camStateBadge").textContent = cam.running ? `Đang chạy Cam ${cam.index}` : "Đang tắt";
    $("camStateBadge").className = `badge ${cam.running ? "badge-green" : "badge-subtle"}`;
    $("btnCamToggle").textContent = cam.running ? "Tắt Camera" : "Bật Camera";
    $("btnCamToggle").className = `btn ${cam.running ? "btn-danger" : "btn-primary"}`;
    $("ocrStatusText").textContent = cam.ocr_status || "Sẵn sàng";

    if (cam.last_plate && cam.last_plate !== lastDetectedPlate) {
      lastDetectedPlate = cam.last_plate;
      $("inpPlate").value = cam.last_plate;
    }

    if (cam.has_frame && cam.frame_seq !== lastFrameSeq) {
      lastFrameSeq = cam.frame_seq;
      const img = $("camPreviewImg");
      img.src = `/api/camera/frame?t=${cam.frame_seq}`;
      img.classList.remove("hidden");
      $("camPlaceholder").classList.add("hidden");
    }

    renderSvgMap(state);
    renderGateCard("g1", state.gates["1"]);
    renderGateCard("g2", state.gates["2"]);
    renderVisits(state);
    renderLogs(state.logs);
  }

  async function pollState() {
    try {
      const res = await fetch("/api/state", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      $("heartbeatPill").classList.remove("offline");
      $("heartbeatText").textContent = "Trực tuyến";
      applyState(data);
    } catch {
      $("heartbeatPill").classList.add("offline");
      $("heartbeatText").textContent = "Mất kết nối";
    }
  }

  function handleImageFile(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async () => {
      const r = await postJson("/api/camera/upload", {
        filename: file.name,
        data_url: reader.result,
        lane: $("selCamLane").value,
        auto_dispatch: $("chkAutoDispatch").checked,
      });
      showToast(r.message || "Đang phân tích ảnh...", !r.ok);
      pollState();
    };
    reader.readAsDataURL(file);
  }

  // Gắn sự kiện các nút điều khiển
  $("btnManualIn").addEventListener("click", async () => {
    const r = await postJson("/api/entry", { plate: $("inpPlate").value });
    showToast(r.message, !r.ok);
    pollState();
  });

  $("btnManualOut").addEventListener("click", async () => {
    const r = await postJson("/api/exit", { plate: $("inpPlate").value });
    showToast(r.message, !r.ok);
    pollState();
  });

  $("inpPlate").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") $("btnManualIn").click();
  });

  $("btnClearChecks").addEventListener("click", async () => {
    await postJson("/api/device/clear-check");
    showToast("Đã xóa cờ CHỜ KIỂM TRA trên cả hai cổng.");
    pollState();
  });

  document.querySelectorAll(".auth-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await postJson("/api/auth-mode", { auth_mode: btn.dataset.mode });
      pollState();
    });
  });

  $("btnCamToggle").addEventListener("click", async () => {
    const enable = !(lastState && lastState.camera.running);
    const r = await postJson("/api/camera/toggle", {
      enable,
      camera: Number($("selCamIdx").value),
      lane: $("selCamLane").value,
      auto_dispatch: $("chkAutoDispatch").checked,
    });
    if (!r.ok && r.message) showToast(r.message, true);
    pollState();
  });

  $("btnSampleImg").addEventListener("click", async () => {
    const r = await postJson("/api/camera/sample", {
      lane: $("selCamLane").value,
      auto_dispatch: $("chkAutoDispatch").checked,
    });
    showToast(r.message || "Đang đọc ảnh biển mẫu...", !r.ok);
    pollState();
  });

  $("fileImgUpload").addEventListener("change", (ev) => {
    handleImageFile(ev.target.files[0]);
    ev.target.value = "";
  });

  const dropZone = $("camDropZone");
  dropZone.addEventListener("dragover", (ev) => { ev.preventDefault(); dropZone.classList.add("dragover"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (ev) => {
    ev.preventDefault();
    dropZone.classList.remove("dragover");
    handleImageFile(ev.dataTransfer.files[0]);
  });

  $("chkAutoGate").addEventListener("change", () => {
    postJson("/api/sim/config", { auto_gate: $("chkAutoGate").checked });
  });
  $("chkAutoPark").addEventListener("change", () => {
    postJson("/api/sim/config", { auto_park: $("chkAutoPark").checked });
  });

  $("btnTapRfidIn").addEventListener("click", async () => {
    const r = await postJson("/api/sim/rfid", { unit_id: 1, uid: $("inpSimRfid").value });
    if (!r.ok) showToast(r.message, true);
    pollState();
  });
  $("btnTapRfidOut").addEventListener("click", async () => {
    const r = await postJson("/api/sim/rfid", { unit_id: 2, uid: $("inpSimRfid").value });
    if (!r.ok) showToast(r.message, true);
    pollState();
  });

  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await postJson("/api/sim/preset", { preset: btn.dataset.preset });
      pollState();
    });
  });

  document.querySelectorAll(".btn-step").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await postJson("/api/sim/step", { unit_id: Number(btn.dataset.unit), action: btn.dataset.act });
      pollState();
    });
  });

  $("visitFilters").querySelectorAll(".ftab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $("visitFilters").querySelectorAll(".ftab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      currentFilter = tab.dataset.filter;
      if (lastState) renderVisits(lastState);
    });
  });

  pollState();
  setInterval(pollState, 350);
})();
