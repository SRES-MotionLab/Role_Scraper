/* Teaching jobs near me – runs entirely in the browser.
 * Loads data/jobs.json (built daily by the GitHub Action), looks up the postcode with postcodes.io,
 * then filters by distance and the chosen filters. */
(() => {
  "use strict";

  const YEARS = ["N", "R", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13"];
  const KS = { EYFS: ["N", "R"], KS1: ["1", "2"], KS2: ["3", "4", "5", "6"], KS3: ["7", "8", "9"], KS4: ["10", "11"], KS5: ["12", "13"] };
  const MULTI = ["role", "phases", "subjects", "pattern", "contract", "pay_scales", "school_type", "faith", "gender", "source"];
  const ORDER = {
    role: ["Teacher", "Leadership", "Middle leadership", "Teaching assistant / support", "Cover / supply", "Non-teaching / other"],
    phases: ["Nursery", "Primary", "Secondary", "All-through", "Sixth form / FE", "Special / AP"],
  };
  const PAGE = 40;
  const $ = (s) => document.querySelector(s);

  const state = {
    jobs: [], meta: null, origin: null, originLabel: "", shown: PAGE,
    sel: Object.fromEntries(MULTI.map((k) => [k, new Set()])), years: new Set(),
  };

  // ------------------------------------------------------------------ helpers
  const toRad = (d) => (d * Math.PI) / 180;
  function miles(a, b) {
    const dLat = toRad(b.lat - a.lat), dLon = toRad(b.lon - a.lon);
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLon / 2) ** 2;
    return 2 * 3958.8 * Math.asin(Math.sqrt(h));
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const today = () => new Date().toISOString().slice(0, 10);
  const daysFromNow = (n) => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10);
  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso.length <= 10 ? iso + "T12:00:00" : iso);
    return isNaN(d) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  }
  function ago(iso) {
    const mins = Math.round((Date.now() - new Date(iso)) / 60000);
    if (mins < 60) return `${mins} min ago`;
    if (mins < 60 * 36) return `${Math.round(mins / 60)} hours ago`;
    return `${Math.round(mins / 1440)} days ago`;
  }
  const yearLabel = (y) => (y === "N" ? "Nursery" : y === "R" ? "Reception" : `Y${y}`);
  function yearsText(ys) {
    if (!ys || !ys.length) return "";
    for (const [k, v] of Object.entries(KS)) if (v.length === ys.length && v.every((x) => ys.includes(x))) return k;
    if (ys.length > 3) return `${yearLabel(ys[0])}–${yearLabel(ys[ys.length - 1])}`;
    return ys.map(yearLabel).join(", ");
  }

  // ------------------------------------------------------------------ postcode lookup
  async function lookupPostcode(raw) {
    const pc = raw.trim().toUpperCase().replace(/\s+/g, " ");
    if (!pc) throw new Error("Enter a postcode");
    const enc = encodeURIComponent(pc);
    let r = await fetch(`https://api.postcodes.io/postcodes/${enc}`);
    if (r.ok) {
      const j = (await r.json()).result;
      return { lat: j.latitude, lon: j.longitude, label: j.postcode };
    }
    r = await fetch(`https://api.postcodes.io/outcodes/${enc.replace(/%20.*/, "")}`);
    if (r.ok) {
      const j = (await r.json()).result;
      return { lat: j.latitude, lon: j.longitude, label: j.outcode };
    }
    throw new Error(`Couldn't find the postcode "${pc}". Check it and try again.`);
  }

  // ------------------------------------------------------------------ filtering
  function readControls() {
    return {
      radius: +$("#miles").value,
      words: $("#keywords").value.toLowerCase().split(/[,\s]+/).filter(Boolean),
      qts: document.querySelector('input[name="qts"]:checked').value,
      inferYears: $("#inferYears").checked,
      minSalary: +$("#minSalary").value || 0,
      sendOnly: $("#sendOnly").checked,
      noSend: $("#noSend").checked,
      posted: $("#postedWithin").value,
      closes: $("#closesAfter").value,
      sort: $("#sort").value,
    };
  }

  function jobValues(job, key) {
    const v = job[key];
    if (Array.isArray(v)) return v;
    return v ? [v] : [];
  }

  function matches(job, c, skipKey) {
    if (state.origin) {
      if (job._dist > c.radius) return false;
    }
    for (const k of MULTI) {
      if (k === skipKey || !state.sel[k].size) continue;
      if (!jobValues(job, k).some((v) => state.sel[k].has(v))) return false;
    }
    if (state.years.size) {
      const explicit = job.years || [];
      let ok = explicit.some((y) => state.years.has(y));
      if (!ok && !explicit.length && c.inferYears) ok = (job.school_years || []).some((y) => state.years.has(y));
      if (!ok) return false;
    }
    if (c.qts === "required" && job.qts !== "required") return false;
    if (c.qts === "not_required" && job.qts !== "not_required") return false;
    if (c.qts === "ect" && !job.ect) return false;
    if (c.qts === "trainee" && !(job.trainee || (job.qts === "not_required" && /teacher|instructor/i.test(job.title)))) return false;
    if (c.minSalary && !(job.salary_max && job.salary_max >= c.minSalary)) return false;
    if (c.sendOnly && !job.send) return false;
    if (c.noSend && job.send) return false;
    if (c.posted && !(job.posted && job.posted >= daysFromNow(-c.posted))) return false;
    if (c.closes && job.closes && job.closes.slice(0, 10) < daysFromNow(+c.closes)) return false;
    if (c.words.length) {
      const hay = job._hay || (job._hay = [job.title, job.org, job.town, job.snippet, job.role, ...(job.subjects || []),
        ...(job.phases || []), job.salary_text, (job.years || []).map(yearLabel).join(" ")].join(" ").toLowerCase());
      if (!c.words.every((w) => hay.includes(w))) return false;
    }
    return true;
  }

  function sortJobs(list, how) {
    const cmp = {
      distance: (a, b) => (a._dist ?? 0) - (b._dist ?? 0) || (b.posted || "").localeCompare(a.posted || ""),
      newest: (a, b) => (b.posted || "").localeCompare(a.posted || ""),
      closing: (a, b) => (a.closes || "9999").localeCompare(b.closes || "9999"),
      salary: (a, b) => (b.salary_max || 0) - (a.salary_max || 0),
    }[how];
    return list.sort(cmp);
  }

  // ------------------------------------------------------------------ rendering
  function renderOptionCounts(c) {
    for (const key of MULTI) {
      const box = document.querySelector(`[data-filter="${key}"]`);
      if (!box) continue;
      const counts = new Map();
      for (const j of state.jobs) {
        if (!matches(j, c, key)) continue;
        for (const v of jobValues(j, key)) counts.set(v, (counts.get(v) || 0) + 1);
      }
      // keep every option we have ever seen, so ticked options don't vanish
      const all = box._all || (box._all = new Set());
      counts.forEach((_, v) => all.add(v));
      state.sel[key].forEach((v) => all.add(v));
      const order = ORDER[key];
      const opts = [...all].sort((a, b) => order ? order.indexOf(a) - order.indexOf(b) : (counts.get(b) || 0) - (counts.get(a) || 0) || a.localeCompare(b));
      box.innerHTML = opts.length ? opts.map((v) => `
        <label class="check"><input type="checkbox" value="${esc(v)}" ${state.sel[key].has(v) ? "checked" : ""}>
          <span>${esc(v)}</span><span class="n">${counts.get(v) || 0}</span></label>`).join("") : '<span class="hint">No options yet</span>';
    }
  }

  function chip(text, soft) { return text ? `<li${soft ? ' class="soft"' : ""}>${esc(text)}</li>` : ""; }

  function card(job) {
    const tpl = $("#cardTpl").content.cloneNode(true);
    const li = tpl.querySelector(".card");
    const a = li.querySelector(".title a");
    a.textContent = job.title;
    a.href = job.url || "#";
    const dist = job._dist != null ? `<b>${job._dist < 1 ? job._dist.toFixed(1) : Math.round(job._dist)} mi</b> · ` : "";
    li.querySelector(".org").innerHTML = `${dist}${esc(job.org)}${job.town ? ", " + esc(job.town) : ""}${job.postcode ? " " + esc(job.postcode) : ""}`;
    const src = li.querySelector(".source");
    src.textContent = job.source;
    src.classList.add(job.source === "School website" ? "sw" : job.source === "Teaching Vacancies" ? "tv" : "other");
    const qts = job.qts === "required" ? (job.qts_inferred ? "QTS likely needed" : "QTS required")
      : job.qts === "not_required" ? (job.role === "Teacher" ? "QTS not required" : "") : "";
    li.querySelector(".chips").innerHTML = [
      chip(job.role),
      ...(job.phases || []).map((p) => chip(p)),
      chip(yearsText(job.years)),
      ...(job.subjects || []).map((s) => chip(s)),
      chip(qts),
      job.ect ? chip("ECTs welcome") : "",
      job.trainee ? chip("Trainee route") : "",
      job.send ? chip("SEN / SEND") : "",
      ...(job.pattern || []).map((p) => chip(p, true)),
      ...(job.contract || []).map((p) => chip(p, true)),
      chip(job.salary_text && job.salary_text.length < 60 ? job.salary_text : (job.salary_min ? `£${job.salary_min.toLocaleString()}${job.salary_max > job.salary_min ? "–£" + job.salary_max.toLocaleString() : ""}` : ""), true),
      ...(job.pay_scales || []).filter((p) => !(job.salary_text || "").includes(p)).map((p) => chip(p, true)),
      chip(job.school_type, true),
      job.faith && job.faith !== "None" ? chip(job.faith, true) : "",
      job.gender && job.gender !== "Mixed" ? chip(job.gender + " school", true) : "",
      job.age_range ? chip(`Ages ${job.age_range}`, true) : "",
      job.start ? chip(`Starts ${job.start}`, true) : "",
    ].join("");
    li.querySelector(".snippet").textContent = job.snippet || (job.source === "School website" ? "Found on the school's own vacancies page – open it for full details." : "");
    const bits = [];
    if (job.posted) bits.push(`${job.source === "School website" ? "First seen" : "Posted"} ${fmtDate(job.posted)}`);
    if (job.closes) bits.push(`Closes ${fmtDate(job.closes)}`);
    else if (job.closes_text) bits.push(`Closes ${job.closes_text}`);
    li.querySelector(".dates").textContent = bits.join(" · ");
    li.querySelector(".view").href = job.url || "#";
    const route = li.querySelector(".route");
    if (state.originLabel) route.href = `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(state.originLabel)}&destination=${job.lat},${job.lon}`;
    else route.href = `https://www.google.com/maps/search/?api=1&query=${job.lat},${job.lon}`;
    route.textContent = state.originLabel ? "Route" : "Map";
    return tpl;
  }

  let lastResults = [];
  function render() {
    const c = readControls();
    if (state.origin) for (const j of state.jobs) j._dist = miles(state.origin, j);
    else for (const j of state.jobs) j._dist = null;
    const res = sortJobs(state.jobs.filter((j) => matches(j, c)), state.origin ? c.sort : (c.sort === "distance" ? "newest" : c.sort));
    lastResults = res;
    renderOptionCounts(c);
    const list = $("#list");
    list.innerHTML = "";
    if (!state.jobs.length) {
      list.innerHTML = `<li class="empty">No job data yet. If you've just set this up, the GitHub Action is probably still collecting jobs – check the Actions tab and refresh in a few minutes.</li>`;
    } else if (!res.length) {
      list.innerHTML = `<li class="empty">No jobs match. Try a bigger distance or fewer filters.</li>`;
    }
    const frag = document.createDocumentFragment();
    res.slice(0, state.shown).forEach((j) => frag.appendChild(card(j)));
    list.appendChild(frag);
    $("#more").hidden = res.length <= state.shown;
    $("#more").textContent = `Show more (${res.length - state.shown} left)`;
    const where = state.origin ? ` within ${c.radius} miles of ${state.originLabel}` : " (enter a postcode to filter by distance)";
    $("#count").textContent = `${res.length.toLocaleString()} job${res.length === 1 ? "" : "s"}${where}`;
    syncUrl();
  }

  // ------------------------------------------------------------------ URL <-> state (so searches can be bookmarked/shared)
  function syncUrl() {
    const p = new URLSearchParams();
    const c = readControls();
    if ($("#postcode").value) p.set("pc", $("#postcode").value.trim());
    p.set("mi", c.radius);
    if ($("#keywords").value) p.set("q", $("#keywords").value);
    for (const k of MULTI) if (state.sel[k].size) p.set(k, [...state.sel[k]].join("|"));
    if (state.years.size) p.set("years", [...state.years].join("|"));
    if (!c.inferYears) p.set("infer", "0");
    if (c.qts) p.set("qts", c.qts);
    if (c.minSalary) p.set("min", c.minSalary);
    if (c.sendOnly) p.set("send", "1");
    if (c.noSend) p.set("send", "0");
    if (c.posted) p.set("posted", c.posted);
    if (c.closes) p.set("closes", c.closes);
    if (c.sort !== "distance") p.set("sort", c.sort);
    history.replaceState(null, "", "?" + p.toString());
  }

  function loadFromUrl() {
    const p = new URLSearchParams(location.search);
    if (p.get("pc")) $("#postcode").value = p.get("pc");
    if (p.get("mi")) $("#miles").value = p.get("mi");
    $("#milesOut").textContent = $("#miles").value;
    if (p.get("q")) $("#keywords").value = p.get("q");
    for (const k of MULTI) if (p.get(k)) p.get(k).split("|").forEach((v) => state.sel[k].add(v));
    if (p.get("years")) p.get("years").split("|").forEach((v) => state.years.add(v));
    if (p.get("infer") === "0") $("#inferYears").checked = false;
    if (p.get("qts")) { const r = document.querySelector(`input[name="qts"][value="${p.get("qts")}"]`); if (r) r.checked = true; }
    if (p.get("min")) $("#minSalary").value = p.get("min");
    if (p.get("send") === "1") $("#sendOnly").checked = true;
    if (p.get("send") === "0") $("#noSend").checked = true;
    if (p.get("posted")) $("#postedWithin").value = p.get("posted");
    if (p.get("closes")) $("#closesAfter").value = p.get("closes");
    if (p.get("sort")) $("#sort").value = p.get("sort");
  }

  // ------------------------------------------------------------------ year chips
  function buildYearChips() {
    $("#yearChips").innerHTML = YEARS.map((y) => `<button type="button" class="chipbtn" data-year="${y}" aria-pressed="${state.years.has(y)}" title="${yearLabel(y)}">${y}</button>`).join("");
    $("#ksChips").innerHTML = Object.keys(KS).map((k) => `<button type="button" class="chipbtn" data-ks="${k}">${k}</button>`).join("");
  }
  function refreshYearChips() {
    document.querySelectorAll("[data-year]").forEach((b) => b.setAttribute("aria-pressed", state.years.has(b.dataset.year)));
    document.querySelectorAll("[data-ks]").forEach((b) => b.setAttribute("aria-pressed", KS[b.dataset.ks].every((y) => state.years.has(y))));
  }

  // ------------------------------------------------------------------ CSV export
  function exportCsv() {
    const cols = ["title", "org", "town", "postcode", "_dist", "role", "phases", "years", "subjects", "qts", "ect", "pattern", "contract",
      "salary_text", "school_type", "faith", "posted", "closes", "source", "url"];
    const head = cols.map((c) => (c === "_dist" ? "miles" : c));
    const rows = lastResults.map((j) => cols.map((c) => {
      let v = j[c];
      if (c === "years") v = yearsText(v);
      if (c === "_dist") v = v == null ? "" : v.toFixed(1);
      if (Array.isArray(v)) v = v.join("; ");
      return `"${String(v ?? "").replace(/"/g, '""')}"`;
    }).join(","));
    const blob = new Blob([[head.join(","), ...rows].join("\n")], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `teaching-jobs-${today()}.csv`;
    a.click();
  }

  // ------------------------------------------------------------------ wiring
  async function doSearch() {
    const msg = $("#searchMsg");
    msg.textContent = "";
    const pc = $("#postcode").value;
    if (!pc.trim()) { state.origin = null; state.originLabel = ""; render(); return; }
    try {
      msg.textContent = "Looking up postcode…";
      const o = await lookupPostcode(pc);
      state.origin = o; state.originLabel = o.label;
      $("#postcode").value = o.label;
      msg.textContent = "";
    } catch (e) {
      msg.textContent = e.message;
      state.origin = null; state.originLabel = "";
    }
    state.shown = PAGE;
    render();
  }

  let t;
  const debounced = () => { clearTimeout(t); t = setTimeout(() => { state.shown = PAGE; render(); }, 150); };

  function wire() {
    $("#search").addEventListener("submit", (e) => { e.preventDefault(); doSearch(); });
    $("#miles").addEventListener("input", () => { $("#milesOut").textContent = $("#miles").value; debounced(); });
    $("#keywords").addEventListener("input", debounced);
    $("#filters").addEventListener("change", (e) => {
      const box = e.target.closest("[data-filter]");
      if (box) {
        const set = state.sel[box.dataset.filter];
        e.target.checked ? set.add(e.target.value) : set.delete(e.target.value);
      }
      if (e.target.id === "sendOnly" && e.target.checked) $("#noSend").checked = false;
      if (e.target.id === "noSend" && e.target.checked) $("#sendOnly").checked = false;
      state.shown = PAGE;
      render();
    });
    $("#minSalary").addEventListener("input", debounced);
    $("#filters").addEventListener("click", (e) => {
      const y = e.target.dataset.year, ks = e.target.dataset.ks;
      if (y) state.years.has(y) ? state.years.delete(y) : state.years.add(y);
      if (ks) {
        const all = KS[ks].every((v) => state.years.has(v));
        KS[ks].forEach((v) => (all ? state.years.delete(v) : state.years.add(v)));
      }
      if (y || ks) { refreshYearChips(); state.shown = PAGE; render(); }
    });
    $("#clearFilters").addEventListener("click", () => {
      MULTI.forEach((k) => state.sel[k].clear());
      state.years.clear();
      refreshYearChips();
      document.querySelector('input[name="qts"][value=""]').checked = true;
      ["#minSalary", "#postedWithin", "#closesAfter"].forEach((s) => ($(s).value = ""));
      $("#sendOnly").checked = $("#noSend").checked = false;
      $("#inferYears").checked = true;
      render();
    });
    $("#sort").addEventListener("change", render);
    $("#more").addEventListener("click", () => { state.shown += PAGE; render(); });
    $("#exportCsv").addEventListener("click", exportCsv);
    $("#copyLink").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(location.href); $("#copyLink").textContent = "Copied!"; }
      catch { prompt("Copy this link:", location.href); }
      setTimeout(() => ($("#copyLink").textContent = "Copy link"), 1500);
    });
    $("#toggleFilters").addEventListener("click", () => $("#filters").classList.toggle("open"));
    $("#locate").addEventListener("click", () => {
      if (!navigator.geolocation) { $("#searchMsg").textContent = "Your browser can't share its location."; return; }
      $("#searchMsg").textContent = "Finding your location…";
      navigator.geolocation.getCurrentPosition(async (pos) => {
        const { latitude: lat, longitude: lon } = pos.coords;
        try {
          const r = await fetch(`https://api.postcodes.io/postcodes?lon=${lon}&lat=${lat}&limit=1`);
          const pc = (await r.json()).result?.[0]?.postcode;
          if (pc) { $("#postcode").value = pc; return doSearch(); }
        } catch { /* fall through */ }
        state.origin = { lat, lon }; state.originLabel = `${lat.toFixed(4)},${lon.toFixed(4)}`;
        $("#searchMsg").textContent = "";
        render();
      }, () => ($("#searchMsg").textContent = "Couldn't get your location – type a postcode instead."));
    });
  }

  function renderMeta() {
    const m = state.meta;
    if (!m || !m.generated) { $("#meta").textContent = "Waiting for the first job update to run."; return; }
    const counts = Object.entries(m.counts || {}).map(([k, v]) => `${k}: ${v.toLocaleString()}`).join(" · ");
    const areas = (m.areas || []).map((a) => `${a.postcode} (+${a.radius_miles} mi)`).join(", ");
    $("#meta").innerHTML = `Jobs updated ${esc(ago(m.generated))}. ${esc(counts)}.` +
      (areas ? ` School websites are checked around: ${esc(areas)}; Teaching Vacancies covers all of England.` : "");
  }

  async function init() {
    buildYearChips();
    loadFromUrl();
    refreshYearChips();
    wire();
    try {
      const [jobs, meta] = await Promise.all([
        fetch("data/jobs.json", { cache: "no-cache" }).then((r) => r.json()),
        fetch("data/meta.json", { cache: "no-cache" }).then((r) => r.json()).catch(() => null),
      ]);
      state.jobs = jobs.jobs || [];
      state.meta = meta;
    } catch (e) {
      $("#count").textContent = "Couldn't load the job list.";
      return;
    }
    renderMeta();
    if ($("#postcode").value) await doSearch(); else render();
  }

  init();
})();
