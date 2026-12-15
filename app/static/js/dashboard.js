/**
 * GUARDIAN-X Dashboard — Professional Security Operations Centre
 * All data sourced from real FastAPI endpoints. No hardcoded statistics.
 * PKT = UTC+5 (Asia/Karachi) used for all displayed timestamps.
 */

"use strict";

/* ══════════════════════════════════════════════════════════════
   GLOBALS
══════════════════════════════════════════════════════════════ */
const PKT_OFFSET_MS = 5 * 60 * 60 * 1000;   // UTC+5
let charts = {};
let refreshTimer = null;
let currentPage = "overview";
let allEvents = [];
let allUsers = [];
let allFaceProfiles = [];
let allAuthLogs = [];
let authLogsLoaded = false;
let _editUserId = null;
let _faceUserId = null;
let _faceProfile = null;
let _associationEventId = null;
let _enrollPoll = null;

/* ══════════════════════════════════════════════════════════════
   UTILITIES
══════════════════════════════════════════════════════════════ */
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, c =>
    ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" })[c]);
}

function pkt(utcString) {
  if (!utcString) return "—";
  try {
    const hasTimezone = /(?:Z|[+-]\d\d:\d\d)$/.test(utcString);
    const d = new Date(hasTimezone ? utcString : utcString + "Z");
    if (Number.isNaN(d.getTime())) return utcString;
    return new Intl.DateTimeFormat("en-PK", {
      timeZone: "Asia/Karachi",
      day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false
    }).format(d);
  } catch { return utcString; }
}

function reltime(utcString) {
  if (!utcString) return "—";
  const hasTimezone = /(?:Z|[+-]\d\d:\d\d)$/.test(utcString);
  const diff = Date.now() - new Date(hasTimezone ? utcString : utcString + "Z").getTime();
  if (diff < 60000)   return Math.floor(diff/1000) + "s ago";
  if (diff < 3600000) return Math.floor(diff/60000) + "m ago";
  if (diff < 86400000)return Math.floor(diff/3600000) + "h ago";
  return pkt(utcString);
}

function isTodayPkt(value) {
  if (!value) return false;
  const hasTimezone = /(?:Z|[+-]\d\d:\d\d)$/.test(value);
  const d = new Date(hasTimezone ? value : value + "Z");
  if (Number.isNaN(d.getTime())) return false;
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit"
  }).format(d);
  const now = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit"
  }).format(new Date());
  return day === now;
}

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  if (r.status === 401) { location.href = "/login"; throw Error("Login required"); }
  if (!r.ok) {
    let detail = "Request failed";
    try { detail = (await r.json()).detail || detail; } catch {}
    throw Error(detail);
  }
  if (r.status === 204 || r.headers.get("Content-Length") === "0") return {};
  return r.json();
}

function toast(msg, type = "info") {
  const c = document.getElementById("toast");
  const el = document.createElement("div");
  el.className = `toast-item toast-${type}`;
  el.textContent = msg;
  c.appendChild(el);
  setTimeout(() => el.classList.add("show"), 10);
  setTimeout(() => { el.classList.remove("show"); setTimeout(() => el.remove(), 350); }, 3500);
}

function severityBadge(sev) {
  const map = { critical:"badge-critical", warning:"badge-warning", info:"badge-info" };
  return `<span class="badge ${map[sev]||"badge-slate"}">${esc(sev||"—")}</span>`;
}

function statusBadge(st) {
  const map = {
    active:"badge-success", pending:"badge-warning", disabled:"badge-slate",
    confirmed:"badge-success", dismissed:"badge-slate", unverified:"badge-warning",
    reviewed:"badge-info", ready:"badge-success"
  };
  return `<span class="badge ${map[st]||"badge-slate"}">${esc(st||"—")}</span>`;
}

function dotClass(ok) { return ok ? "dot-green" : "dot-red"; }

function openModal(id) { document.getElementById(id).classList.add("open"); }
function closeModal(id) {
  if (id === "modalEnroll" && _enrollPoll) { clearInterval(_enrollPoll); _enrollPoll = null; }
  document.getElementById(id).classList.remove("open");
}

function switchPage(name) {
  currentPage = name;
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".nav-item").forEach(n => n.classList.remove("active"));
  const pg = document.getElementById(`page-${name}`);
  if (pg) pg.classList.add("active");
  document.querySelector(`[data-page="${name}"]`)?.classList.add("active");
  const titles = {
    overview:"System Overview", surveillance:"Live Surveillance",
    alerts:"Alert Center", users:"User Management",
    access:"Access Control", analytics:"AI Analytics", hardware:"Hardware Monitor"
  };
  const subs = {
    overview:"Real-time security monitoring",
    surveillance:"Live camera stream and AI detection",
    alerts:"Security events requiring attention",
    users:"Registered personnel and enrollment",
    access:"Authentication history and door control",
    analytics:"AI detection statistics and trends",
    hardware:"Arduino, sensors and peripherals"
  };
  document.getElementById("pageTitle").textContent = titles[name] || name;
  document.getElementById("pageSubtitle").textContent = subs[name] || "";
  refreshPage(name);
}

/* ══════════════════════════════════════════════════════════════
   CAMERA STREAM
══════════════════════════════════════════════════════════════ */
let _streamRunning = false;

function updateStreamImg(online, camIndex) {
  const ids = ["ov-liveImg","surv-liveImg"];
  const offIds = ["ov-cameraOffline","surv-offlineMsg"];
  const shouldRun = online === true && camIndex !== null;
  const changed = _streamRunning !== shouldRun;
  _streamRunning = shouldRun;
  ids.forEach((id, i) => {
    const img = document.getElementById(id);
    const off = document.getElementById(offIds[i]);
    if (_streamRunning) {
      if (changed || !img.getAttribute("src")) img.src = "/api/camera/stream?ts=" + Date.now();
      img.classList.remove("hidden");
      off?.classList.add("hidden");
    } else {
      img.removeAttribute("src");
      img.classList.add("hidden");
      off?.classList.remove("hidden");
    }
  });
}

/* ══════════════════════════════════════════════════════════════
   STATUS / OVERVIEW REFRESH
══════════════════════════════════════════════════════════════ */
async function refreshStatus() {
  let s;
  try { s = await api("/api/status"); } catch (e) {
    updateStreamImg(false, null);
    document.getElementById("sysStatusText").textContent = "API error: " + e.message;
    document.getElementById("sysStatusDot").className = "dot dot-red";
    set("ov-aiModels", '<p class="badge badge-warning">AI status unavailable</p>');
    set("ov-inferenceMs", '<span class="text-slate-600">No fresh inference</span>');
    setBadge("surv-faceStatus", "Status unavailable", "badge-warning");
    setBadge("surv-maskStatus", "Status unavailable", "badge-warning");
    setBadge("surv-weaponStatus", "Status unavailable", "badge-warning");
    set("ov-faceState", "Face: —");
    return;
  }

  document.getElementById("sysStatusDot").className = "dot dot-green";
  document.getElementById("sysStatusText").textContent = "Connected";
  document.getElementById("lastUpdated").textContent =
    new Date().toLocaleTimeString("en-PK",{timeZone:"Asia/Karachi"});

  const cam = s.camera || {};
  const isOnline = cam.online === true;
  updateStreamImg(isOnline, cam.camera_index);
  const cameraError = cam.error || cam.connection || "offline";

  // Cam label in multiple places
  const camLabel = isOnline
    ? `Online · Cam ${cam.camera_index}${cam.resolution ? " · " + cam.resolution.join("×") : ""}`
    : cameraError;
  ["ov-camLabel","surv-camLabel"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.textContent = camLabel;
  });
  ["ov-camDot","surv-camDot"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.className = "dot " + (isOnline ? "dot-green" : (cam.error ? "dot-red" : "dot-slate"));
  });
  set("ov-offlineDetail", isOnline ? "" : cameraError);
  set("surv-offlineDetail", isOnline ? "" : cameraError);

  // Overview access counters come from the normalized access-log endpoint,
  // rather than inferring authentication from surveillance events.
  const todayLogs = allAuthLogs.filter(e => isTodayPkt(e.timestamp));
  const accessGranted = todayLogs.filter(e => e.access_result === "granted").length;
  const authFails = todayLogs.filter(e => e.access_result !== "granted").length;
  set("ov-accessToday", authLogsLoaded ? String(accessGranted) : "—");
  set("ov-authFails",   authLogsLoaded ? String(authFails) : "—");
  document.getElementById("ov-accessToday").className =
    "stat-value " + (authLogsLoaded ? "text-green-400" : "text-slate-400");
  document.getElementById("ov-authFails").className =
    "stat-value " + (authLogsLoaded && authFails > 0 ? "text-amber-400" : "text-slate-400");

  set("ov-camera", isOnline ? "Online" : "Offline");
  const arduino = typeof s.arduino === "string" ? s.arduino : (s.arduino?.status || "—");
  const hwOk = s.arduino?.connected === true;
  set("ov-hw", hwOk ? "Connected" : arduino);
  document.getElementById("ov-hw").className =
    "stat-value text-xl " + (hwOk ? "text-green-400" : "text-amber-400");

  // AI model status panel
  const ai = cam.ai || {};
  const infMs = cam.ai_inference_ms || {};
  const aiFresh = isOnline && cam.ai_running === true && cam.ai_analysis_age_seconds != null
    && cam.ai_analysis_age_seconds <= Math.max(2, cam.frame_timeout_seconds || 5);
  const aiHtml = Object.entries(ai).map(([k,v]) => `
    <div class="hw-row">
      <span class="text-sm text-slate-300 capitalize">${esc(k)}</span>
      <span class="badge ${v==="ready"&&aiFresh?"badge-success":"badge-warning"}">${esc(v)}</span>
    </div>`).join("");
  set("ov-aiModels", aiHtml || '<p class="text-slate-600 text-sm">No model status</p>');

  const infHtml = aiFresh ? Object.entries(infMs).map(([k,v]) =>
    `<div class="flex justify-between"><span class="capitalize">${esc(k)}</span><span class="text-cyan-400">${esc(v)} ms</span></div>`
  ).join("") : "";
  set("ov-inferenceMs", infHtml || '<span class="text-slate-600">No fresh inference</span>');

  // Surveillance detection state
  const latestEv = isOnline ? cam.latest_event : null;
  const personInZone = isOnline && cam.person_in_zone === true;
  const activePersonSessions = isOnline ? (cam.active_person_sessions ?? 0) : null;
  set("ov-zoneState", isOnline ? `Zone: ${personInZone ? "⚠ Person detected" : "Clear"}` : "Zone: —");
  document.getElementById("ov-zoneState").className =
    "text-xs " + (personInZone ? "text-amber-400" : "text-slate-400");
  set("ov-personState", activePersonSessions === null ? "Person: —" : `Person: ${activePersonSessions} active`);

  // Surv page detection badges
  setBadge("surv-personZone", !isOnline ? "Offline" : personInZone ? "Person present" : "Clear",
    !isOnline ? "badge-slate" : personInZone ? "badge-warning" : "badge-success");
  setBadge("surv-faceStatus",   ai.face   || "—", ai.face==="ready"&&aiFresh?"badge-success":"badge-warning");
  setBadge("surv-maskStatus",   ai.mask   || "—", ai.mask==="ready"&&aiFresh?"badge-success":"badge-warning");
  setBadge("surv-weaponStatus", ai.weapon || "—", ai.weapon==="ready"&&aiFresh?"badge-success":"badge-warning");

  // Surveillance last frame
  const lastFrame = cam.last_frame_at;
  set("surv-lastFrame", lastFrame
    ? `Last frame: ${new Date(lastFrame*1000).toLocaleTimeString("en-PK",{timeZone:"Asia/Karachi"})} · ${cam.frame_age_seconds ?? "—"}s ago`
    : "Last frame: —");
  const liveFace = cam.live_face || {};
  const faceState = !isOnline ? "—" : liveFace.state === "recognized"
    ? liveFace.identities.join(", ")
    : liveFace.state === "unknown" ? "UNKNOWN USER"
    : liveFace.state === "no_face" ? "No face detected"
    : liveFace.state === "error" ? "Model error"
    : liveFace.state === "stale" ? "Detection stale" : "Awaiting detection";
  set("ov-faceState", `Face: ${faceState}`);

  // Latest evidence photo
  if (latestEv?.event_id) {
    const img = document.getElementById("surv-evidenceImg");
    img.src = `${latestEv.snapshot_url || latestEv.thumbnail_url || `/api/events/${latestEv.event_id}/evidence/photo`}?ts=${Date.now()}`;
    img.classList.remove("hidden");
    document.getElementById("surv-evidenceEmpty").classList.add("hidden");
    const meta = document.getElementById("surv-evidenceMeta");
    meta.textContent = `${latestEv.event_type || ""} · ${pkt(latestEv.timestamp || latestEv.created_at)}`;
    meta.classList.remove("hidden");
    const details = document.getElementById("surv-evidenceDetails");
    details.classList.remove("hidden");
    set("surv-evidenceIdentity", latestEv.identity_label || latestEv.event_type || "Security event");
    set("surv-evidenceEvent", `Event #${latestEv.event_id} · ${pkt(latestEv.timestamp || latestEv.created_at)}`);
    set("surv-evidenceCamera", `Camera source: ${latestEv.camera_source || `Camera ${latestEv.camera_id ?? "—"}`}`);
    set("surv-evidenceReview", `Review status: ${latestEv.review_status || latestEv.verification_status || "unverified"}`);
  } else {
    const img = document.getElementById("surv-evidenceImg");
    img.removeAttribute("src");
    img.classList.add("hidden");
    document.getElementById("surv-evidenceEmpty").classList.remove("hidden");
    document.getElementById("surv-evidenceMeta").classList.add("hidden");
    document.getElementById("surv-evidenceDetails").classList.add("hidden");
  }

  // Camera select dropdown (surveillance page)
  try {
    const cams = await api("/api/cameras");
    const sel = document.getElementById("cameraSelect");
    sel.innerHTML = cams.available?.length
      ? cams.available.map(i => `<option value="${i}"${i===cams.active?" selected":""}>Camera ${i}</option>`).join("")
      : '<option value="">No cameras found</option>';
  } catch {}

  // Sensors on hardware page
  const sensors = s.sensors || {};
  const sensorHtml = [
    ["PIR Motion", sensors.pir === "motion" || sensors.pir_motion ? "Motion" : "Clear",
      sensors.pir === "motion" || sensors.pir_motion],
    ["Door (Reed)", sensors.door || "unknown", sensors.door === "open"],
    ["Last panel message", s.arduino?.last_message_age_seconds != null
      ? `${Math.round(s.arduino.last_message_age_seconds)}s ago` : "—", false],
  ].map(([label, val, warn]) => hwRow(label, String(val), warn ? "badge-warning" : "badge-info")).join("");
  set("hw-sensorRows", sensorHtml);

  // HW arduino rows
  const ardRows = [
    ["Status",   arduino,                              hwOk],
    ["Port",     s.arduino?.configured_port || "—",   false],
    ["WhatsApp", s.whatsapp_enabled?"Enabled":"Disabled", s.whatsapp_enabled],
  ].map(([k,v,ok]) => hwRow(k, v, ok ? "badge-success" : "badge-slate")).join("");
  set("hw-arduinoRows", ardRows);

  const camRows = [
    ["Connection", cam.connection || "—",   isOnline],
    ["Index",      cam.camera_index ?? "—", isOnline],
    ["Backend",    cam.capture_backend || "—", false],
    ["Resolution", Array.isArray(cam.resolution) ? cam.resolution.join("×") : "—", false],
    ["Frame age",  cam.frame_age_seconds != null ? `${cam.frame_age_seconds}s` : "—", isOnline],
    ["Error",      cam.error || "—", false],
    ["Zone",       Array.isArray(cam.zone) ? cam.zone.join(", ") : "—", false],
    ["Person detector", ai.person || "—",  ai.person==="ready"],
  ].map(([k,v,ok]) => hwRow(k, String(v), ok ? "badge-success" : "badge-slate")).join("");
  set("hw-cameraRows", camRows);

  const infRowsHw = Object.entries(infMs).map(([k,v]) =>
    hwRow(k+" model", v+" ms", false, "badge-info")).join("");
  set("hw-inferenceRows", infRowsHw ||
    '<div class="text-slate-600 text-sm py-2">No inference data yet</div>');

  // Door status on access page
  setBadge("ac-doorStatus",
    sensors.door || "unknown",
    sensors.door==="open" ? "badge-warning" : "badge-info");
  const security = s.arduino?.security || {};
  const lockText = security.threat_active ? "Threat lockout"
    : security.lockout_remaining_seconds > 0 ? `Auth lockout · ${Math.ceil(security.lockout_remaining_seconds)}s`
    : hwOk ? "2FA ready" : "Offline · fail-locked";
  setBadge("ac-lockState", lockText,
    security.threat_active ? "badge-critical"
    : security.lockout_remaining_seconds > 0 ? "badge-warning"
    : hwOk ? "badge-success" : "badge-slate");
}

function hwRow(label, val, badgeCls = "badge-info") {
  return `<div class="hw-row">
    <span class="text-sm text-slate-300">${esc(label)}</span>
    <span class="badge ${badgeCls}">${esc(val)}</span>
  </div>`;
}

function set(id, html) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = html;
}

function setBadge(id, text, cls) {
  const el = document.getElementById(id);
  if (el) { el.textContent = text; el.className = "badge " + cls; }
}

/* ══════════════════════════════════════════════════════════════
   EVENTS / ALERTS
══════════════════════════════════════════════════════════════ */
async function refreshEvents() {
  try {
    allEvents = await api("/api/events?limit=200");
  } catch { allEvents = []; return; }

  const critical = allEvents.filter(e => e.severity === "critical").length;
  const warning  = allEvents.filter(e => e.severity === "warning").length;
  const unverified = allEvents.filter(e =>
    ["warning", "critical"].includes(e.severity) && e.verification_status === "unverified"
  ).length;
  const activeCritical = allEvents.filter(e =>
    e.severity === "critical" && !["reviewed", "dismissed"].includes(e.verification_status)
  ).length;
  const dismissed  = allEvents.filter(e => e.verification_status === "dismissed").length;

  // Overview stat
  set("ov-openAlerts", unverified);
  document.getElementById("ov-openAlerts").className =
    "stat-value " + (unverified > 0 ? "text-rose-400" : "text-green-400");

  // Alert page counts
  set("al-critical", critical);
  set("al-warning", warning);
  set("al-unverified", unverified);
  set("al-dismissed", dismissed);

  // Sidebar badge
  if (activeCritical > 0) {
    document.getElementById("sidebarAlertBadge").classList.remove("hidden");
    set("sidebarAlertCount", `${activeCritical} active critical alert${activeCritical>1?"s":""}`);
    document.getElementById("navAlertBadge").textContent = activeCritical;
    document.getElementById("navAlertBadge").classList.remove("hidden");
    document.getElementById("criticalBanner").classList.add("show");
  } else {
    document.getElementById("sidebarAlertBadge").classList.add("hidden");
    document.getElementById("navAlertBadge").classList.add("hidden");
    document.getElementById("criticalBanner").classList.remove("show");
  }

  renderEventsTable();
  renderAlertsTable();
  renderAnalytics();
}

function renderEventsTable() {
  const recent = allEvents.slice(0, 15);
  set("ov-eventsBody", recent.length
    ? recent.map(eventRow).join("")
    : '<tr><td colspan="7" class="text-center text-slate-600 py-6">No events recorded yet</td></tr>');
}

function eventRow(e) {
  const photoUrl  = e.photo_url || (e.photo_path  ? `/api/events/${e.id}/evidence/photo`  : null);
  const videoUrl  = e.video_url || (e.video_path  ? `/api/events/${e.id}/evidence/video`  : null);
  const thumbUrl  = `/api/events/${e.id}/evidence/thumbnail`;
  const evidence = [
    photoUrl  ? `<a href="#" class="text-cyan-400 hover:underline text-xs" onclick="showEvidence('${photoUrl}','Photo — Event ${e.id}');return false;">📷 Photo</a>` : "",
    videoUrl  ? `<a href="${esc(videoUrl)}" target="_blank" class="text-cyan-400 hover:underline text-xs">🎥 Video</a>` : ""
  ].filter(Boolean).join(" ");

  return `<tr>
    <td class="text-slate-400 whitespace-nowrap text-xs">${pkt(e.created_at||e.timestamp)}</td>
    <td class="text-xs font-mono text-slate-300">${esc(e.event_type||"—")}</td>
    <td class="text-sm"><span class="${e.severity==="critical"?"text-rose-400":e.severity==="warning"?"text-amber-400":"text-slate-300"}">${esc(e.description||"—")}</span></td>
    <td>${severityBadge(e.severity)}</td>
    <td class="text-xs text-slate-400">${e.confidence != null ? (e.confidence*100).toFixed(1)+"%" : "—"}</td>
    <td>${evidence||"—"}</td>
    <td>${statusBadge(e.verification_status)}</td>
  </tr>`;
}

function renderAlertsTable() {
  const search  = (document.getElementById("alertSearch")?.value || "").toLowerCase();
  const sevFilt = document.getElementById("alertSeverityFilter")?.value || "";
  const stFilt  = document.getElementById("alertStatusFilter")?.value  || "";

  let rows = allEvents.filter(e => {
    if (sevFilt && e.severity !== sevFilt) return false;
    if (stFilt  && e.verification_status !== stFilt) return false;
    if (search) {
      const hay = `${e.description} ${e.event_type} ${e.detection_class}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  set("alertsBody", rows.length
    ? rows.map(e => alertRow(e)).join("")
    : '<tr><td colspan="8" class="text-center text-slate-600 py-8">No matching alerts</td></tr>');
}

function alertRow(e) {
  const photoUrl = e.photo_url || (e.photo_path ? `/api/events/${e.id}/evidence/photo` : null);
  const videoUrl = e.video_url || (e.video_path ? `/api/events/${e.id}/evidence/video` : null);
  const evidence = [
    photoUrl ? `<button class="btn btn-ghost btn-sm" onclick="showEvidence('${photoUrl}','Event ${e.id}')">📷</button>` : "",
    videoUrl ? `<a href="${esc(videoUrl)}" target="_blank" class="btn btn-ghost btn-sm">🎥</a>` : ""
  ].filter(Boolean).join("");
  const associated = e.associated_user;
  const identity = associated
    ? `Manual association: ${associated.full_name}${associated.employee_id ? ` · ${associated.employee_id}` : ""}`
    : e.association_eligible ? "Unknown person · not associated" : "";
  const actionButtons = [];
  if (e.association_eligible) {
    actionButtons.push(`<button class="btn btn-ghost btn-sm" onclick="openEventAssociation(${e.id})">${associated ? "Correct" : "Associate"}</button>`);
  }
  if (e.verification_status === "unverified") {
    actionButtons.push(`<button class="btn btn-success btn-sm" onclick="verifyEvent(${e.id})">✓ Verify</button>`);
    actionButtons.push(`<button class="btn btn-ghost btn-sm" onclick="dismissEvent(${e.id})">✕</button>`);
  }
  const actions = actionButtons.length ? `<div class="flex gap-1">${actionButtons.join("")}</div>` : "—";

  const rowClass = e.severity === "critical"
    ? "bg-rose-950/20" : e.severity === "warning" ? "bg-amber-950/10" : "";

  return `<tr class="${rowClass}">
    <td class="text-xs text-slate-400 whitespace-nowrap">${pkt(e.created_at||e.timestamp)}</td>
    <td class="text-xs font-mono text-slate-300 whitespace-nowrap">${esc(e.event_type||"—")}</td>
    <td class="text-sm text-slate-200 max-w-xs truncate">${esc(e.description||"—")}${identity ? `<div class="text-xs text-cyan-300 mt-1">${esc(identity)}</div>` : ""}</td>
    <td>${severityBadge(e.severity)}</td>
    <td class="text-xs text-slate-400">${e.confidence!=null?(e.confidence*100).toFixed(1)+"%":"—"}</td>
    <td>${evidence||"—"}</td>
    <td>${statusBadge(e.verification_status)}</td>
    <td>${actions}</td>
  </tr>`;
}

async function verifyEvent(id) {
  try {
    await api(`/api/ai/events/${id}/verify`, {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({verification_status:"confirmed"})
    });
    toast("Event confirmed", "success");
    await refreshEvents();
  } catch (e) { toast(e.message, "error"); }
}

async function dismissEvent(id) {
  try {
    await api(`/api/ai/events/${id}/dismiss`, { method: "POST" });
    toast("Event dismissed", "info");
    await refreshEvents();
  } catch (e) { toast(e.message, "error"); }
}

async function openEventAssociation(id) {
  let event = allEvents.find(item => item.id === id);
  if (!event) {
    try { event = await api(`/api/events/${id}`); }
    catch (err) { toast(err.message, "error"); return; }
  }
  if (!event.association_eligible) {
    toast("Only unknown-person events can be associated", "error");
    return;
  }
  if (!allUsers.length) {
    try { allUsers = await api("/api/users"); }
    catch (err) { toast(err.message, "error"); return; }
  }
  _associationEventId = id;
  document.getElementById("associationEventId").value = String(id);
  document.getElementById("associationNote").value = "";
  const current = event.associated_user
    ? `${event.associated_user.full_name}${event.associated_user.employee_id ? ` (${event.associated_user.employee_id})` : ""}`
    : "None";
  document.getElementById("associationEventMeta").textContent =
    `Event ${id} · Camera ${event.camera_id ?? "unknown"} · ${pkt(event.created_at || event.timestamp)} · Current: ${current}`;
  const select = document.getElementById("associationUser");
  select.replaceChildren();
  const users = [...allUsers].sort((a, b) => a.full_name.localeCompare(b.full_name));
  if (!users.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "No existing users available";
    option.disabled = true;
    select.appendChild(option);
  } else {
    users.forEach(user => {
      const option = document.createElement("option");
      option.value = String(user.id);
      option.textContent = `${user.full_name} · ${user.employee_id || "No employee ID"} · ${user.department} · ${user.status}`;
      option.selected = event.associated_user?.id === user.id;
      select.appendChild(option);
    });
  }
  openModal("modalAssociate");
}

document.getElementById("formEventAssociation").addEventListener("submit", async e => {
  e.preventDefault();
  const eventId = _associationEventId;
  const userId = Number(document.getElementById("associationUser").value);
  const note = document.getElementById("associationNote").value;
  if (!eventId || !userId) { toast("Select an existing user", "error"); return; }
  const button = document.getElementById("btnSaveAssociation");
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    const response = await api(`/api/ai/events/${eventId}/associate`, {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({user_id: userId, note})
    });
    closeModal("modalAssociate");
    toast(`Association saved for ${response.associated_user.full_name}; live recognition was not changed`, "success");
    await refreshEvents();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    button.disabled = false;
    button.textContent = "Save Association";
  }
});

function showEvidence(url, caption) {
  document.getElementById("evidenceImg").src = url;
  document.getElementById("evidenceCaption").textContent = caption || "";
  openModal("modalEvidence");
}

/* ══════════════════════════════════════════════════════════════
   ANALYTICS CHARTS
══════════════════════════════════════════════════════════════ */
function renderAnalytics() {
  try {
    const a = buildAnalytics(allEvents);
    set("an-face",   a.counts.face   || 0);
    set("an-mask",   a.counts.mask   || 0);
    set("an-weapon", a.counts.weapon || 0);
    set("an-person", a.counts.person || 0);

    // Bar chart
    destroyChart("analyticsBar");
    destroyChart("analyticsDoughnut");

    const barCtx = document.getElementById("analyticsBar");
    if (barCtx) {
      charts.analyticsBar = new Chart(barCtx, {
        type: "bar",
        data: {
          labels: a.labels,
          datasets: [{
            label: "Events",
            data: a.values,
            backgroundColor: a.labels.map(l =>
              l.includes("weapon") ? "rgba(239,68,68,.5)"
              : l.includes("face") ? "rgba(6,182,212,.5)"
              : l.includes("mask") ? "rgba(20,184,166,.5)"
              : "rgba(99,102,241,.5)"
            ),
            borderWidth: 0, borderRadius: 4,
          }]
        },
        options: chartOptions()
      });
    }

    // Doughnut
    const sevCounts = { critical:0, warning:0, info:0 };
    allEvents.forEach(e => { if (sevCounts[e.severity] !== undefined) sevCounts[e.severity]++; });
    const dCtx = document.getElementById("analyticsDoughnut");
    if (dCtx) {
      charts.analyticsDoughnut = new Chart(dCtx, {
        type: "doughnut",
        data: {
          labels: ["Critical","Warning","Info"],
          datasets: [{
            data: [sevCounts.critical, sevCounts.warning, sevCounts.info],
            backgroundColor: ["rgba(239,68,68,.7)","rgba(245,158,11,.6)","rgba(6,182,212,.5)"],
            borderWidth: 0
          }]
        },
        options: {
          responsive: true,
          plugins: {
            legend: { labels: { color: "#94a3b8", padding: 16 } }
          }
        }
      });
    }

    // Analytics events table
    const aiTypes = ["face","mask","weapon","person","unknown_face","person_zone_entry","no_mask"];
    const aiEvents = allEvents.filter(e =>
      aiTypes.some(t => (e.event_type||"").toLowerCase().includes(t))
    ).slice(0, 50);
    set("analyticsEventsBody", aiEvents.length
      ? aiEvents.map(e => `<tr>
          <td class="text-xs text-slate-400">${reltime(e.created_at||e.timestamp)}</td>
          <td class="text-xs font-mono text-slate-300">${esc(e.event_type||"—")}</td>
          <td class="text-xs text-slate-400">${esc(e.detection_class||"—")}</td>
          <td class="text-xs text-slate-400">${e.confidence!=null?(e.confidence*100).toFixed(1)+"%":"—"}</td>
          <td>${severityBadge(e.severity)}</td>
          <td>${statusBadge(e.verification_status)}</td>
        </tr>`).join("")
      : '<tr><td colspan="6" class="text-center text-slate-600 py-6">No AI detection events yet</td></tr>'
    );
  } catch {}
}

function buildAnalytics(events) {
  const counts = {};
  events.forEach(e => {
    const k = (e.event_type || "unknown").toLowerCase();
    counts[k] = (counts[k] || 0) + 1;
  });
  const sorted = Object.entries(counts).sort((a,b) => b[1]-a[1]).slice(0,10);
  const byType = {};
  ["face","mask","weapon","person"].forEach(k => {
    byType[k] = events.filter(e => (e.event_type||"").toLowerCase().includes(k)).length;
  });
  return {
    labels: sorted.map(([k]) => k),
    values: sorted.map(([,v]) => v),
    counts: byType
  };
}

function destroyChart(id) {
  if (charts[id]) { charts[id].destroy(); delete charts[id]; }
}

function chartOptions() {
  return {
    responsive: true,
    plugins: {
      legend: { labels: { color: "#94a3b8" } }
    },
    scales: {
      x: { ticks: { color: "#64748b" }, grid: { color: "#1e293b" } },
      y: { beginAtZero: true, ticks: { color: "#64748b" }, grid: { color: "#1e293b" } }
    }
  };
}

/* ══════════════════════════════════════════════════════════════
   USERS
══════════════════════════════════════════════════════════════ */
async function refreshUsers() {
  try {
    allUsers = await api("/api/users");
  } catch { allUsers = []; }
  try {
    allFaceProfiles = await api("/api/face/profiles");
  } catch { allFaceProfiles = []; }
  set("ov-totalUsers", allUsers.length);
  document.getElementById("ov-totalUsers").className = "stat-value text-cyan-400";
  renderUsersTable();
}

function renderUsersTable() {
  const search = (document.getElementById("userSearch")?.value || "").toLowerCase();
  const stFilt = document.getElementById("userStatusFilter")?.value || "";
  let rows = allUsers.filter(u => {
    if (stFilt && u.status !== stFilt) return false;
    if (search) {
      const hay = `${u.full_name} ${u.employee_id} ${u.department} ${u.username||""}`.toLowerCase();
      if (!hay.includes(search)) return false;
    }
    return true;
  });

  set("usersBody", rows.length
    ? rows.map(userRow).join("")
    : '<tr><td colspan="9" class="text-center text-slate-600 py-8">No users found</td></tr>');
}

function userRow(u) {
  const fpBadge = u.fingerprint_enrolled
    ? `<span class="badge badge-success">Enrolled</span>`
    : `<span class="badge badge-warning">Not enrolled</span>`;
  const faceProfile = allFaceProfiles.find(p => p.user_id === u.id);
  const faceBadge = faceProfile?.photo_count
    ? `<span class="badge badge-success">${faceProfile.photo_count} sample${faceProfile.photo_count===1?"":"s"}</span>`
    : `<span class="badge badge-slate">Not enrolled</span>`;

  return `<tr>
    <td class="text-xs text-slate-500">${u.id}</td>
    <td class="text-sm font-medium text-slate-200">${esc(u.full_name)}</td>
    <td class="text-xs text-slate-400 font-mono">${esc(u.employee_id||"—")}</td>
    <td class="text-xs text-slate-400">${esc(u.department)}</td>
    <td>${statusBadge(u.role)}</td>
    <td>${fpBadge}</td>
    <td>${faceBadge}</td>
    <td>${statusBadge(u.status)}</td>
    <td>
      <div class="flex gap-1">
        <button class="btn btn-ghost btn-sm" onclick="openEditUser(${u.id})">Edit</button>
        ${!u.fingerprint_enrolled
          ? `<button class="btn btn-primary btn-sm" onclick="startEnroll(${u.id})">Fingerprint</button>`
          : ""}
        ${faceProfile || u.status !== "disabled"
          ? `<button class="btn btn-success btn-sm" onclick="openFaceEnrollment(${u.id})">${faceProfile ? "Manage Face" : "Enroll Face"}</button>`
          : ""}
        ${u.status !== "disabled"
          ? `<button class="btn btn-danger btn-sm" onclick="disableUser(${u.id})">Disable</button>`
          : ""}
      </div>
    </td>
  </tr>`;
}

function openAddUser() {
  _editUserId = null;
  document.getElementById("modalUserTitle").textContent = "Add User";
  document.getElementById("fu-pinLabel").textContent = "PIN (6–8 digits) *";
  document.getElementById("formUser").reset();
  document.getElementById("fu-id").value = "";
  document.getElementById("fu-pin").required = true;
  openModal("modalUser");
}

function openEditUser(id) {
  const u = allUsers.find(x => x.id === id);
  if (!u) return;
  _editUserId = id;
  document.getElementById("modalUserTitle").textContent = "Edit User";
  document.getElementById("fu-pinLabel").textContent = "New PIN (leave blank to keep)";
  document.getElementById("fu-id").value = id;
  document.getElementById("fu-fullName").value = u.full_name || "";
  document.getElementById("fu-empId").value    = u.employee_id || "";
  document.getElementById("fu-username").value = u.username || "";
  document.getElementById("fu-dept").value     = u.department || "";
  document.getElementById("fu-role").value     = u.role || "user";
  document.getElementById("fu-pin").value      = "";
  document.getElementById("fu-pin").required   = false;
  openModal("modalUser");
}

document.getElementById("formUser").addEventListener("submit", async e => {
  e.preventDefault();
  const fullName = document.getElementById("fu-fullName").value.trim();
  const empId    = document.getElementById("fu-empId").value.trim();
  const username = document.getElementById("fu-username").value.trim() || null;
  const dept     = document.getElementById("fu-dept").value.trim();
  const role     = document.getElementById("fu-role").value;
  const pin      = document.getElementById("fu-pin").value.trim();

  try {
    if (_editUserId) {
      const payload = { full_name:fullName, employee_id:empId, department:dept, role };
      if (username) payload.username = username;
      if (pin) payload.pin = pin;
      await api(`/api/users/${_editUserId}`, {
        method:"PUT",
        headers:{"Content-Type":"application/json"},
        body: JSON.stringify(payload)
      });
      toast("User updated", "success");
    } else {
      if (!pin) { toast("PIN is required for new users", "error"); return; }
      await api("/api/users", {
        method:"POST",
        headers:{"Content-Type":"application/json"},
        body: JSON.stringify({ full_name:fullName, employee_id:empId, username,
          department:dept, role, pin })
      });
      toast("User created — fingerprint enrollment required to activate", "success");
    }
    closeModal("modalUser");
    await refreshUsers();
  } catch (err) { toast(err.message, "error"); }
});

async function disableUser(id) {
  if (!confirm("Disable this user? They will lose access immediately.")) return;
  try {
    await api(`/api/users/${id}`, { method: "DELETE" });
    toast("User disabled", "info");
    await refreshUsers();
  } catch (e) { toast(e.message, "error"); }
}

async function startEnroll(userId) {
  const u = allUsers.find(x => x.id === userId);
  document.getElementById("enrollTitle").textContent = `Enroll: ${u?.full_name || "User " + userId}`;
  document.getElementById("enrollMsg").textContent = "Initiating fingerprint enrollment…";
  document.getElementById("enrollStatus").textContent = "Starting";
  document.getElementById("enrollStatus").className = "badge badge-info";
  openModal("modalEnroll");
  if (_enrollPoll) { clearInterval(_enrollPoll); _enrollPoll = null; }

  try {
    const r = await api(`/api/users/${userId}/enrollment/start`, { method:"POST" });
    document.getElementById("enrollMsg").textContent = r.message || "Place finger on sensor twice.";
    document.getElementById("enrollStatus").textContent = `Template slot ${r.template_id ?? "?"}`;
    document.getElementById("enrollStatus").className = "badge badge-warning";
    toast("Enrollment started — follow the sensor and keypad instructions", "info");

    const started = Date.now();
    _enrollPoll = setInterval(async () => {
      try {
        const st = await api("/api/hardware/status");
        if (st.enrollment_error) {
          clearInterval(_enrollPoll); _enrollPoll = null;
          document.getElementById("enrollMsg").textContent = st.enrollment_error;
          document.getElementById("enrollStatus").textContent = "Failed";
          document.getElementById("enrollStatus").className = "badge badge-critical";
          toast("Enrollment failed: " + st.enrollment_error, "error");
          await refreshUsers();
          return;
        }
        if (st.enrollment_template_id) {
          document.getElementById("enrollMsg").textContent =
            `Slot ${st.enrollment_template_id}: place the same finger twice, then enter the 4-digit PIN on the keypad.`;
          return;
        }
        const user = await api(`/api/users/${userId}`);
        if (user.fingerprint_enrolled) {
          clearInterval(_enrollPoll); _enrollPoll = null;
          document.getElementById("enrollMsg").textContent =
            `Enrolled as template slot ${user.fingerprint_template_id}. This user can now sign in at the panel.`;
          document.getElementById("enrollStatus").textContent = "Enrolled";
          document.getElementById("enrollStatus").className = "badge badge-success";
          toast("Fingerprint enrollment complete", "success");
        }
        await refreshUsers();
      } catch {}
      if (Date.now() - started > 130000) {
        clearInterval(_enrollPoll); _enrollPoll = null;
        document.getElementById("enrollMsg").textContent = "Enrollment timed out. Restart enrollment.";
        document.getElementById("enrollStatus").textContent = "Timed out";
        document.getElementById("enrollStatus").className = "badge badge-warning";
      }
    }, 2000);
  } catch (err) {
    document.getElementById("enrollMsg").textContent = err.message;
    document.getElementById("enrollStatus").textContent = "Failed";
    document.getElementById("enrollStatus").className = "badge badge-critical";
    toast(err.message, "error");
  }
}

/* ══════════════════════════════════════════════════════════════
   FACE PROFILES
══════════════════════════════════════════════════════════════ */
function cacheFaceProfile(profile) {
  allFaceProfiles = allFaceProfiles.filter(p => p.user_id !== profile.user_id && p.id !== profile.id);
  allFaceProfiles.push(profile);
}

function renderFaceSamples() {
  const container = document.getElementById("faceSamples");
  const existing = document.getElementById("faceExisting");
  const photos = _faceProfile?.photos || [];
  existing.classList.toggle("hidden", !_faceProfile);
  document.getElementById("faceSampleCount").textContent =
    `${photos.length} sample${photos.length === 1 ? "" : "s"}`;

  container.innerHTML = photos.length ? photos.map(photo => `
    <div class="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-3" data-face-photo="${photo.id}">
      <img src="${esc(photo.image_url)}" alt="Consented face sample ${photo.id}"
           class="w-full h-36 object-cover rounded-md bg-slate-800" loading="lazy" />
      <div class="min-w-0">
        <div class="text-sm text-slate-200 truncate" title="${esc(photo.original_filename)}">${esc(photo.original_filename)}</div>
        <div class="text-xs text-slate-500 mt-1">${photo.width}×${photo.height} face crop · ${pkt(photo.created_at)}</div>
        <div class="text-xs text-slate-500 mt-1">Detection ${Number(photo.detection_confidence).toFixed(3)} · Sharpness ${Number(photo.sharpness).toFixed(1)}</div>
      </div>
      <div class="flex gap-2">
        <button type="button" class="btn btn-ghost btn-sm flex-1 justify-center"
                onclick="chooseFaceReplacement(${photo.id}, this)">Replace</button>
        <button type="button" class="btn btn-danger btn-sm flex-1 justify-center"
                onclick="removeFaceSample(${photo.id})">Remove</button>
      </div>
    </div>`).join("")
    : '<div class="text-sm text-slate-500">No stored samples.</div>';
}

function configureFaceModal() {
  const user = allUsers.find(u => u.id === _faceUserId);
  const enrolled = Boolean(_faceProfile);
  document.getElementById("faceTitle").textContent = enrolled ? "Manage Face Profile" : "Face Registration";
  document.getElementById("faceUserMeta").textContent = user
    ? `${user.full_name} · ${user.employee_id || "No employee ID"} · ${user.department} · ${user.status}`
    : `User ${_faceUserId ?? "—"}`;
  document.getElementById("faceUserId").value = _faceUserId ?? "";
  document.getElementById("faceUploadLabel").textContent = enrolled ? "Add face images" : "Face images";
  document.getElementById("btnSaveFace").textContent = enrolled ? "Add Samples" : "Register Face Profile";
  renderFaceSamples();
}

async function reloadFaceModal() {
  const userId = _faceUserId;
  const profileId = _faceProfile?.id;
  _faceProfile = profileId ? await api(`/api/face/profiles/${profileId}`) : null;
  if (userId !== _faceUserId) return;
  if (_faceProfile) cacheFaceProfile(_faceProfile);
  configureFaceModal();
}

async function openFaceEnrollment(userId) {
  const user = allUsers.find(u => u.id === userId);
  if (!user) { toast("User not found", "error"); return; }
  _faceUserId = userId;
  _faceProfile = allFaceProfiles.find(p => p.user_id === userId) || null;
  document.getElementById("formFaceEnroll").reset();
  configureFaceModal();
  openModal("modalFace");
  try {
    await reloadFaceModal();
  } catch (err) {
    toast(err.message, "error");
  }
}

function chooseFaceReplacement(photoId, button) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/jpeg,image/png,image/webp";
  input.hidden = true;
  button.disabled = true;
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    if (file) await replaceFaceSample(photoId, file);
    button.disabled = false;
    input.remove();
  });
  document.body.appendChild(input);
  input.addEventListener("cancel", () => { button.disabled = false; input.remove(); });
  input.click();
}

async function replaceFaceSample(photoId, file) {
  if (!_faceProfile || !file) return;
  const body = new FormData();
  body.append("file", file);
  try {
    _faceProfile = await api(`/api/face/profiles/${_faceProfile.id}/photos/${photoId}`, { method:"PUT", body });
    cacheFaceProfile(_faceProfile);
    configureFaceModal();
    toast("Face sample replaced", "success");
    await refreshUsers();
  } catch (err) { toast(err.message, "error"); }
}

async function removeFaceSample(photoId) {
  if (!_faceProfile || !confirm("Remove this face sample? The person may no longer be recognized reliably.")) return;
  try {
    await api(`/api/face/profiles/${_faceProfile.id}/photos/${photoId}`, { method:"DELETE" });
    toast("Face sample removed", "info");
    await reloadFaceModal();
    await refreshUsers();
  } catch (err) { toast(err.message, "error"); }
}

async function deleteFaceProfile() {
  if (!_faceProfile || !confirm("Permanently delete this entire face profile and all stored samples?")) return;
  const profileId = _faceProfile.id;
  try {
    await api(`/api/face/profiles/${profileId}`, { method:"DELETE" });
    allFaceProfiles = allFaceProfiles.filter(p => p.id !== profileId);
    _faceProfile = null;
    document.getElementById("formFaceEnroll").reset();
    configureFaceModal();
    closeModal("modalFace");
    toast("Face profile deleted", "info");
    await refreshUsers();
  } catch (err) { toast(err.message, "error"); }
}

document.getElementById("formFaceEnroll").addEventListener("submit", async e => {
  e.preventDefault();
  const files = Array.from(document.getElementById("faceFiles").files || []);
  if (!files.length) { toast("Select at least one face image", "error"); return; }
  const button = document.getElementById("btnSaveFace");
  const body = new FormData();
  body.append("user_id", _faceUserId);
  files.forEach(file => body.append("files", file));
  const url = _faceProfile ? `/api/face/profiles/${_faceProfile.id}/photos` : "/api/face/register";
  button.disabled = true;
  button.textContent = "Validating faces…";
  try {
    const response = await api(url, { method:"POST", body });
    _faceProfile = response.profile || response;
    cacheFaceProfile(_faceProfile);
    document.getElementById("formFaceEnroll").reset();
    configureFaceModal();
    toast(_faceProfile.user_status === "active"
      ? "Face samples saved and live recognition gallery updated"
      : "Face samples saved; recognition starts when the user is active", "success");
    await refreshUsers();
  } catch (err) {
    toast(err.message, "error");
  } finally {
    button.disabled = false;
    configureFaceModal();
  }
});

/* ══════════════════════════════════════════════════════════════
   ACCESS CONTROL
══════════════════════════════════════════════════════════════ */
async function refreshAccess() {
  try {
    allAuthLogs = await api("/api/access-logs?limit=200");
    authLogsLoaded = true;
  } catch {
    allAuthLogs = [];
    authLogsLoaded = false;
  }

  const todayLogs = allAuthLogs.filter(e => isTodayPkt(e.timestamp));
  const granted = todayLogs.filter(e => e.access_result === "granted").length;
  const denied = todayLogs.filter(e => e.access_result === "denied").length;
  const locked = todayLogs.filter(e => e.access_result === "locked_out").length;
  set("ac-granted", granted);
  set("ac-denied", denied);
  set("ac-lockedOut", locked);

  destroyChart("accessChart");
  const ctx = document.getElementById("accessChart");
  if (ctx) {
    charts.accessChart = new Chart(ctx, {
      type: "bar",
      data: {
        labels: ["Granted", "Denied", "Locked out"],
        datasets: [{
          label: "Today",
          data: [granted, denied, locked],
          backgroundColor: ["rgba(34,197,94,.45)", "rgba(245,158,11,.45)", "rgba(239,68,68,.45)"],
          borderWidth: 0, borderRadius: 4,
        }]
      },
      options: { ...chartOptions(), plugins: { legend: { display: false } } }
    });
  }

  // Auth log table (from all events, filter auth-related)
  const authRows = allAuthLogs.slice(0, 100);

  set("accessBody", authRows.length
    ? authRows.map(e => `<tr>
        <td class="text-xs text-slate-400 whitespace-nowrap">${pkt(e.timestamp)}</td>
        <td class="text-sm text-slate-300">${esc(e.user_name || (e.user_id ? "User "+e.user_id : "Unknown"))}</td>
        <td class="text-xs text-slate-400">${esc(e.authentication_method||"—")}</td>
        <td>${severityBadge(e.access_result === "granted" ? "info" : "warning")}</td>
        <td class="text-xs text-slate-400 max-w-xs truncate">${esc(e.failure_reason || e.access_result || "—")}</td>
      </tr>`).join("")
    : '<tr><td colspan="5" class="text-center text-slate-600 py-6">No authentication events recorded</td></tr>'
  );
}

async function alarmReset() {
  try {
    await api("/api/hardware/alarm-reset", { method: "POST" });
    toast("Alarm reset command sent to Arduino", "success");
  } catch (e) { toast(e.message, "error"); }
}

/* ══════════════════════════════════════════════════════════════
   HARDWARE
══════════════════════════════════════════════════════════════ */
async function refreshHardwarePorts() {
  try {
    const r = await api("/api/hardware/ports");
    const sel = document.getElementById("hwPortSelect");
    const ports = r.ports || [];
    sel.innerHTML = ports.length
      ? ports.map(p => {
          const value = typeof p === "string" ? p : p.port;
          const label = typeof p === "string" ? p : `${p.port} · ${p.description || "Serial device"}`;
          return `<option value="${esc(value)}"${value===r.selected?" selected":""}>${esc(label)}</option>`;
        }).join("")
      : '<option value="">No ports found</option>';
  } catch (e) { toast("Port scan failed: " + e.message, "error"); }
}

async function applyHwPort() {
  const port = document.getElementById("hwPortSelect").value;
  if (!port) { toast("Select a port first", "error"); return; }
  try {
    await api("/api/hardware/port", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ port })
    });
    toast("Serial port updated", "success");
  } catch (e) { toast(e.message, "error"); }
}

async function hwReconnect() {
  try {
    await api("/api/hardware/connect", { method: "POST" });
    toast("Reconnect requested", "info");
  } catch (e) { toast(e.message, "error"); }
}

/* ══════════════════════════════════════════════════════════════
   PAGE-LEVEL REFRESH DISPATCH
══════════════════════════════════════════════════════════════ */
async function refreshPage(name) {
  switch (name) {
    case "overview":    await Promise.all([refreshEvents(), refreshUsers(), refreshAccess()]); await refreshStatus(); break;
    case "surveillance":await refreshStatus(); break;
    case "alerts":      await refreshEvents(); break;
    case "users":       await refreshUsers(); break;
    case "access":      await Promise.all([refreshEvents(), refreshAccess(), refreshStatus()]); break;
    case "analytics":   await refreshEvents(); break;
    case "hardware":    await Promise.all([refreshStatus(), refreshHardwarePorts()]); break;
  }
}

async function fullRefresh() {
  await refreshPage(currentPage);
  document.getElementById("lastUpdated").textContent =
    new Date().toLocaleTimeString("en-PK",{timeZone:"Asia/Karachi"});
}

/* ══════════════════════════════════════════════════════════════
   EVENT WIRING
══════════════════════════════════════════════════════════════ */

// Sidebar navigation
document.querySelectorAll(".nav-item[data-page]").forEach(item => {
  item.addEventListener("click", () => switchPage(item.dataset.page));
});

// Logout
document.getElementById("btnLogout").addEventListener("click", async () => {
  try { await api("/api/auth/logout", {method:"POST"}); } catch {}
  location.href = "/login";
});

// Global refresh button
document.getElementById("btnRefresh").addEventListener("click", fullRefresh);

// Surveillance camera controls
document.getElementById("btnStartCam").addEventListener("click", async () => {
  try { await api("/api/camera/start", {method:"POST"}); await refreshStatus(); toast("Camera started","success"); }
  catch (e) { await refreshStatus(); toast(e.message,"error"); }
});
document.getElementById("btnStopCam").addEventListener("click", async () => {
  try { await api("/api/camera/stop", {method:"POST"}); await refreshStatus(); toast("Camera stopped","info"); }
  catch (e) { toast(e.message,"error"); }
});
document.getElementById("btnRefreshCams").addEventListener("click", refreshStatus);
document.getElementById("cameraSelect").addEventListener("change", async e => {
  try {
    await api(`/api/camera/select/${e.target.value}`, {method:"POST"});
    await refreshStatus();
    toast(`Switched to Camera ${e.target.value}`,"info");
  } catch (err) { await refreshStatus(); toast(err.message,"error"); }
});

// Alert filters
document.getElementById("alertSearch").addEventListener("input", renderAlertsTable);
document.getElementById("alertSeverityFilter").addEventListener("change", renderAlertsTable);
document.getElementById("alertStatusFilter").addEventListener("change", renderAlertsTable);
document.getElementById("btnRefreshAlerts").addEventListener("click", () => refreshEvents());

// User filters
document.getElementById("userSearch").addEventListener("input", renderUsersTable);
document.getElementById("userStatusFilter").addEventListener("change", renderUsersTable);
document.getElementById("btnAddUser").addEventListener("click", openAddUser);
document.getElementById("btnDeleteFaceProfile").addEventListener("click", deleteFaceProfile);

// Access
document.getElementById("btnRefreshAccess").addEventListener("click", refreshAccess);
document.getElementById("btnAlarmReset").addEventListener("click", alarmReset);

// Hardware
document.getElementById("btnHwConnect").addEventListener("click", hwReconnect);
document.getElementById("btnAlarmReset2").addEventListener("click", alarmReset);
document.getElementById("btnHwSetPort").addEventListener("click", applyHwPort);
document.getElementById("btnHwRefreshPorts").addEventListener("click", refreshHardwarePorts);

// Modal keyboard close
document.addEventListener("keydown", e => {
  if (e.key === "Escape") document.querySelectorAll(".modal-overlay.open")
    .forEach(m => m.classList.remove("open"));
});

// Expose globals needed by inline onclick handlers
window.switchPage   = switchPage;
window.verifyEvent  = verifyEvent;
window.dismissEvent = dismissEvent;
window.openEventAssociation = openEventAssociation;
window.showEvidence = showEvidence;
window.openEditUser = openEditUser;
window.disableUser  = disableUser;
window.startEnroll  = startEnroll;
window.openFaceEnrollment = openFaceEnrollment;
window.chooseFaceReplacement = chooseFaceReplacement;
window.replaceFaceSample = replaceFaceSample;
window.removeFaceSample = removeFaceSample;
window.deleteFaceProfile = deleteFaceProfile;
window.closeModal   = closeModal;

/* ══════════════════════════════════════════════════════════════
   BOOT
══════════════════════════════════════════════════════════════ */
(async function boot() {
  // Initial full load
  await Promise.all([
    refreshEvents(),
    refreshUsers(),
    refreshAccess()
  ]);
  await refreshStatus();
  // Auto-refresh every 15 s
  refreshTimer = setInterval(fullRefresh, 15000);
})();
