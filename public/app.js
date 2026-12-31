(() => {
  const state = {
    tab: "overview",
    figData: null,
    figVersion: "labelled",
    figTargetId: "t04",
    quizCurrent: null,
    resolvedFps: [],
    cwMode: "prompt",
    generatedCourse: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    if (!res.ok) throw new Error(`API ${res.status}: ${url}`);
    return res.json();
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
      $("#source-chip").textContent = `${data.book.id}  [${data.book.fingerprint}]  locked`;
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

  async function loadFigure() {
    const data = await api("/api/figures");
    state.figData = data;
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
    tbody.innerHTML = data.figure.items.map((item) => `
      <tr>
        <td><strong>${esc(item.text)}</strong></td>
        <td>${esc(item.kind)}</td>
        <td><span class="tag ${item.action === "remove" ? "tag--critical" : ""}">${esc(item.action)}</span></td>
        <td>${esc(item.reason)}</td>
        <td>${Math.round(item.confidence * 100)}%</td>
        <td>
          ${item.action === "remove"
            ? `<button class="btn btn--small" data-figtest="label-off" data-id="${esc(item.id)}">Hide label</button>
               <button class="btn btn--small" data-figtest="part-off" data-id="${esc(item.id)}">Hide part</button>`
            : "Kept"}
        </td>
      </tr>
    `).join("");

    $$("[data-figtest]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.figVersion = btn.dataset.figtest;
        state.figTargetId = btn.dataset.id;
        syncVersionButtons();
        renderHeartSVG();
      });
    });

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
    const maskG = $("#layer-part-mask");
    const linesG = $("#layer-lines");
    const labelsG = $("#layer-labels");
    maskG.innerHTML = "";
    linesG.innerHTML = "";
    labelsG.innerHTML = "";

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
      if (!hideText) {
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
    const res = await api("/api/conversion/preflight", { method: "POST", body: JSON.stringify({ target }) });
    $("#conv-preflight-out").innerHTML = `
      <p><strong>Target:</strong> ${esc(res.target_format)} | <strong>Forecast fidelity:</strong> ${esc(res.forecast_fidelity_percent)}%</p>
      ${res.findings.map((f) => `<p><span class="tag ${f.risk === "high" ? "tag--critical" : "tag--major"}">${esc(f.risk)}</span> p.${esc(f.page)} (${esc(f.block_id)}): ${esc(f.finding)}</p>`).join("")}
      <p class="mono-small">${esc(res.note)}</p>
    `;
  }

  async function runConvert() {
    const target = $("#conv-target").value;
    const res = await api("/api/conversion/run", { method: "POST", body: JSON.stringify({ target }) });
    $("#conv-out").textContent = res.content;
    loadOverview();
  }

  async function runEpubFix() {
    const res = await api("/api/conversion/epub-fix");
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
    const data = await api("/api/audio");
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
    const res = await api("/api/ask", { method: "POST", body: JSON.stringify({ question, language: "en" }) });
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
  $("#btn-qa-selftest").addEventListener("click", runSelfTest);

  $$("#fig-version-btns .seg").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.figVersion = btn.dataset.ver;
      syncVersionButtons();
      renderHeartSVG();
    });
  });
  $("#btn-quiz-start").addEventListener("click", startQuiz);
  $("#btn-quiz-submit").addEventListener("click", () => checkQuizAnswer($("#quiz-select").value));

  $("#btn-conv-preflight").addEventListener("click", runPreflight);
  $("#btn-conv-run").addEventListener("click", runConvert);
  $("#btn-epub-fix").addEventListener("click", runEpubFix);

  async function buildCourse(e) {
    e.preventDefault();
    const statusEl = $("#cw-create-status");
    const std = $("#cw-standard").value;
    const level = $("#cw-level").value;
    const modules_count = Number($("#cw-modules").value || 3);
    statusEl.textContent = "Building LMS-ready course…";

    const payload = { mode: state.cwMode, standard: std, level, modules_count };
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
  $("#btn-cw-download").addEventListener("click", downloadScormZip);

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

  // Boot
  const initialTab = new URL(window.location.href).searchParams.get("tab") || "overview";
  loadOverview();
  switchTab(initialTab);
})();
