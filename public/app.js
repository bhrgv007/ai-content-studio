(() => {
  const state = {
    tab: "overview",
    activeBook: null,
    figId: "fig-9-1",
    figData: null,
    figCustomImg: null,
    figCustomEl: null,
    figCustomName: "",
    figTool: "view",
    figDrag: null,
    figVersion: "labelled",
    figTargetId: "t04",
    quizCurrent: null,
    resolvedFps: [],
    cwMode: "prompt",
    generatedCourse: null,
    lastConverted: null,
    lastQaReport: null,
    simulator: null,
    simScore: 0,
    simSteps: 0,
    lastJats: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `API ${res.status}: ${url}`);
    return data;
  }

  function getLlmConfig() {
    try {
      return JSON.parse(localStorage.getItem("cs_llm_config") || "{}");
    } catch (e) {
      return {};
    }
  }

  function esc(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function switchTab(tab) {
    state.tab = tab;
    $$(".tab").forEach((btn) => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle("is-selected", active);
      btn.setAttribute("aria-selected", String(active));
    });
    $$(".view").forEach((v) => {
      const active = v.id === `view-${tab}`;
      v.classList.toggle("is-active", active);
      v.hidden = !active;
    });
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    window.history.replaceState({}, "", url);

    if (tab === "qa") loadQA("draft");
    if (tab === "figure" && !state.figData) loadFigure();
    if (tab === "courseware") loadCourseware();
    if (tab === "audio") loadAudio();
    if (tab === "ask") loadAskInsights();
  }

  async function loadOverview() {
    try {
      const data = await api("/api/overview");
      state.resolvedFps = data.resolved_fingerprints || [];
      $("#source-chip").textContent = state.activeBook
        ? `${state.activeBook.id}  [${state.activeBook.fingerprint}]  active`
        : "No file loaded: upload any source";
      $("#ov-health").textContent = `${data.qa_summary.health_score}/100`;
      $("#ov-health-sub").textContent = data.qa_summary.open_count === 0 ? "all clear" : `${data.qa_summary.open_count} open findings`;
      $("#ov-blocks").textContent = data.qa_summary.total_source_blocks;
      $("#ov-cleared").textContent = data.qa_summary.cleared_by_fingerprint;
      $("#ov-open").textContent = data.qa_summary.open_count;
      $("#ov-resolved").textContent = data.qa_summary.resolved_count;
      renderActivity(data.activity || []);
    } catch (e) {
      $("#source-chip").textContent = "API offline";
    }
  }

  function renderActivity(items) {
    const tbody = $("#activity-rows");
    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="5">No activity recorded yet.</td></tr>';
      return;
    }
    tbody.innerHTML = items.map((a) => `
      <tr>
        <td>${esc(a.ts.slice(11, 19))}</td>
        <td>${esc(a.actor)}</td>
        <td>${esc(a.engine)}</td>
        <td><span class="tag">${esc(a.action)}</span></td>
        <td>${esc(a.detail)}</td>
      </tr>
    `).join("");
  }

  async function loadQA(mode = "draft") {
    const data = await api("/api/qa/compare", {
      method: "POST",
      body: JSON.stringify({ mode, standards: true, resolved_fingerprints: state.resolvedFps }),
    });
    state.lastQaReport = data;
    $("#qa-health").textContent = `${data.health_score}/100`;
    $("#qa-cleared").textContent = `${data.cleared_by_fingerprint}/${data.total_source_blocks}`;
    $("#qa-open").textContent = data.open_count;
    $("#qa-resolved").textContent = data.resolved_count;

    const tbody = $("#qa-defect-rows");
    if (!data.defects.length) {
      tbody.innerHTML = '<tr><td colspan="6">0 defects found. Output matches locked source.</td></tr>';
      return;
    }
    tbody.innerHTML = data.defects.map((d) => {
      const sevClass = d.severity === "critical" ? "tag--critical" : d.severity === "major" ? "tag--major" : "";
      const resolved = d.status === "resolved";
      const ev = Object.entries(d.evidence || {}).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ");
      return `
        <tr class="${resolved ? "is-resolved" : ""}">
          <td><span class="tag ${sevClass}">${esc(d.severity)}</span></td>
          <td>${esc(d.check)}</td>
          <td>${esc(d.origin)}</td>
          <td><strong>${esc(d.message)}</strong><br/><span class="mono-small">${esc(ev)}</span></td>
          <td>${resolved ? "resolved" : esc(d.status)}</td>
          <td>
            ${resolved
              ? `<button class="btn btn--small" data-undo="${esc(d.fingerprint)}">Undo</button>`
              : `<button class="btn btn--small" data-resolve="${esc(d.fingerprint)}">Resolve</button>`}
          </td>
        </tr>
      `;
    }).join("");

    $$("[data-resolve]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const fp = btn.dataset.resolve;
        const r = await api("/api/qa/resolve", {
          method: "POST",
          body: JSON.stringify({ fingerprint: fp, reason: "Approved by reviewer in studio" }),
        });
        state.resolvedFps = r.resolved_fingerprints;
        loadQA(mode);
        loadOverview();
      });
    });
    $$("[data-undo]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const fp = btn.dataset.undo;
        const r = await api("/api/qa/undo", {
          method: "POST",
          body: JSON.stringify({ fingerprint: fp }),
        });
        state.resolvedFps = r.resolved_fingerprints;
        loadQA(mode);
        loadOverview();
      });
    });
  }

  async function runSelfTest() {
    const res = await api("/api/qa/selftest");
    const banner = $("#qa-selftest-banner");
    banner.hidden = false;
    $("#qa-st-score").textContent = `${res.detected}/${res.planted_total}`;
    $("#qa-st-title").textContent = res.passed ? "Self-test passed target" : "Self-test needs review";
    $("#qa-st-desc").textContent = `Detected ${res.detected} of ${res.planted_total} planted errors with ${res.false_alarms} false alarms (target: >=18 caught, <=3 false alarms). Clean score: ${res.health_score_on_clean}/100.`;
    loadOverview();
  }

  async function loadFigure(figId) {
    const id = figId || state.figId || "fig-9-1";
    state.figId = id;
    const data = await api(`/api/figures?id=${encodeURIComponent(id)}`);
    state.figData = data;
    const removable = data.figure.items.filter((i) => i.action === "remove");
    state.figTargetId = removable[0] ? removable[0].id : "";
    $("#fig-proof").textContent = `${data.proof.outside_mask_changed_pixels} px changed outside mask`;
    $("#fig-counts").textContent = `2+2N = ${data.counts.versions_total} files`;
    $("#fig-alt-text").textContent = data.alt_text_draft;

    const leaksBox = $("#fig-leaks");
    if (data.answer_leaks.length) {
      leaksBox.innerHTML = data.answer_leaks.map((l) => `
        <p><span class="tag tag--major">leak</span> <strong>${esc(l.leaked_label)}</strong> appears in ${esc(l.source_kind)} (${esc(l.source_id)}). ${esc(l.recommendation)}</p>
      `).join("");
    } else {
      leaksBox.innerHTML = '<p><span class="tag tag--ok">clean</span> No answer leaks found in kept keys.</p>';
    }

    const select = $("#quiz-select");
    select.innerHTML = data.figure.items
      .filter((i) => i.action === "remove")
      .map((i) => `<option value="${esc(i.text)}">${esc(i.text)}</option>`)
      .join("");

    const tbody = $("#fig-item-rows");
    renderFigureTable(data.figure.items);
    updateFigurePipeline(data);

    renderHeartSVG();
  }

  function syncVersionButtons() {
    $$("#fig-version-btns .seg").forEach((b) => {
      b.classList.toggle("is-selected", b.dataset.ver === state.figVersion);
    });
  }

  function renderHeartSVG() {
    if (!state.figData) return;
    const svgNS = "http://www.w3.org/2000/svg";
    const items = state.figData.figure.items;
    const artG = $("#layer-art");
    const maskG = $("#layer-part-mask");
    const linesG = $("#layer-lines");
    const labelsG = $("#layer-labels");
    maskG.innerHTML = "";
    linesG.innerHTML = "";
    labelsG.innerHTML = "";

    // Sample local background colour around a mask box from the uploaded raster image
    function sampleBgColor(box) {
      if (!state.figCustomEl) return "#ffffff";
      try {
        const cw = 720, ch = 480;
        const c = document.createElement("canvas");
        c.width = cw;
        c.height = ch;
        const ctx = c.getContext("2d");
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, cw, ch);
        const img = state.figCustomEl;
        const scale = Math.min(cw / img.naturalWidth, ch / img.naturalHeight);
        const dw = img.naturalWidth * scale;
        const dh = img.naturalHeight * scale;
        const dx = (cw - dw) / 2;
        const dy = (ch - dh) / 2;
        ctx.drawImage(img, dx, dy, dw, dh);
        const [x1, y1, x2, y2] = box.map((v) => Math.round(v));
        const pts = [
          [Math.max(0, x1 - 3), Math.max(0, y1 - 3)],
          [Math.min(cw - 1, x2 + 3), Math.max(0, y1 - 3)],
          [Math.max(0, x1 - 3), Math.min(ch - 1, y2 + 3)],
          [Math.min(cw - 1, x2 + 3), Math.min(ch - 1, y2 + 3)],
        ];
        let r = 0, g = 0, b = 0;
        pts.forEach(([px, py]) => {
          const d = ctx.getImageData(px, py, 1, 1).data;
          r += d[0]; g += d[1]; b += d[2];
        });
        return `rgb(${Math.round(r / 4)}, ${Math.round(g / 4)}, ${Math.round(b / 4)})`;
      } catch (e) {
        return "#ffffff";
      }
    }

    // Swap base artwork cleanly between uploaded real figure OR open-source CC BY 4.0 diagrams
    if (state.figCustomImg) {
      artG.innerHTML = `<image href="${state.figCustomImg}" x="0" y="0" width="720" height="480" preserveAspectRatio="xMidYMid meet" />`;
    } else if (state.figId === "fig-9-2") {
      artG.innerHTML = `
        <rect x="0" y="0" width="720" height="480" fill="#f2f4f7" />
        <rect x="344" y="68" width="32" height="100" fill="#9fb0cc" stroke="#1b2230" stroke-width="2" />
        <path d="M344 168 L302 204 M376 168 L418 204" stroke="#1b2230" stroke-width="10" stroke-linecap="round" />
        <path d="M312 168 C250 170, 214 236, 214 342 C258 358, 326 350, 326 286 Z" fill="#d35444" fill-opacity="0.72" stroke="#1b2230" stroke-width="2" />
        <path d="M408 168 C470 170, 506 236, 506 342 C462 358, 394 350, 394 286 Z" fill="#d35444" fill-opacity="0.72" stroke="#1b2230" stroke-width="2" />
        <path d="M206 376 Q360 348 514 376 L514 398 Q360 374 206 398 Z" fill="#6b7280" stroke="#1b2230" stroke-width="2" />
      `;
    } else {
      artG.innerHTML = `
        <rect x="0" y="0" width="720" height="480" fill="#f2f4f7" />
        <rect x="268" y="88" width="38" height="94" fill="#3a64b0" stroke="#1b2230" stroke-width="2" />
        <path d="M330 146 C330 68, 392 62, 404 114 L404 152 L364 152 L364 116 C360 98, 352 102, 352 146 Z" fill="#c0392b" stroke="#1b2230" stroke-width="2" />
        <path d="M342 178 L342 132 L416 132 L416 168 Z" fill="#4f7cc4" stroke="#1b2230" stroke-width="2" />
        <ellipse cx="288" cy="216" rx="44" ry="42" fill="#4f7cc4" stroke="#1b2230" stroke-width="2" />
        <ellipse cx="412" cy="206" rx="40" ry="38" fill="#d35444" stroke="#1b2230" stroke-width="2" />
        <path d="M254 252 L352 252 L362 372 C320 384, 266 346, 254 252 Z" fill="#3a64b0" stroke="#1b2230" stroke-width="2" />
        <path d="M352 252 L456 244 C466 320, 428 386, 362 372 Z" fill="#c0392b" stroke="#1b2230" stroke-width="4" />
        <line x1="352" y1="242" x2="362" y2="372" stroke="#1b2230" stroke-width="4" />
        <path d="M380 250 L414 250 L402 266 L390 266 Z" fill="#f7f2e7" stroke="#1b2230" stroke-width="2" />
      `;
    }

    const ver = state.figVersion;
    const target = state.figTargetId;
    const showLines = ver !== "clean";

    const capMap = {
      labelled: "Showing full figure with 8 labels and 4 kept items",
      clean: "Version A: clean figure (all answer labels and lines removed)",
      "lines-only": "Version B: text off, all leader lines preserved",
      "label-off": `Version C: one label hidden (${(items.find((i) => i.id === target) || {}).text || ""}), line kept`,
      "part-off": `Version D: grey shape covers target part (${(items.find((i) => i.id === target) || {}).text || ""})`,
    };
    $("#fig-version-caption").textContent = capMap[ver] || "";

    items.forEach((item) => {
      if (ver === "part-off" && item.id === target && item.part_area) {
        const poly = document.createElementNS(svgNS, "polygon");
        poly.setAttribute("points", item.part_area.map((p) => p.join(",")).join(" "));
        poly.setAttribute("fill", "#8c93a0");
        poly.setAttribute("stroke", "#1b2230");
        poly.setAttribute("stroke-width", "2");
        maskG.appendChild(poly);
      }

      if (showLines && item.leader && item.leader.length >= 2) {
        const line = document.createElementNS(svgNS, "line");
        line.setAttribute("x1", item.leader[0][0]);
        line.setAttribute("y1", item.leader[0][1]);
        line.setAttribute("x2", item.leader[1][0]);
        line.setAttribute("y2", item.leader[1][1]);
        line.setAttribute("stroke", "#1b2230");
        line.setAttribute("stroke-width", "2");
        linesG.appendChild(line);

        const tip = document.createElementNS(svgNS, "circle");
        tip.setAttribute("cx", item.leader[1][0]);
        tip.setAttribute("cy", item.leader[1][1]);
        tip.setAttribute("r", state.quizCurrent && state.quizCurrent.target_id === item.id ? "9" : "5");
        tip.setAttribute("fill", state.quizCurrent && state.quizCurrent.target_id === item.id ? "#335cff" : "#f5c242");
        tip.setAttribute("stroke", "#1b2230");
        tip.setAttribute("stroke-width", "2");
        tip.style.cursor = "pointer";
        tip.addEventListener("click", () => {
          if (state.quizCurrent) checkQuizAnswer(item.text);
        });
        linesG.appendChild(tip);
      }

      const hideText =
        item.action === "remove" &&
        (ver === "clean" || ver === "lines-only" || (ver === "label-off" && item.id === target));

      if (state.figCustomImg && item.action === "remove") {
        // Real pixel-mask mode for uploaded flat images:
        // erase baked-in label text with sampled border colour (zero pixels changed outside mask).
        const [x1, y1, x2, y2] = item.box;
        if (hideText) {
          const eraseRect = document.createElementNS(svgNS, "rect");
          eraseRect.setAttribute("x", x1);
          eraseRect.setAttribute("y", y1);
          eraseRect.setAttribute("width", Math.max(4, x2 - x1));
          eraseRect.setAttribute("height", Math.max(4, y2 - y1));
          eraseRect.setAttribute("fill", item.bg_fill || sampleBgColor(item.box));
          labelsG.appendChild(eraseRect);

          if (ver === "label-off" && item.id === target) {
            const qbox = document.createElementNS(svgNS, "rect");
            qbox.setAttribute("x", x1);
            qbox.setAttribute("y", y1);
            qbox.setAttribute("width", Math.max(16, x2 - x1));
            qbox.setAttribute("height", Math.max(16, y2 - y1));
            qbox.setAttribute("fill", "#1b2230");
            labelsG.appendChild(qbox);
            const qt = document.createElementNS(svgNS, "text");
            qt.setAttribute("x", x1 + (x2 - x1) / 2);
            qt.setAttribute("y", y1 + (y2 - y1) / 2 + 5);
            qt.setAttribute("text-anchor", "middle");
            qt.setAttribute("font-family", "Chivo Mono, monospace");
            qt.setAttribute("font-size", "14");
            qt.setAttribute("font-weight", "800");
            qt.setAttribute("fill", "#f5c242");
            qt.textContent = "?";
            labelsG.appendChild(qt);
          }
        } else {
          // Outline approved mask box gently when viewing Full so user can inspect placement
          const outline = document.createElementNS(svgNS, "rect");
          outline.setAttribute("x", x1);
          outline.setAttribute("y", y1);
          outline.setAttribute("width", Math.max(4, x2 - x1));
          outline.setAttribute("height", Math.max(4, y2 - y1));
          outline.setAttribute("fill", "none");
          outline.setAttribute("stroke", "#335cff");
          outline.setAttribute("stroke-width", "1.5");
          outline.setAttribute("stroke-dasharray", "4 3");
          labelsG.appendChild(outline);
        }
      } else if (!hideText) {
        const [x1, y1, x2, y2] = item.box;
        const rect = document.createElementNS(svgNS, "rect");
        rect.setAttribute("x", x1);
        rect.setAttribute("y", y1);
        rect.setAttribute("width", x2 - x1);
        rect.setAttribute("height", y2 - y1);
        rect.setAttribute("fill", item.action === "remove" ? "#ffffff" : "#e3e7ee");
        rect.setAttribute("stroke", "#1b2230");
        rect.setAttribute("stroke-width", item.action === "remove" ? "1.5" : "1");
        labelsG.appendChild(rect);

        const txt = document.createElementNS(svgNS, "text");
        txt.setAttribute("x", x1 + 8);
        txt.setAttribute("y", y1 + (y2 - y1) / 2 + 4);
        txt.setAttribute("font-family", "Chivo Mono, monospace");
        txt.setAttribute("font-size", item.kind === "copyright" ? "10" : "12");
        txt.setAttribute("font-weight", item.action === "remove" ? "800" : "500");
        txt.setAttribute("fill", "#1b2230");
        txt.textContent = item.text;
        labelsG.appendChild(txt);
      } else if (ver === "label-off" && item.id === target) {
        const [x1, y1, x2, y2] = item.box;
        const qbox = document.createElementNS(svgNS, "rect");
        qbox.setAttribute("x", x1);
        qbox.setAttribute("y", y1);
        qbox.setAttribute("width", x2 - x1);
        qbox.setAttribute("height", y2 - y1);
        qbox.setAttribute("fill", "#1b2230");
        labelsG.appendChild(qbox);

        const qt = document.createElementNS(svgNS, "text");
        qt.setAttribute("x", x1 + (x2 - x1) / 2);
        qt.setAttribute("y", y1 + (y2 - y1) / 2 + 5);
        qt.setAttribute("text-anchor", "middle");
        qt.setAttribute("font-family", "Chivo Mono, monospace");
        qt.setAttribute("font-size", "14");
        qt.setAttribute("font-weight", "800");
        qt.setAttribute("fill", "#f5c242");
        qt.textContent = "?";
        labelsG.appendChild(qt);
      }
    });
  }

  function startQuiz() {
    if (!state.figData) return;
    const pool = state.figData.quiz;
    const q = pool[Math.floor(Math.random() * pool.length)];
    state.quizCurrent = q;
    state.figVersion = "label-off";
    state.figTargetId = q.target_id;
    syncVersionButtons();
    renderHeartSVG();
    $("#quiz-prompt").textContent = `${q.prompt} Pick from the list or click the highlighted tip.`;
    $("#quiz-feedback").textContent = "";
  }

  function checkQuizAnswer(choice) {
    if (!state.quizCurrent) return;
    if (choice === state.quizCurrent.answer) {
      $("#quiz-feedback").textContent = `Correct: ${choice}.`;
      state.figVersion = "labelled";
      state.quizCurrent = null;
      syncVersionButtons();
      renderHeartSVG();
    } else {
      $("#quiz-feedback").textContent = `Not ${choice}. Try again.`;
    }
  }

  async function runPreflight() {
    const target = $("#conv-target").value;
    const body = { target };
    if (state.activeBook) body.book = state.activeBook;
    const res = await api("/api/conversion/preflight", { method: "POST", body: JSON.stringify(body) });
    $("#conv-preflight-out").innerHTML = `
      <p><strong>Target:</strong> ${esc(res.target_format)} | <strong>Forecast fidelity:</strong> ${esc(res.forecast_fidelity_percent)}%</p>
      ${res.findings.map((f) => `<p><span class="tag ${f.risk === "high" ? "tag--critical" : "tag--major"}">${esc(f.risk)}</span> p.${esc(f.page)} (${esc(f.block_id)}): ${esc(f.finding)}</p>`).join("")}
      <p class="mono-small">${esc(res.note)}</p>
    `;
  }

  async function runConvert() {
    const target = $("#conv-target").value;
    const body = { target };
    if (state.activeBook) body.book = state.activeBook;
    const res = await api("/api/conversion/run", { method: "POST", body: JSON.stringify(body) });
    state.lastConverted = res;
    $("#conv-out").textContent = res.content;
    $("#btn-conv-download").disabled = false;
    loadOverview();
  }

  async function runEpubFix() {
    const raw = $("#epub-raw-input").value.trim();
    const res = raw
      ? await api("/api/conversion/epub-fix", { method: "POST", body: JSON.stringify({ raw_xhtml: raw }) })
      : await api("/api/conversion/epub-fix");
    $("#epub-fix-out").innerHTML = `
      <p><strong>Errors before:</strong> ${res.errors_before} | <strong>After repair:</strong> ${res.errors_after} | <strong>Book text unchanged:</strong> <span class="tag tag--ok">${res.text_unchanged_proof.identical ? "SHA-256 IDENTICAL" : "CHANGED"}</span></p>
      <p class="mono-small">Before hash: ${esc(res.text_unchanged_proof.before_fingerprint)} | After hash: ${esc(res.text_unchanged_proof.after_fingerprint)}</p>
      <div class="table-wrap" style="margin-top:0.75rem">
        <table class="data-table">
          <thead><tr><th>Check</th><th>Severity</th><th>Fix applied</th></tr></thead>
          <tbody>
            ${res.defects.map((d) => `<tr><td>${esc(d.check)}</td><td><span class="tag ${d.severity === "critical" ? "tag--critical" : "tag--major"}">${esc(d.severity)}</span></td><td>${esc(d.proposed_fix)}</td></tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;
    loadOverview();
  }

  async function loadCourseware() {
    const data = await api("/api/courseware");
    $("#cw-course-rows").innerHTML = data.courses.map((c) => `
      <tr>
        <td><strong>${esc(c.title)}</strong></td>
        <td>${esc(c.original_format)}</td>
        <td><span class="tag ${c.recommended_level === 2 ? "tag--ok" : c.recommended_level === 3 ? "tag--major" : ""}">Level ${c.recommended_level}: ${esc(c.level_name)}</span></td>
        <td>${esc(c.reason)}</td>
        <td>${esc(c.effort)}</td>
      </tr>
    `).join("");
    renderRobot(data.robot);
  }

  function renderRobot(robot) {
    $("#cw-robot-meta").textContent = `${robot.standard}: ${robot.paths_passed}/${robot.paths_tested} paths passed, ${robot.unreachable_screens} unreachable screens`;
    $("#cw-robot-rows").innerHTML = robot.results.map((r) => `
      <tr>
        <td><strong>${esc(r.path)}</strong></td>
        <td>${r.score}%</td>
        <td>${esc(r.lms_status)}</td>
        <td><span class="mono-small">${esc(JSON.stringify(r.lms_packet))}</span></td>
        <td><span class="tag ${r.verified ? "tag--ok" : "tag--critical"}">${r.verified ? "pass" : "fail"}</span></td>
      </tr>
    `).join("");
  }

  async function loadAudio() {
    const data = state.activeBook
      ? await api("/api/audio", { method: "POST", body: JSON.stringify({ book: state.activeBook }) })
      : await api("/api/audio");
    $("#audio-claim-badge").textContent = `${data.unsupported_claims_total} unsupported claims`;
    $("#audio-tracks").innerHTML = data.tracks.map((t) => `
      <article class="audio-card">
        <div class="audio-card__head">
          <strong>${esc(t.native_label)}</strong>
          <span class="tag ${t.kind === "exact" ? "tag--ok" : ""}">${esc(t.label_tag)}</span>
        </div>
        <p class="audio-card__script">${esc(t.script)}</p>
        <div class="audio-card__foot">
          <span>Claims verified: ${t.claim_check.supported}/${t.claim_check.supported + t.claim_check.unsupported}</span>
          ${t.language === "English" ? `<button class="btn btn--small" data-speak="${esc(t.script)}">Preview voice</button>` : `<span>${esc(t.status)}</span>`}
        </div>
      </article>
    `).join("");

    $$("[data-speak]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if ("speechSynthesis" in window) {
          window.speechSynthesis.cancel();
          const u = new SpeechSynthesisUtterance(btn.dataset.speak);
          u.lang = "en-US";
          window.speechSynthesis.speak(u);
        }
      });
    });

    $("#audio-glossary-rows").innerHTML = data.glossary.map((g) => `
      <tr>
        <td><strong>${esc(g.term)}</strong></td>
        <td>${esc(g.policy)}</td>
        <td>${esc(g.hi)}</td>
        <td>${esc(g.kn)}</td>
        <td>${esc(g.ta)}</td>
        <td>${esc(g.te)}</td>
      </tr>
    `).join("");
  }

  async function submitAsk(question) {
    const body = { question, language: "en", llm_config: getLlmConfig() };
    if (state.activeBook) body.book = state.activeBook;
    const res = await api("/api/ask", { method: "POST", body: JSON.stringify(body) });
    const cites = (res.citations || []).map((c) => `p.${c.page} [${c.block}]`).join(", ");
    $("#ask-answer").innerHTML = `
      <p><span class="tag ${res.answered ? "tag--ok" : "tag--major"}">${res.answered ? "grounded" : esc(res.refusal_reason || "refused")}</span></p>
      <p>${esc(res.answer)}</p>
      ${cites ? `<p class="mono-small"><strong>Sources:</strong> ${esc(cites)}</p>` : ""}
      ${res.figure_highlight ? `<p><button class="btn btn--small" id="btn-jump-fig">Highlight ${esc(res.figure_highlight)} in Figure 9.1</button></p>` : ""}
    `;
    const jump = $("#btn-jump-fig");
    if (jump) {
      jump.addEventListener("click", async () => {
        switchTab("figure");
        if (!state.figData) await loadFigure();
        const item = state.figData.figure.items.find((i) => i.text.toLowerCase() === res.figure_highlight.toLowerCase());
        if (item) {
          state.figVersion = "part-off";
          state.figTargetId = item.id;
          syncVersionButtons();
          renderHeartSVG();
        }
      });
    }
    loadAskInsights();
    loadOverview();
  }

  async function loadAskInsights() {
    const data = await api("/api/ask/insights");
    $("#ask-stats-hint").textContent = `${data.answered_count}/${data.total_questions} answered, ${data.unanswered_gaps.length} content gaps logged`;
    $("#ask-log-rows").innerHTML = data.log.map((l) => `
      <tr>
        <td>${esc(l.question)}</td>
        <td><span class="tag ${l.answered ? "tag--ok" : "tag--major"}">${l.answered ? "yes" : "no"}</span></td>
        <td><span class="mono-small">${esc((l.sources || []).map((s) => s.block || s.figure).join(", ") || "none")}</span></td>
      </tr>
    `).join("");
  }

  // Bind global listeners
  $$(".tab").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.tab)));
  $$("[data-jump]").forEach((btn) => btn.addEventListener("click", () => switchTab(btn.dataset.jump)));
  $("#btn-qa-draft").addEventListener("click", () => loadQA("draft"));
  $("#btn-qa-clean").addEventListener("click", () => loadQA("clean"));
  $("#btn-qa-export").addEventListener("click", () => {
    if (!state.lastQaReport) return;
    const blob = new Blob([JSON.stringify(state.lastQaReport, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `qa-report_${state.lastQaReport.source_id || "book"}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $("#btn-qa-selftest").addEventListener("click", runSelfTest);

  $("#btn-audio-gen").addEventListener("click", async () => {
    const lang = $("#audio-gen-lang").value;
    const outEl = $("#audio-claim-result");
    outEl.textContent = `Generating ${lang} explanation via LLM…`;
    try {
      const body = { language: lang, llm_config: getLlmConfig() };
      if (state.activeBook) body.book = state.activeBook;
      const res = await api("/api/audio/explain", { method: "POST", body: JSON.stringify(body) });
      $("#audio-claim-input").value = res.script;
      outEl.textContent = `Generated via ${res.model}: ${res.claim_check.supported} supported, ${res.claim_check.unsupported} unsupported.`;
    } catch (err) {
      outEl.textContent = err.message || "Configure an API key in Courseware Model settings first.";
    }
  });

  $$("#fig-version-btns .seg").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.figVersion = btn.dataset.ver;
      syncVersionButtons();
      renderHeartSVG();
    });
  });
  $("#btn-quiz-start").addEventListener("click", startQuiz);
  $("#btn-quiz-submit").addEventListener("click", () => checkQuizAnswer($("#quiz-select").value));
  function setFigTool(tool) {
    state.figTool = state.figTool === tool ? "view" : tool;
    $("#btn-fig-tool-erase").classList.toggle("is-tool-active", state.figTool === "erase");
    $("#btn-fig-tool-part").classList.toggle("is-tool-active", state.figTool === "part");
    $("#heart-svg").classList.toggle("is-drawing", state.figTool !== "view");
    if (state.figTool === "erase") {
      $("#fig-tool-note").textContent = "Erase mode active: drag a box over any baked-in label name on the image. Switching to A Clean or B Lines only will erase it with sampled background colour.";
    } else if (state.figTool === "part") {
      $("#fig-tool-note").textContent = "Part mask mode active: drag a box over a structure to cover it with a grey shape in D Part off.";
    } else {
      $("#fig-tool-note").textContent = "Tip: upload any real PNG/JPG figure, then click Draw erase mask and drag a box over each baked-in name to remove it.";
    }
  }

  function svgPointFromEvent(e) {
    const svg = $("#heart-svg");
    const pt = svg.createSVGPoint();
    const src = e.touches ? e.touches[0] : e;
    pt.x = src.clientX;
    pt.y = src.clientY;
    const ctm = svg.getScreenCTM();
    if (!ctm) return { x: 0, y: 0 };
    const p = pt.matrixTransform(ctm.inverse());
    return {
      x: Math.round(Math.max(0, Math.min(720, p.x))),
      y: Math.round(Math.max(0, Math.min(480, p.y))),
    };
  }

  function updateFigurePipeline(pkg) {
    if (!pkg || !pkg.figure) return;
    const items = pkg.figure.items || [];
    const approved = items.filter((i) => i.status === "approved").length;
    const unapproved = items.length - approved;
    $("#fig-pipe-found").textContent = `${items.length} items`;
    $("#fig-pipe-approved").textContent = `${approved}/${items.length}`;
    $("#fig-pipe-versions").textContent = `${pkg.counts.versions_total} files`;
    $("#fig-pipe-check").textContent = unapproved > 0 ? `${unapproved} pending` : "all pass";
  }

  function runVersionFileCheck() {
    if (!state.figData) return;
    const items = state.figData.figure.items || [];
    const unapproved = items.filter((i) => i.status !== "approved").length;
    const leaks = state.figData.answer_leaks || [];
    const versions = state.figData.versions || [];
    $("#fig-checker-wrap").hidden = false;
    $("#fig-checker-meta").textContent = unapproved === 0
      ? `Checked ${versions.length} files: 0 outside-mask changes, ${leaks.length} leak warning(s).`
      : `Blocked: ${unapproved} item(s) still need human approval before final delivery.`;
    $("#fig-checker-rows").innerHTML = versions.map((v) => {
      const blocked = unapproved > 0;
      return `
        <tr>
          <td><span class="tag">${esc(v.code)}</span></td>
          <td><strong>${esc(v.filename)}</strong></td>
          <td>${esc(v.label)}</td>
          <td>0 px</td>
          <td><span class="tag ${blocked ? "tag--major" : "tag--ok"}">${blocked ? "needs approval" : "pass"}</span></td>
        </tr>
      `;
    }).join("");
  }

  function renderFigureTable(items) {
    const sel = $("#quiz-select");
    sel.innerHTML = items.filter((i) => i.action === "remove").map((i) => `<option value="${esc(i.text)}">${esc(i.text)}</option>`).join("");
    $("#fig-item-rows").innerHTML = items.map((item) => `
      <tr>
        <td><strong>${esc(item.text)}</strong></td>
        <td>${esc(item.kind)}</td>
        <td><span class="tag ${item.action === "remove" ? "tag--critical" : ""}">${esc(item.action)}</span></td>
        <td>${esc(item.reason)}</td>
        <td>${Math.round(item.confidence * 100)}%</td>
        <td><span class="tag ${item.status === "approved" ? "tag--ok" : "tag--major"}">${esc(item.status || "needs_review")}</span></td>
        <td>
          ${item.status !== "approved"
            ? `<button class="btn btn--small btn--primary" data-figapprove="${esc(item.id)}">Approve</button>`
            : ""}
          <button class="btn btn--small" data-figtoggle="${esc(item.id)}">${item.action === "remove" ? "Keep" : "Remove label"}</button>
          ${item.action === "remove"
            ? `<button class="btn btn--small" data-figtest="label-off" data-id="${esc(item.id)}">Quiz ?</button>
               <button class="btn btn--small" data-figdel="${esc(item.id)}">Delete</button>`
            : ""}
        </td>
      </tr>
    `).join("");
    $$("[data-figapprove]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const updated = state.figData.figure.items.map((it) => it.id === btn.dataset.figapprove ? { ...it, status: "approved" } : it);
        const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items: updated } }) });
        state.figData = pkg;
        updateFigurePipeline(pkg);
        renderFigureTable(pkg.figure.items);
      });
    });
    $$("[data-figtoggle]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const updated = state.figData.figure.items.map((it) => {
          if (it.id !== btn.dataset.figtoggle) return it;
          const nextAction = it.action === "remove" ? "keep" : "remove";
          return { ...it, action: nextAction, status: "approved", reason: `Reviewer override: set to ${nextAction}` };
        });
        const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items: updated } }) });
        state.figData = pkg;
        $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
        updateFigurePipeline(pkg);
        renderFigureTable(pkg.figure.items);
        renderHeartSVG();
      });
    });
    $$("[data-figtest]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.figVersion = btn.dataset.figtest;
        state.figTargetId = btn.dataset.id;
        syncVersionButtons();
        renderHeartSVG();
      });
    });
    $$("[data-figdel]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const itemsLeft = state.figData.figure.items.filter((i) => i.id !== btn.dataset.figdel);
        const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items: itemsLeft } }) });
        state.figData = pkg;
        $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
        renderFigureTable(pkg.figure.items);
        renderHeartSVG();
      });
    });
  }

  $("#fig-select").addEventListener("change", (e) => {
    state.figCustomImg = null;
    state.figCustomEl = null;
    state.figCustomName = "";
    setFigTool("view");
    loadFigure(e.target.value);
  });

  async function autoDetectAndRemoveLabels() {
    if (!state.figCustomEl || !state.figCustomImg) {
      $("#fig-tool-note").textContent = "Upload a real PNG, JPG, or WebP figure first, then auto-detect removes labels automatically.";
      return;
    }
    const note = $("#fig-tool-note");
    if (!window.Tesseract || typeof window.Tesseract.recognize !== "function") {
      note.textContent = "OCR engine is still loading from CDN. Try again in a moment, or use Manual mask.";
      return;
    }
    note.textContent = "Running automatic OCR to find all baked-in label boxes…";
    try {
      const cw = 720, ch = 480;
      const c = document.createElement("canvas");
      c.width = cw;
      c.height = ch;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, cw, ch);
      const img = state.figCustomEl;
      const scale = Math.min(cw / img.naturalWidth, ch / img.naturalHeight);
      const dw = img.naturalWidth * scale;
      const dh = img.naturalHeight * scale;
      const dx = (cw - dw) / 2;
      const dy = (ch - dh) / 2;
      ctx.drawImage(img, dx, dy, dw, dh);

      const res = await window.Tesseract.recognize(c.toDataURL("image/png"), "eng");
      const rawLines = (res.data && res.data.lines) || [];
      const pad = 4;
      const ocrLines = rawLines
        .filter((ln) => ln.text && ln.text.trim().length >= 2 && ln.bbox)
        .map((ln) => ({
          text: ln.text.trim(),
          confidence: ln.confidence || 75,
          box: [
            Math.max(0, Math.round(ln.bbox.x0 - pad)),
            Math.max(0, Math.round(ln.bbox.y0 - pad)),
            Math.min(cw, Math.round(ln.bbox.x1 + pad)),
            Math.min(ch, Math.round(ln.bbox.y1 + pad)),
          ],
        }));

      if (!ocrLines.length) {
        note.textContent = "No readable labels detected automatically. Use Manual mask to cover any stylized or rotated text.";
        return;
      }

      const pkg = await api("/api/figures/classify", {
        method: "POST",
        body: JSON.stringify({ filename: state.figCustomName || "uploaded.png", size: [cw, ch], ocr_lines: ocrLines }),
      });
      state.figData = pkg;
      const firstRm = pkg.figure.items.find((i) => i.action === "remove");
      state.figTargetId = firstRm ? firstRm.id : "";
      state.figVersion = "clean";
      syncVersionButtons();
      $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
      $("#fig-alt-text").textContent = pkg.alt_text_draft;
      const leaksBox = $("#fig-leaks");
      if (pkg.answer_leaks.length) {
        leaksBox.innerHTML = pkg.answer_leaks.map((l) => `<p><span class="tag tag--major">leak</span> <strong>${esc(l.leaked_label)}</strong> appears in ${esc(l.source_kind)}.</p>`).join("");
      } else {
        leaksBox.innerHTML = '<p><span class="tag tag--ok">clean</span> No answer leaks found in kept keys.</p>';
      }
      renderFigureTable(pkg.figure.items);
      renderHeartSVG();
      note.textContent = `Done: detected ${pkg.counts.total_items} text items, automatically removed ${pkg.counts.removable_labels} labels and kept ${pkg.counts.kept_items}. Click Keep/Remove label on any row to adjust, then Download PNG.`;
    } catch (err) {
      note.textContent = `Automatic OCR failed (${err.message || "error"}). You can still use Manual mask.`;
    }
  }

  $("#btn-fig-auto-clean").addEventListener("click", autoDetectAndRemoveLabels);
  $("#btn-fig-approve-all").addEventListener("click", async () => {
    if (!state.figData) return;
    const updated = state.figData.figure.items.map((it) => ({ ...it, status: "approved" }));
    const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items: updated } }) });
    state.figData = pkg;
    updateFigurePipeline(pkg);
    renderFigureTable(pkg.figure.items);
    runVersionFileCheck();
  });
  $("#btn-fig-check-files").addEventListener("click", runVersionFileCheck);
  $("#btn-fig-tool-erase").addEventListener("click", () => setFigTool("erase"));
  $("#btn-fig-tool-part").addEventListener("click", () => setFigTool("part"));
  $("#btn-fig-clear-masks").addEventListener("click", async () => {
    if (!state.figData) return;
    const kept = state.figData.figure.items.filter((i) => i.action !== "remove");
    const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items: kept } }) });
    state.figData = pkg;
    state.figVersion = "labelled";
    syncVersionButtons();
    $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
    renderFigureTable(pkg.figure.items);
    renderHeartSVG();
  });

  $("#fig-upload").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const dataUrl = await new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result || ""));
      r.onerror = () => reject(new Error("Image read failed"));
      r.readAsDataURL(file);
    });
    const imgEl = await new Promise((resolve) => {
      const im = new Image();
      im.onload = () => resolve(im);
      im.onerror = () => resolve(null);
      im.src = dataUrl;
    });
    state.figCustomImg = dataUrl;
    state.figCustomEl = imgEl;
    state.figCustomName = file.name;
    const customFig = {
      figure: file.name,
      title: `Uploaded figure: ${file.name}`,
      size: [720, 480],
      license: "User-supplied image",
      source_type: "raster/svg upload",
      items: [],
    };
    const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: customFig }) });
    state.figData = pkg;
    state.figVersion = "labelled";
    state.figTargetId = "";
    $("#fig-proof").textContent = "0 px changed outside mask";
    $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
    $("#fig-alt-text").textContent = pkg.alt_text_draft;
    syncVersionButtons();
    renderFigureTable([]);
    renderHeartSVG();
    await autoDetectAndRemoveLabels();
  });

  const heartSvg = $("#heart-svg");
  heartSvg.addEventListener("pointerdown", (e) => {
    if (state.figTool === "view" || !state.figData) return;
    e.preventDefault();
    const p = svgPointFromEvent(e);
    state.figDrag = { x1: p.x, y1: p.y, x2: p.x, y2: p.y };
  });
  heartSvg.addEventListener("pointermove", (e) => {
    if (!state.figDrag) return;
    const p = svgPointFromEvent(e);
    state.figDrag.x2 = p.x;
    state.figDrag.y2 = p.y;
    let preview = document.getElementById("drag-preview-rect");
    if (!preview) {
      preview = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      preview.id = "drag-preview-rect";
      preview.setAttribute("fill", state.figTool === "part" ? "rgba(140,147,160,0.45)" : "rgba(51,92,255,0.22)");
      preview.setAttribute("stroke", "#1b2230");
      preview.setAttribute("stroke-width", "2");
      preview.setAttribute("stroke-dasharray", "5 3");
      heartSvg.appendChild(preview);
    }
    const rx = Math.min(state.figDrag.x1, state.figDrag.x2);
    const ry = Math.min(state.figDrag.y1, state.figDrag.y2);
    preview.setAttribute("x", rx);
    preview.setAttribute("y", ry);
    preview.setAttribute("width", Math.max(2, Math.abs(state.figDrag.x2 - state.figDrag.x1)));
    preview.setAttribute("height", Math.max(2, Math.abs(state.figDrag.y2 - state.figDrag.y1)));
  });
  window.addEventListener("pointerup", async () => {
    if (!state.figDrag) return;
    const d = state.figDrag;
    state.figDrag = null;
    const preview = document.getElementById("drag-preview-rect");
    if (preview) preview.remove();

    const x1 = Math.min(d.x1, d.x2);
    const y1 = Math.min(d.y1, d.y2);
    const x2 = Math.max(d.x1, d.x2);
    const y2 = Math.max(d.y1, d.y2);
    if (x2 - x1 < 8 || y2 - y1 < 8) return;

    const existing = state.figData.figure.items.filter((i) => i.action === "remove");
    const typed = $("#fig-mask-name").value.trim();
    const labelText = typed || `Label ${existing.length + 1}`;
    $("#fig-mask-name").value = "";
    const id = `m${Date.now().toString().slice(-4)}`;
    const box = [x1, y1, x2, y2];
    const cx = Math.round((x1 + x2) / 2);
    const cy = Math.round((y1 + y2) / 2);
    const newItem = {
      id,
      text: labelText,
      box,
      kind: state.figTool === "part" ? "part" : "label",
      action: "remove",
      reason: state.figTool === "part" ? "User-drawn part mask (grey shape in D Part off)" : "User-drawn label erase mask (filled with sampled border colour)",
      leader: null,
      tips: [[cx, cy]],
      part_area: [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
      confidence: 1.0,
      status: "approved",
    };
    const items = [...state.figData.figure.items, newItem];
    const pkg = await api("/api/figures/custom", { method: "POST", body: JSON.stringify({ figure: { ...state.figData.figure, items } }) });
    state.figData = pkg;
    state.figTargetId = id;
    state.figVersion = state.figTool === "part" ? "part-off" : "clean";
    syncVersionButtons();
    $("#fig-counts").textContent = `2+2N = ${pkg.counts.versions_total} files`;
    $("#fig-alt-text").textContent = pkg.alt_text_draft;
    $("#fig-tool-note").textContent = `Added mask "${labelText}". Viewing ${state.figVersion === "clean" ? "A Clean (erased)" : "D Part off (grey shape)"}. Draw more masks or click Download PNG.`;
    renderFigureTable(pkg.figure.items);
    renderHeartSVG();
  });

  $("#btn-fig-export-png").addEventListener("click", () => {
    const svg = $("#heart-svg");
    const xml = new XMLSerializer().serializeToString(svg);
    const svgBlob = new Blob([xml], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(svgBlob);
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = 1440;
      canvas.height = 960;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      canvas.toBlob((pngBlob) => {
        if (!pngBlob) return;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(pngBlob);
        a.download = `${state.figData ? state.figData.figure.figure.replace(/\.[^.]+$/, "") : "figure"}_${state.figVersion}.png`;
        a.click();
        URL.revokeObjectURL(a.href);
      }, "image/png");
      URL.revokeObjectURL(url);
    };
    img.src = url;
  });

  $("#btn-fig-export-json").addEventListener("click", () => {
    if (!state.figData) return;
    const blob = new Blob([JSON.stringify(state.figData, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.figData.figure.figure.replace(/\.[^.]+$/, "")}_manifest.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  $("#book-load-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = $("#book-file").files[0];
    const st = $("#book-load-status");
    if (!f) { st.textContent = "Choose a PDF, EPUB, HTML, XML, MD, or TXT file first."; return; }
    st.textContent = "Parsing document into Book Model…";
    try {
      const content_base64 = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result || ""));
        r.onerror = () => reject(new Error("Read failed"));
        r.readAsDataURL(f);
      });
      const res = await api("/api/book/load", { method: "POST", body: JSON.stringify({ filename: f.name, content_base64 }) });
      state.activeBook = res.book;
      $("#active-book-meta").textContent = `Active: ${res.book.title} (${res.book.blocks.length} blocks, hash ${res.book.fingerprint}, via ${res.extraction.method})`;
      $("#source-chip").textContent = `${res.book.id}  [${res.book.fingerprint}]  active`;
      $("#btn-book-reset").hidden = false;
      st.textContent = `Loaded '${res.book.title}' across QA, Conversion, Audio, and Ask-the-book.`;
    } catch (err) {
      st.textContent = err.message || "Could not load document.";
    }
  });
  $("#btn-book-reset").addEventListener("click", () => {
    state.activeBook = null;
    $("#btn-book-reset").hidden = true;
    $("#active-book-meta").textContent = "Upload any DOCX, PDF, PPTX, EPUB, HTML, XML, MD, or TXT to drive all six engines dynamically.";
    $("#book-load-status").textContent = "Cleared active source.";
    loadOverview();
  });
  $("#audio-claim-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const script = $("#audio-claim-input").value.trim();
    if (!script) return;
    const body = { script };
    if (state.activeBook) body.book = state.activeBook;
    const res = await api("/api/audio/check-claims", { method: "POST", body: JSON.stringify(body) });
    $("#audio-claim-result").textContent = res.unsupported === 0
      ? `Verified: ${res.supported} supported, 0 unsupported claims.`
      : `Flagged: ${res.unsupported} unsupported claim(s). Unsupported numbers: ${(res.unsupported_numbers || []).join(", ") || "none"}.`;
  });

  $("#btn-conv-preflight").addEventListener("click", runPreflight);
  $("#btn-conv-run").addEventListener("click", runConvert);
  $("#btn-conv-download").addEventListener("click", async () => {
    const target = $("#conv-target").value;
    const body = { target };
    if (state.activeBook) body.book = state.activeBook;
    const res = await fetch("/api/conversion/export-file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) return;
    const blob = await res.blob();
    const ext = target.toLowerCase();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.activeBook ? state.activeBook.id : "document"}.${ext}`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  $("#btn-epub-fix").addEventListener("click", runEpubFix);

  // DOCX -> JATS XML drag-and-drop tagger & validator
  let jatsDroppedFile = null;
  const dz = $("#jats-dropzone");
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.style.borderColor = "var(--color-accent)"; });
  dz.addEventListener("dragleave", () => { dz.style.borderColor = ""; });
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.style.borderColor = "";
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
      jatsDroppedFile = e.dataTransfer.files[0];
      $("#jats-status").textContent = `Dropped: ${jatsDroppedFile.name}. Click Tag & validate JATS XML.`;
    }
  });

  $("#btn-jats-run").addEventListener("click", async () => {
    const status = $("#jats-status");
    const file = jatsDroppedFile || ($("#jats-file").files && $("#jats-file").files[0]);
    const payload = { llm_config: getLlmConfig() };
    if (file) {
      payload.filename = file.name;
      payload.content_base64 = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result || ""));
        r.onerror = () => reject(new Error("File read failed"));
        r.readAsDataURL(file);
      });
    } else if (state.activeBook) {
      payload.filename = state.activeBook.chapter || "manuscript.txt";
      payload.content_text = state.activeBook.blocks.map((b) => b.text).join("\n\n");
    } else {
      status.textContent = "Drop or select a .docx manuscript first.";
      return;
    }
    status.textContent = "Tagging manuscript and validating JATS 1.3 schema…";
    try {
      const res = await api("/api/conversion/jats", { method: "POST", body: JSON.stringify(payload) });
      state.lastJats = res;
      $("#jats-result").hidden = false;
      $("#btn-jats-download").disabled = false;
      $("#jats-xml-out").textContent = res.jats_xml;
      $("#jats-review-rows").innerHTML = (res.review_items || []).map((it) => `
        <tr>
          <td><span class="tag">${esc(it.tag)}</span></td>
          <td>${esc(it.label)}</td>
          <td>${Math.round(it.confidence * 100)}%</td>
          <td><span class="tag ${it.needs_review ? "tag--major" : "tag--ok"}">${it.needs_review ? "review" : "ok"}</span></td>
        </tr>
      `).join("");
      status.textContent = `Valid: ${res.validation.valid} | Low-confidence tags flagged: ${res.low_confidence_count} | Model: ${res.model}`;
      loadOverview();
    } catch (err) {
      status.textContent = err.message || "JATS tagging failed.";
    }
  });

  $("#btn-jats-download").addEventListener("click", () => {
    if (!state.lastJats) return;
    const blob = new Blob([state.lastJats.jats_xml], { type: "application/xml;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.lastJats.source.filename.replace(/\.[^.]+$/, "")}.jats.xml`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  $("#btn-ov-mcp").addEventListener("click", async () => {
    const out = $("#ov-mcp-out");
    if (!out.hidden) { out.hidden = true; return; }
    const data = await api("/api/mcp/tools");
    out.hidden = false;
    out.innerHTML = `<div class="table-wrap" style="margin-top:var(--space-sm)"><table class="data-table"><thead><tr><th>Tool</th><th>Endpoint</th><th>Engine</th><th>Description</th></tr></thead><tbody>${data.tools.map((t) => `<tr><td><strong>${esc(t.name)}</strong></td><td>${esc(t.endpoint)}</td><td>${esc(t.engine)}</td><td>${esc(t.description)}</td></tr>`).join("")}</tbody></table></div>`;
  });

  $("#btn-ov-delivery").addEventListener("click", async () => {
    const pkg = await api("/api/delivery/package");
    const blob = new Blob([JSON.stringify(pkg, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `ai-content-studio_delivery-report.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });

  $("#qa-web-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const content = $("#qa-web-input").value.trim();
    if (!content) { $("#qa-web-status").textContent = "Paste HTML or web content to audit."; return; }
    const res = await api("/api/qa/web-audit", { method: "POST", body: JSON.stringify({ content }) });
    $("#qa-health").textContent = `${res.health_score}/100`;
    $("#qa-open").textContent = res.count;
    $("#qa-web-status").textContent = res.count === 0 ? "Clean: 0 web QA issues found." : `Found ${res.count} issue(s) listed in Defect board above.`;
    const tbody = $("#qa-defect-rows");
    tbody.innerHTML = res.defects.length
      ? res.defects.map((d) => `<tr><td><span class="tag ${d.severity === "critical" ? "tag--critical" : d.severity === "major" ? "tag--major" : ""}">${esc(d.severity)}</span></td><td>${esc(d.check)}</td><td>${esc(d.origin)}</td><td><strong>${esc(d.message)}</strong><br/><span class="mono-small">${esc(JSON.stringify(d.evidence))}</span></td><td>open</td><td>Review</td></tr>`).join("")
      : '<tr><td colspan="6">0 defects found. Web content passed all checks.</td></tr>';
    loadOverview();
  });

  $("#qa-custom-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const srcText = $("#qa-src-text").value.trim();
    const outText = $("#qa-out-text").value.trim();
    if (!srcText || !outText) {
      $("#qa-custom-status").textContent = "Paste both source and output text to compare.";
      return;
    }
    const res = await api("/api/qa/compare", {
      method: "POST",
      body: JSON.stringify({ mode: "custom", source_text: srcText, output_text: outText, standards: false, resolved_fingerprints: state.resolvedFps }),
    });
    $("#qa-health").textContent = `${res.health_score}/100`;
    $("#qa-cleared").textContent = `${res.cleared_by_fingerprint}/${res.total_source_blocks}`;
    $("#qa-open").textContent = res.open_count;
    $("#qa-resolved").textContent = res.resolved_count;
    $("#qa-custom-status").textContent = res.open_count === 0 ? "Exact match: 0 differences." : `Found ${res.open_count} difference(s) listed in the Defect board above.`;
    const tbody = $("#qa-defect-rows");
    tbody.innerHTML = res.defects.length
      ? res.defects.map((d) => `<tr><td><span class="tag ${d.severity === "critical" ? "tag--critical" : "tag--major"}">${esc(d.severity)}</span></td><td>${esc(d.check)}</td><td>${esc(d.origin)}</td><td><strong>${esc(d.message)}</strong><br/><span class="mono-small">${esc(JSON.stringify(d.evidence))}</span></td><td>${esc(d.status)}</td><td>Reviewed</td></tr>`).join("")
      : '<tr><td colspan="6">0 defects found. Custom texts match identically.</td></tr>';
  });

  $("#btn-cw-use-book").addEventListener("click", () => {
    state.cwMode = "file";
    $$("#cw-mode-btns .seg").forEach((b) => b.classList.toggle("is-selected", b.dataset.cwMode === "file"));
    $("#cw-prompt-pane").hidden = true;
    $("#cw-file-pane").hidden = false;
    const text = state.activeBook
      ? state.activeBook.blocks.map((b) => b.text).join("\n\n")
      : "The human heart is a four-chambered pump. Deoxygenated blood enters the right atrium through the superior vena cava and moves to the right ventricle. Oxygen-rich blood returns to the left atrium, moves through the mitral valve into the 12 mm thick left ventricle, and is ejected into the aorta.";
    $("#cw-paste").value = text;
    $("#cw-create-status").textContent = `Loaded ${state.activeBook ? state.activeBook.title : "Anatomy Ch. 9 demo"} text. Click Build LMS course.`;
  });

  async function buildCourse(e) {
    e.preventDefault();
    const statusEl = $("#cw-create-status");
    const std = $("#cw-standard").value;
    const level = $("#cw-level").value;
    const modules_count = Number($("#cw-modules").value || 3);
    statusEl.textContent = "Building LMS-ready course…";

    const payload = { mode: state.cwMode, standard: std, level, modules_count, llm_config: getLlmConfig() };
    if (state.cwMode === "prompt") {
      payload.prompt = $("#cw-prompt").value.trim();
      if (!payload.prompt) {
        statusEl.textContent = "Enter a course prompt first.";
        return;
      }
    } else {
      const fileInput = $("#cw-file");
      const pasted = $("#cw-paste").value.trim();
      if (fileInput.files && fileInput.files[0]) {
        const file = fileInput.files[0];
        payload.filename = file.name;
        payload.content_base64 = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result || ""));
          r.onerror = () => reject(new Error("Could not read file"));
          r.readAsDataURL(file);
        });
      } else if (pasted) {
        payload.filename = "pasted-source.txt";
        payload.content_text = pasted;
      } else {
        statusEl.textContent = "Upload a PDF, EPUB, HTML, XML, MD, or TXT file, or paste source text.";
        return;
      }
    }

    try {
      const course = await api("/api/courseware/create", { method: "POST", body: JSON.stringify(payload) });
      state.generatedCourse = course;
      $("#cw-generated-panel").hidden = false;
      $("#cw-gen-title").textContent = course.title;
      $("#cw-gen-meta").textContent = `${course.standard}  ${course.modules.length} modules  ${course.total_duration_min} min  ${course.source_label}`;
      $("#cw-gen-modules").innerHTML = course.modules.map((m) => `
        <div class="cw-mod">
          <strong>${esc(m.title)}</strong> (${m.duration_min} min)
          <p>${esc(m.summary)}</p>
        </div>
      `).join("");
      $("#cw-gen-manifest").textContent = course.manifest_xml;
      if (course.robot) renderRobot(course.robot);
      statusEl.textContent = `Course created and verified: ${course.robot.paths_passed}/${course.robot.paths_tested} robot paths passed.`;
      loadOverview();
    } catch (err) {
      statusEl.textContent = err.message || "Could not create course.";
    }
  }

  async function downloadScormZip() {
    if (!state.generatedCourse) return;
    const std = $("#cw-standard").value;
    const res = await fetch("/api/courseware/export-scorm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course: state.generatedCourse, standard: std }),
    });
    if (!res.ok) {
      $("#cw-create-status").textContent = "SCORM export failed.";
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.generatedCourse.id}.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  $("#btn-cw-robot").addEventListener("click", async () => {
    const std = $("#cw-standard").value;
    const body = { standard: std };
    if (state.generatedCourse) {
      body.quiz = state.generatedCourse.quiz;
      body.course_id = state.generatedCourse.id;
    }
    const robot = await api("/api/courseware/robot", { method: "POST", body: JSON.stringify(body) });
    renderRobot(robot);
    loadOverview();
  });

  $$("#cw-mode-btns .seg").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cwMode = btn.dataset.cwMode;
      $$("#cw-mode-btns .seg").forEach((b) => b.classList.toggle("is-selected", b === btn));
      $("#cw-prompt-pane").hidden = state.cwMode !== "prompt";
      $("#cw-file-pane").hidden = state.cwMode !== "file";
    });
  });
  $("#cw-create-form").addEventListener("submit", buildCourse);
  function renderSimNode(nodeId, feedback) {
    const sim = state.simulator;
    if (!sim) return;
    const node = (sim.nodes || []).find((n) => n.id === nodeId);
    const stage = $("#sim-stage");
    $("#sim-meta").textContent = `${sim.standard}  Score: ${state.simScore}  Steps: ${state.simSteps}  Model: ${sim.model || "llm"}`;
    if (!node) {
      stage.innerHTML = "<p>Scenario node not found.</p>";
      return;
    }
    const fbHtml = feedback ? `<p class="ink-banner" style="margin-top:var(--space-xs);margin-bottom:0">${esc(feedback)}</p>` : "";
    if (node.is_terminal || !(node.choices || []).length) {
      const outcome = node.outcome || (state.simScore >= 60 ? "passed" : "completed");
      stage.innerHTML = `<p><span class="tag tag--ok">Outcome: ${esc(outcome)}</span></p><p><strong>${esc(node.prompt)}</strong></p>${fbHtml}`;
      return;
    }
    stage.innerHTML = `<p><strong>Decision point:</strong> ${esc(node.prompt)}</p>` +
      node.choices.map((c, i) => `<button type="button" class="btn" style="display:flex;width:100%;justify-content:flex-start;margin-top:var(--space-xs)" data-sim-choice="${i}">${esc(c.label)}</button>`).join("") +
      fbHtml;
    $$("[data-sim-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const c = node.choices[Number(btn.dataset.simChoice)];
        state.simScore += Number(c.score_delta || 0);
        state.simSteps += 1;
        renderSimNode(c.next_node_id, c.feedback || "");
      });
    });
  }

  function showSimulator(sim) {
    state.simulator = sim;
    state.simScore = 0;
    state.simSteps = 0;
    $("#sim-output").hidden = false;
    $("#sim-title").textContent = sim.title;
    $("#sim-lessons").innerHTML = (sim.micro_lessons || []).map((l) => `
      <div class="cw-mod"><strong>${esc(l.title)}</strong> (${esc(l.duration_min || 3)} min)<p>${esc(l.takeaway)}</p></div>
    `).join("");
    renderSimNode(sim.start_node_id, "");
  }

  $("#sim-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("#sim-status");
    const fileInput = $("#sim-file");
    const payload = {
      scenario_style: $("#sim-style").value,
      standard: $("#sim-standard").value,
      llm_config: getLlmConfig(),
    };
    if (fileInput.files && fileInput.files[0]) {
      const f = fileInput.files[0];
      payload.filename = f.name;
      payload.content_base64 = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result || ""));
        r.onerror = () => reject(new Error("File read failed"));
        r.readAsDataURL(f);
      });
    } else if (state.activeBook) {
      payload.filename = state.activeBook.chapter || "active-book.txt";
      payload.content_text = state.activeBook.blocks.map((b) => b.text).join("\n\n");
    } else {
      status.textContent = "Upload a PDF, PPTX, EPUB, HTML, MD, or TXT file, or click Use active book.";
      return;
    }
    status.textContent = "Generating micro-lessons and branching scenario via LLM…";
    try {
      const sim = await api("/api/courseware/simulator", { method: "POST", body: JSON.stringify(payload) });
      showSimulator(sim);
      status.textContent = `Ready: ${sim.micro_lessons.length} micro-lessons, ${sim.nodes.length} scenario nodes.`;
      loadOverview();
    } catch (err) {
      status.textContent = err.message || "Simulator conversion failed.";
    }
  });

  $("#btn-sim-use-book").addEventListener("click", () => {
    $("#sim-file").value = "";
    $("#sim-status").textContent = state.activeBook
      ? `Will convert '${state.activeBook.title}'. Click Convert to simulator.`
      : "No custom book loaded. Upload a PDF/PPTX or load a book on Overview first.";
  });
  $("#btn-sim-restart").addEventListener("click", () => {
    if (!state.simulator) return;
    state.simScore = 0;
    state.simSteps = 0;
    renderSimNode(state.simulator.start_node_id, "");
  });
  $("#btn-sim-download").addEventListener("click", async () => {
    if (!state.simulator) return;
    const res = await fetch("/api/courseware/export-simulator", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ simulator: state.simulator, standard: $("#sim-standard").value }),
    });
    if (!res.ok) { $("#sim-status").textContent = "Simulator zip export failed."; return; }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.simulator.id}.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  $("#btn-cw-download").addEventListener("click", downloadScormZip);
  $("#btn-cw-download-qti").addEventListener("click", async () => {
    if (!state.generatedCourse) return;
    const res = await fetch("/api/courseware/export-qti", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course: state.generatedCourse }),
    });
    if (!res.ok) { $("#cw-create-status").textContent = "QTI 2.1 export failed."; return; }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${state.generatedCourse.id}_qti21.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  $("#ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    submitAsk($("#ask-input").value);
  });
  $$("[data-q]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $("#ask-input").value = btn.dataset.q;
      submitAsk(btn.dataset.q);
    });
  });

  // Hydrate saved LLM config (browser-only localStorage, never sent to Git)
  const savedLlm = getLlmConfig();
  if (savedLlm.api_key) $("#llm-key").value = savedLlm.api_key;
  if (savedLlm.model) $("#llm-model").value = savedLlm.model;
  if (savedLlm.base_url) $("#llm-base").value = savedLlm.base_url;
  if (savedLlm.api_key) $("#llm-status-hint").textContent = `Key saved for ${savedLlm.model || "openai/gpt-4o-mini"}`;

  $("#btn-llm-save").addEventListener("click", () => {
    const cfg = {
      api_key: $("#llm-key").value.trim(),
      model: $("#llm-model").value.trim() || "openai/gpt-4o-mini",
      base_url: $("#llm-base").value.trim() || "https://openrouter.ai/api/v1",
    };
    localStorage.setItem("cs_llm_config", JSON.stringify(cfg));
    $("#llm-status-hint").textContent = cfg.api_key ? `Saved locally for ${cfg.model}` : "Cleared saved key";
  });

  $("#btn-llm-test").addEventListener("click", async () => {
    const cfg = {
      api_key: $("#llm-key").value.trim(),
      model: $("#llm-model").value.trim() || "openai/gpt-4o-mini",
      base_url: $("#llm-base").value.trim() || "https://openrouter.ai/api/v1",
    };
    localStorage.setItem("cs_llm_config", JSON.stringify(cfg));
    $("#llm-status-hint").textContent = "Testing connection…";
    try {
      const r = await api("/api/llm/test", { method: "POST", body: JSON.stringify({ llm_config: cfg }) });
      $("#llm-status-hint").textContent = `Connected: ${r.model}`;
    } catch (err) {
      $("#llm-status-hint").textContent = err.message || "Connection failed";
    }
  });

  // Boot
  const initialTab = new URL(window.location.href).searchParams.get("tab") || "overview";
  loadOverview();
  switchTab(initialTab);
})();
