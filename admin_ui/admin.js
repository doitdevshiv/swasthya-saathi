(function () {
  "use strict";
  var root = document.getElementById("root");
  var me = null, view = "overview", page = 1, filt = {}, cache = {};
  var VIEWS = [
    ["overview", "Overview & Analytics", "📊"],
    ["sos", "SOS Emergency Alerts", "🚨"],
    ["hospitals", "Healthcare Locations", "🏥"],
    ["doctors", "Doctors Review", "👨‍⚕️"],
    ["users", "Citizens & Patients", "👥"],
    ["consults", "Consultations", "🩺"],
    ["audit", "Audit Trail & Logs", "📜"]
  ];
  var KINDS = [
    ["govt_hospital", "Government Hospital"],
    ["phc", "Primary Health Centre (PHC)"],
    ["chc", "Community Health Centre (CHC)"],
    ["private_hospital", "Private Hospital"],
    ["clinic", "Clinic"],
    ["pharmacy", "Pharmacy"],
    ["ambulance", "Ambulance Service"]
  ];
  var ACTIONS = ["", "emergency_flag", "admin_login", "admin_login_failed", "doctor_registered", "doctor_document_uploaded", "doctor_verified", "doctor_rejected", "doctor_suspended", "doctor_pending", "doctor_document_viewed", "consult_accepted", "consult_messages_viewed", "user_updated", "user_deleted", "account_deleted_by_user", "hospital_created", "hospital_updated", "hospital_deleted", "hospitals_imported", "admin_registered", "admin_invite_key_created", "sos_triggered"];

  function $(s, r) { return (r || document).querySelector(s); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function when(s) { if (!s) return "—"; try { return new Date(s + "Z").toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }); } catch (e) { return esc(s); } }
  function bd(text, cls) { return '<span class="badge-pill ' + (cls || "neutral") + '">' + esc(text) + '</span>'; }
  function why(x) {
    var d = x && x.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d) && d[0]) return (d[0].loc ? d[0].loc.slice(1).join(".") + ": " : "") + d[0].msg;
    return "Something went wrong";
  }
  async function api(path, o) {
    o = o || {};
    var init = { method: o.method || "GET", headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" };
    if (o.body instanceof FormData) init.body = o.body;
    else if (o.body) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(o.body); }
    var r = await fetch(path, init), d = null;
    try { d = await r.json(); } catch (e) {}
    if (!r.ok) throw { status: r.status, detail: d && d.detail };
    return d;
  }
  function flash(text, ok) { var f = $("#flash"); if (f) { f.className = ok ? "ok" : "err"; f.textContent = text || ""; } }
  function table(cols, rows) {
    if (!rows.length) return '<p class="sub" style="padding:20px;text-align:center;color:var(--admin-text-muted)">No matching records found.</p>';
    return '<div class="admin-table-container"><table class="admin-table"><thead><tr>' +
      cols.map(function (c) { return '<th>' + esc(c[0]) + '</th>'; }).join("") + '</tr></thead><tbody>' +
      rows.map(function (r) { return '<tr>' + cols.map(function (c) { return '<td>' + c[1](r) + '</td>'; }).join("") + '</tr>'; }).join("") + '</tbody></table></div>';
  }
  function pager(total, size) {
    var pages = Math.max(1, Math.ceil(total / size));
    return '<div style="display:flex;justify-content:space-between;align-items:center;margin-top:16px;padding:8px 4px">' +
      '<button class="btn-outline" data-act="prev"' + (page <= 1 ? " disabled" : "") + '>← Previous</button>' +
      '<span style="font-size:0.85rem;color:var(--admin-text-muted)">Page <b>' + page + '</b> of <b>' + pages + '</b> · <b>' + total + '</b> total entries</span>' +
      '<button class="btn-outline" data-act="next"' + (page >= pages ? " disabled" : "") + '>Next →</button></div>';
  }
  function fld(name, label, val, type, extra) {
    return '<label class="auth-input-group"><span>' + esc(label) + '</span><input name="' + name + '" type="' + (type || "text") + '" value="' + esc(val) + '" ' + (extra || "") + '></label>';
  }
  function chk(name, label, on) { return '<label style="display:inline-flex;align-items:center;gap:8px;margin:8px 0;cursor:pointer;font-size:0.9rem"><input type="checkbox" name="' + name + '"' + (on ? " checked" : "") + '> ' + esc(label) + '</label>'; }
  function opts(list, cur) { return list.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (o[0] === cur ? " selected" : "") + '>' + esc(o[1]) + '</option>'; }).join(""); }

  /* ---------- traffic chart & audit breakdown helpers ---------- */
  function renderTrafficChart(data) {
    if (!data || !data.length) return '<p class="sub">No traffic activity recorded in the past 7 days.</p>';
    var maxVal = Math.max.apply(null, data.map(function (d) { return Math.max(d.requests || 0, d.sos || 0, d.users || 0); }).concat([6]));
    var chartH = 150, barW = 28, gap = 24;
    var totalW = data.length * (barW * 2 + gap) + 40;

    var bars = data.map(function (d, i) {
      var x = 32 + i * (barW * 2 + gap);
      var reqH = Math.max(3, Math.round(((d.requests || 0) / maxVal) * chartH));
      var sosH = Math.max((d.sos > 0 ? 5 : 0), Math.round(((d.sos || 0) / maxVal) * chartH));
      var reqY = chartH - reqH + 20;
      var sosY = chartH - sosH + 20;
      return '<g>' +
        '<rect x="' + x + '" y="' + reqY + '" width="' + barW + '" height="' + reqH + '" fill="#0D6B57" rx="4"><title>' + esc(d.date) + ': ' + d.requests + ' platform events</title></rect>' +
        (d.requests > 0 ? '<text x="' + (x + barW / 2) + '" y="' + (reqY - 5) + '" text-anchor="middle" font-size="10" fill="#0D6B57" font-weight="700">' + d.requests + '</text>' : '') +
        '<rect x="' + (x + barW + 3) + '" y="' + sosY + '" width="' + (barW - 4) + '" height="' + sosH + '" fill="#E11D48" rx="4"><title>' + esc(d.date) + ': ' + d.sos + ' emergency SOS calls</title></rect>' +
        (d.sos > 0 ? '<text x="' + (x + barW + 3 + (barW - 4) / 2) + '" y="' + (sosY - 5) + '" text-anchor="middle" font-size="10" fill="#E11D48" font-weight="700">' + d.sos + '</text>' : '') +
        '<text x="' + (x + barW) + '" y="' + (chartH + 36) + '" text-anchor="middle" font-size="11" fill="#334155" font-weight="600">' + esc(d.day) + '</text>' +
        '<text x="' + (x + barW) + '" y="' + (chartH + 48) + '" text-anchor="middle" font-size="9" fill="#94A3B8">' + esc(d.date) + '</text>' +
        '</g>';
    }).join("");

    return '<div style="overflow-x:auto;padding-bottom:10px">' +
      '<svg viewBox="0 0 ' + totalW + ' ' + (chartH + 58) + '" style="width:100%;max-width:' + totalW + 'px;height:auto;display:block">' +
      '<line x1="10" y1="' + (chartH + 20) + '" x2="' + (totalW - 10) + '" y2="' + (chartH + 20) + '" stroke="#E2E8F0" stroke-width="1.5"/>' +
      bars +
      '</svg>' +
      '<div style="display:flex;gap:24px;justify-content:center;margin-top:12px;font-size:0.85rem">' +
      '<span style="display:inline-flex;align-items:center;gap:6px"><span style="display:inline-block;width:12px;height:12px;background:#0D6B57;border-radius:3px"></span><b>Platform Traffic & User Actions</b></span>' +
      '<span style="display:inline-flex;align-items:center;gap:6px"><span style="display:inline-block;width:12px;height:12px;background:#E11D48;border-radius:3px"></span><b>Emergency SOS Dispatches</b></span>' +
      '</div></div>';
  }

  function renderAuditBreakdown(counts) {
    if (!counts || !counts.length) return '<p class="sub">No audit actions recorded yet.</p>';
    var total = counts.reduce(function (sum, c) { return sum + c.count; }, 0) || 1;
    return '<div style="display:flex;flex-direction:column;gap:12px;margin-top:12px">' +
      counts.slice(0, 8).map(function (c) {
        var pct = Math.round((c.count / total) * 100);
        return '<div>' +
          '<div style="display:flex;justify-content:space-between;font-size:0.85rem;margin-bottom:4px">' +
          '<b>' + esc(c.action.replace(/_/g, " ").toUpperCase()) + '</b>' +
          '<span style="color:var(--admin-text-muted)">' + c.count + ' <small>(' + pct + '%)</small></span>' +
          '</div>' +
          '<div style="background:#F1F5F9;height:8px;border-radius:4px;overflow:hidden">' +
          '<div style="background:linear-gradient(90deg, #0D6B57, #10B981);height:100%;width:' + Math.max(pct, 4) + '%;border-radius:4px"></div>' +
          '</div></div>';
      }).join("") +
      '</div>';
  }

  /* ---------- sign in, registration and shell ---------- */
  function loginView(msg) {
    root.innerHTML = '<div class="admin-auth-screen">' +
      '<div class="admin-auth-card">' +
      '<div class="auth-logo-row">' +
      '<div class="brand-badge-icon">🛡️</div>' +
      '<div><h2 style="margin:0;font-size:1.3rem;font-weight:700">Executive Console</h2><span style="font-size:0.75rem;color:#64748b;font-weight:600;text-transform:uppercase;letter-spacing:1px">Swasthya Saathi</span></div>' +
      '</div>' +
      '<h1 style="font-size:1.15rem;margin:0 0 6px 0;color:#0f172a">Sign In to Dashboard</h1>' +
      '<p style="font-size:0.85rem;color:#64748b;margin:0 0 20px 0">Authorised administrative personnel only. All access is cryptographically audited.</p>' +
      '<form id="lf">' +
      '<div class="auth-input-group"><label>Admin Email</label><input name="email" type="email" autocomplete="username" required placeholder="admin@domain.com"></div>' +
      '<div class="auth-input-group"><label>Password</label><div style="position:relative;display:flex;align-items:center"><input name="password" type="password" autocomplete="current-password" required placeholder="••••••••" style="width:100%;padding-right:42px"><button type="button" class="admin-pw-toggle" aria-label="Toggle password visibility" title="Show/Hide Password" style="position:absolute;right:8px;background:none;border:none;cursor:pointer;font-size:1.15rem;padding:4px;color:#64748b">👁️</button></div></div>' +
      '<div style="display:flex;justify-content:flex-end;margin:4px 0 12px 0"><a href="/#/forgot-password" style="font-size:0.8rem;color:#0d6b57;text-decoration:none;font-weight:600">Forgot Password?</a></div>' +
      '<p class="err" role="alert" id="le" style="color:#ef4444;font-size:0.85rem;margin:8px 0">' + esc(msg || "") + '</p>' +
      '<div style="display:flex;gap:10px;margin-top:20px">' +
      '<button class="btn-prime" style="flex-grow:1;justify-content:center" type="submit">Sign In</button>' +
      '<button class="btn-outline" id="to-reg" type="button">Register with Key</button>' +
      '</div></form>' +
      '<p style="margin-top:24px;border-top:1px solid #e2e8f0;padding-top:16px;text-align:center;font-size:0.85rem"><a href="/#/" style="color:#0d6b57;text-decoration:none;font-weight:600">← Back to Swasthya Saathi Citizen Portal</a></p>' +
      '</div></div>';

    $("#to-reg").addEventListener("click", function () { registerView(); });
    $("#lf").addEventListener("submit", async function (e) {
      e.preventDefault();
      var b = $("button[type=submit]", this); b.disabled = true;
      try {
        me = await api("/api/admin/login", { method: "POST", body: { email: this.email.value, password: this.password.value } });
        view = "overview";
        go("overview");
      } catch (x) {
        $("#le").textContent = x.status === 401 ? "Wrong email or password." : x.status === 429 ? "Too many attempts. Please wait a few minutes." : why(x);
        b.disabled = false;
      }
    });
  }

  function registerView(msg) {
    root.innerHTML = '<div class="admin-auth-screen">' +
      '<div class="admin-auth-card" style="max-width:480px">' +
      '<div class="auth-logo-row">' +
      '<div class="brand-badge-icon">👑</div>' +
      '<div><h2 style="margin:0;font-size:1.3rem;font-weight:700">Administrator Onboarding</h2><span style="font-size:0.75rem;color:#64748b;font-weight:600;text-transform:uppercase;letter-spacing:1px">Master Key Clearance</span></div>' +
      '</div>' +
      '<p style="font-size:0.85rem;color:#64748b;margin:0 0 20px 0">New administrator accounts require an exclusive single-use invite key generated by the Master Administrator (<code>shivxmu@gmail.com</code>).</p>' +
      '<form id="rf">' +
      '<div class="auth-input-group"><label>Full Name</label><input name="name" required placeholder="Administrator Full Name"></div>' +
      '<div class="auth-input-group"><label>Admin Email</label><input name="email" type="email" required placeholder="admin@domain.com"></div>' +
      '<div class="auth-input-group"><label>Mobile Phone</label><input name="phone" type="tel" pattern="[6-9][0-9]{9}" placeholder="9876543210 (10 digits)"></div>' +
      '<div class="auth-input-group"><label>Password</label><div style="position:relative;display:flex;align-items:center"><input name="password" type="password" minlength="8" required placeholder="At least 8 characters" style="width:100%;padding-right:42px"><button type="button" class="admin-pw-toggle" aria-label="Toggle password visibility" title="Show/Hide Password" style="position:absolute;right:8px;background:none;border:none;cursor:pointer;font-size:1.15rem;padding:4px;color:#64748b">👁️</button></div></div>' +
      '<div class="auth-input-group"><label>Master Admin Invite Key</label><input name="invite_key" required placeholder="SAATHI-ADM-XXXXXXXX" style="font-family:monospace;font-size:1.05rem;letter-spacing:1px"></div>' +
      '<p class="err" role="alert" id="re" style="color:#ef4444;font-size:0.85rem;margin:8px 0">' + esc(msg || "") + '</p>' +
      '<div style="display:flex;gap:10px;margin-top:20px">' +
      '<button class="btn-prime" style="flex-grow:1;justify-content:center" type="submit">Verify & Register</button>' +
      '<button class="btn-outline" id="to-login" type="button">Back to Sign In</button>' +
      '</div></form>' +
      '</div></div>';

    $("#to-login").addEventListener("click", function () { loginView(); });
    $("#rf").addEventListener("submit", async function (e) {
      e.preventDefault();
      var b = $("button[type=submit]", this); b.disabled = true;
      try {
        me = await api("/api/admin/register", {
          method: "POST",
          body: {
            name: this.name.value.trim(),
            email: this.email.value.trim(),
            phone: this.phone.value.trim(),
            password: this.password.value,
            invite_key: this.invite_key.value.trim()
          }
        });
        view = "overview";
        go("overview");
      } catch (x) {
        $("#re").textContent = why(x);
        b.disabled = false;
      }
    });
  }

  function shell() {
    var masterBadge = me && me.is_master ? '<span class="master-crown-pill">👑 MASTER</span>' : '<span class="badge-pill neutral">Admin</span>';
    var userInitial = (me && me.name ? me.name.charAt(0).toUpperCase() : "A");

    var navItems = VIEWS.map(function (v) {
      var isAct = v[0] === view;
      var badge = "";
      if (v[0] === "sos" && cache.stats && cache.stats.sos_alerts_total) {
        badge = '<span class="nav-badge-pill">' + cache.stats.sos_alerts_total + '</span>';
      }
      return '<button class="admin-nav-item' + (isAct ? ' active' : '') + '" type="button" data-act="nav" data-id="' + v[0] + '">' +
        '<span class="nav-icon">' + v[2] + '</span><span>' + esc(v[1]) + '</span>' + badge + '</button>';
    }).join("");

    root.innerHTML = '<div class="admin-app-layout">' +
      '<aside class="admin-sidebar">' +
      '<div class="admin-sidebar-brand">' +
      '<div class="brand-badge-icon">🩺</div>' +
      '<div class="brand-text"><h2>Swasthya Saathi</h2><span>Executive Portal</span></div>' +
      '</div>' +
      '<nav class="admin-sidebar-nav">' +
      '<p class="nav-section-title">Operations & Intelligence</p>' +
      navItems +
      '</nav>' +
      '<div class="admin-sidebar-footer">' +
      '<a href="/#/" target="_blank" style="color:#94a3b8;font-size:0.8rem;text-decoration:none;display:flex;align-items:center;gap:6px">🌐 <span>Citizen App</span></a>' +
      '<button class="btn-outline" data-act="logout" type="button" style="padding:4px 10px;font-size:0.75rem;background:transparent;color:#cbd5e1;border-color:rgba(255,255,255,0.15)">Sign Out</button>' +
      '</div>' +
      '</aside>' +
      '<div class="admin-main-viewport">' +
      '<header class="admin-topbar">' +
      '<div class="topbar-left">' +
      '<h1 class="topbar-page-title">' + esc((VIEWS.find(function(x){return x[0]===view;}) || ["", "Dashboard"])[1]) + '</h1>' +
      '<div class="topbar-live-status"><span class="live-pulse-dot"></span><span>Live System Stream</span></div>' +
      '</div>' +
      '<div class="topbar-right">' +
      '<a href="/" style="display:inline-flex;align-items:center;gap:6px;padding:6px 14px;font-size:0.82rem;font-weight:600;color:#38bdf8;border:1px solid rgba(56,189,248,0.3);border-radius:8px;text-decoration:none;margin-right:12px;background:rgba(56,189,248,0.06)">🏥 Citizen App</a>' +
      '<div class="user-profile-badge">' +
      '<div class="user-avatar-circle">' + userInitial + '</div>' +
      '<div class="user-details-text"><span class="user-name-line">' + esc(me.name) + '</span><span class="user-role-line">' + esc(me.email) + '</span></div>' +
      masterBadge +
      '</div>' +
      '</div>' +
      '</header>' +
      '<main class="admin-page-body">' +
      '<div id="flash" role="status"></div>' +
      '<div id="v"><div class="admin-loading"><div class="spinner"></div><p>Aggregating data…</p></div></div>' +
      '</main>' +
      '</div>' +
      '</div>';
  }

  var LOADERS = {
    overview: overviewView,
    sos: sosView,
    hospitals: hospitalsView,
    doctors: doctorsView,
    users: usersView,
    consults: consultsView,
    audit: auditView
  };

  async function go(v, keepPage) {
    view = LOADERS[v] ? v : "overview";
    if (!keepPage) { page = 1; }
    try { history.replaceState(null, "", "#" + view); } catch (e) {}
    shell();
    try { await LOADERS[view](); } catch (x) { fail(x); }
  }
  function fail(x) {
    if (x && x.status === 401) { me = null; loginView("Your session has ended. Please sign in again."); return; }
    flash(why(x), false);
  }
  async function start() { go((location.hash || "").replace("#", "") || "overview"); }

  /* ---------- overview & analytics ---------- */
  async function overviewView() {
    var s = await api("/api/admin/stats");
    cache.stats = s;

    var tiles = [
      { num: s.patients, label: "Registered Citizens", icon: "👥", sub: "Patients served" },
      { num: s.doctors_verified, label: "Verified Doctors", icon: "👨‍⚕️", sub: (s.doctors_pending ? s.doctors_pending + " pending review" : "All verified") },
      { num: s.hospitals, label: "Healthcare Facilities", icon: "🏥", sub: s.hospitals_verified + " verified" },
      { num: s.consults_total, label: "Total Consultations", icon: "🩺", sub: s.consults_active + " active now" },
      { num: s.sos_alerts_total || 0, label: "Emergency SOS Calls", icon: "🚨", urgent: true, sub: (s.sos_alerts_7d || 0) + " in last 7 days" },
      { num: s.new_users_7d, label: "New Users (7 Days)", icon: "📈", sub: "Weekly acquisition" },
      { num: s.active_sessions || 0, label: "Active Live Sessions", icon: "⚡", sub: "Currently authenticated" },
      { num: s.admins, label: "System Admins", icon: "🛡️", sub: "Security operators" }
    ];

    var deckHtml = tiles.map(function (t) {
      return '<div class="kpi-card-lux' + (t.urgent ? ' urgent' : '') + '">' +
        '<div class="kpi-header"><span class="kpi-label">' + esc(t.label) + '</span><span class="kpi-icon-bubble">' + t.icon + '</span></div>' +
        '<div class="kpi-value">' + esc(t.num) + '</div>' +
        '<div class="kpi-subtext">' + esc(t.sub) + '</div>' +
        '</div>';
    }).join("");

    var masterBox = "";
    if (me && me.is_master) {
      masterBox = '<div class="master-clearance-box">' +
        '<div class="master-clearance-header">' +
        '<div class="master-badge-title">' +
        '<div class="master-badge-icon">👑</div>' +
        '<div><h3>Master Security Clearance · Invite Key Issuer</h3>' +
        '<p>Only <code>shivxmu@gmail.com</code> can generate admin credentials. Keys are single-use, expire in 24 hours, and only one active key can exist at a time.</p></div>' +
        '</div>' +
        '<button class="btn-gold" id="btn-gen-key" type="button">🔑 Generate Single-Use Invite Key</button>' +
        '</div>' +
        '<div id="key-display" style="margin-top:14px"></div>' +
        '</div>';
    }

    var trafficHtml = renderTrafficChart(s.traffic_7d || []);
    var auditHtml = renderAuditBreakdown(s.audit_action_counts || []);

    $("#v").innerHTML = '<div class="kpi-deck">' + deckHtml + '</div>' +
      (s.doctors_pending ? '<div class="admin-card" style="background:#fffbeb;border-color:#fde68a;display:flex;align-items:center;justify-content:space-between;padding:16px 20px">' +
        '<div><b style="color:#92400e">⚠️ ' + s.doctors_pending + ' doctor credential verification(s) are awaiting review.</b><p style="margin:4px 0 0 0;font-size:0.85rem;color:#b45309">Verify council numbers and certificates before approving public consultation rights.</p></div>' +
        '<button class="btn-prime" data-act="nav" data-id="doctors" type="button">Review Doctors Now</button></div>' : "") +
      masterBox +
      '<div class="admin-card">' +
      '<div class="admin-card-title"><span>📈 7-Day Platform Traffic & Emergency Activity</span><span class="badge-pill success">Real-time Telemetry</span></div>' +
      trafficHtml +
      '</div>' +
      '<div class="grid-cols-2">' +
      '<div class="admin-card">' +
      '<div class="admin-card-title"><span>📜 Audit Log Events Distribution</span><span class="badge-pill neutral">' + (s.total_audit_logs || 0) + ' Records</span></div>' +
      auditHtml +
      '</div>' +
      '<div class="admin-card">' +
      '<div class="admin-card-title"><span>🛡️ Security Health & Access Vitals</span><span class="badge-pill success">Zero Breaches</span></div>' +
      '<table style="width:100%;line-height:2.2;font-size:0.9rem">' +
      '<tr><td style="color:var(--admin-text-muted)">Currently Active Sessions:</td><td style="text-align:right"><b>' + (s.active_sessions || 0) + ' sessions</b></td></tr>' +
      '<tr><td style="color:var(--admin-text-muted)">Total Audit Trail Entries:</td><td style="text-align:right"><b>' + (s.total_audit_logs || 0) + ' events</b></td></tr>' +
      '<tr><td style="color:var(--admin-text-muted)">Successful Admin Logins (7d):</td><td style="text-align:right;color:#0d6b57"><b>' + (s.successful_logins_7d || 0) + '</b></td></tr>' +
      '<tr><td style="color:var(--admin-text-muted)">Failed Authentication Blocks (7d):</td><td style="text-align:right;color:#ef4444"><b>' + (s.failed_logins_7d || 0) + '</b></td></tr>' +
      '<tr><td style="color:var(--admin-text-muted)">Rate Limiter Status:</td><td style="text-align:right"><span class="badge-pill success">ACTIVE & ENFORCED</span></td></tr>' +
      '</table>' +
      '</div></div>';

    if (me && me.is_master) {
      var kd = $("#key-display");
      try {
        var act = await api("/api/admin/active-invite-key");
        if (act && act.invite_key) {
          kd.innerHTML = '<div style="background:#ffffff;border:1.5px dashed #d97706;padding:10px 16px;border-radius:8px;display:inline-flex;align-items:center;gap:12px">' +
            '<span style="color:#78350f;font-weight:600;font-size:0.85rem">Active Invite Key:</span>' +
            '<code style="font-size:1.15rem;font-weight:700;color:#92400e;background:#fef3c7;padding:3px 8px;border-radius:4px">' + esc(act.invite_key) + '</code>' +
            '<small style="color:#78350f">(Expires: ' + when(act.expires_at) + ')</small></div>';
        } else {
          kd.innerHTML = '<span style="color:#78350f;font-size:0.85rem">No active key. Click "Generate Single-Use Invite Key" above to create one.</span>';
        }
      } catch (e) {}

      var bgk = $("#btn-gen-key");
      if (bgk) {
        bgk.addEventListener("click", async function () {
          this.disabled = true;
          try {
            var res = await api("/api/admin/generate-invite-key", { method: "POST" });
            kd.innerHTML = '<div style="background:#ecfdf5;border:1px solid #10b981;color:#065f46;padding:12px 18px;border-radius:8px;margin-top:8px">' +
              '<b>✅ New Master Admin Invite Key Generated:</b><br>' +
              '<div style="display:flex;align-items:center;gap:10px;margin:8px 0">' +
              '<code style="font-size:1.3rem;font-weight:800;letter-spacing:1px;background:#ffffff;padding:4px 10px;border-radius:6px;border:1px solid #10b981">' + esc(res.invite_key) + '</code>' +
              '</div>' +
              '<small>Share this key with the new admin. It is valid for 1 registration only within 24 hours.</small></div>';
          } catch (x) {
            kd.innerHTML = '<span style="color:#ef4444;font-size:0.85rem">' + why(x) + '</span>';
          } finally {
            this.disabled = false;
          }
        });
      }
    }
  }

  /* ---------- sos emergency alerts ---------- */
  async function sosView() {
    var r = await api("/api/admin/sos-alerts?page=" + page);
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>🚨 Real-Time Emergency SOS Distress Alerts</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">Live telemetry of all citizen SOS alerts, caller phone numbers, precise GPS coordinates, and response dispatch details.</p></div>' +
      '<span class="badge-pill danger">' + r.total + ' Emergency Calls</span></div>' +
      table([
        ["Timestamp", function (x) { return when(x.at); }],
        ["Citizen / Caller", function (x) { return '<b>' + esc(x.user_name || "Citizen") + '</b><br><a href="tel:' + esc(x.user_phone) + '" style="color:#0d6b57;font-weight:600">📞 ' + esc(x.user_phone || "N/A") + '</a>'; }],
        ["GPS Coordinates", function (x) {
          if (!x.lat || !x.lng) return '<span class="badge-pill neutral">Location Unavailable</span>';
          return '<code>' + x.lat.toFixed(5) + ', ' + x.lng.toFixed(5) + '</code><br>' +
            '<a target="_blank" rel="noopener" href="' + esc(x.maps_url) + '" style="color:#2563eb;font-weight:600;font-size:0.82rem">🗺️ Open in Google Maps</a>';
        }],
        ["Dispatch Info & IP", function (x) { return '<span style="font-size:0.85rem">' + esc(x.detail || "SOS Triggered") + '</span><br><code style="font-size:0.75rem;color:#64748b">' + esc(x.ip || "—") + '</code>'; }]
      ], r.items) +
      pager(r.total, 25) +
      '</div>';
  }

  /* ---------- doctors ---------- */
  async function doctorsView() {
    var st = filt.dstatus == null ? "pending" : filt.dstatus;
    var r = await api("/api/admin/doctors?status=" + encodeURIComponent(st) + "&page=" + page);
    cache.doctors = r.items;
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>👨‍⚕️ Medical Practitioners & Health Workers</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">Verify medical registrations against official state/NMC councils prior to enabling public consultations.</p></div>' +
      '<div style="display:flex;align-items:center;gap:8px"><label style="font-size:0.85rem;color:var(--admin-text-muted)">Status Filter: </label>' +
      '<select id="dst" class="auth-input-group" style="padding:6px 12px;border:1px solid var(--admin-border);border-radius:6px;font-size:0.85rem">' +
      opts([["pending", "Pending Verification"], ["verified", "Verified Doctors"], ["rejected", "Rejected"], ["suspended", "Suspended"], ["", "All Records"]], st) +
      '</select></div></div>' +
      table([
        ["Doctor / Practitioner", function (d) { return '<b>' + esc(d.name) + '</b><br><span style="font-size:0.8rem;color:var(--admin-text-muted)">' + esc(d.phone) + '</span>'; }],
        ["Type", function (d) { return '<span class="badge-pill neutral">' + esc(d.practitioner_type) + '</span>'; }],
        ["Council Registration", function (d) { return esc(d.council || "—") + '<br><code>' + esc(d.reg_number) + '</code>'; }],
        ["Qualification", function (d) { return esc(d.qualification || "—") + '<br><small style="color:var(--admin-text-muted)">' + esc(d.specialization) + '</small>'; }],
        ["Facility", function (d) { return esc(d.facility || "—"); }],
        ["Document Proof", function (d) { return d.has_document ? '<a class="btn-outline" style="padding:4px 8px;font-size:0.75rem" href="/api/admin/doctors/' + d.user_id + '/document" target="_blank" rel="noopener">📄 View Document</a>' : '<span class="badge-pill warning">No File</span>'; }],
        ["Status", function (d) {
          var cls = d.status === "verified" ? "success" : d.status === "pending" ? "warning" : "danger";
          return '<span class="badge-pill ' + cls + '">' + esc(d.status) + '</span>';
        }],
        ["Actions", function (d) { return '<button class="btn-prime" style="padding:5px 12px;font-size:0.8rem" data-act="review" data-id="' + d.user_id + '" type="button">Review Decision</button>'; }]
      ], r.items) +
      pager(r.total, 25) +
      '<div id="panel"></div></div>';
  }

  function reviewPanel(id) {
    var d = cache.doctors.filter(function (x) { return x.user_id === id; })[0];
    if (!d) return;
    $("#panel").innerHTML = '<div class="admin-card" style="margin-top:20px;border-color:var(--admin-primary)">' +
      '<h3>Review Medical Credentials · ' + esc(d.name) + '</h3>' +
      '<div class="grid-cols-2" style="margin-bottom:16px">' +
      '<div>' +
      '<p><b>Practitioner Type:</b> ' + esc(d.practitioner_type) + '</p>' +
      '<p><b>Registration Council:</b> ' + esc(d.council || "None") + '</p>' +
      '<p><b>License / Reg Number:</b> <code>' + esc(d.reg_number) + '</code></p>' +
      '</div><div>' +
      '<p><b>Qualification:</b> ' + esc(d.qualification) + '</p>' +
      '<p><b>Facility:</b> ' + esc(d.facility || "Private Practice") + '</p>' +
      '<p><b>Document:</b> ' + (d.has_document ? '<a href="/api/admin/doctors/' + d.user_id + '/document" target="_blank">📄 Open Uploaded Certificate</a>' : 'No document uploaded') + '</p>' +
      '</div></div>' +
      '<label class="auth-input-group"><span>Audit Review Reason / Internal Note (shared on rejection)</span>' +
      '<textarea id="note" style="width:100%;height:80px;border:1px solid var(--admin-border);border-radius:6px;padding:8px" placeholder="Write rationale for verification, rejection or suspension..."></textarea></label>' +
      '<p id="pe" style="color:#ef4444;font-size:0.85rem"></p>' +
      '<div style="display:flex;gap:10px;margin-top:12px">' +
      '<button class="btn-prime" data-act="decide" data-status="verified" data-id="' + id + '" type="button">✔ Approve & Verify Doctor</button>' +
      '<button class="btn-outline" style="color:#ef4444;border-color:#fca5a5" data-act="decide" data-status="rejected" data-id="' + id + '" type="button">✖ Reject</button>' +
      '<button class="btn-outline" data-act="decide" data-status="suspended" data-id="' + id + '" type="button">⚠️ Suspend</button>' +
      '<button class="btn-outline" data-act="cancel" type="button">Cancel</button>' +
      '</div></div>';
    $("#panel").scrollIntoView({ behavior: "smooth" });
  }

  /* ---------- hospitals & locations ---------- */
  async function hospitalsView() {
    var q = filt.hq || "";
    var r = await api("/api/admin/hospitals?q=" + encodeURIComponent(q) + "&page=" + page);
    cache.hospitals = r.items;
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>🏥 Healthcare Facilities & Locations (' + r.total + ')</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">Manage verified PHCs, CHCs, hospitals, pharmacies and ambulances shown to citizens.</p></div>' +
      '<div style="display:flex;gap:8px">' +
      '<button class="btn-prime" type="button" data-act="hnew">➕ Add New Facility</button>' +
      '<button class="btn-outline" type="button" data-act="himport">📂 Import CSV</button>' +
      '</div></div>' +
      '<form id="hf" style="display:flex;gap:10px;margin-bottom:16px">' +
      '<input class="auth-input-group" name="q" placeholder="Search facility name, district, village, or PIN..." value="' + esc(q) + '" style="flex-grow:1;margin:0;padding:8px 12px;border:1px solid var(--admin-border);border-radius:6px">' +
      '<button class="btn-prime" type="submit">Search</button>' +
      '</form>' +
      table([
        ["Facility Name", function (h) { return '<b>' + esc(h.name) + '</b><br><small style="color:var(--admin-text-muted)">' + esc(h.address || h.village || "") + '</small>'; }],
        ["Type", function (h) { return '<span class="badge-pill neutral">' + esc((KINDS.find(function(k){return k[0]===h.kind;}) || [0, h.kind])[1]) + '</span>'; }],
        ["Location", function (h) { return esc([h.village, h.district, h.state].filter(Boolean).join(", ") || "—") + '<br><code>PIN: ' + esc(h.pincode || "—") + '</code>'; }],
        ["Coordinates", function (h) { return h.lat ? '<code>' + h.lat.toFixed(4) + ', ' + h.lng.toFixed(4) + '</code>' : '—'; }],
        ["Phone", function (h) { return esc(h.phone || "—") + (h.emergency_phone ? '<br><small style="color:#ef4444">Emerg: ' + esc(h.emergency_phone) + '</small>' : ''); }],
        ["Verified Status", function (h) { return h.verified ? '<span class="badge-pill success">Verified ' + esc(h.verified_on || "") + '</span>' : '<span class="badge-pill warning">Unverified</span>'; }],
        ["Public", function (h) { return h.is_active ? '<span class="badge-pill success">Active</span>' : '<span class="badge-pill neutral">Hidden</span>'; }],
        ["Actions", function (h) {
          return '<div style="display:flex;gap:6px">' +
            '<button class="btn-outline" style="padding:4px 8px;font-size:0.75rem" data-act="hedit" data-id="' + h.id + '" type="button">Edit</button>' +
            '<button class="btn-prime" style="padding:4px 8px;font-size:0.75rem" data-act="hverify" data-id="' + h.id + '" type="button">Verify</button>' +
            '<button class="btn-outline" style="padding:4px 8px;font-size:0.75rem;color:#ef4444" data-act="hdel" data-id="' + h.id + '" type="button">Delete</button>' +
            '</div>';
        }]
      ], r.items) +
      pager(r.total, 25) +
      '<div id="panel"></div></div>';

    $("#hf").addEventListener("submit", function (e) {
      e.preventDefault();
      filt.hq = this.q.value.trim();
      page = 1;
      go("hospitals", true);
    });
  }

  function hospitalForm(h) {
    var n = !h;
    h = h || { name: "", kind: "phc", address: "", village: "", district: "", state: "", pincode: "", lat: "", lng: "", phone: "", emergency_phone: "", services: "", open_24x7: false, verified: false, is_active: true, notes: "" };
    $("#panel").innerHTML = '<div class="admin-card" style="margin-top:20px;border-color:var(--admin-primary)">' +
      '<h3>' + (n ? "Add New Healthcare Facility" : "Edit Facility · " + esc(h.name)) + '</h3>' +
      '<form id="hfm" data-id="' + (n ? "" : h.id) + '">' +
      '<div class="grid-cols-2">' +
      fld("name", "Facility Name", h.name, "text", 'required minlength="2" maxlength="200"') +
      '<div class="auth-input-group"><label>Facility Type</label><select name="kind" style="width:100%;padding:10px 14px;border:1px solid var(--admin-border);border-radius:8px">' + opts(KINDS, h.kind) + '</select></div>' +
      fld("address", "Address / Landmark", h.address, "text", 'maxlength="300"') +
      fld("village", "Village / Town", h.village, "text", 'maxlength="120"') +
      fld("district", "District", h.district, "text", 'maxlength="120"') +
      fld("state", "State", h.state, "text", 'maxlength="120"') +
      fld("pincode", "PIN Code (6 digits)", h.pincode, "text", 'maxlength="6" pattern="\\d{6}"') +
      fld("phone", "Telephone / Help Desk", h.phone, "text", 'maxlength="40"') +
      fld("emergency_phone", "24x7 Emergency Contact", h.emergency_phone, "text", 'maxlength="40"') +
      fld("lat", "Latitude (e.g. 19.6967)", h.lat, "number", 'step="any" min="6" max="38" required') +
      fld("lng", "Longitude (e.g. 72.7699)", h.lng, "number", 'step="any" min="68" max="98" required') +
      fld("services", "Specialities / Services (ICU, Maternity, Snakebite)", h.services, "text", 'maxlength="400"') +
      '</div>' +
      '<div class="auth-input-group"><label>Internal Audit Notes</label><textarea name="notes" style="width:100%;height:60px;border:1px solid var(--admin-border);border-radius:8px;padding:8px">' + esc(h.notes) + '</textarea></div>' +
      '<div style="display:flex;gap:20px;flex-wrap:wrap;margin:12px 0">' +
      chk("open_24x7", "Open 24 Hours", h.open_24x7) +
      chk("verified", "Mark Verified by Admin Team", h.verified) +
      chk("is_active", "Visible in Public Search", h.is_active) +
      '</div>' +
      '<p class="err" role="alert" style="color:#ef4444"></p>' +
      '<div style="display:flex;gap:10px;margin-top:16px">' +
      '<button class="btn-prime" type="submit">Save Facility</button>' +
      '<button class="btn-outline" data-act="cancel" type="button">Cancel</button>' +
      '</div></form></div>';

    var f = $("#hfm"); f._orig = h;
    f.addEventListener("submit", async function (e) {
      e.preventDefault();
      var er = $(".err", f), id = f.dataset.id, o = f._orig;
      var body = {
        name: f.name.value.trim(), kind: f.kind.value, address: f.address.value.trim(), village: f.village.value.trim(),
        district: f.district.value.trim(), state: f.state.value.trim(), pincode: f.pincode.value.trim(), phone: f.phone.value.trim(),
        emergency_phone: f.emergency_phone.value.trim(), services: f.services.value.trim(), notes: f.notes.value.trim(),
        lat: parseFloat(f.lat.value), lng: parseFloat(f.lng.value), open_24x7: f.open_24x7.checked, is_active: f.is_active.checked
      };
      if (f.verified.checked !== !!o.verified) body.verified = f.verified.checked;
      try {
        await api(id ? "/api/admin/hospitals/" + id : "/api/admin/hospitals", { method: id ? "PATCH" : "POST", body: body });
        flash("Facility successfully saved.", true);
        await hospitalsView();
      } catch (x) { er.textContent = why(x); }
    });
    $("#panel").scrollIntoView({ behavior: "smooth" });
  }

  function importPanel() {
    $("#panel").innerHTML = '<div class="admin-card" style="margin-top:20px;border-color:var(--admin-accent)">' +
      '<h3>Import Healthcare Facilities via CSV</h3>' +
      '<p class="sub">Upload UTF-8 encoded CSV. Headers: <code>name, kind, address, village, district, state, pincode, lat, lng, phone, emergency_phone, services, open_24x7</code></p>' +
      '<form id="imf" style="margin-top:16px">' +
      '<input type="file" name="file" accept=".csv,text/csv" required style="padding:10px;border:1px dashed var(--admin-border);border-radius:8px;width:100%">' +
      '<p class="err" role="alert" style="color:#ef4444"></p>' +
      '<div style="display:flex;gap:10px;margin-top:14px">' +
      '<button class="btn-prime" type="submit">Upload & Import</button>' +
      '<button class="btn-outline" data-act="cancel" type="button">Cancel</button>' +
      '</div></form><div id="imr" style="margin-top:12px"></div></div>';

    $("#imf").addEventListener("submit", async function (e) {
      e.preventDefault();
      var er = $(".err", this), b = $("button[type=submit]", this);
      b.disabled = true; er.textContent = "";
      try {
        var r = await api("/api/admin/hospitals/import", { method: "POST", body: new FormData(this) });
        $("#imr").innerHTML = '<p style="color:#065f46;background:#ecfdf5;padding:10px;border-radius:6px">Added <b>' + r.added + '</b> facilities, <b>' + r.duplicates + '</b> duplicates skipped, <b>' + r.error_count + '</b> errors.</p>';
      } catch (x) { er.textContent = why(x); } finally { b.disabled = false; }
    });
  }

  /* ---------- users & citizens ---------- */
  async function usersView() {
    var q = filt.uq || "";
    var r = await api("/api/admin/users?q=" + encodeURIComponent(q) + "&page=" + page);
    cache.users = r.items;
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>👥 Registered Citizens & Users (' + r.total + ')</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">User directory, role assignments, and active account security statuses.</p></div></div>' +
      table([
        ["Citizen / Name", function (u) { return '<b>' + esc(u.name) + '</b><br><small style="color:var(--admin-text-muted)">' + esc(u.phone || u.email || "") + '</small>'; }],
        ["Role", function (u) { return '<span class="badge-pill ' + (u.role === "admin" ? "warning" : u.role === "doctor" ? "success" : "neutral") + '">' + esc(u.role.toUpperCase()) + '</span>'; }],
        ["Village & Area", function (u) { return esc(u.village || "—") + (u.pincode ? ' (PIN: ' + esc(u.pincode) + ')' : ''); }],
        ["Account Status", function (u) { return u.is_active ? '<span class="badge-pill success">Active</span>' : '<span class="badge-pill danger">Suspended</span>'; }],
        ["Joined Date", function (u) { return when(u.created_at); }],
        ["Actions", function (u) {
          if (u.role === "admin") return '<span class="sub">Admin Protected</span>';
          return '<div style="display:flex;gap:6px">' +
            '<button class="btn-outline" style="padding:4px 8px;font-size:0.75rem" data-act="utoggle" data-id="' + u.id + '" type="button">' + (u.is_active ? 'Suspend' : 'Activate') + '</button>' +
            '<button class="btn-outline" style="padding:4px 8px;font-size:0.75rem;color:#ef4444" data-act="udel" data-id="' + u.id + '" type="button">Delete</button>' +
            '</div>';
        }]
      ], r.items) +
      pager(r.total, 25) +
      '<div id="panel"></div></div>';
  }

  /* ---------- consultations & audit ---------- */
  async function consultsView() {
    var st = filt.cstatus || "";
    var r = await api("/api/admin/consults?status=" + st + "&page=" + page);
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>🩺 Doctor Consultations Oversight</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">Patient consultations, doctor assignments, and emergency symptom escalations.</p></div>' +
      '<select id="cst" style="padding:6px 12px;border:1px solid var(--admin-border);border-radius:6px;font-size:0.85rem">' +
      opts([["", "All Consultations"], ["requested", "Awaiting Doctor"], ["accepted", "Active"], ["completed", "Completed"], ["cancelled", "Cancelled"]], st) +
      '</select></div>' +
      table([
        ["#ID", function (c) { return '<code>#' + c.id + '</code>'; }],
        ["Status", function (c) {
          var cls = c.status === "accepted" || c.status === "completed" ? "success" : c.status === "requested" ? "warning" : "neutral";
          return '<span class="badge-pill ' + cls + '">' + esc(c.status) + '</span>' + (c.urgent ? ' <span class="badge-pill danger">🚨 URGENT</span>' : '');
        }],
        ["Speciality", function (c) { return '<b>' + esc(c.specialization || "General") + '</b>'; }],
        ["Patient", function (c) { return esc(c.patient); }],
        ["Assigned Doctor", function (c) { return esc(c.doctor || "Unassigned"); }],
        ["Requested When", function (c) { return when(c.created_at); }],
        ["Audit", function (c) { return '<button class="btn-outline" style="padding:4px 8px;font-size:0.75rem" data-act="cmsg" data-id="' + c.id + '" type="button">Audit Transcript</button>'; }]
      ], r.items) +
      pager(r.total, 25) +
      '<div id="panel"></div></div>';
  }

  async function auditView() {
    var a = filt.action || "";
    var r = await api("/api/admin/audit?action=" + encodeURIComponent(a) + "&page=" + page);
    $("#v").innerHTML = '<div class="admin-card">' +
      '<div class="admin-card-title"><div><span>📜 Immutable System Audit Trail</span>' +
      '<p class="sub" style="margin:4px 0 0 0;font-weight:normal;color:var(--admin-text-muted)">Cryptographic log of all logins, verification decisions, location edits, and patient safety events.</p></div>' +
      '<div style="display:flex;align-items:center;gap:10px">' +
      '<select id="act" style="padding:6px 12px;border:1px solid var(--admin-border);border-radius:6px;font-size:0.85rem">' +
      opts(ACTIONS.map(function (x) { return [x, x ? x.replace(/_/g, " ").toUpperCase() : "All Recorded Actions"]; }), a) +
      '</select>' +
      '<span class="badge-pill neutral"><b>' + r.total + '</b> Events</span>' +
      '</div></div>' +
      table([
        ["Timestamp", function (x) { return when(x.at); }],
        ["Action Type", function (x) {
          var cls = x.action.indexOf("sos") >= 0 || x.action.indexOf("failed") >= 0 ? "danger" : x.action.indexOf("verified") >= 0 || x.action.indexOf("login") >= 0 ? "success" : "neutral";
          return '<span class="badge-pill ' + cls + '">' + esc(x.action) + '</span>';
        }],
        ["Actor (User ID)", function (x) { return x.actor_id == null ? '<span style="color:var(--admin-text-muted)">System</span>' : '<code>User #' + x.actor_id + '</code>'; }],
        ["Target", function (x) { return esc(x.target_type) + (x.target_id != null ? ' <code>#' + x.target_id + '</code>' : ''); }],
        ["Details & Metadata", function (x) { return esc(x.detail || "—"); }],
        ["Client IP", function (x) { return '<code style="font-size:0.75rem">' + esc(x.ip || "—") + '</code>'; }]
      ], r.items) +
      pager(r.total, 50) +
      '</div>';
  }

  /* ---------- event handlers ---------- */
  root.addEventListener("change", function (e) {
    if (e.target.id === "dst") { filt.dstatus = e.target.value; page = 1; go("doctors", true); }
    if (e.target.id === "cst") { filt.cstatus = e.target.value; page = 1; go("consults", true); }
    if (e.target.id === "act") { filt.action = e.target.value; page = 1; go("audit", true); }
  });

  root.addEventListener("click", async function (e) {
    var b = e.target.closest("[data-act]"); if (!b) return;
    var a = b.dataset.act, id = parseInt(b.dataset.id, 10);
    try {
      if (a === "nav") return go(b.dataset.id);
      if (a === "logout") { try { await api("/api/admin/logout", { method: "POST" }); } catch (x) {} me = null; return loginView(); }
      if (a === "prev" || a === "next") { page += a === "next" ? 1 : -1; return go(view, true); }
      if (a === "review") return reviewPanel(id);
      if (a === "decide") {
        var note = ($("#note").value || "").trim(), st = b.dataset.status;
        if ((st === "rejected" || st === "suspended") && !note) { $("#pe").textContent = "Please write a reason for the practitioner."; return; }
        await api("/api/admin/doctors/" + id + "/review", { method: "POST", body: { status: st, note: note } });
        flash("Medical verification decision saved.", true);
        return doctorsView();
      }
      if (a === "utoggle") {
        var u = cache.users.filter(function (x) { return x.id === id; })[0];
        await api("/api/admin/users/" + id, { method: "PATCH", body: { is_active: !u.is_active } });
        flash(u.is_active ? "Citizen account suspended." : "Citizen account reactivated.", true);
        return usersView();
      }
      if (a === "udel") {
        var d = cache.users.filter(function (x) { return x.id === id; })[0];
        $("#panel").innerHTML = '<div class="admin-card" style="border-color:#ef4444">' +
          '<h3>Confirm Permanent Account Deletion</h3>' +
          '<p>Are you sure you want to permanently delete <b>' + esc(d.name) + '</b>? This removes their record and all consultation links. This action cannot be undone.</p>' +
          '<div style="display:flex;gap:10px">' +
          '<button class="btn-prime" style="background:#ef4444" data-act="udel2" data-id="' + id + '" type="button">Yes, Delete Account</button>' +
          '<button class="btn-outline" data-act="cancel" type="button">Cancel</button>' +
          '</div></div>';
        return;
      }
      if (a === "udel2") {
        await api("/api/admin/users/" + id, { method: "DELETE" });
        flash("Account deleted.", true);
        return usersView();
      }
      if (a === "cancel") { $("#panel").innerHTML = ""; return; }
      if (a === "hnew") return hospitalForm(null);
      if (a === "himport") return importPanel();
      if (a === "hedit") return hospitalForm(cache.hospitals.filter(function (x) { return x.id === id; })[0]);
      if (a === "hverify") {
        await api("/api/admin/hospitals/" + id, { method: "PATCH", body: { verified: true } });
        flash("Facility verified today.", true);
        return hospitalsView();
      }
      if (a === "hdel") {
        var h = cache.hospitals.filter(function (x) { return x.id === id; })[0];
        $("#panel").innerHTML = '<div class="admin-card" style="border-color:#ef4444">' +
          '<h3>Delete Healthcare Facility · ' + esc(h.name) + '</h3>' +
          '<p>Are you sure you want to delete this location? To hide without deleting, edit the facility and untick "Visible in Public Search".</p>' +
          '<div style="display:flex;gap:10px">' +
          '<button class="btn-prime" style="background:#ef4444" data-act="hdel2" data-id="' + id + '" type="button">Yes, Delete Location</button>' +
          '<button class="btn-outline" data-act="cancel" type="button">Cancel</button>' +
          '</div></div>';
        return;
      }
      if (a === "hdel2") {
        await api("/api/admin/hospitals/" + id, { method: "DELETE" });
        flash("Facility removed.", true);
        return hospitalsView();
      }
      if (a === "cmsg") {
        var r = await api("/api/admin/consults/" + id + "/messages");
        $("#panel").innerHTML = '<div class="admin-card" style="margin-top:20px;border-color:var(--admin-primary)">' +
          '<h3>Consultation #' + id + ' Transcript (Audit Logged)</h3>' +
          '<p class="note" style="background:#f8fafc;padding:10px;border-radius:6px;border:1px solid #e2e8f0;font-size:0.85rem"><b>Summary:</b> ' + esc(r.summary) + '</p>' +
          '<div style="display:flex;flex-direction:column;gap:10px;margin-top:12px;max-height:300px;overflow-y:auto">' +
          (r.messages.length ? r.messages.map(function (m) {
            var isP = m.from === "patient";
            return '<div style="padding:10px 14px;border-radius:8px;background:' + (isP ? '#ecfdf5' : '#f1f5f9') + ';border:1px solid ' + (isP ? '#a7f3d0' : '#e2e8f0') + '">' +
              '<div style="display:flex;justify-content:space-between;font-size:0.75rem;color:#64748b;margin-bottom:4px"><b>' + esc(m.from.toUpperCase()) + '</b><span>' + when(m.at) + '</span></div>' +
              '<div style="font-size:0.9rem">' + esc(m.body) + '</div>' +
              '</div>';
          }).join("") : "<p>No transcript messages recorded.</p>") +
          '</div></div>';
        return;
      }
    } catch (x) { fail(x); }
  });

  // Delegated click listener for password visibility toggles (CSP compliant)
  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".admin-pw-toggle, .pw-toggle-btn");
    if (!btn) return;
    e.preventDefault();
    var inp = btn.previousElementSibling;
    if (!inp) inp = btn.parentElement ? btn.parentElement.querySelector("input") : null;
    if (!inp) return;
    var isP = inp.type === "password";
    inp.type = isP ? "text" : "password";
    btn.textContent = isP ? "🙈" : "👁️";
  });

  (async function init() {
    try { me = await api("/api/admin/me"); start(); } catch (x) { loginView(); }
  })();
})();
