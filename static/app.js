(function () {
  "use strict";
  var LANGS = [["en", "English", "en-IN"], ["hi", "हिन्दी", "hi-IN"], ["mr", "मराठी", "mr-IN"]];
  var NAV = [["home", "nav_home"], ["talk", "nav_talk"], ["hospitals", "nav_hospitals"], ["danger", "nav_danger"], ["consult", "nav_consult"]];
  var lang = "en", T = {}, EN = {}, me = null, poll = null, lastLoc = null, afterLogin = "home";
  var turns = [], hospFilter = { radius: 10, type: "all" };
  var app = document.getElementById("app");

  try { var sv = localStorage.getItem("lang"); if (sv && LANGS.some(function (l) { return l[0] === sv; })) lang = sv; } catch (e) {}

  function $(s, r) { return (r || document).querySelector(s); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function t(k) { return T[k] || EN[k] || k; }
  function code() { return LANGS.filter(function (l) { return l[0] === lang; })[0][2]; }
  function fmtDate(s) { try { return new Date(s).toLocaleDateString(code(), { day: "numeric", month: "short", year: "numeric" }); } catch (e) { return s; } }
  function fmtTime(s) { try { return new Date(s + "Z").toLocaleString(code(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch (e) { return s; } }

  var ICON = {
    mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>',
    pin: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s7-6.2 7-11a7 7 0 0 0-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>',
    alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/></svg>',
    doctor: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7M12 14v4M10 16h4"/></svg>',
    badge: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3z"/><path d="M9 12l2 2 4-4"/></svg>'
  };

  /* ---------- helpers ---------- */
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
  function msg(x) {
    if (!x) return t("err_generic");
    var d = x.detail;
    if (typeof d === "string" && d) return d;
    if (Array.isArray(d) && d[0]) return (d[0].loc ? d[0].loc.slice(1).join(".") + ": " : "") + d[0].msg;
    var s = x && x.status;
    if (s === 429) return t("err_wait");
    if (s === 401) return t("err_login");
    if (s === 409) return t("err_exists");
    if (s === 422) return t("err_check");
    if (s === 403) return t("err_forbidden");
    if (s === 413 || s === 415) return t("err_file");
    return t("err_generic");
  }
  function fd(form) { var o = {}; new FormData(form).forEach(function (v, k) { o[k] = v; }); return o; }
  function onSubmit(form, fn) {
    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      var btn = $("button[type=submit]", form), err = $(".err", form);
      if (err) err.textContent = "";
      btn.disabled = true;
      try { await fn(fd(form)); } catch (x) { if (err) err.textContent = msg(x); } finally { btn.disabled = false; }
    });
  }
  function inp(name, label, o) {
    o = o || {};
    var isPw = o.type === "password";
    var inputHtml = '<input name="' + name + '" type="' + (o.type || "text") + '"' + (o.req ? " required" : "") +
      (o.max ? ' maxlength="' + o.max + '"' : "") + (o.auto ? ' autocomplete="' + o.auto + '"' : "") + (o.mode ? ' inputmode="' + o.mode + '"' : "") +
      (o.min != null ? ' min="' + o.min + '" max="' + o.maxv + '"' : "") + (o.pattern ? ' pattern="' + o.pattern + '"' : "") +
      (o.placeholder ? ' placeholder="' + esc(o.placeholder) + '"' : "") + '>';
    if (isPw) {
      inputHtml = '<div class="pw-wrap">' + inputHtml +
        '<button type="button" class="pw-toggle-btn" aria-label="Toggle password visibility" title="Show/Hide Password">👁️</button></div>';
    }
    return '<label class="f"><span>' + esc(label) + '</span>' + inputHtml + '</label>';
  }

  // Delegated click listener for password visibility toggles (CSP compliant)
  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".pw-toggle-btn");
    if (!btn) return;
    e.preventDefault();
    var inp = btn.previousElementSibling;
    if (!inp) inp = btn.parentElement ? btn.parentElement.querySelector("input") : null;
    if (!inp) return;
    var isP = inp.type === "password";
    inp.type = isP ? "text" : "password";
    btn.textContent = isP ? "🙈" : "👁️";
    btn.title = isP ? "Hide Password" : "Show Password";
  });
  function tileHtml(href, ic, title, desc, red) {
    return '<a class="tile' + (red ? " red" : "") + '" href="' + href + '"><span class="ic">' + ICON[ic] + '</span><span><b>' + esc(title) + '</b><small>' + esc(desc) + '</small></span></a>';
  }
  var activeAudio = null;
  function stopPoll() { if (poll) { clearInterval(poll); poll = null; } }
  function stopSpeech() {
    try {
      if (activeAudio) {
        activeAudio.pause();
        activeAudio.currentTime = 0;
        activeAudio = null;
      }
      if ("speechSynthesis" in window) speechSynthesis.cancel();
    } catch (e) {}
  }

  /* ---------- language, header, footer ---------- */
  async function loadLang() {
    var get = async function (l) { var r = await fetch("/static/i18n/" + l + ".json"); return r.json(); };
    if (!Object.keys(EN).length) EN = await get("en");
    T = lang === "en" ? EN : await get(lang);
    document.documentElement.lang = lang;
    document.title = t("app_name");
  }
  function current() { return (location.hash.replace(/^#\/?/, "") || "home").split("/")[0]; }
  function header() {
    var cur = current();
    var links = NAV.map(function (n) { return '<a href="#/' + n[0] + '"' + (cur === n[0] ? ' aria-current="page"' : "") + '>' + esc(t(n[1])) + '</a>'; }).join("");
    var opts = LANGS.map(function (l) { return '<option value="' + l[0] + '"' + (l[0] === lang ? " selected" : "") + '>' + l[1] + '</option>'; }).join("");
    var who = me ? '<a href="#/' + (me.role === "doctor" ? "doctor" : "account") + '">' + esc(me.name) + '</a>' : '<a href="#/login">' + esc(t("login")) + '</a>';
    var adminPill = (me && me.role === "admin") ? '<a class="btn small" style="background:#0F172A;border-color:#38bdf8;color:#38bdf8;margin-right:8px;font-size:0.85rem;padding:0 12px;min-height:36px;text-decoration:none" href="/admin">🛡️ ' + esc(t("admin_portal")) + '</a>' : '';
    document.getElementById("hdr").innerHTML = '<div class="bar"><a class="brand" href="#/home"><svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="10" fill="#0d6b57"/><path d="M17 9h6v8h8v6h-8v8h-6v-8H9v-6h8z" fill="#fff"/></svg><span>' + esc(t("app_name")) + '</span></a>' +
      adminPill +
      '<label class="who"><span class="hidden">' + esc(t("language")) + '</span><select id="langsel" aria-label="' + esc(t("language")) + '">' + opts + '</select></label><span class="who">' + who + '</span>' +
      '<nav class="nav" aria-label="Main">' + links + '</nav></div>';
    $("#langsel").addEventListener("change", async function (e) {
      lang = e.target.value;
      try { localStorage.setItem("lang", lang); } catch (x) {}
      await loadLang(); chrome(); route();
    });
    document.getElementById("skip").textContent = t("skip");
  }
  function chrome() {
    header();
    document.getElementById("sos").innerHTML = '<div><span><strong>' + esc(t("sos_title")) + '</strong> ' + esc(t("sos_text")) + ' <a href="tel:112">112</a> · <a href="tel:108">108</a></span>' +
      '<button class="sos-btn-pulse" id="sos-btn" type="button">🚨 ' + esc(t("sos_btn")) + '</button></div>';
    document.getElementById("sos-btn").addEventListener("click", triggerSos);
    document.getElementById("ftr").innerHTML = '<p>' + esc(t("footer_disclaimer")) + '</p>' +
      '<p class="sub" style="margin-top:8px"><a href="#/terms">📜 ' + esc(t("terms_title")) + '</a> · <a href="/admin">🛡️ ' + esc(t("admin_portal")) + '</a></p>';
    checkTermsConsent();
  }

  function checkTermsConsent() {
    var accepted = localStorage.getItem("terms_accepted_2026");
    var m = document.getElementById("terms-modal");
    if (!m) return;
    if (!accepted && location.hash !== "#/terms") {
      m.classList.remove("hidden");
      m.innerHTML = '<div class="sos-box" style="max-width:540px">' +
        '<h2>🩺 ' + esc(t("app_name")) + '</h2>' +
        '<div class="disclaimer-banner" style="margin:12px 0">' +
        '<b>IMPORTANT MEDICAL DISCLAIMER</b><br>' +
        'AI is here to guide and support you — not to replace a doctor. For serious symptoms, seek advice from a doctor or call 112 / 108.' +
        '</div>' +
        '<p>' + esc(t("terms_popup_text")) + ' <a href="#/terms" id="terms-open-link" style="color:var(--brand);font-weight:bold;text-decoration:underline">' + esc(t("terms_link_label")) + '</a>.</p>' +
        '<div style="display:flex;gap:10px;justify-content:flex-end;margin-top:16px">' +
        '<button class="btn" id="terms-agree-btn" type="button">✔ ' + esc(t("terms_agree")) + '</button>' +
        '</div></div>';
      document.getElementById("terms-agree-btn").addEventListener("click", function () {
        localStorage.setItem("terms_accepted_2026", "true");
        m.classList.add("hidden");
      });
      document.getElementById("terms-open-link").addEventListener("click", function () {
        m.classList.add("hidden");
      });
    } else if (accepted) {
      m.classList.add("hidden");
    }
  }

  function getBestLocation() {
    return new Promise(function (resolve) {
      var cached = null;
      try {
        var s = localStorage.getItem("ss-last-gps");
        if (s) cached = JSON.parse(s);
      } catch (e) {}
      if (!cached && lastLoc && lastLoc[0] && lastLoc[1]) {
        cached = { lat: parseFloat(lastLoc[0]), lng: parseFloat(lastLoc[1]) };
      }

      if (!navigator.geolocation) {
        return resolve(cached || { lat: 19.6967, lng: 72.7699, is_approximate: true });
      }

      var done = false;
      var fallbackTimer = setTimeout(function () {
        if (!done) {
          done = true;
          resolve(cached || { lat: 19.6967, lng: 72.7699, is_approximate: true });
        }
      }, 5000);

      navigator.geolocation.getCurrentPosition(
        function (pos) {
          if (!done) {
            done = true;
            clearTimeout(fallbackTimer);
            var loc = { lat: pos.coords.latitude, lng: pos.coords.longitude, accuracy: pos.coords.accuracy };
            try { localStorage.setItem("ss-last-gps", JSON.stringify(loc)); } catch (e) {}
            resolve(loc);
          }
        },
        function () {
          navigator.geolocation.getCurrentPosition(
            function (p2) {
              if (!done) {
                done = true;
                clearTimeout(fallbackTimer);
                var loc2 = { lat: p2.coords.latitude, lng: p2.coords.longitude, accuracy: p2.coords.accuracy };
                try { localStorage.setItem("ss-last-gps", JSON.stringify(loc2)); } catch (e) {}
                resolve(loc2);
              }
            },
            function () {
              if (!done) {
                done = true;
                clearTimeout(fallbackTimer);
                resolve(cached || { lat: 19.6967, lng: 72.7699, is_approximate: true });
              }
            },
            { enableHighAccuracy: false, timeout: 3000, maximumAge: 60000 }
          );
        },
        { enableHighAccuracy: true, timeout: 4000, maximumAge: 30000 }
      );
    });
  }

  async function triggerSos() {
    var modal = document.getElementById("sos-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    modal.innerHTML = '<div class="sos-box"><div class="sos-header"><h2>🚨 ' + esc(t("sos_modal_title")) + '</h2><button class="btn-close" id="sos-close" aria-label="Close">&times;</button></div>' +
      '<p style="font-size:1.05rem;color:#b91c1c;margin:16px 0"><b>📍 ' + esc(t("sos_locating")) + '</b></p></div>';
    document.getElementById("sos-close").addEventListener("click", closeSosModal);

    var best = await getBestLocation();
    var lat = (best && best.lat) ? best.lat : 19.6967;
    var lng = (best && best.lng) ? best.lng : 72.7699;

    var r = null;
    try {
      r = await api("/api/auth/sos", { method: "POST", body: { lat: lat, lng: lng } });
    } catch (e) {
      var coordsStr = lat.toFixed(5) + ", " + lng.toFixed(5);
      var mapsUrl = "https://maps.google.com/?q=" + coordsStr;
      var dirUrl = "https://www.google.com/maps/dir/?api=1&destination=" + coordsStr;
      var fallbackMsg = "🚨 EMERGENCY SOS ALERT: Medical help needed immediately!\n📍 Live GPS Coordinates: " + coordsStr + "\n🗺️ Google Map: " + mapsUrl + "\n🚗 Direct Route & Navigation: " + dirUrl + "\n⚠️ Call 108 (Ambulance) or 112 (National Emergency Helpline)!";
      r = {
        sos_message: fallbackMsg,
        location: { lat: lat, lng: lng, coordinates: coordsStr, maps_url: mapsUrl, directions_url: dirUrl, is_approximate: !best || best.is_approximate },
        whatsapp_share_url: "https://api.whatsapp.com/send?text=" + encodeURIComponent(fallbackMsg),
        group_sms_url: "sms:?body=" + encodeURIComponent(fallbackMsg),
        government_emergency_services: [
          { name: "112 National Emergency Helpline", number: "112", authority: "Govt of India - Police, Fire & Health Emergency (ERSS)", action: "tel:112" },
          { name: "108 Emergency Medical Response (Ambulance)", number: "108", authority: "Govt 24x7 Free Medical Transport", action: "tel:108" },
          { name: "102 Janani Shishu Ambulance", number: "102", authority: "Govt Free Transport for Pregnant Women & Infants", action: "tel:102" }
        ],
        emergency_contacts: me && me.emergency_contact_phone ? [{ name: me.emergency_contact_name, phone: me.emergency_contact_phone, relation: me.emergency_contact_relation, sms_url: "sms:" + me.emergency_contact_phone + "?body=" + encodeURIComponent(fallbackMsg), whatsapp_url: "https://wa.me/91" + me.emergency_contact_phone.replace(/\D/g, "") + "?text=" + encodeURIComponent(fallbackMsg), call_url: "tel:" + me.emergency_contact_phone }] : [],
        emergency_contact: me ? { name: me.emergency_contact_name, phone: me.emergency_contact_phone } : null
      };
    }

    drawSosModal(r);

    if (navigator.share && r && r.sos_message) {
      try {
        navigator.share({
          title: "🚨 EMERGENCY SOS - Swasthya Saathi",
          text: r.sos_message,
          url: (r.location && (r.location.directions_url || r.location.maps_url)) || window.location.href
        }).catch(function () {});
      } catch (err) {}
    }
  }

  function closeSosModal() {
    var modal = document.getElementById("sos-modal");
    if (modal) modal.classList.add("hidden");
  }

  function fallbackCopyText(text, cb) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); if (cb) cb(); } catch (e) {}
    document.body.removeChild(ta);
  }

  function drawSosModal(data) {
    var modal = document.getElementById("sos-modal");
    if (!modal) return;
    var svcs = data.government_emergency_services || [];
    var contacts = (data.emergency_contacts && data.emergency_contacts.length) ? data.emergency_contacts : (data.emergency_contact && data.emergency_contact.phone ? [data.emergency_contact] : []);
    var hasContacts = contacts.length > 0 && contacts.some(function (c) { return c && c.phone; });

    var sosMsg = data.sos_message || ("🚨 EMERGENCY SOS: Medical help needed immediately! Live map: " + ((data.location && data.location.maps_url) || window.location.href));
    var waUrl = data.whatsapp_share_url || ("https://api.whatsapp.com/send?text=" + encodeURIComponent(sosMsg));
    var smsUrl = data.group_sms_url || ("sms:?body=" + encodeURIComponent(sosMsg));
    var canShare = !!(navigator.share);

    var validContacts = contacts.filter(function(c) { return c && (c.phone || c.raw_phone); });
    var hasDual = !!(data.has_dual_contacts || (validContacts.length >= 2));
    var dualBtnHtml = hasDual ?
      '<button class="sos-quick-btn" id="btn-both-contacts" type="button" style="grid-column:1/-1;background:linear-gradient(135deg,#dc2626,#991b1b);color:#fff;font-size:1.02rem;font-weight:700;padding:12px;border-radius:10px;box-shadow:0 4px 14px rgba(220,38,38,0.4);cursor:pointer;border:none">' +
      '⚡ ' + esc(t("sos_dual_instant")) + '</button>' : '';

    var quickBarHtml = '<div class="sos-quick-bar">' +
      '<h3>⚡ ' + esc(t("sos_instant_title")) + '</h3>' +
      '<div class="sos-quick-grid">' +
      dualBtnHtml +
      (canShare ? '<button class="sos-quick-btn sos-btn-share" id="btn-sos-share" type="button">📲 ' + esc(t("sos_device_share")) + '</button>' : '') +
      '<a class="sos-quick-btn sos-btn-wa" target="_blank" rel="noopener" href="' + esc(waUrl) + '">🟢 WhatsApp</a>' +
      '<a class="sos-quick-btn sos-btn-sms" href="' + esc(smsUrl) + '">💬 ' + esc(t("sos_sms_btn")) + '</a>' +
      '<button class="sos-quick-btn sos-btn-copy" id="btn-sos-copy" type="button">📋 ' + esc(t("sos_copy_btn")) + '</button>' +
      '</div></div>';

    var svcsHtml = svcs.map(function (s) {
      return '<div class="sos-card urgent"><div><b>' + esc(s.name) + '</b><small>' + esc(s.authority || "") + '</small></div>' +
        '<a class="btn danger" href="' + esc(s.action || 'tel:' + s.number) + '">📞 ' + esc(s.number) + '</a></div>';
    }).join("");

    var locHtml = '';
    if (data.location && (data.location.coordinates || data.location.lat)) {
      var coordsStr = data.location.coordinates || (data.location.lat.toFixed(5) + ', ' + data.location.lng.toFixed(5));
      var isApprox = data.location.is_approximate;
      var mapsUrl = data.location.maps_url || ('https://maps.google.com/?q=' + encodeURIComponent(coordsStr));
      var dirUrl = data.location.directions_url || ('https://www.google.com/maps/dir/?api=1&destination=' + encodeURIComponent(coordsStr));
      locHtml = '<div class="sos-card" style="background:#f0f9ff;border:2px solid #38bdf8;margin-bottom:12px">' +
        '<div style="width:100%"><div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">' +
        '<div><b>📍 ' + esc(t("sos_coords_label")) + ':</b> <code style="font-size:1.15em;font-weight:bold;color:#0369a1">' + esc(coordsStr) + '</code> ' +
        (isApprox ? '<span class="badge warn">Approximate</span>' : '<span class="badge ok">Live GPS Active</span>') + '</div>' +
        '<button class="btn ghost small" id="btn-refresh-gps" type="button" style="border-color:#0284c7;color:#0284c7">🔄 ' + esc(t("sos_refresh_gps")) + '</button>' +
        '</div></div>' +
        '<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">' +
        '<a class="btn ghost small" target="_blank" rel="noopener" href="' + esc(mapsUrl) + '">🗺️ ' + esc(t("hosp_map_label")) + '</a>' +
        '<a class="btn small" style="background:#0284c7;border-color:#0284c7;color:#fff;font-weight:bold" target="_blank" rel="noopener" href="' + esc(dirUrl) + '">🚗 ' + esc(t("sos_nav_btn")) + '</a>' +
        '</div></div>';
    }

    var contactsHtml = '';
    if (hasContacts) {
      contactsHtml = contacts.map(function (c, idx) {
        if (!c || (!c.phone && !c.name)) return '';
        var title = c.name || (t("sos_contact1") + ' #' + (idx + 1));
        return '<div class="sos-card"><div><b>👤 ' + esc(title) + '</b>' +
          '<small>' + esc(c.phone) + (c.relation ? ' (' + esc(c.relation) + ')' : '') + '</small></div>' +
          '<div class="sos-actions">' +
          (c.sms_url ? '<a class="btn" href="' + esc(c.sms_url) + '">💬 ' + esc(t("sos_send_sms")) + '</a>' : '') +
          (c.whatsapp_url ? '<a class="btn" style="background:#25D366;border-color:#25D366;color:#fff" target="_blank" rel="noopener" href="' + esc(c.whatsapp_url) + '">🟢 ' + esc(t("sos_send_wa")) + '</a>' : '') +
          (c.call_url ? '<a class="btn ghost" href="' + esc(c.call_url) + '">📞 ' + esc(t("hosp_call")) + '</a>' : '') +
          '</div></div>';
      }).join("");

      contactsHtml += '<div class="sos-card urgent" style="margin-top:10px"><div><b>📢 ' + esc(t("sos_broadcast_title")) + '</b>' +
        '<small>' + esc(t("sos_share_wa")) + '</small></div>' +
        '<div class="sos-actions">' +
        '<a class="btn" style="background:#128C7E;border-color:#128C7E;color:#fff;font-weight:bold" target="_blank" rel="noopener" href="' + esc(data.whatsapp_share_url || ('https://api.whatsapp.com/send?text=' + encodeURIComponent(data.sos_message || ''))) + '">📲 ' + esc(t("sos_share_wa")) + '</a>' +
        (data.group_sms_url ? '<a class="btn" href="' + esc(data.group_sms_url) + '">💬 ' + esc(t("sos_sms_all")) + '</a>' : '') +
        '</div></div>';
    } else {
      contactsHtml = '<div class="sos-card"><p>' + esc(t("sos_no_contact")) + '</p>' +
        '<div class="sos-actions" style="margin-bottom:8px">' +
        (data.sos_message ? '<a class="btn" style="background:#25D366;border-color:#25D366;color:#fff" target="_blank" rel="noopener" href="https://api.whatsapp.com/send?text=' + encodeURIComponent(data.sos_message) + '">🟢 ' + esc(t("sos_share_wa")) + '</a>' : '') +
        '</div>' +
        (me ? '<form id="sos-ecf" class="card form" style="width:100%;margin-top:8px">' +
        '<b>' + esc(t("sos_contact1")) + '</b>' +
        '<input class="field" name="name" placeholder="' + esc(t("f_contact_name")) + '">' +
        '<input class="field" name="phone" required placeholder="' + esc(t("f_contact_phone")) + '" type="tel" pattern="[6-9][0-9]{9}" minlength="10" maxlength="10" inputmode="numeric">' +
        '<input class="field" name="relation" placeholder="' + esc(t("f_contact_rel")) + '">' +
        '<b style="margin-top:8px">' + esc(t("sos_contact2")) + '</b>' +
        '<input class="field" name="emergency_contact2_name" placeholder="' + esc(t("f_contact_name")) + '">' +
        '<input class="field" name="emergency_contact2_phone" placeholder="' + esc(t("f_contact_phone")) + '" type="tel" pattern="[6-9][0-9]{9}" minlength="10" maxlength="10" inputmode="numeric">' +
        '<input class="field" name="emergency_contact2_relation" placeholder="' + esc(t("f_contact_rel")) + '">' +
        '<button class="btn" type="submit">' + esc(t("sos_save_contact")) + '</button></form>' :
        '<a class="btn ghost" href="#/login">' + esc(t("login")) + '</a>') + '</div>';
    }

    modal.innerHTML = '<div class="sos-box"><div class="sos-header"><h2>🚨 ' + esc(t("sos_modal_title")) + '</h2><button class="btn-close" id="sos-close" aria-label="Close">&times;</button></div>' +
      '<p class="meta sub">' + esc(t("sos_dispatch_info")) + '</p>' +
      quickBarHtml +
      locHtml +
      '<h3>' + esc(t("hosp_ambulance")) + ' (Govt of India)</h3><div class="sos-grid">' + svcsHtml + '</div>' +
      '<h3>' + esc(t("sos_contact_title")) + '</h3><div class="sos-grid">' + contactsHtml + '</div>' +
      '</div>';

    document.getElementById("sos-close").addEventListener("click", closeSosModal);

    var bothBtn = document.getElementById("btn-both-contacts");
    if (bothBtn && hasDual) {
      bothBtn.addEventListener("click", function () {
        bothBtn.innerHTML = "✅ Dispatching to Contact 1 & Contact 2...";
        bothBtn.style.background = "#059669";

        if (data.group_sms_url) {
          window.location.href = data.group_sms_url;
        }

        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(sosMsg);
        }

        var c1 = validContacts[0], c2 = validContacts[1];
        if (c1 && c1.whatsapp_url) {
          window.open(c1.whatsapp_url, "_blank", "noopener");
        }
        if (c2 && c2.whatsapp_url) {
          setTimeout(function () {
            window.open(c2.whatsapp_url, "_blank", "noopener");
          }, 600);
        }

        setTimeout(function () {
          bothBtn.innerHTML = "✅ " + esc(t("sos_sent_alert") || "Dispatched Successfully");
        }, 1500);
      });
    }

    var shareBtn = document.getElementById("btn-sos-share");
    if (shareBtn && navigator.share) {
      shareBtn.addEventListener("click", function () {
        navigator.share({
          title: "🚨 EMERGENCY SOS - Swasthya Saathi",
          text: sosMsg,
          url: (data.location && data.location.maps_url) || window.location.href
        }).catch(function () {});
      });
    }

    var copyBtn = document.getElementById("btn-sos-copy");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        var orig = copyBtn.innerHTML;
        var doFeedback = function () {
          copyBtn.innerHTML = "✅ " + esc(t("sos_copied"));
          copyBtn.style.background = "#059669";
          setTimeout(function () {
            copyBtn.innerHTML = orig;
            copyBtn.style.background = "";
          }, 2500);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(sosMsg).then(doFeedback).catch(function () {
            fallbackCopyText(sosMsg, doFeedback);
          });
        } else {
          fallbackCopyText(sosMsg, doFeedback);
        }
      });
    }

    var refreshGpsBtn = document.getElementById("btn-refresh-gps");
    if (refreshGpsBtn) {
      refreshGpsBtn.addEventListener("click", function () {
        refreshGpsBtn.disabled = true;
        refreshGpsBtn.textContent = "⏳ " + t("loading");
        if (navigator.geolocation) {
          navigator.geolocation.getCurrentPosition(
            async function (pos) {
              var loc = { lat: pos.coords.latitude, lng: pos.coords.longitude };
              try { localStorage.setItem("ss-last-gps", JSON.stringify(loc)); } catch (e) {}
              var r = await api("/api/auth/sos", { method: "POST", body: loc });
              drawSosModal(r);
            },
            function () {
              refreshGpsBtn.disabled = false;
              refreshGpsBtn.textContent = "🔄 " + t("sos_refresh_gps");
              alert("Could not update GPS. Please check browser location permissions.");
            },
            { enableHighAccuracy: true, timeout: 8000, maximumAge: 0 }
          );
        } else {
          refreshGpsBtn.disabled = false;
          refreshGpsBtn.textContent = "🔄 " + t("sos_refresh_gps");
        }
      });
    }

    document.getElementById("sos-close").addEventListener("click", closeSosModal);
    var ecf = document.getElementById("sos-ecf");
    if (ecf) {
      onSubmit(ecf, async function (o) {
        var updated = await api("/api/auth/emergency-contact", { method: "PATCH", body: {
          name: o.name || "",
          phone: o.phone || "",
          relation: o.relation || "",
          emergency_contact2_name: o.emergency_contact2_name || "",
          emergency_contact2_phone: o.emergency_contact2_phone || "",
          emergency_contact2_relation: o.emergency_contact2_relation || ""
        } });
        me = updated;
        triggerSos();
      });
    }
  }

  /* ---------- pages ---------- */
  function home() {
    app.innerHTML = '<section class="wrap hero"><h1>' + esc(t("home_title")) + '</h1><p>' + esc(t("home_sub")) + '</p></section><section class="wrap tiles">' +
      tileHtml("#/talk", "mic", t("tile_talk"), t("tile_talk_d")) + tileHtml("#/hospitals", "pin", t("tile_hosp"), t("tile_hosp_d")) +
      tileHtml("#/danger", "alert", t("tile_danger"), t("tile_danger_d"), true) + tileHtml("#/consult", "doctor", t("tile_consult"), t("tile_consult_d")) + '</section>' +
      '<section class="wrap"><div class="strip"><span><b>' + esc(t("strip_title")) + '</b><br>' + esc(t("strip_text")) + '</span><a class="btn ghost" href="#/doctor-register">' + esc(t("tile_doctor")) + '</a></div></section>';
  }

  /* --- talk to AI --- */
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var STARTERS = {
    en: ["I have fever and body ache", "My child has loose motions", "How do I make ORS?", "I was bitten by a dog", "Care during pregnancy"],
    hi: ["मुझे बुखार और बदन दर्द है", "मेरे बच्चे को दस्त हो रहे हैं", "ORS कैसे बनाते हैं?", "मुझे कुत्ते ने काटा है", "गर्भावस्था में देखभाल"],
    mr: ["मला ताप आणि अंगदुखी आहे", "माझ्या मुलाला जुलाब होत आहेत", "ORS कसे बनवतात?", "मला कुत्रा चावला आहे", "गर्भारपणात काळजी"]
  };

  var serverVoices = [];
  var elevenEnabled = false;

  async function loadVoicePacks() {
    try {
      var r = await fetch("/api/voices", { headers: { "x-requested-with": "fetch" } });
      if (r.ok) {
        var data = await r.json();
        elevenEnabled = !!data.elevenlabs_configured;
        serverVoices = data.voices || [];
      }
    } catch (e) {}
  }

  function allVoices() { try { return "speechSynthesis" in window ? speechSynthesis.getVoices() : []; } catch (e) { return []; } }
  function langVoices() { return allVoices().filter(function (v) { return v.lang && v.lang.toLowerCase().replace("_", "-").indexOf(lang) === 0; }); }

  var ttsToken = 0;
  async function speak(text, force) {
    var spk = $("#spk");
    if (!force && spk && !spk.checked) return;
    stopSpeech();

    var myToken = ++ttsToken;
    var sel = $("#voice");
    var chosen = (sel && sel.value) ? sel.value : (localStorage.getItem("voice-" + lang) || "");
    if (!chosen && serverVoices.length && elevenEnabled) chosen = "eleven:" + serverVoices[0].id;

    // 1. High-fidelity Neural AI Voice Pack via ElevenLabs
    if (chosen && chosen.indexOf("eleven:") === 0) {
      var voiceId = chosen.replace("eleven:", "");
      var vItem = serverVoices.filter(function (x) { return x.id === voiceId; })[0];
      var vTitle = vItem ? vItem.name : "Neural Voice";
      var note = $("#vnote");
      if (note) note.textContent = "⏳ Generating " + vTitle + " voice...";

      try {
        var res = await fetch("/api/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-requested-with": "fetch" },
          body: JSON.stringify({ text: text, voice_id: voiceId, lang: lang })
        });

        if (myToken !== ttsToken) return;

        if (res.ok) {
          var blob = await res.blob();
          var audioUrl = URL.createObjectURL(blob);
          if (activeAudio) { activeAudio.pause(); activeAudio = null; }
          activeAudio = new Audio(audioUrl);
          activeAudio.onended = function () { activeAudio = null; };
          activeAudio.onerror = function () { activeAudio = null; fallbackSpeak(text); };
          await activeAudio.play();
          if (note) note.textContent = "✨ Speaking: " + vTitle + " (ElevenLabs Studio HD)";
          return;
        } else {
          if (note) {
            if (res.status === 503) {
              note.textContent = "⚠️ ElevenLabs key missing in Render (using device " + vTitle + ")";
            } else {
              note.textContent = "⚠️ Voice API returned " + res.status + " (using device " + vTitle + ")";
            }
          }
        }
      } catch (e) {
        if (note) note.textContent = "⚠️ Audio playback error (using device " + vTitle + ")";
      }
    }

    if (myToken !== ttsToken) return;
    // 2. Fallback to client browser synthesis with distinct pitch & speed per persona
    fallbackSpeak(text);
  }

  function fallbackSpeak(text) {
    if (!("speechSynthesis" in window)) return;
    try {
      speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(String(text).replace(/[*_#`>~|]/g, "").replace(/\s*\n+\s*/g, ". "));
      var sel = $("#voice"), v = null, all = allVoices();
      var chosenVal = (sel && sel.value) ? sel.value : (localStorage.getItem("voice-" + lang) || "");
      var baseRate = parseFloat(($("#rate") || {}).value) || 0.95;
      var pitch = 1.0;
      var rateMultiplier = 1.0;
      var personaName = "";

      if (chosenVal && chosenVal.indexOf("eleven:") === 0) {
        var vid = chosenVal.replace("eleven:", "");
        var vItem = serverVoices.filter(function (x) { return x.id === vid; })[0];
        personaName = vItem ? vItem.name : "AI Doctor";
        var isFemale = (vid === "EXAVITQu4vr4xnSDxMaL" || vid === "Xb7hH8MSUJpSbSDYk0k2" || vid === "cgSgspJ2msm6clMCkdW9");
        var femaleVoices = all.filter(function (x) { return /female|zira|samantha|karen|victoria|moira|tessa|veena|catherine|susan/i.test(x.name); });
        var maleVoices = all.filter(function (x) { return /male|david|george|mark|alex|daniel|fred|rishi|ravi/i.test(x.name); });

        if (isFemale && femaleVoices.length) {
          v = femaleVoices[vid === "Xb7hH8MSUJpSbSDYk0k2" && femaleVoices.length > 1 ? 1 : 0];
        } else if (!isFemale && maleVoices.length) {
          v = maleVoices[vid === "JBFqnCBsd6RMkjVDRZzb" && maleVoices.length > 1 ? 1 : 0];
        }

        // Distinct pitch and speed per persona
        if (vid === "EXAVITQu4vr4xnSDxMaL") { pitch = 1.15; rateMultiplier = 1.0; } // Dr. Sarah
        else if (vid === "N2lVS1w4EtoT3dr4eOWO") { pitch = 0.82; rateMultiplier = 0.92; } // Dr. Brian
        else if (vid === "Xb7hH8MSUJpSbSDYk0k2") { pitch = 1.30; rateMultiplier = 1.05; } // Alice
        else if (vid === "JBFqnCBsd6RMkjVDRZzb") { pitch = 0.72; rateMultiplier = 0.88; } // Dr. George
        else if (vid === "cgSgspJ2msm6clMCkdW9") { pitch = 1.05; rateMultiplier = 1.02; } // Dr. Jessica
      } else if (chosenVal) {
        v = all.filter(function (x) { return x.name === chosenVal; })[0];
      }

      if (!v) v = langVoices()[0] || all[0];
      if (v) {
        u.voice = v;
        u.lang = v.lang || code();
      } else {
        u.lang = code();
      }
      u.pitch = pitch;
      u.rate = Math.max(0.6, Math.min(1.4, baseRate * rateMultiplier));
      speechSynthesis.speak(u);
      var note = $("#vnote");
      if (note && personaName) {
        note.textContent = "🎙️ Speaking: " + personaName + " (Device voice: " + (v ? v.name.split(" - ")[0] : "Default") + ")";
      }
    } catch (e) {}
  }

  function fillVoices() {
    var sel = $("#voice"); if (!sel) return;
    var saved = ""; try { saved = localStorage.getItem("voice-" + lang) || ""; } catch (e) {}
    var optHtml = "";

    // A. Studio ElevenLabs Neural Voices
    if (serverVoices.length && elevenEnabled) {
      optHtml += '<optgroup label="🌟 ElevenLabs Studio AI Voice Packs">';
      serverVoices.forEach(function (v) {
        var val = "eleven:" + v.id;
        optHtml += '<option value="' + esc(val) + '">' + esc(v.title) + '</option>';
      });
      optHtml += '</optgroup>';
    } else if (serverVoices.length && !elevenEnabled) {
      optHtml += '<optgroup label="⚠️ ElevenLabs (Requires ELEVENLABS_API_KEY in Render)">';
      serverVoices.forEach(function (v) {
        var val = "eleven:" + v.id;
        optHtml += '<option value="' + esc(val) + '">' + esc(v.name) + ' [Requires ELEVENLABS_API_KEY on Render]</option>';
      });
      optHtml += '</optgroup>';
    }

    // B. Browser local voices
    var list = langVoices(); if (!list.length) list = allVoices();
    if (list.length) {
      optHtml += '<optgroup label="🎙️ Device / Browser Voices">';
      list.forEach(function (v) {
        optHtml += '<option value="' + esc(v.name) + '">' + esc(v.name) + ' (' + esc(v.lang) + ')</option>';
      });
      optHtml += '</optgroup>';
    }

    sel.innerHTML = optHtml;
    if (saved) {
      sel.value = saved;
    }
    if (!sel.value && serverVoices.length && elevenEnabled) {
      sel.value = "eleven:" + serverVoices[0].id;
    } else if (!sel.value && list.length) {
      sel.value = list[0].name;
    }
    var note = $("#vnote");
    if (note) {
      note.textContent = elevenEnabled ? "✨ Studio AI Voice Active" : "⚠️ Device fallback active (add ELEVENLABS_API_KEY in Render)";
    }
  }

  function talk() {
    var listening = false, rec = null, heard = false, busy = false;
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("talk_title")) + '</h1><p class="sub">' + esc(t("talk_disclaimer")) + '</p>' +
      '<div class="chat" id="log" aria-live="polite"></div><div class="starters" id="starters"></div>' +
      '<div class="composer"><button class="mic' + (SR ? "" : " hidden") + '" id="mic" type="button" aria-pressed="false" aria-label="' + esc(t("talk_mic")) + '">' + ICON.mic + '</button>' +
      '<input class="field" id="q" type="text" autocomplete="off" maxlength="1000" placeholder="' + esc(t("talk_ph")) + '" aria-label="' + esc(t("talk_ph")) + '">' +
      '<button class="btn" id="go" type="button">' + esc(t("talk_send")) + '</button></div><p class="status" id="st">' + esc(SR ? t("talk_hint") : t("talk_nomic")) + '</p>' +
      '<label class="chk"><input type="checkbox" id="spk" checked> ' + esc(t("talk_speak")) + '</label>' +
      '<details class="vset"><summary>' + esc(t("talk_voice_settings")) + '</summary><div class="vgrid"><label for="voice">' + esc(t("talk_voice")) + '</label><select id="voice" class="field"></select>' +
      '<label for="rate">' + esc(t("talk_speed")) + '</label><input id="rate" type="range" min="0.6" max="1.4" step="0.05" value="0.95"><span></span><div><button class="chip" id="vtest" type="button">' + esc(t("talk_sample")) + '</button> <span class="status" id="vnote"></span></div></div></details></section>';
    var log = $("#log"), q = $("#q"), st = $("#st"), mic = $("#mic"), go = $("#go");
    function add(cls, text) { var d = document.createElement("div"); d.className = cls; d.textContent = text; log.appendChild(d); log.scrollTop = log.scrollHeight; return d; }
    add("msg ai", t("talk_hello"));
    turns.forEach(function (x) { add("msg " + (x.role === "user" ? "me" : "ai"), x.content); });
    $("#starters").innerHTML = STARTERS[lang].map(function (s) { return '<button class="chip" type="button">' + esc(s) + '</button>'; }).join("");
    $("#starters").addEventListener("click", function (e) { if (e.target.classList.contains("chip")) { q.value = e.target.textContent; send(); } });
    try { var r = localStorage.getItem("rate"); if (r) $("#rate").value = r; } catch (e) {}
    if (!serverVoices.length) {
      loadVoicePacks().then(fillVoices);
    } else {
      fillVoices();
    }
    if ("speechSynthesis" in window) speechSynthesis.onvoiceschanged = fillVoices;
    $("#voice").addEventListener("change", function () {
      try { localStorage.setItem("voice-" + lang, this.value); } catch (e) {}
      var note = $("#vnote");
      var text = this.options[this.selectedIndex] ? this.options[this.selectedIndex].text : this.value;
      if (note) note.textContent = "🎙️ Selected: " + text;
      speak(t("talk_hello"), true);
    });
    $("#rate").addEventListener("change", function () { try { localStorage.setItem("rate", this.value); } catch (e) {} });
    $("#vtest").addEventListener("click", function () { speak(t("talk_hello"), true); });

    async function send() {
      var text = q.value.trim(); if (!text || busy) return;
      stopSpeech(); q.value = ""; heard = false; busy = true; go.disabled = true; mic.disabled = true;
      add("msg me", text); turns.push({ role: "user", content: text });
      var bubble = add("msg ai", t("talk_thinking")); st.textContent = "";
      try {
        var r = await api("/api/chat", { method: "POST", body: { messages: turns.slice(-12), lang: lang } });
        if (r.emergency && r.emergency_text) { var f = document.createElement("div"); f.className = "flag"; f.textContent = r.emergency_text; log.insertBefore(f, bubble); }
        bubble.textContent = r.reply; turns.push({ role: "assistant", content: r.reply }); speak(r.reply);
      } catch (x) {
        turns.pop(); bubble.textContent = msg(x);
      } finally { busy = false; go.disabled = false; mic.disabled = false; st.textContent = SR ? t("talk_hint") : t("talk_nomic"); log.scrollTop = log.scrollHeight; }
    }
    go.addEventListener("click", send);
    q.addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); send(); } });

    if (SR) mic.addEventListener("click", function () {
      stopSpeech();
      if (listening && rec) { rec.stop(); return; }
      rec = new SR(); rec.lang = code(); rec.interimResults = true; rec.continuous = false; heard = false;
      rec.onstart = function () { listening = true; mic.setAttribute("aria-pressed", "true"); st.textContent = t("talk_listening"); };
      rec.onresult = function (e) { var s = ""; for (var i = 0; i < e.results.length; i++) s += e.results[i][0].transcript; q.value = s; heard = true; };
      rec.onerror = function (e) { st.textContent = e.error === "not-allowed" || e.error === "service-not-allowed" ? t("talk_denied") : (e.error === "no-speech" ? t("talk_nospeech") : t("talk_micerr")); heard = false; };
      rec.onend = function () { listening = false; mic.setAttribute("aria-pressed", "false"); if (heard && q.value.trim()) send(); };
      try { rec.start(); } catch (x) { st.textContent = t("talk_micerr"); }
    });
  }

  /* --- hospitals --- */
  var mapInstance = null, markersLayer = null, userMarker = null;
  function hospitals() {
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("hosp_title")) + '</h1><p class="sub">' + esc(t("hosp_sub")) + '</p>' +
      '<article class="hosp emergency"><h3>' + esc(t("hosp_ambulance")) + '</h3><p class="meta">' + esc(t("hosp_ambulance_d")) + '</p><div class="acts"><a class="btn danger" href="tel:108">' + esc(t("hosp_call")) + ' 108</a><a class="btn danger" href="tel:112">' + esc(t("hosp_call")) + ' 112</a></div></article>' +
      '<div class="finder"><button class="btn" id="loc" type="button">' + ICON.pin + ' ' + esc(t("hosp_use_loc")) + '</button>' +
      '<form class="row" id="sf"><input class="field" name="q" required minlength="3" maxlength="100" placeholder="' + esc(t("hosp_search_ph")) + '" aria-label="' + esc(t("hosp_search_ph")) + '"><button class="btn ghost" type="submit">' + esc(t("hosp_search")) + '</button></form>' +
      '<div class="opts"><label>' + esc(t("hosp_radius")) + ' <select id="rad">' + [5, 10, 25, 50].map(function (n) { return '<option value="' + n + '"' + (n === hospFilter.radius ? " selected" : "") + '>' + n + ' ' + esc(t("hosp_km")) + '</option>'; }).join("") + '</select></label>' +
      '<label>' + esc(t("hosp_type")) + ' <select id="typ">' + ["all", "hospital", "clinic", "pharmacy"].map(function (n) { return '<option value="' + n + '"' + (n === hospFilter.type ? " selected" : "") + '>' + esc(t("type_" + n)) + '</option>'; }).join("") + '</select></label></div>' +
      '<p class="status" id="hst" aria-live="polite"></p></div>' +
      '<div id="map" role="region" aria-label="Hospitals map"></div>' +
      '<div class="list" id="res"></div></section>';
    var st = $("#hst"), res = $("#res");

    function renderMap(lat, lng, items) {
      if (typeof L === "undefined") return;
      var el = document.getElementById("map");
      if (!el) return;
      if (mapInstance) {
        try { mapInstance.remove(); } catch (e) {}
        mapInstance = null;
      }
      try {
        delete L.Icon.Default.prototype._getIconUrl;
        L.Icon.Default.mergeOptions({
          iconRetinaUrl: '/static/leaflet/images/marker-icon-2x.png',
          iconUrl: '/static/leaflet/images/marker-icon.png',
          shadowUrl: '/static/leaflet/images/marker-shadow.png'
        });
      } catch (e) {}

      mapInstance = L.map(el).setView([lat, lng], hospFilter.radius > 20 ? 10 : (hospFilter.radius > 10 ? 11 : 12));
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        subdomains: ["a", "b", "c"],
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
      }).addTo(mapInstance);
      markersLayer = L.layerGroup().addTo(mapInstance);

      if (markersLayer) markersLayer.clearLayers();
      if (userMarker) { mapInstance.removeLayer(userMarker); userMarker = null; }

      userMarker = L.circleMarker([lat, lng], {
        radius: 8,
        fillColor: "#0D6B57",
        color: "#FFFFFF",
        weight: 2,
        opacity: 1,
        fillOpacity: 0.95
      }).addTo(mapInstance).bindPopup("<b>" + esc(t("hosp_use_loc")) + "</b>");

      (items || []).forEach(function (p) {
        if (!p.lat || !p.lng) return;
        var m = L.marker([p.lat, p.lng]).addTo(markersLayer);
        var phone = String(p.phone || "").split(/[;,]/)[0].replace(/[^\d+\-\s]/g, "").trim();
        var pop = '<b>' + esc(p.name || t("hosp_unnamed")) + '</b><br>' +
          '<small>' + esc(t("type_" + p.group)) + ' · ' + esc(p.distance_km) + ' ' + esc(t("hosp_km")) + '</small><br>' +
          (phone ? '<a href="tel:' + esc(phone) + '">📞 ' + esc(phone) + '</a><br>' : '') +
          '<a target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=' + esc(p.lat) + ',' + esc(p.lng) + '">🗺️ ' + esc(t("hosp_directions")) + '</a>';
        m.bindPopup(pop);
      });
      setTimeout(function () { if (mapInstance) mapInstance.invalidateSize(); }, 200);
    }

    async function load(lat, lng) {
      lastLoc = [lat, lng]; st.textContent = t("loading"); res.innerHTML = "";
      try {
        var r = await api("/api/hospitals/nearby?lat=" + lat + "&lng=" + lng + "&radius_km=" + hospFilter.radius + "&type=" + hospFilter.type);
        st.textContent = r.osm_error ? t("hosp_osm_err") : "";
        res.innerHTML = r.items.length ? r.items.map(card).join("") : '<p>' + esc(t("hosp_none")) + '</p>';
        renderMap(parseFloat(lat), parseFloat(lng), r.items);
      } catch (x) { st.textContent = msg(x); }
    }
    function card(p) {
      var phone = String(p.phone || "").split(/[;,]/)[0].replace(/[^\d+\-\s]/g, "").trim();
      var badge = p.verified ? '<span class="badge ok">' + esc(t("hosp_verified")) + ' ' + esc(fmtDate(p.verified_on)) + '</span>' :
        '<span class="badge warn">' + esc(p.source === "osm" ? t("hosp_unverified") : t("hosp_listed")) + '</span>';
      var name = p.name || (t("hosp_unnamed") + " (" + t("type_" + p.group) + ")");
      return '<article class="hosp"><h3>' + esc(name) + '</h3><p class="meta">' + esc(t("type_" + p.group)) + ' · ' + esc(p.distance_km) + ' ' + esc(t("hosp_km")) + '</p>' +
        (p.address ? '<p>' + esc(p.address) + '</p>' : "") + (p.services ? '<p class="meta">' + esc(p.services) + '</p>' : "") +
        '<p>' + badge + (p.open_24x7 ? '<span class="badge ok">' + esc(t("hosp_open24")) + '</span>' : "") + '</p>' +
        '<div class="acts">' + (phone ? '<a class="btn" href="tel:' + esc(phone) + '">' + esc(t("hosp_call")) + ' ' + esc(phone) + '</a>' : "") +
        '<a class="btn ghost" target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=' + esc(p.lat) + ',' + esc(p.lng) + '">' + esc(t("hosp_directions")) + '</a></div></article>';
    }
    $("#loc").addEventListener("click", function () {
      if (!navigator.geolocation) { st.textContent = t("hosp_denied"); return; }
      st.textContent = t("hosp_locating");
      navigator.geolocation.getCurrentPosition(function (p) { load(p.coords.latitude.toFixed(5), p.coords.longitude.toFixed(5)); }, function () { st.textContent = t("hosp_denied"); }, { timeout: 15000, maximumAge: 60000 });
    });
    onSubmit($("#sf"), async function (o) {
      st.textContent = t("loading");
      var g = await api("/api/hospitals/search?q=" + encodeURIComponent(o.q));
      await load(g.lat.toFixed(5), g.lng.toFixed(5));
    });
    $("#rad").addEventListener("change", function () { hospFilter.radius = +this.value; if (lastLoc) load(lastLoc[0], lastLoc[1]); });
    $("#typ").addEventListener("change", function () { hospFilter.type = this.value; if (lastLoc) load(lastLoc[0], lastLoc[1]); });
    if (lastLoc) {
      load(lastLoc[0], lastLoc[1]);
    } else {
      // Default to regional center where demo hospitals are located
      load("19.6967", "72.7699");
    }
  }

  /* --- danger signs --- */
  async function danger() {
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("danger_title")) + '</h1><p class="sub">' + esc(t("danger_sub")) + '</p><div class="acc" id="acc">' + esc(t("loading")) + '</div>' +
      '<div class="strip"><span>' + esc(t("danger_find")) + '</span><a class="btn" href="#/hospitals">' + esc(t("tile_hosp")) + '</a></div></section>';
    try {
      var r = await api("/api/content/dangers?lang=" + lang);
      var li = function (a) { return a.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join(""); };
      $("#acc").innerHTML = r.items.map(function (c) {
        return '<details><summary>' + esc(c.title) + '</summary><div class="s"><h4>' + esc(t("danger_signs")) + '</h4><ul>' + li(c.signs) + '</ul></div>' +
          '<div class="d"><h4>' + esc(t("danger_do")) + '</h4><ul>' + li(c.do) + '</ul></div><div class="n"><h4>' + esc(t("danger_dont")) + '</h4><ul>' + li(c.dont) + '</ul></div></details>';
      }).join("");
    } catch (x) { $("#acc").textContent = msg(x); }
  }

  /* --- consultation --- */
  var SPECS = ["", "General physician", "Paediatrics (children)", "Gynaecology (women and pregnancy)", "Skin", "Eye", "Mental health", "Other"];
  function needLogin(title) {
    afterLogin = "consult";
    app.innerHTML = '<section class="wrap"><h1>' + esc(title) + '</h1><div class="card"><p>' + esc(t("consult_need_login")) + '</p><p><a class="btn" href="#/login">' + esc(t("login")) + '</a> <a class="btn ghost" href="#/register">' + esc(t("register")) + '</a></p></div></section>';
  }
  function statusBadge(s) { return '<span class="badge ' + (s === "accepted" ? "ok" : s === "requested" ? "warn" : "mute") + '">' + esc(t("st_" + s)) + '</span>'; }
  function consult(arg) {
    if (!me) return needLogin(t("consult_title"));
    if (arg) return thread(+arg);
    if (me.role === "doctor") return doctorQueue();
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("consult_title")) + '</h1><p class="sub">' + esc(t("consult_sub")) + '</p>' +
      '<div class="card form"><form id="cf"><label class="f"><span>' + esc(t("consult_summary")) + '</span><textarea name="summary" required minlength="10" maxlength="2000"></textarea></label>' +
      '<label class="f"><span>' + esc(t("consult_spec")) + '</span><select name="specialization">' + SPECS.map(function (s, i) { return '<option value="' + esc(s) + '">' + esc(i ? t("spec_" + i) : t("consult_any")) + '</option>'; }).join("") + '</select></label>' +
      '<label class="chk"><input type="checkbox" name="urgent" value="1"> ' + esc(t("consult_urgent")) + '</label><p class="note">' + esc(t("consult_emerg_note")) + '</p><p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("consult_submit")) + '</button></form></div>' +
      '<h2>' + esc(t("consult_mine")) + '</h2><div id="mine">' + esc(t("loading")) + '</div></section>';
    onSubmit($("#cf"), async function (o) {
      var r = await api("/api/consults", { method: "POST", body: { summary: o.summary, specialization: o.specialization, urgent: !!o.urgent, language: lang } });
      location.hash = "#/consult/" + r.id;
    });
    api("/api/consults").then(function (r) {
      $("#mine").innerHTML = r.mine.length ? r.mine.map(function (c) { return consultItem(c); }).join("") : '<p>' + esc(t("consult_none")) + '</p>';
    }).catch(function (x) { $("#mine").textContent = msg(x); });
  }
  function consultItem(c, acceptBtn) {
    var who = c.doctor ? c.doctor.name : (c.patient ? c.patient.name + (c.patient.village ? ", " + c.patient.village : "") : "");
    return '<div class="item"><div><p><b>#' + c.id + '</b> ' + statusBadge(c.status) + (c.urgent ? '<span class="badge bad">' + esc(t("consult_urgent_tag")) + '</span>' : "") + '</p><p>' + esc(c.summary.slice(0, 110)) + (c.summary.length > 110 ? "…" : "") + '</p><p class="meta sub">' + esc(who) + ' · ' + esc(fmtDate(c.created_at)) + '</p></div><a class="btn ghost small" href="#/consult/' + c.id + '">' + esc(t("consult_open")) + '</a></div>';
  }
  async function doctorQueue() {
    if (me.doctor_status !== "verified") { location.hash = "#/doctor"; return; }
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("consult_title")) + '</h1><h2>' + esc(t("consult_open_reqs")) + '</h2><div id="open">' + esc(t("loading")) + '</div><h2>' + esc(t("consult_mine")) + '</h2><div id="mine"></div></section>';
    try {
      var r = await api("/api/consults");
      $("#open").innerHTML = r.open.length ? r.open.map(function (c) { return consultItem(c); }).join("") : '<p>' + esc(t("consult_none")) + '</p>';
      $("#mine").innerHTML = r.mine.length ? r.mine.map(function (c) { return consultItem(c); }).join("") : '<p>' + esc(t("consult_none")) + '</p>';
    } catch (x) { $("#open").textContent = msg(x); }
  }
  async function thread(id) {
    app.innerHTML = '<section class="wrap"><p><a href="#/consult">← ' + esc(t("consult_back")) + '</a></p><div id="th">' + esc(t("loading")) + '</div></section>';
    var last = -1;
    async function draw(first) {
      var c;
      try { c = await api("/api/consults/" + id); } catch (x) { $("#th").textContent = msg(x); stopPoll(); return; }
      var isDoc = me.role === "doctor", open = c.status === "requested" || c.status === "accepted";
      var key = c.status + ":" + c.messages.length;
      if (!first && key === last) return;
      var keep = $("#mt") ? $("#mt").value : "";
      last = key;
      var who = c.doctor ? c.doctor.name + (c.doctor.specialization ? " · " + c.doctor.specialization : "") : (c.patient ? c.patient.name : "");
      $("#th").innerHTML = '<h1>#' + c.id + ' ' + statusBadge(c.status) + '</h1><p class="sub">' + esc(who) + '</p><div class="note">' + esc(c.summary) + '</div>' +
        '<p class="note">' + esc(t("consult_emerg_note")) + '</p>' +
        '<div class="acts">' + (c.video_url ? '<a class="btn" target="_blank" rel="noopener" href="' + esc(c.video_url) + '">' + esc(t("consult_join_video")) + '</a> ' : "") +
        (isDoc && c.status === "requested" ? '<button class="btn" id="acc" type="button">' + esc(t("consult_accept")) + '</button> ' : "") +
        (isDoc && c.status === "accepted" ? '<button class="btn ghost" id="cmp" type="button">' + esc(t("consult_complete")) + '</button> ' : "") +
        (!isDoc && open ? '<button class="btn ghost" id="cnl" type="button">' + esc(t("consult_cancel")) + '</button>' : "") + '</div>' +
        '<h2>' + esc(t("consult_messages")) + '</h2><div class="chat" id="mlog">' + (c.messages.length ? "" : '<p class="sub">' + esc(t("consult_nomsg")) + '</p>') + '</div>' +
        ((open && !(isDoc && c.status !== "accepted")) ? '<form id="mf"><label class="f"><span class="hidden">' + esc(t("consult_msg_ph")) + '</span><textarea id="mt" name="body" required maxlength="2000" placeholder="' + esc(t("consult_msg_ph")) + '"></textarea></label><p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("consult_send")) + '</button></form>' : "");
      var ml = $("#mlog");
      c.messages.forEach(function (m) {
        var d = document.createElement("div"); d.className = "msg " + (m.mine ? "me" : "ai"); d.textContent = m.body;
        var tm = document.createElement("time"); tm.textContent = fmtTime(m.at); d.appendChild(tm); ml.appendChild(d);
      });
      ml.scrollTop = ml.scrollHeight;
      if ($("#mt")) $("#mt").value = keep;
      var act = function (sel, path) { var b = $(sel); if (b) b.addEventListener("click", async function () { b.disabled = true; try { await api("/api/consults/" + id + "/" + path, { method: "POST" }); await draw(true); } catch (x) { alert(msg(x)); b.disabled = false; } }); };
      act("#acc", "accept"); act("#cmp", "complete"); act("#cnl", "cancel");
      if ($("#mf")) onSubmit($("#mf"), async function (o) { await api("/api/consults/" + id + "/messages", { method: "POST", body: { body: o.body } }); $("#mt").value = ""; await draw(true); });
    }
    await draw(true);
    poll = setInterval(function () { draw(false); }, 8000);
  }

  /* --- accounts --- */
  var googleClientId = "";
  async function loadAuthConfig() {
    try {
      var r = await api("/api/auth/config");
      googleClientId = r.google_client_id || "";
    } catch (e) {}
  }

  function googleButtonHtml() {
    return '<div class="google-auth-box">' +
      '<div id="g_id_signin"></div>' +
      '<button id="custom-google-btn" type="button" class="google-btn">' +
      '<svg width="18" height="18" viewBox="0 0 18 18"><path fill="#4285F4" d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844c-.209 1.125-.843 2.078-1.796 2.717v2.258h2.908c1.702-1.567 2.684-3.874 2.684-6.616z"/><path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.184l-2.908-2.258c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332C2.438 15.983 5.482 18 9 18z"/><path fill="#FBBC05" d="M3.964 10.707c-.18-.54-.282-1.117-.282-1.707s.102-1.167.282-1.707V4.961H.957C.347 6.175 0 7.55 0 9s.347 2.825.957 4.039l3.007-2.332z"/><path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0 5.482 0 2.438 2.017.957 4.961L3.964 7.293C4.672 5.166 6.656 3.58 9 3.58z"/></svg>' +
      '<span>' + esc(t("login_google")) + '</span>' +
      '</button>' +
      '</div>' +
      '<div class="auth-divider"><span>' + esc(t("or_divider")) + '</span></div>';
  }

  function setupGoogleAuth() {
    var btn = $("#custom-google-btn");
    if (window.google && window.google.accounts && googleClientId) {
      try {
        google.accounts.id.initialize({
          client_id: googleClientId,
          callback: async function (res) {
            if (res && res.credential) {
              try {
                var authRes = await api("/api/auth/google", { method: "POST", body: { credential: res.credential } });
                if (authRes.account_linking_required) {
                  showLinkAccountModal(res.credential, authRes.email, authRes.name);
                } else {
                  me = authRes.user;
                  chrome();
                  if (authRes.is_new_user) {
                    location.hash = "#/account";
                  } else {
                    location.hash = (me.role === "doctor") ? "#/doctor" : "#/" + afterLogin;
                  }
                }
              } catch (err) {
                alert(msg(err));
              }
            }
          }
        });
        var target = document.getElementById("g_id_signin");
        if (target) {
          google.accounts.id.renderButton(target, { theme: "outline", size: "large", width: 280, text: "signin_with" });
          if (btn) btn.style.display = "none";
        }
      } catch (e) {}
    } else if (btn) {
      btn.addEventListener("click", function () {
        if (!googleClientId) {
          var cid = prompt("Google Client ID not yet set in .env.\\n\\nIf you have a Google OAuth Client ID, enter it here:", "");
          if (cid && cid.trim()) {
            googleClientId = cid.trim();
            setupGoogleAuth();
          } else {
            alert("To enable Google Sign-In:\\n1. Open .env\\n2. Set: GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com\\n3. Restart server!");
          }
        }
      });
    }
  }

  function showLinkAccountModal(credential, email, name) {
    app.innerHTML = '<section class="wrap"><div class="card form">' +
      '<h1>🔗 ' + esc(t("link_google_title") || "Link Google Account") + '</h1>' +
      '<div class="disclaimer-banner" style="margin:12px 0;background:#eff6ff;border:1px solid #bfdbfe;color:#1e40af">' +
      '<b>Account Found:</b> An existing account is registered with <b>' + esc(email) + '</b>' + (name ? ' (' + esc(name) + ')' : '') + '.<br>' +
      'To securely link your Google account, please enter your existing password below:' +
      '</div>' +
      '<form id="glf">' +
      inp("password", t("f_password") || "Existing Account Password", { type: "password", req: 1, auto: "current-password", max: 128 }) +
      '<p class="err" role="alert"></p>' +
      '<button class="btn" type="submit">🔒 ' + esc(t("btn_link_account") || "Verify & Link Account") + '</button>' +
      '</form>' +
      '<p style="margin-top:14px"><a href="#/login">← Cancel and return to Login</a></p>' +
      '</div></section>';

    onSubmit($("#glf"), async function (o) {
      var res = await api("/api/auth/google/link", {
        method: "POST",
        body: { credential: credential, password: o.password }
      });
      me = res.user;
      chrome();
      alert("Google account linked successfully!");
      location.hash = (me.role === "doctor") ? "#/doctor" : "#/" + afterLogin;
    });
  }

  async function refreshMe() { try { var r = await api("/api/auth/me"); me = r.user; } catch (e) { me = null; } }
  function login() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>' + esc(t("login")) + '</h1>' +
      googleButtonHtml() +
      '<form id="lf">' + inp("phone", t("f_identifier"), { type: "text", req: 1, auto: "username", max: 120 }) +
      inp("password", t("f_password"), { type: "password", req: 1, auto: "current-password", max: 128 }) + '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("login")) + '</button></form>' +
      '<p style="margin:8px 0"><a href="#/forgot-password">🔑 ' + esc(t("forgot_password")) + '</a></p>' +
      '<p>' + esc(t("login_new")) + ' <a href="#/register">' + esc(t("register")) + '</a><br><a href="#/doctor-register">' + esc(t("tile_doctor")) + '</a> · <a href="/admin">🛡️ ' + esc(t("admin_portal")) + '</a></p></div></section>';
    setupGoogleAuth();
    onSubmit($("#lf"), async function (o) {
      me = await api("/api/auth/login", { method: "POST", body: o });
      chrome();
      location.hash = me.role === "doctor" ? "#/doctor" : "#/" + afterLogin;
    });
  }
  function register() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>' + esc(t("register")) + '</h1>' +
      googleButtonHtml() +
      '<form id="rf">' + inp("name", t("f_name"), { req: 1, max: 120, auto: "name" }) +
      inp("phone", t("f_phone"), { type: "tel", req: 1, auto: "tel", mode: "numeric", max: 20 }) + inp("password", t("f_password_new"), { type: "password", req: 1, auto: "new-password", max: 128 }) +
      '<div class="grid2">' + inp("village", t("f_village"), { max: 120 }) + inp("pincode", t("f_pincode"), { mode: "numeric", max: 6, pattern: "\\d{6}" }) + '</div>' +
      '<h2>🚨 ' + esc(t("sos_contact_title")) + '</h2>' +
      '<h3>' + esc(t("sos_contact1")) + '</h3>' +
      '<div class="grid2">' + inp("emergency_contact_name", t("f_contact_name"), { max: 120 }) + inp("emergency_contact_phone", t("f_contact_phone"), { type: "tel", mode: "numeric", max: 10, pattern: "[6-9][0-9]{9}" }) + '</div>' +
      inp("emergency_contact_relation", t("f_contact_rel"), { max: 60 }) +
      '<h3 style="margin-top:12px">' + esc(t("sos_contact2")) + '</h3>' +
      '<div class="grid2">' + inp("emergency_contact2_name", t("f_contact_name"), { max: 120 }) + inp("emergency_contact2_phone", t("f_contact_phone"), { type: "tel", mode: "numeric", max: 10, pattern: "[6-9][0-9]{9}" }) + '</div>' +
      inp("emergency_contact2_relation", t("f_contact_rel"), { max: 60 }) +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("register")) + '</button></form><p><a href="#/login">' + esc(t("login")) + '</a></p></div></section>';
    setupGoogleAuth();
    onSubmit($("#rf"), async function (o) { o.language = lang; me = await api("/api/auth/register", { method: "POST", body: o }); chrome(); location.hash = "#/" + afterLogin; });
  }
  var TYPES = ["doctor", "nurse", "anm", "asha", "pharmacist", "other"];
  function doctorRegister() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>' + esc(t("doc_title")) + '</h1><p class="sub">' + esc(t("doc_sub")) + '</p><form id="df">' +
      inp("name", t("f_name"), { req: 1, max: 120 }) + inp("phone", t("f_phone"), { type: "tel", req: 1, mode: "numeric", max: 20 }) + inp("password", t("f_password_new"), { type: "password", req: 1, auto: "new-password", max: 128 }) +
      '<label class="f"><span>' + esc(t("doc_type")) + '</span><select name="practitioner_type">' + TYPES.map(function (x) { return '<option value="' + x + '">' + esc(t("pt_" + x)) + '</option>'; }).join("") + '</select></label>' +
      inp("council", t("doc_council"), { max: 120 }) + inp("reg_number", t("doc_regno"), { req: 1, max: 60 }) + inp("qualification", t("doc_qual"), { max: 160 }) +
      inp("specialization", t("doc_spec"), { max: 80 }) + inp("languages", t("doc_langs"), { max: 160 }) +
      '<div class="grid2">' + inp("years_experience", t("doc_years"), { type: "number", min: 0, maxv: 70, mode: "numeric" }) + inp("facility", t("doc_facility"), { max: 160 }) + '</div>' +
      '<label class="f"><span>' + esc(t("doc_bio")) + '</span><textarea name="bio" maxlength="1000"></textarea></label><p class="note">' + esc(t("doc_notice")) + '</p>' +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("doc_submit")) + '</button></form></div></section>';
    onSubmit($("#df"), async function (o) {
      o.language = lang; o.years_experience = parseInt(o.years_experience || "0", 10) || 0;
      me = await api("/api/doctors/register", { method: "POST", body: o }); chrome(); location.hash = "#/doctor";
    });
  }
  async function doctor() {
    if (!me || me.role !== "doctor") { afterLogin = "doctor"; return login(); }
    app.innerHTML = '<section class="wrap"><h1>' + esc(t("doc_dash")) + '</h1><div id="dp">' + esc(t("loading")) + '</div></section>';
    try {
      var p = await api("/api/doctors/me"); me.doctor_status = p.status;
      var cls = p.status === "verified" ? "ok" : (p.status === "pending" ? "warn" : "bad");
      $("#dp").innerHTML = '<div class="card"><p><span class="badge ' + cls + '">' + esc(t("ds_" + p.status)) + '</span></p><p>' + esc(t("dsd_" + p.status)) + '</p>' +
        (p.review_note ? '<p class="note"><b>' + esc(t("doc_note")) + ':</b> ' + esc(p.review_note) + '</p>' : "") +
        '<p class="sub">' + esc(p.name) + ' · ' + esc(t("pt_" + p.practitioner_type)) + ' · ' + esc(p.council) + ' ' + esc(p.reg_number) + '</p>' +
        (p.status === "verified" ? '<p><a class="btn" href="#/consult">' + esc(t("doc_open_queue")) + '</a></p>' : "") + '</div>' +
        '<div class="card"><h2>' + esc(t("doc_upload")) + '</h2><p class="sub">' + esc(t("doc_upload_d")) + (p.has_document ? ' ✔ ' + esc(t("doc_uploaded")) : "") + '</p><form id="uf"><label class="f"><span class="hidden">' + esc(t("doc_upload")) + '</span><input type="file" name="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" required></label><p class="err" role="alert"></p><p class="ok" id="uok"></p><button class="btn" type="submit">' + esc(t("doc_upload_btn")) + '</button></form></div>';
      $("#uf").addEventListener("submit", async function (e) {
        e.preventDefault(); var b = $("button", this), er = $(".err", this); er.textContent = ""; b.disabled = true;
        try { await api("/api/doctors/document", { method: "POST", body: new FormData(this) }); $("#uok").textContent = t("doc_uploaded"); } catch (x) { er.textContent = msg(x); } finally { b.disabled = false; }
      });
    } catch (x) { $("#dp").textContent = msg(x); }
  }
  function account() {
    if (!me) { afterLogin = "account"; return login(); }
    if (me.role === "doctor") return doctor();
    var adminBanner = (me.role === "admin") ? '<div class="card form" style="background:linear-gradient(135deg,#0f172a,#1e293b);color:#fff;border:2px solid #38bdf8"><h2>🛡️ Administrator Clearance</h2><p style="color:#94a3b8">You are signed in with an executive administrator account.</p><p><a class="btn" style="background:#0284c7;border-color:#38bdf8;color:#fff;text-decoration:none" href="/admin">🚀 Open Executive Admin Dashboard</a></p></div>' : '';
    app.innerHTML = '<section class="wrap">' + adminBanner + '<div class="card form"><h1>' + esc(me.name) + '</h1><p class="sub">' + esc(me.phone || "") + (me.village ? " · " + esc(me.village) : "") + '</p><p><button class="btn ghost" id="lo" type="button">' + esc(t("logout")) + '</button></p></div>' +
      '<div class="card form"><h2>🚨 ' + esc(t("sos_contact_title")) + '</h2>' +
      '<form id="ecf">' +
      '<h3>' + esc(t("sos_contact1")) + '</h3>' +
      inp("emergency_contact_name", t("f_contact_name"), { max: 120 }) +
      inp("emergency_contact_phone", t("f_contact_phone"), { type: "tel", mode: "numeric", max: 10, pattern: "[6-9][0-9]{9}" }) +
      inp("emergency_contact_relation", t("f_contact_rel"), { max: 60 }) +
      '<h3 style="margin-top:16px">' + esc(t("sos_contact2")) + '</h3>' +
      inp("emergency_contact2_name", t("f_contact_name"), { max: 120 }) +
      inp("emergency_contact2_phone", t("f_contact_phone"), { type: "tel", mode: "numeric", max: 10, pattern: "[6-9][0-9]{9}" }) +
      inp("emergency_contact2_relation", t("f_contact_rel"), { max: 60 }) +
      '<p class="err" role="alert"></p><p class="ok" id="ecok"></p><button class="btn" type="submit">' + esc(t("sos_save_contact")) + '</button></form></div>' +
      '<div class="card form"><h2>' + esc(t("acc_delete")) + '</h2><p>' + esc(t("acc_delete_d")) + '</p><form id="xf">' + inp("password", t("f_password"), { type: "password", req: 1, auto: "current-password" }) + '<p class="err" role="alert"></p><button class="btn danger" type="submit">' + esc(t("acc_delete")) + '</button></form></div></section>';
    $("#lo").addEventListener("click", logout);
    var ecf = $("#ecf");
    if (ecf) {
      if (me.emergency_contact_name) $("input[name=emergency_contact_name]", ecf).value = me.emergency_contact_name;
      if (me.emergency_contact_phone) $("input[name=emergency_contact_phone]", ecf).value = me.emergency_contact_phone;
      if (me.emergency_contact_relation) $("input[name=emergency_contact_relation]", ecf).value = me.emergency_contact_relation;
      if (me.emergency_contact2_name) $("input[name=emergency_contact2_name]", ecf).value = me.emergency_contact2_name;
      if (me.emergency_contact2_phone) $("input[name=emergency_contact2_phone]", ecf).value = me.emergency_contact2_phone;
      if (me.emergency_contact2_relation) $("input[name=emergency_contact2_relation]", ecf).value = me.emergency_contact2_relation;
      onSubmit(ecf, async function (o) {
        var updated = await api("/api/auth/emergency-contact", { method: "PATCH", body: {
          name: o.emergency_contact_name,
          phone: o.emergency_contact_phone,
          relation: o.emergency_contact_relation,
          emergency_contact2_name: o.emergency_contact2_name,
          emergency_contact2_phone: o.emergency_contact2_phone,
          emergency_contact2_relation: o.emergency_contact2_relation
        } });
        me = updated;
        $("#ecok").textContent = "✔ " + t("sos_sent_alert");
      });
    }
    onSubmit($("#xf"), async function (o) { await api("/api/auth/delete-account", { method: "POST", body: o }); me = null; turns = []; chrome(); location.hash = "#/home"; });
  }
  async function logout() { try { await api("/api/auth/logout", { method: "POST" }); } catch (e) {} me = null; turns = []; stopSpeech(); chrome(); location.hash = "#/home"; }

  /* --- Terms & Conditions --- */
  function termsPage() {
    app.innerHTML = '<section class="wrap terms-doc">' +
      '<h1>SWASTHYA SAATHI</h1>' +
      '<h2>' + esc(t("terms_title")) + '</h2>' +
      '<p class="meta"><b>Effective Date:</b> 25 November 2026</p>' +
      '<p>Welcome to <b>Swasthya Saathi</b> — your supportive health companion. Our aim is to make health information easier to understand, offer helpful initial guidance through AI, and help you connect with qualified healthcare professionals when you need them.</p>' +
      '<p>These Terms explain how the application is intended to be used. By accessing or using Swasthya Saathi, you agree to the following:</p>' +
      '<div class="disclaimer-banner">' +
      '<h3>IMPORTANT MEDICAL DISCLAIMER</h3>' +
      '<p><b>AI is here to guide and support you — not to replace a doctor.</b> The information provided by AI is general and educational. It may help you understand health topics and decide what questions to ask, but it cannot examine you, confirm a diagnosis or provide personalised treatment. Please do not depend on AI alone for important health decisions. For symptoms, ongoing concerns or uncertainty, speak with a qualified doctor. You can use Swasthya Saathi to explore the option of booking a doctor consultation.</p>' +
      '</div>' +
      '<h3>1. Purpose of the Application</h3>' +
      '<ul><li>Swasthya Saathi provides general health information, AI-supported preliminary guidance and a way to discover or request appointments with healthcare professionals.</li>' +
      '<li>The application is intended to support informed health awareness. It is not a hospital, clinic or emergency response service.</li></ul>' +
      '<h3>2. Use of AI Guidance</h3>' +
      '<ul><li>AI-generated responses are based on the information you provide and may not always be complete, current or suitable for your individual circumstances.</li>' +
      '<li>Use AI guidance as a starting point for understanding a concern, not as a final medical opinion. When something feels serious, unclear or persistent, seek advice from a qualified doctor.</li>' +
      '<li>Do not delay professional medical care because you are waiting for or relying on an AI response.</li></ul>' +
      '<h3>3. Medicines and Treatment</h3>' +
      '<ul><li>Do not start, stop, change or take prescription medicines solely because of an AI response.</li>' +
      '<li>Always consult a qualified healthcare professional before making decisions about medicines, treatment or changes to prescribed care.</li>' +
      '<li>Swasthya Saathi does not encourage self-medication. A doctor or other appropriately qualified professional should guide diagnosis and treatment.</li></ul>' +
      '<h3>4. Doctor Appointments</h3>' +
      '<ul><li>Where available, users may request appointments with healthcare professionals listed on the platform.</li>' +
      '<li>Doctors are responsible for their own consultations, medical opinions, diagnoses, prescriptions and treatment decisions.</li>' +
      '<li>Appointment availability, fees and consultation arrangements may vary. Please review the details shown before confirming an appointment.</li></ul>' +
      '<h3>5. Emergencies</h3>' +
      '<ul><li>Swasthya Saathi is not designed to handle medical emergencies and may not be monitored in real time.</li>' +
      '<li>If you experience severe symptoms, chest pain, difficulty breathing, a serious injury or another possible emergency, contact local emergency services (112 / 108) or go to the nearest hospital immediately.</li></ul>' +
      '<h3>6. Your Information and Responsibilities</h3>' +
      '<ul><li>Please provide accurate information when using the application, as incomplete or incorrect details may affect the guidance provided.</li>' +
      '<li>Keep your account details secure and use the application lawfully and respectfully.</li>' +
      '<li>Health information shared through the application will be handled as described in our Privacy Policy and in accordance with applicable Indian laws.</li></ul>' +
      '<h3>7. Privacy and Data Protection</h3>' +
      '<ul><li>We take reasonable steps to protect information shared with Swasthya Saathi. No digital platform can promise absolute security, so please read our Privacy Policy to understand what information is collected, how it is used and your available choices.</li></ul>' +
      '<h3>8. Service Availability and Updates</h3>' +
      '<ul><li>We work to keep the application useful and available, but some features may be temporarily unavailable due to maintenance, technical issues or third-party services.</li>' +
      '<li>We may improve, update or change features and these Terms from time to time, subject to applicable law. Significant changes will be communicated through the application or another appropriate channel.</li></ul>' +
      '<h3>9. Limitation of Responsibility</h3>' +
      '<ul><li>Swasthya Saathi aims to provide helpful health information and access to healthcare professionals, but does not guarantee that AI responses will be error-free or suitable for every person.</li>' +
      '<li>Users should use their judgement and seek professional care when needed. Swasthya Saathi is not responsible for independent medical decisions made by healthcare professionals.</li>' +
      '<li>Nothing in these Terms limits any rights or liabilities that cannot lawfully be limited under applicable Indian law.</li></ul>' +
      '<h3>10. Third-Party Services</h3>' +
      '<ul><li>Certain features may depend on third-party platforms or independent healthcare professionals. Their services may be subject to separate terms, availability and policies.</li></ul>' +
      '<h3>11. Governing Law</h3>' +
      '<ul><li>These Terms are governed by the applicable laws of India. Disputes will be subject to the jurisdiction of the competent courts under applicable law.</li></ul>' +
      '<h3>12. Your Agreement</h3>' +
      '<ul><li>By registering for, accessing or using Swasthya Saathi, you confirm that you have read and understood these Terms and the Medical Disclaimer. If you do not agree, please do not use the application.</li></ul>' +
      '<div class="tagline-banner">' +
      '<p style="font-size:1.1rem;margin:0 0 6px 0"><b>Your Health Matters. We\'re Here to Help You Take the Next Step.</b></p>' +
      '<p style="margin:0;color:var(--sub)">SWASTHYA SAATHI — Health guidance, with care and connection.</p>' +
      '</div>' +
      '<p style="margin-top:20px;text-align:center"><button class="btn" id="terms-accept-page" type="button">✔ ' + esc(t("terms_agree")) + '</button> <a class="btn ghost" href="#/home">Back to Home</a></p>' +
      '</section>';
    $("#terms-accept-page").addEventListener("click", function () {
      localStorage.setItem("terms_accepted_2026", "true");
      location.hash = "#/home";
    });
  }

  /* --- Forgot Password --- */
  function forgotPassword() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>' + esc(t("forgot_password_title")) + '</h1>' +
      '<p class="sub">Enter your registered mobile number or email address to receive a secure 6-digit verification code.</p>' +
      '<form id="fpf">' +
      inp("identifier", t("f_identifier"), { req: 1, max: 160, placeholder: "e.g. user@gmail.com or 10-digit mobile" }) +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("btn_send_code")) + '</button></form>' +
      '<p style="margin-top:12px"><a href="#/login">← Back to Login</a></p></div></section>';

    onSubmit($("#fpf"), async function (o) {
      var res = await api("/api/auth/forgot-password", { method: "POST", body: o });
      if (res && res.token) {
        drawResetForm(res.token, res.masked_target);
      } else {
        var errEl = $("#fpf .err");
        if (errEl) errEl.textContent = (res && res.message) || "Could not initiate verification code dispatch.";
      }
    });
  }

  function drawResetForm(token, target) {
    var subText = 'A 6-digit verification code has been dispatched to your registered email <b>' + esc(target) + '</b>. Please check your inbox (and spam folder) and enter it below.';
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>' + esc(t("btn_reset_password")) + '</h1>' +
      '<p class="sub">' + subText + '</p>' +
      '<form id="rpf">' +
      inp("otp", t("f_otp"), { req: 1, max: 10, mode: "numeric", pattern: "\\d{4,10}", placeholder: "Enter 6-digit OTP from email" }) +
      inp("new_password", t("f_password_new"), { type: "password", req: 1, max: 128, auto: "new-password" }) +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("btn_reset_password")) + '</button></form>' +
      '<p style="margin-top:12px"><a href="#/login">← Cancel</a></p></div></section>';

    onSubmit($("#rpf"), async function (o) {
      var res = await api("/api/auth/reset-password", { method: "POST", body: { token: token, otp: o.otp, new_password: o.new_password } });
      me = res.user;
      chrome();
      alert("Password updated successfully! Welcome back.");
      location.hash = "#/home";
    });
  }

  /* --- Admin Portal --- */
  var adminMe = null;

  async function adminLogin() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>🛡️ ' + esc(t("admin_portal")) + '</h1>' +
      '<p class="sub">Official administration console for Swasthya Saathi.</p>' +
      '<form id="alf">' +
      inp("email", "Admin Email", { type: "email", req: 1, auto: "email", max: 160 }) +
      inp("password", t("f_password"), { type: "password", req: 1, auto: "current-password", max: 128 }) +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("login")) + '</button></form>' +
      '<p style="margin-top:16px;border-top:1px solid var(--line);padding-top:12px">' +
      'Have an invitation key? <a href="#/admin-register"><b>Register with Master Key</b></a>' +
      '</p></div></section>';
    onSubmit($("#alf"), async function (o) {
      adminMe = await api("/api/admin/login", { method: "POST", body: o });
      location.hash = "#/admin";
      adminDashboard();
    });
  }

  function adminRegister() {
    app.innerHTML = '<section class="wrap"><div class="card form"><h1>🛡️ ' + esc(t("admin_register")) + '</h1>' +
      '<div class="disclaimer-banner" style="margin:8px 0 16px">' +
      '<b>Strict Security Policy:</b> Admin accounts require a single-use invite key issued exclusively by the master administrator (<code>shivxmu@gmail.com</code>).' +
      '</div>' +
      '<form id="arf">' +
      inp("name", t("f_name"), { req: 1, max: 120 }) +
      inp("email", "Admin Email", { type: "email", req: 1, max: 160 }) +
      inp("password", t("f_password_new"), { type: "password", req: 1, max: 128 }) +
      inp("invite_key", t("admin_invite_key"), { req: 1, max: 64, placeholder: "e.g. SAATHI-ADM-XXXXXXXX" }) +
      '<p class="err" role="alert"></p><button class="btn" type="submit">' + esc(t("admin_register")) + '</button></form>' +
      '<p style="margin-top:12px"><a href="#/admin-login">← Back to Admin Login</a></p></div></section>';
    onSubmit($("#arf"), async function (o) {
      adminMe = await api("/api/admin/register", { method: "POST", body: o });
      alert("Admin account registered successfully!");
      location.hash = "#/admin";
      adminDashboard();
    });
  }

  async function adminDashboard(tab) {
    tab = tab || "stats";
    try {
      adminMe = await api("/api/admin/me");
    } catch (e) {
      return adminLogin();
    }

    app.innerHTML = '<section class="wrap adm">' +
      '<div class="tools"><div class="grow"><h1>🛡️ ' + esc(t("admin_dash")) + '</h1>' +
      '<p class="sub">' + esc(adminMe.name) + ' (' + esc(adminMe.email) + ')' +
      (adminMe.is_master ? ' <span class="badge gold">★ ' + esc(t("admin_master_badge")) + '</span>' : ' <span class="badge ok">Admin</span>') +
      '</p></div>' +
      '<button class="btn ghost" id="adm-lo" type="button">Logout</button></div>' +
      '<div class="tabs" style="display:flex;gap:8px;flex-wrap:wrap;margin:12px 0">' +
      '<a class="chip" ' + (tab === "stats" ? 'aria-current="page"' : '') + ' href="#/admin/stats">📊 Overview Stats</a>' +
      '<a class="chip" ' + (tab === "hospitals" ? 'aria-current="page"' : '') + ' href="#/admin/hospitals">🏥 Hospitals & Locations</a>' +
      '<a class="chip" ' + (tab === "doctors" ? 'aria-current="page"' : '') + ' href="#/admin/doctors">👨‍⚕️ Doctors Review</a>' +
      '<a class="chip" ' + (tab === "sos" ? 'aria-current="page"' : '') + ' href="#/admin/sos">🚨 Emergency SOS Logs</a>' +
      '<a class="chip" ' + (tab === "audit" ? 'aria-current="page"' : '') + ' href="#/admin/audit">📜 Audit Logs</a>' +
      (adminMe.is_master ? '<a class="chip" ' + (tab === "invites" ? 'aria-current="page"' : '') + ' href="#/admin/invites">🔑 Master Invite Key</a>' : '') +
      '</div>' +
      '<div id="adm-content" class="panel"><p>' + esc(t("loading")) + '...</p></div>' +
      '</section>';

    $("#adm-lo").addEventListener("click", async function () {
      await api("/api/admin/logout", { method: "POST" });
      adminMe = null;
      location.hash = "#/home";
    });

    renderAdminTab(tab);
  }

  function renderSvgTrafficChart(data) {
    if (!data || !data.length) return '<p class="sub">No traffic activity recorded in the past 7 days.</p>';
    var maxVal = Math.max.apply(null, data.map(function (d) { return Math.max(d.requests || 0, d.sos || 0, d.users || 0); }).concat([5]));
    var chartH = 140, barW = 28, gap = 20;
    var totalW = data.length * (barW * 2 + gap) + 40;

    var bars = data.map(function (d, i) {
      var x = 30 + i * (barW * 2 + gap);
      var reqH = Math.max(2, Math.round(((d.requests || 0) / maxVal) * chartH));
      var sosH = Math.max((d.sos > 0 ? 4 : 0), Math.round(((d.sos || 0) / maxVal) * chartH));
      var reqY = chartH - reqH + 20;
      var sosY = chartH - sosH + 20;
      return '<g>' +
        '<rect x="' + x + '" y="' + reqY + '" width="' + barW + '" height="' + reqH + '" fill="#0D6B57" rx="3"><title>' + esc(d.date) + ': ' + d.requests + ' total activity events</title></rect>' +
        (d.requests > 0 ? '<text x="' + (x + barW / 2) + '" y="' + (reqY - 4) + '" text-anchor="middle" font-size="10" fill="#0D6B57" font-weight="bold">' + d.requests + '</text>' : '') +
        '<rect x="' + (x + barW + 2) + '" y="' + sosY + '" width="' + (barW - 4) + '" height="' + sosH + '" fill="#E11D48" rx="3"><title>' + esc(d.date) + ': ' + d.sos + ' SOS alerts</title></rect>' +
        (d.sos > 0 ? '<text x="' + (x + barW + 2 + (barW - 4) / 2) + '" y="' + (sosY - 4) + '" text-anchor="middle" font-size="10" fill="#E11D48" font-weight="bold">' + d.sos + '</text>' : '') +
        '<text x="' + (x + barW) + '" y="' + (chartH + 34) + '" text-anchor="middle" font-size="11" fill="#475569" font-weight="600">' + esc(d.day) + '</text>' +
        '<text x="' + (x + barW) + '" y="' + (chartH + 46) + '" text-anchor="middle" font-size="9" fill="#94A3B8">' + esc(d.date) + '</text>' +
        '</g>';
    }).join("");

    return '<div style="overflow-x:auto;padding-bottom:10px">' +
      '<svg viewBox="0 0 ' + totalW + ' ' + (chartH + 55) + '" style="width:100%;max-width:' + totalW + 'px;height:auto;display:block">' +
      '<line x1="10" y1="' + (chartH + 20) + '" x2="' + (totalW - 10) + '" y2="' + (chartH + 20) + '" stroke="#E2E8F0" stroke-width="1"/>' +
      bars +
      '</svg>' +
      '<div style="display:flex;gap:20px;justify-content:center;margin-top:10px;font-size:0.85rem">' +
      '<span><span style="display:inline-block;width:12px;height:12px;background:#0D6B57;border-radius:2px;margin-right:5px;vertical-align:middle"></span><b>Web Traffic & User Actions</b></span>' +
      '<span><span style="display:inline-block;width:12px;height:12px;background:#E11D48;border-radius:2px;margin-right:5px;vertical-align:middle"></span><b>Emergency SOS Dispatches</b></span>' +
      '</div></div>';
  }

  function renderAuditBars(counts) {
    if (!counts || !counts.length) return '<p class="sub">No audit actions recorded yet.</p>';
    var total = counts.reduce(function (sum, c) { return sum + c.count; }, 0) || 1;
    return '<div style="display:flex;flex-direction:column;gap:10px;margin-top:10px">' +
      counts.slice(0, 8).map(function (c) {
        var pct = Math.round((c.count / total) * 100);
        return '<div>' +
          '<div style="display:flex;justify-content:space-between;font-size:0.85rem;margin-bottom:3px">' +
          '<b>' + esc(c.action.replace(/_/g, " ").toUpperCase()) + '</b>' +
          '<span>' + c.count + ' (' + pct + '%)</span>' +
          '</div>' +
          '<div style="background:#F1F5F9;height:8px;border-radius:4px;overflow:hidden">' +
          '<div style="background:#0D6B57;height:100%;width:' + Math.max(pct, 3) + '%;border-radius:4px"></div>' +
          '</div></div>';
      }).join("") +
      '</div>';
  }

  async function renderAdminTab(tab) {
    var cnt = $("#adm-content");
    if (!cnt) return;

    if (tab === "stats") {
      try {
        var s = await api("/api/admin/stats");
        var chartHtml = renderSvgTrafficChart(s.traffic_7d || []);
        var auditHtml = renderAuditBars(s.audit_action_counts || []);
        cnt.innerHTML = '<h3>Platform Performance & Health Analytics</h3>' +
          '<div class="kpi-grid">' +
          '<div class="kpi-card"><div class="num">' + s.patients + '</div><div class="lbl">Registered Patients</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.doctors_verified + '</div><div class="lbl">Verified Doctors</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.doctors_pending + '</div><div class="lbl">Pending Doctors</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.hospitals + '</div><div class="lbl">Active Hospitals</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.consults_total + '</div><div class="lbl">Total Consultations</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.sos_alerts_total + '</div><div class="lbl">Total SOS Alerts</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.sos_alerts_7d + '</div><div class="lbl">SOS Calls (7d)</div></div>' +
          '<div class="kpi-card"><div class="num">' + s.new_users_7d + '</div><div class="lbl">New Users (7d)</div></div>' +
          '</div>' +
          '<div style="margin-top:24px;background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px">' +
          '<h4 style="margin:0 0 12px 0">📈 Website Traffic & Activity (Past 7 Days)</h4>' +
          chartHtml +
          '</div>' +
          '<div class="grid2" style="margin-top:16px">' +
          '<div style="background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px">' +
          '<h4 style="margin:0 0 8px 0">📜 Audit Log Actions Breakdown</h4>' +
          auditHtml +
          '</div>' +
          '<div style="background:#fff;border:1px solid var(--line);border-radius:8px;padding:16px">' +
          '<h4 style="margin:0 0 8px 0">🛡️ Security & Platform Vitals</h4>' +
          '<table style="width:100%;font-size:.9rem;line-height:2">' +
          '<tr><td>Active Sessions:</td><td style="text-align:right"><b>' + (s.active_sessions || 0) + '</b></td></tr>' +
          '<tr><td>Total Audit Records:</td><td style="text-align:right"><b>' + (s.total_audit_logs || 0) + '</b></td></tr>' +
          '<tr><td>Successful Logins (7d):</td><td style="text-align:right;color:#0D6B57"><b>' + (s.successful_logins_7d || 0) + '</b></td></tr>' +
          '<tr><td>Failed Login Attempts (7d):</td><td style="text-align:right;color:#E11D48"><b>' + (s.failed_logins_7d || 0) + '</b></td></tr>' +
          '</table></div></div>';
      } catch (x) { cnt.textContent = msg(x); }
    } else if (tab === "hospitals") {
      try {
        var hRes = await api("/api/admin/hospitals");
        cnt.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">' +
          '<h3 style="margin:0">Manage Healthcare Facilities (' + hRes.total + ')</h3>' +
          '<button class="btn" id="toggle-add-hosp" type="button">➕ Add New Location</button>' +
          '</div>' +
          '<div id="add-hosp-box" class="card form hidden" style="margin-bottom:16px">' +
          '<h4>Add Healthcare Location</h4>' +
          '<form id="new-hosp-form">' +
          '<div class="grid2">' + inp("name", "Facility Name", { req: 1, max: 200 }) +
          '<label class="f"><span>Type</span><select name="kind" class="field">' +
          '<option value="govt_hospital">Govt Hospital</option><option value="phc">PHC (Primary Health Centre)</option>' +
          '<option value="chc">CHC (Community Health Centre)</option><option value="private_hospital">Private Hospital</option>' +
          '<option value="clinic">Clinic</option><option value="pharmacy">Pharmacy</option><option value="ambulance">Ambulance Service</option>' +
          '</select></label></div>' +
          '<div class="grid2">' + inp("lat", "Latitude (e.g. 19.0760)", { req: 1, type: "number", step: "any" }) +
          inp("lng", "Longitude (e.g. 72.8777)", { req: 1, type: "number", step: "any" }) + '</div>' +
          '<div class="grid2">' + inp("village", "Village / Town", { max: 120 }) + inp("district", "District", { max: 120 }) + '</div>' +
          '<div class="grid2">' + inp("pincode", "PIN Code", { max: 6, pattern: "\\d{6}" }) + inp("phone", "Contact Phone", { max: 40 }) + '</div>' +
          inp("emergency_phone", "24x7 Emergency Phone", { max: 40 }) +
          inp("services", "Available Services (ICU, Maternity, Emergency)", { max: 400 }) +
          '<p class="err" role="alert"></p><button class="btn" type="submit">Save Location</button></form></div>' +
          '<div class="table-wrap"><table style="width:100%;font-size:.9rem">' +
          '<thead><tr><th>Name</th><th>Type</th><th>Location</th><th>Coordinates</th><th>Phone</th><th>Actions</th></tr></thead>' +
          '<tbody>' +
          hRes.items.map(function (h) {
            return '<tr><td><b>' + esc(h.name) + '</b>' + (h.verified ? ' <span class="badge ok">Verified</span>' : '') + '</td>' +
              '<td>' + esc(h.kind) + '</td><td>' + esc(h.village || h.district || "") + '</td>' +
              '<td><code>' + h.lat.toFixed(4) + ', ' + h.lng.toFixed(4) + '</code></td>' +
              '<td>' + esc(h.phone || h.emergency_phone || "N/A") + '</td>' +
              '<td><button class="btn danger del-hosp" data-id="' + h.id + '" style="padding:4px 8px;font-size:.8rem">Delete</button></td></tr>';
          }).join("") + '</tbody></table></div>';

        $("#toggle-add-hosp").addEventListener("click", function () { $("#add-hosp-box").classList.toggle("hidden"); });
        onSubmit($("#new-hosp-form"), async function (o) {
          o.lat = parseFloat(o.lat); o.lng = parseFloat(o.lng);
          await api("/api/admin/hospitals", { method: "POST", body: o });
          alert("Location added successfully!");
          renderAdminTab("hospitals");
        });
        document.querySelectorAll(".del-hosp").forEach(function (b) {
          b.addEventListener("click", async function () {
            if (confirm("Delete this location?")) {
              await api("/api/admin/hospitals/" + this.getAttribute("data-id"), { method: "DELETE" });
              renderAdminTab("hospitals");
            }
          });
        });
      } catch (x) { cnt.textContent = msg(x); }
    } else if (tab === "doctors") {
      try {
        var dRes = await api("/api/admin/doctors");
        cnt.innerHTML = '<h3>Doctor Credential & License Reviews (' + dRes.total + ')</h3>' +
          '<div class="table-wrap"><table style="width:100%;font-size:.9rem">' +
          '<thead><tr><th>Doctor</th><th>Type</th><th>Registration</th><th>Qualifications</th><th>Status</th><th>Review</th></tr></thead>' +
          '<tbody>' +
          dRes.items.map(function (d) {
            var cls = d.status === "verified" ? "ok" : (d.status === "pending" ? "warn" : "bad");
            return '<tr><td><b>' + esc(d.name) + '</b><br><small>' + esc(d.phone || "") + '</small></td>' +
              '<td>' + esc(d.practitioner_type) + '</td>' +
              '<td><b>' + esc(d.council) + '</b><br>Reg: ' + esc(d.reg_number) + '</td>' +
              '<td>' + esc(d.qualification) + ' (' + esc(d.specialization) + ')</td>' +
              '<td><span class="badge ' + cls + '">' + esc(d.status) + '</span></td>' +
              '<td>' +
              (d.status === "pending" ?
                '<button class="btn ok-doc" data-id="' + d.user_id + '" style="padding:4px 8px;font-size:.8rem;margin-right:4px">Approve</button>' +
                '<button class="btn danger rej-doc" data-id="' + d.user_id + '" style="padding:4px 8px;font-size:.8rem">Reject</button>' :
                '<small>Processed</small>') +
              '</td></tr>';
          }).join("") + '</tbody></table></div>';

        document.querySelectorAll(".ok-doc").forEach(function (b) {
          b.addEventListener("click", async function () {
            await api("/api/admin/doctors/" + this.getAttribute("data-id") + "/review", { method: "POST", body: { status: "verified", note: "Approved by Admin" } });
            renderAdminTab("doctors");
          });
        });
        document.querySelectorAll(".rej-doc").forEach(function (b) {
          b.addEventListener("click", async function () {
            var reason = prompt("Enter reason for rejection/suspension:", "License details incomplete");
            if (reason) {
              await api("/api/admin/doctors/" + this.getAttribute("data-id") + "/review", { method: "POST", body: { status: "rejected", note: reason } });
              renderAdminTab("doctors");
            }
          });
        });
      } catch (x) { cnt.textContent = msg(x); }
    } else if (tab === "sos") {
      try {
        var sRes = await api("/api/admin/sos-alerts");
        cnt.innerHTML = '<h3>Live Emergency Distress & SOS Alert Log (' + sRes.total + ')</h3>' +
          '<div class="table-wrap"><table style="width:100%;font-size:.9rem">' +
          '<thead><tr><th>Timestamp</th><th>User</th><th>Contact</th><th>GPS Location</th><th>IP Address</th></tr></thead>' +
          '<tbody>' +
          sRes.items.map(function (a) {
            return '<tr><td>' + esc(a.timestamp.replace("T", " ").substring(0, 19)) + '</td>' +
              '<td><b>' + esc(a.user_name) + '</b></td>' +
              '<td>' + esc(a.user_phone) + '</td>' +
              '<td><code>' + esc(a.location_detail) + '</code></td>' +
              '<td>' + esc(a.ip) + '</td></tr>';
          }).join("") + '</tbody></table></div>';
      } catch (x) { cnt.textContent = msg(x); }
    } else if (tab === "audit") {
      try {
        var aRes = await api("/api/admin/audit");
        cnt.innerHTML = '<h3>Security & Audit Trail Log (' + aRes.total + ')</h3>' +
          '<div class="table-wrap"><table style="width:100%;font-size:.85rem">' +
          '<thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th><th>IP</th></tr></thead>' +
          '<tbody>' +
          aRes.items.map(function (a) {
            return '<tr><td>' + esc(a.at.replace("T", " ").substring(0, 19)) + '</td>' +
              '<td>ID ' + (a.actor_id || "Anon") + '</td>' +
              '<td><b>' + esc(a.action) + '</b></td>' +
              '<td>' + esc(a.detail) + '</td>' +
              '<td>' + esc(a.ip) + '</td></tr>';
          }).join("") + '</tbody></table></div>';
      } catch (x) { cnt.textContent = msg(x); }
    } else if (tab === "invites") {
      try {
        var invRes = await api("/api/admin/active-invite-key");
        cnt.innerHTML = '<h3>Master Admin Credentials & Invite Key Generator</h3>' +
          '<div class="disclaimer-banner">' +
          '<b>Single-Use Key Protocol:</b> As the master administrator (<code>shivxmu@gmail.com</code>), you control who can register as an administrator. Only ONE active invite key can exist at a time. Once used by a new admin, it is permanently consumed.' +
          '</div>' +
          '<div class="card form" style="margin:16px 0">' +
          '<p><b>Active Invite Key:</b> ' + (invRes.invite_key ? '<code style="font-size:1.3rem;font-weight:bold;color:var(--brand)">' + esc(invRes.invite_key) + '</code> (Expires: ' + esc(invRes.expires_at.substring(0, 16).replace("T", " ")) + ')' : '<span style="color:var(--sub)">No active key currently. Click below to generate one.</span>') + '</p>' +
          '<button class="btn" id="gen-key-btn" type="button">🔑 ' + esc(t("admin_gen_key")) + '</button>' +
          '</div>';

        $("#gen-key-btn").addEventListener("click", async function () {
          var created = await api("/api/admin/generate-invite-key", { method: "POST" });
          alert("New single-use Admin Invite Key generated:\\n\\n" + created.invite_key + "\\n\\nShare this key with the new admin. It is valid for 48 hours.");
          renderAdminTab("invites");
        });
      } catch (x) { cnt.textContent = msg(x); }
    }
  }

  /* ---------- router ---------- */
  var ROUTES = {
    home: home,
    talk: talk,
    hospitals: hospitals,
    danger: danger,
    consult: consult,
    login: login,
    register: register,
    "doctor-register": doctorRegister,
    doctor: doctor,
    account: account,
    terms: termsPage,
    "forgot-password": forgotPassword,
    "admin-login": function () { window.location.href = "/admin"; },
    "admin-register": function () { window.location.href = "/admin"; },
    admin: function () { window.location.href = "/admin"; }
  };
  function route() {
    stopPoll(); stopSpeech();
    var parts = (location.hash.replace(/^#\/?/, "") || "home").split("/");
    (ROUTES[parts[0]] || home)(parts[1]);
    header(); app.focus(); window.scrollTo(0, 0);
    checkTermsConsent();
  }
  window.addEventListener("hashchange", route);
  (async function init() { await loadLang(); await loadAuthConfig(); await loadVoicePacks(); await refreshMe(); chrome(); route(); })();
})();
