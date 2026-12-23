/* BirdBuddy main.js - UI interactions (nav, toasts, favourites, identify, filters, forms) */
(function () {
  "use strict";

  const $ = (s, ctx = document) => ctx.querySelector(s);
  const $$ = (s, ctx = document) => Array.from(ctx.querySelectorAll(s));
  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
  }

  function toast(message, type = "info") {
    const container = $("#toastContainer");
    if (!container) return;
    const el = document.createElement("div");
    el.className = "toast" + (type === "error" ? " toast-error" : "");
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateY(8px)"; }, 2800);
    setTimeout(() => el.remove(), 3200);
  }
  window.BirdBuddyToast = toast;

  function showError(el, msg) {
    if (!el) return;
    el.style.display = msg ? "flex" : "none";
    el.textContent = msg || "";
  }

  function setLoading(btn, loading, labelHtml) {
    if (!btn) return;
    btn.disabled = loading;
    btn.innerHTML = loading
      ? '<span class="spinner" aria-hidden="true"></span><span>Analyzing...</span>'
      : labelHtml;
  }

  // Responsive navigation toggle
  const navToggle = $("#navToggle");
  const navMenu = $("#navMenu");
  if (navToggle && navMenu) {
    const closeNav = () => {
      navMenu.classList.remove("open");
      navToggle.setAttribute("aria-expanded", "false");
      navToggle.innerHTML = '<i class="fa-solid fa-bars" aria-hidden="true"></i>';
    };
    navToggle.addEventListener("click", () => {
      const open = navMenu.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(open));
      navToggle.innerHTML = open
        ? '<i class="fa-solid fa-xmark" aria-hidden="true"></i>'
        : '<i class="fa-solid fa-bars" aria-hidden="true"></i>';
    });
    document.addEventListener("click", (e) => {
      if (window.innerWidth > 960 || !navMenu.classList.contains("open")) return;
      if (navMenu.contains(e.target) || navToggle.contains(e.target)) return;
      closeNav();
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeNav(); });
  }

  // Auto-dismiss flash alerts
  $$(".flash-stack .alert").forEach((el, i) => {
    setTimeout(() => {
      if (!el.isConnected) return;
      el.style.transition = "opacity 0.25s ease";
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 260);
    }, 6500 + i * 500);
  });

  // Confirm destructive forms
  $$("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.getAttribute("data-confirm") || "Are you sure?")) {
        e.preventDefault();
      }
    });
  });

  // Favourite toggle (AJAX + SQLite)
  async function toggleFavourite(btn) {
    const birdId = btn.dataset.favToggle;
    if (btn.dataset.loggedIn !== "1") {
      window.location.href = btn.dataset.loginUrl || "/login";
      return;
    }
    btn.disabled = true;
    try {
      const res = await fetch("/api/favourites/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf() },
        body: JSON.stringify({ bird_id: Number(birdId) }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "Unable to update favourite.");
      const isFav = !!data.favourited;
      const icon = btn.querySelector("i");
      btn.classList.toggle("is-fav", isFav);
      btn.setAttribute("aria-pressed", String(isFav));
      if (icon) {
        icon.className = (isFav ? "fa-solid" : "fa-regular") + " fa-heart";
        if (btn.dataset.favDetail) icon.style.color = isFav ? "#c24136" : "";
      }
      const label = btn.querySelector("span");
      if (label) label.textContent = isFav ? "Saved to Favourites" : "Save Favourite";
      toast(data.message || (isFav ? "Saved to favourites." : "Removed from favourites."));
      if (!isFav && document.getElementById("favouritesGrid") && btn.closest(".bird-card")) {
        const card = btn.closest(".bird-card");
        card.style.opacity = "0";
        card.style.transform = "scale(0.96)";
        card.style.transition = "all 0.22s ease";
        setTimeout(() => {
          card.remove();
          if (!$("#favouritesGrid .bird-card")) window.location.reload();
        }, 230);
      }
    } catch (err) {
      toast(err.message || "Could not update favourite.", "error");
    } finally {
      btn.disabled = false;
    }
  }
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-fav-toggle]");
    if (btn) { e.preventDefault(); toggleFavourite(btn); }
  });

  // Subtle reveal animation
  const revealEls = $$(".reveal");
  if ("IntersectionObserver" in window && revealEls.length) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("is-visible"));
  }

  // Stat counter animation
  const counters = $$("[data-count]");
  if ("IntersectionObserver" in window && counters.length) {
    const io2 = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const el = entry.target;
        const target = parseInt(el.dataset.count || "0", 10);
        io2.unobserve(el);
        if (!target || el.dataset.counted) return;
        el.dataset.counted = "1";
        let cur = 0;
        const step = Math.max(1, Math.ceil(target / 26));
        const tick = () => {
          cur = Math.min(target, cur + step);
          el.textContent = String(cur);
          if (cur < target) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
    }, { threshold: 0.4 });
    counters.forEach((el) => io2.observe(el));
  }

  // ---------------- Bird Identification ----------------
  function renderResult(target, data) {
    if (!target) return;
    const status = data.status;
    const preds = data.predictions || [];
    const file = data.file || {};
    let html = "";

    if (status === "completed" && preds.length) {
      html += '<div class="alert alert-success mb-2"><i class="fa-solid fa-circle-check" aria-hidden="true"></i><div><strong>Identification complete.</strong> ' + escapeHtml(data.message || "") + "</div></div>";
      html += '<div class="grid" style="gap:0.75rem;">';
      preds.forEach((p, idx) => {
        const conf = typeof p.confidence === "number" ? p.confidence : 0;
        html += '<div class="card" style="padding:0.9rem 1rem;">' +
          '<div class="flex-between" style="gap:0.75rem; align-items:flex-start;">' +
            "<div>" +
              '<div style="font-weight:700; color:var(--forest-950);">' +
                (idx === 0 ? '<i class="fa-solid fa-crown" style="color:#b8860b" aria-hidden="true"></i> ' : "") +
                escapeHtml(p.common_name || "Unknown") +
              "</div>" +
              '<div class="text-sm" style="font-style:italic;color:var(--ink-soft);">' + escapeHtml(p.scientific_name || "") + "</div>" +
              (p.notes ? '<div class="text-sm text-muted mt-1">' + escapeHtml(p.notes) + "</div>" : "") +
            "</div>" +
            '<div style="text-align:right; min-width:72px;">' +
              '<div style="font-weight:700;color:var(--forest-800);">' +
                (typeof conf.toFixed === "function" ? conf.toFixed(1) : conf) + "%" +
              '</div><div class="text-sm text-muted">confidence</div>' +
            "</div>" +
          "</div>" +
          '<div class="progress-track" style="margin-top:0.55rem;"><div class="progress-fill" style="width:' + Math.max(2, Math.min(100, conf)) + '%;"></div></div>' +
        "</div>";
      });
      html += "</div>";
    } else {
      const unconf = status === "provider_unconfigured";
      html += '<div class="alert ' + (unconf ? "alert-info" : "alert-error") + ' mb-2">' +
        '<i class="fa-solid ' + (unconf ? "fa-circle-info" : "fa-triangle-exclamation") + '" aria-hidden="true"></i>' +
        "<div><strong>" + (unconf ? "No live AI provider configured" : "Identification unavailable") + "</strong>" +
        '<div class="text-sm mt-1">' + escapeHtml(data.message || "No result.") + "</div></div></div>";
      if (data.setup_hint && data.setup_hint.length) {
        html += '<div class="card" style="padding:0.9rem 1rem;"><strong class="text-sm" style="color:var(--forest-900);">Setup steps</strong><ul class="text-sm text-muted" style="margin:0.4rem 0 0; padding-left:1.1rem;">';
        data.setup_hint.forEach((h) => { html += "<li>" + escapeHtml(h) + "</li>"; });
        html += "</ul></div>";
      }
    }
    if (file && (file.name || file.metadata)) {
      const m = file.metadata || {};
      html += '<div class="mt-2 text-sm text-muted" style="padding-top:0.75rem;border-top:1px solid var(--cream-200);">' +
        "<strong>File:</strong> " + escapeHtml(file.name || "") +
        (m.size_kb ? " &middot; " + m.size_kb + " KB" : "") +
        (m.width ? " &middot; " + m.width + "×" + m.height + "px" : "") +
        (m.format ? " &middot; " + escapeHtml(m.format) : "") +
        "</div>";
    }
    target.innerHTML = html;
  }

  function setupDropzone(dropEl, inputEl, onFile) {
    if (!dropEl || !inputEl) return;
    const picker = () => inputEl.click();
    dropEl.addEventListener("click", (e) => { if (e.target !== inputEl) picker(); });
    dropEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); picker(); }
    });
    ["dragenter", "dragover"].forEach((ev) => dropEl.addEventListener(ev, (e) => {
      e.preventDefault(); dropEl.classList.add("dragover");
    }));
    ["dragleave", "drop"].forEach((ev) => dropEl.addEventListener(ev, (e) => {
      e.preventDefault(); dropEl.classList.remove("dragover");
    }));
    dropEl.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
        inputEl.files = e.dataTransfer.files;
        inputEl.dispatchEvent(new Event("change"));
      }
    });
    inputEl.addEventListener("change", () => onFile(inputEl.files && inputEl.files[0]));
  }

  const imageForm = $("#imageIdentifyForm");
  const imgInput = $("#birdImageInput");
  const imgPreview = $("#imagePreviewBox");
  const imgPreviewImg = $("#imagePreviewImg");
  const imgPreviewName = $("#imagePreviewName");
  const imgError = $("#imageUploadError");
  const imgResult = $("#imageResultArea");

  setupDropzone($("#imageDropzone"), imgInput, (f) => {
    showError(imgError, "");
    if (!f) { imgPreview.style.display = "none"; return; }
    imgPreviewImg.src = URL.createObjectURL(f);
    imgPreviewName.textContent = f.name + " (" + Math.round(f.size / 1024) + " KB)";
    imgPreview.style.display = "block";
  });
  $("#clearImageBtn")?.addEventListener("click", () => {
    imgInput.value = "";
    imgPreview.style.display = "none";
    imgPreviewImg.src = "";
    showError(imgError, "");
  });
  imageForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError(imgError, "");
    const f = imgInput?.files?.[0];
    if (!f) { showError(imgError, "Please select a bird photograph before analyzing."); return; }
    const btn = $("#imageSubmitBtn");
    const label = '<i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i><span>Analyze Bird Photograph</span>';
    setLoading(btn, true, "");
    imgResult.innerHTML = '<div class="empty-state" style="padding:2rem 1rem;"><span class="spinner spinner-dark" style="width:28px;height:28px;border-width:3px;"></span><p class="text-sm text-muted mt-2 mb-0">Validating photograph and contacting configured AI provider...</p></div>';
    try {
      const fd = new FormData();
      fd.append("bird_image", f);
      const res = await fetch("/api/identify/image", { method: "POST", headers: { "X-CSRF-Token": csrf() }, body: fd });
      const data = await res.json();
      renderResult(imgResult, data);
      if (!res.ok && data.status !== "provider_unconfigured") showError(imgError, data.error || data.message || "Upload failed.");
    } catch (_err) {
      renderResult(imgResult, { status: "error", message: "Network error while contacting the server. Please try again." });
    } finally {
      setLoading(btn, false, label);
    }
  });

  const audioForm = $("#audioIdentifyForm");
  const audioInput = $("#birdAudioInput");
  const audioPreview = $("#audioPreviewBox");
  const audioPlayer = $("#audioPreviewPlayer");
  const audioPreviewName = $("#audioPreviewName");
  const audioError = $("#audioUploadError");
  const audioResult = $("#audioResultArea");

  setupDropzone($("#audioDropzone"), audioInput, (f) => {
    showError(audioError, "");
    if (!f) { audioPreview.style.display = "none"; return; }
    audioPlayer.src = URL.createObjectURL(f);
    audioPreviewName.textContent = f.name + " (" + Math.round(f.size / 1024) + " KB)";
    audioPreview.style.display = "block";
  });
  $("#clearAudioBtn")?.addEventListener("click", () => {
    audioInput.value = "";
    audioPreview.style.display = "none";
    audioPlayer.removeAttribute("src");
    audioPlayer.load();
    showError(audioError, "");
  });
  audioForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    showError(audioError, "");
    const f = audioInput?.files?.[0];
    if (!f) { showError(audioError, "Please select a bird-call audio recording before analyzing."); return; }
    const btn = $("#audioSubmitBtn");
    const label = '<i class="fa-solid fa-wave-square" aria-hidden="true"></i><span>Analyze Bird Call</span>';
    setLoading(btn, true, "");
    audioResult.innerHTML = '<div class="empty-state" style="padding:2rem 1rem;"><span class="spinner spinner-dark" style="width:28px;height:28px;border-width:3px;"></span><p class="text-sm text-muted mt-2 mb-0">Validating recording and contacting configured recognition service...</p></div>';
    try {
      const fd = new FormData();
      fd.append("bird_audio", f);
      const res = await fetch("/api/identify/audio", { method: "POST", headers: { "X-CSRF-Token": csrf() }, body: fd });
      const data = await res.json();
      renderResult(audioResult, data);
      if (!res.ok && data.status !== "provider_unconfigured") showError(audioError, data.error || data.message || "Upload failed.");
    } catch (_err) {
      renderResult(audioResult, { status: "error", message: "Network error while contacting the server. Please try again." });
    } finally {
      setLoading(btn, false, label);
    }
  });

  // Tabs on identify page
  $$(".tab-btn[data-tab-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tabTarget;
      $$(".tab-btn[data-tab-target]").forEach((b) => {
        b.classList.toggle("active", b === btn);
        b.setAttribute("aria-selected", b === btn ? "true" : "false");
      });
      $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === target));
      const url = new URL(window.location.href);
      url.searchParams.set("tab", target === "panel-audio" ? "audio" : "image");
      window.history.replaceState({}, "", url);
    });
  });

  // ---------------- Explore Birds live filtering (progressive enhancement) ----------------
  const birdForm = $("#birdFilterForm");
  const birdsGrid = $("#birdsGrid");
  const resultsCount = $("#birdResultsCount");
  const filterLoading = $("#birdFilterLoading");
  let birdFilterTimer = null;

  function birdCardHtml(b, isFav, loggedIn, loginUrl) {
    const s = escapeHtml;
    return '<article class="card card-hover bird-card reveal is-visible">' +
      '<div class="bird-card-media">' +
        '<a href="' + s(b.detail_url) + '" tabindex="-1" aria-hidden="true"><img src="' + s(b.image_url) + '" alt="' + s(b.common_name) + ' (' + s(b.scientific_name) + ') in wild habitat" loading="lazy"></a>' +
        '<div class="bird-card-badges">' +
          '<span class="badge badge-' + s(b.status_code) + '" title="Conservation Status: ' + s(b.conservation_status) + '">' + s(b.status_code) + '</span>' +
          (b.is_sample ? '<span class="badge badge-sample" title="Curated educational sample species record">Sample</span>' : "") +
        "</div>" +
        '<button type="button" class="fav-btn ' + (isFav ? "is-fav" : "") + '" data-fav-toggle="' + b.id + '" data-logged-in="' + (loggedIn ? "1" : "0") + '" data-login-url="' + s(loginUrl) + '" aria-label="' + (isFav ? "Remove" : "Save") + " " + s(b.common_name) + " " + (isFav ? "from" : "to") + ' favourites" aria-pressed="' + (isFav ? "true" : "false") + '">' +
          '<i class="' + (isFav ? "fa-solid" : "fa-regular") + ' fa-heart" aria-hidden="true"></i>' +
        "</button>" +
      "</div>" +
      '<div class="bird-card-body">' +
        '<h3 class="bird-card-title"><a href="' + s(b.detail_url) + '">' + s(b.common_name) + "</a></h3>" +
        '<div class="bird-sci">' + s(b.scientific_name) + "</div>" +
        '<div class="bird-meta-row">' +
          '<span class="badge badge-habitat"><i class="fa-solid fa-tree" aria-hidden="true"></i> ' + s(b.habitat) + "</span>" +
          '<span class="badge badge-earth">' + s(b.size_category) + "</span>" +
          '<span class="badge badge-earth">' + s(b.bird_family) + "</span>" +
        "</div>" +
        '<div class="bird-card-footer">' +
          '<span class="text-muted"><i class="fa-solid fa-compass" aria-hidden="true"></i> ' + s(b.migratory_status) + "</span>" +
          '<a href="' + s(b.detail_url) + '" class="feature-link" style="margin-top:0;">Profile <i class="fa-solid fa-arrow-right" aria-hidden="true"></i></a>' +
        "</div>" +
      "</div>" +
    "</article>";
  }

  async function refreshBirds() {
    if (!birdForm || !birdsGrid) return;
    const params = new URLSearchParams(new FormData(birdForm));
    if (filterLoading) filterLoading.style.display = "inline-flex";
    try {
      const res = await fetch("/api/birds?" + params.toString(), { headers: { Accept: "application/json" } });
      const data = await res.json();
      if (!data.ok) throw new Error("Failed to load birds");
      const loggedIn = birdsGrid.dataset.loggedIn === "1";
      const loginUrl = birdsGrid.dataset.loginUrl || "/login";
      if (resultsCount) resultsCount.innerHTML = "Showing <strong>" + data.count + "</strong> wild bird species (sample educational records).";
      if (!data.birds.length) {
        birdsGrid.innerHTML = '<div class="empty-state" style="grid-column:1/-1;"><div class="empty-state-icon"><i class="fa-solid fa-feather" aria-hidden="true"></i></div><h3>No matching wild birds found</h3><p class="text-muted">Try clearing one of your filters or searching with a broader common or scientific name.</p><a href="/birds" class="btn btn-primary mt-1">Show All Species</a></div>';
      } else {
        birdsGrid.innerHTML = data.birds.map((b) => birdCardHtml(b, b.is_favourite, loggedIn, loginUrl)).join("");
      }
      window.history.replaceState({}, "", "/birds?" + params.toString());
    } catch (err) {
      console.warn("Bird filter refresh failed", err);
    } finally {
      if (filterLoading) filterLoading.style.display = "none";
    }
  }
  if (birdForm && birdsGrid) {
    birdForm.addEventListener("submit", (e) => { e.preventDefault(); refreshBirds(); });
    $$("#birdFilterForm select").forEach((sel) => sel.addEventListener("change", () => {
      clearTimeout(birdFilterTimer);
      birdFilterTimer = setTimeout(refreshBirds, 120);
    }));
    const q = $("#filter-q");
    if (q) q.addEventListener("input", () => {
      clearTimeout(birdFilterTimer);
      birdFilterTimer = setTimeout(refreshBirds, 350);
    });
  }

  // ---------------- Sighting Form ----------------
  const birdSelect = $("#bird_id");
  const customGroup = $("#customSpeciesGroup");
  const customInput = $("#custom_species_name");
  const hotspotSelect = $("#hotspot_id");
  const locationInput = $("#general_location");
  const habitatSelect = $("#habitat_observed");

  function syncCustomSpecies() {
    if (!birdSelect || !customGroup) return;
    const isOther = birdSelect.value === "other";
    customGroup.style.display = isOther ? "flex" : "none";
    if (customInput) {
      customInput.required = isOther;
      if (!isOther) customInput.value = "";
    }
    if (!isOther && habitatSelect && birdSelect.selectedOptions[0]) {
      const h = birdSelect.selectedOptions[0].dataset.habitat;
      if (h && !habitatSelect.value) habitatSelect.value = h;
    }
  }
  if (birdSelect) {
    birdSelect.addEventListener("change", syncCustomSpecies);
    syncCustomSpecies();
  }
  hotspotSelect?.addEventListener("change", () => {
    const opt = hotspotSelect.selectedOptions[0];
    if (!opt) return;
    if (opt.dataset.label && locationInput && !locationInput.value.trim()) locationInput.value = opt.dataset.label;
    if (opt.dataset.habitat && habitatSelect && !habitatSelect.value) habitatSelect.value = opt.dataset.habitat;
  });
  const notes = $("#notes");
  const notesCounter = $("#notesCounter");
  if (notes && notesCounter) {
    const upd = () => { notesCounter.textContent = String(notes.value.length); };
    notes.addEventListener("input", upd);
    upd();
  }

  // ---------------- Registration Password Strength ----------------
  const pw = $("#reg-password");
  const pwBar = $("#pwStrengthBar");
  const pwLabel = $("#pwStrengthLabel");
  if (pw && pwBar && pwLabel) {
    pw.addEventListener("input", () => {
      const v = pw.value;
      let score = 0;
      if (v.length >= 8) score++;
      if (v.length >= 12) score++;
      if (/[a-z]/.test(v) && /[A-Z]/.test(v)) score++;
      if (/\d/.test(v)) score++;
      if (/[^A-Za-z0-9]/.test(v)) score++;
      score = Math.min(5, score);
      const colors = ["#ddd", "#c75d3a", "#d39b2a", "#7aa35a", "#3f8f5f", "#2d6a4f"];
      const labels = ["Use at least 8 characters with letters and numbers.", "Very weak", "Weak", "Fair", "Strong", "Very strong"];
      pwBar.style.width = [0, 20, 40, 60, 80, 100][score] + "%";
      pwBar.style.background = colors[score];
      pwLabel.textContent = v ? labels[score] : labels[0];
    });
  }
})();
