/*
 * Saimo TV - Carregador OTA Seguro para LG Smart TV 2016-2019 (webOS 3.5 / Chromium 38-53)
 * 100% ES5 puro (zero dependências externas).
 *
 * Recursos:
 *  - Dupla redundância SSL: GitHub Pages + GitHub API / jsDelivr CDN (certificado Sectigo nativo na LG 2017)
 *  - Timeout curto na descoberta para nunca atrasar a abertura do app
 *  - Verificação SHA-256: o saimo-tv.js baixado só roda se o hash bater com o do manifest
 *  - Cache da última versão OTA que funcionou (IndexedDB): abre sem baixar de novo e serve de
 *    rollback/offline em vez de voltar direto para a versão embutida no .ipk
 *  - Watchdog anti-travamento: se uma atualização OTA falhar ao iniciar, marca a tag como problemática
 *    e volta para a última versão boa (ou para a versão local do .ipk)
 *  - Tela de diagnóstico: Vermelho, Verde, Amarelo, Azul no controle (em até 4 s)
 */
(function () {
  "use strict";

  var CONFIG = {
    owner: "__OTA_OWNER__",
    repo: "__OTA_REPO__",
    baseVersion: "__BASE_VERSION__",
    baseBuild: Number("__BASE_BUILD__") || 1,
    pagesBase: "https://__OTA_OWNER__.github.io/__OTA_REPO__",
    apiLatest: "https://api.github.com/repos/__OTA_OWNER__/__OTA_REPO__/releases/latest",
    jsdelivrMainManifest: "https://cdn.jsdelivr.net/gh/__OTA_OWNER__/__OTA_REPO__@main/ota/manifest.json",
    jsdelivrTagPrefix: "https://cdn.jsdelivr.net/gh/__OTA_OWNER__/__OTA_REPO__@",
    localScript: "./saimo-tv.js",
    serviceInfo: "http://127.0.0.1:8999/info",
    serviceReset: "http://127.0.0.1:8999/pair/reset",
    loaderRevision: 2
  };

  window.__SAIMO_OTA_CONFIG__ = CONFIG;
  var STATE = window.__SAIMO_OTA_STATE__ = {
    mode: "checking",
    baseVersion: CONFIG.baseVersion,
    baseBuild: CONFIG.baseBuild,
    activeVersion: CONFIG.baseVersion,
    activeBuild: CONFIG.baseBuild,
    activeTag: "v" + CONFIG.baseVersion + "-b" + CONFIG.baseBuild,
    sourceMirror: "local",
    notes: "",
    status: "checking",
    hashCheck: "n/a",
    cacheTag: "",
    loaderRevision: CONFIG.loaderRevision
  };

  var BAD_TAG_KEY = "saimo_ota_bad_tag_v1";
  var LAST_GOOD_KEY = "saimo_ota_last_good_v1";
  var ERRLOG_KEY = "saimo_ota_errlog_v1";
  var IDB_NAME = "saimo-ota-cache";
  var IDB_STORE = "bundle";
  var IDB_KEY = "last-good";

  function storageGet(key) {
    try { return window.localStorage ? window.localStorage.getItem(key) : null; } catch (e) { return null; }
  }
  function storageSet(key, val) {
    try { if (window.localStorage) window.localStorage.setItem(key, String(val)); } catch (e) {}
  }
  function storageRemove(key) {
    try { if (window.localStorage) window.localStorage.removeItem(key); } catch (e) {}
  }

  /* ---------- Registro de erros (para a tela de diagnóstico) ---------- */
  var errLog = [];
  try { errLog = JSON.parse(storageGet(ERRLOG_KEY) || "[]") || []; } catch (e) { errLog = []; }
  function logError(msg) {
    try {
      var d = new Date();
      var stamp = d.getHours() + ":" + (d.getMinutes() < 10 ? "0" : "") + d.getMinutes();
      errLog.push(stamp + " " + String(msg).slice(0, 220));
      while (errLog.length > 12) errLog.shift();
      storageSet(ERRLOG_KEY, JSON.stringify(errLog));
    } catch (e) {}
  }
  if (window.addEventListener) {
    window.addEventListener("error", function (ev) {
      try {
        var src = ev && ev.filename ? String(ev.filename).split("/").pop() : "";
        logError((ev && ev.message ? ev.message : "erro") + (src ? " (" + src + ":" + (ev.lineno || 0) + ")" : ""));
      } catch (e) {}
    });
  }

  /* ---------- SHA-256 em ES5 puro (Chromium 38 não tem crypto.subtle em file://) ---------- */
  var SHA_K = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
  ];

  /* Codifica em UTF-8 já com o padding do SHA-256 (Uint8Array quando disponível: menos memória na TV) */
  function utf8Padded(str) {
    var n = 0, i, c, c2;
    for (i = 0; i < str.length; i++) {
      c = str.charCodeAt(i);
      if (c < 0x80) n += 1;
      else if (c < 0x800) n += 2;
      else if (c >= 0xd800 && c <= 0xdbff && i + 1 < str.length &&
               (c2 = str.charCodeAt(i + 1)) >= 0xdc00 && c2 <= 0xdfff) { n += 4; i++; }
      else n += 3;
    }
    var total = n + 9;
    total += (64 - (total % 64)) % 64;
    var out = typeof Uint8Array === "function" ? new Uint8Array(total) : new Array(total);
    if (!(typeof Uint8Array === "function")) for (i = 0; i < total; i++) out[i] = 0;
    var p = 0;
    for (i = 0; i < str.length; i++) {
      c = str.charCodeAt(i);
      if (c >= 0xd800 && c <= 0xdbff && i + 1 < str.length) {
        c2 = str.charCodeAt(i + 1);
        if (c2 >= 0xdc00 && c2 <= 0xdfff) {
          c = 0x10000 + ((c - 0xd800) << 10) + (c2 - 0xdc00);
          i++;
        }
      }
      if (c < 0x80) { out[p++] = c; }
      else if (c < 0x800) { out[p++] = 0xc0 | (c >> 6); out[p++] = 0x80 | (c & 63); }
      else if (c < 0x10000) { out[p++] = 0xe0 | (c >> 12); out[p++] = 0x80 | ((c >> 6) & 63); out[p++] = 0x80 | (c & 63); }
      else { out[p++] = 0xf0 | (c >> 18); out[p++] = 0x80 | ((c >> 12) & 63); out[p++] = 0x80 | ((c >> 6) & 63); out[p++] = 0x80 | (c & 63); }
    }
    out[p] = 0x80;
    var bitLenHi = Math.floor(n / 0x20000000);
    var bitLenLo = (n * 8) >>> 0;
    out[total - 8] = (bitLenHi >>> 24) & 255; out[total - 7] = (bitLenHi >>> 16) & 255;
    out[total - 6] = (bitLenHi >>> 8) & 255; out[total - 5] = bitLenHi & 255;
    out[total - 4] = (bitLenLo >>> 24) & 255; out[total - 3] = (bitLenLo >>> 16) & 255;
    out[total - 2] = (bitLenLo >>> 8) & 255; out[total - 1] = bitLenLo & 255;
    return out;
  }

  function sha256Hex(str) {
    var bytes = utf8Padded(String(str));

    var h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
    var h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
    var w = new Array(64);
    for (var off = 0; off < bytes.length; off += 64) {
      for (var t = 0; t < 16; t++) {
        var j = off + t * 4;
        w[t] = ((bytes[j] << 24) | (bytes[j + 1] << 16) | (bytes[j + 2] << 8) | bytes[j + 3]) | 0;
      }
      for (t = 16; t < 64; t++) {
        var x = w[t - 15], y = w[t - 2];
        var s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
        var s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
        w[t] = (w[t - 16] + s0 + w[t - 7] + s1) | 0;
      }
      var a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
      for (t = 0; t < 64; t++) {
        var S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        var ch = (e & f) ^ (~e & g);
        var t1 = (h + S1 + ch + SHA_K[t] + w[t]) | 0;
        var S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2 = (S0 + maj) | 0;
        h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      h0 = (h0 + a) | 0; h1 = (h1 + b) | 0; h2 = (h2 + c) | 0; h3 = (h3 + d) | 0;
      h4 = (h4 + e) | 0; h5 = (h5 + f) | 0; h6 = (h6 + g) | 0; h7 = (h7 + h) | 0;
    }
    var hs = [h0, h1, h2, h3, h4, h5, h6, h7], hex = "";
    for (var k = 0; k < 8; k++) hex += ("00000000" + (hs[k] >>> 0).toString(16)).slice(-8);
    return hex;
  }
  window.__saimoSha256 = sha256Hex;

  function isSha(v) { return /^[0-9a-f]{64}$/.test(String(v || "").toLowerCase()); }

  /* ---------- Versões ---------- */
  function parseVersionParts(v) {
    var s = String(v || "0").replace(/^v/i, "").split("-")[0].split(".");
    var out = [];
    for (var i = 0; i < 3; i++) {
      var n = parseInt(s[i], 10);
      out.push(isNaN(n) ? 0 : n);
    }
    return out;
  }

  function compareVerBuild(vA, bA, vB, bB) {
    var pa = parseVersionParts(vA);
    var pb = parseVersionParts(vB);
    for (var i = 0; i < 3; i++) {
      if (pa[i] !== pb[i]) return pa[i] > pb[i] ? 1 : -1;
    }
    var nbA = Number(bA) || 0;
    var nbB = Number(bB) || 0;
    if (nbA !== nbB) return nbA > nbB ? 1 : -1;
    return 0;
  }

  function parseTag(tag) {
    var m = /^v?(\d+\.\d+\.\d+)(?:-b(\d+))?/.exec(String(tag || "").trim());
    if (!m) return null;
    return { version: m[1], build: m[2] ? parseInt(m[2], 10) : 1, tag: String(tag).trim() };
  }

  /* ---------- Splash ---------- */
  var splashEl = null;
  function setSplash(msg) {
    try {
      if (!splashEl && document.body) {
        splashEl = document.createElement("div");
        splashEl.id = "saimo-ota-splash";
        splashEl.style.cssText =
          "position:fixed;left:0;right:0;bottom:28px;text-align:center;" +
          "color:rgba(255,255,255,0.72);font-family:sans-serif;font-size:20px;" +
          "z-index:99999;pointer-events:none;text-shadow:0 2px 6px rgba(0,0,0,0.9);";
        document.body.appendChild(splashEl);
      }
      if (splashEl) splashEl.textContent = msg;
    } catch (e) {}
  }

  function clearSplash() {
    try {
      if (splashEl && splashEl.parentNode) splashEl.parentNode.removeChild(splashEl);
      splashEl = null;
    } catch (e) {}
  }

  /* ---------- Rede ---------- */
  function xhrGet(url, timeoutMs, asJson, cb) {
    var done = false;
    var timer = null;
    function finish(err, data) {
      if (done) return;
      done = true;
      if (timer) clearTimeout(timer);
      cb(err, data);
    }
    try {
      var xhr = new XMLHttpRequest();
      xhr.open("GET", url, true);
      try { xhr.timeout = timeoutMs; } catch (e) {}
      xhr.onreadystatechange = function () {
        if (xhr.readyState !== 4) return;
        if (xhr.status >= 200 && xhr.status < 300 && xhr.responseText) {
          if (!asJson) { finish(null, xhr.responseText); return; }
          try {
            finish(null, JSON.parse(xhr.responseText));
          } catch (pe) {
            finish(pe, null);
          }
        } else {
          finish(new Error("HTTP " + xhr.status), null);
        }
      };
      xhr.onerror = function () { finish(new Error("Network error"), null); };
      xhr.ontimeout = function () { finish(new Error("Timeout"), null); };
      timer = setTimeout(function () {
        try { xhr.abort(); } catch (e) {}
        finish(new Error("Manual timeout"), null);
      }, timeoutMs + 200);
      xhr.send();
    } catch (e) {
      finish(e, null);
    }
  }
  function xhrGetJson(url, timeoutMs, cb) { xhrGet(url, timeoutMs, true, cb); }
  function xhrGetText(url, timeoutMs, cb) { xhrGet(url, timeoutMs, false, cb); }

  function appendScript(url, timeoutMs, onLoad, onFail) {
    var settled = false;
    var s = document.createElement("script");
    var timer = null;
    function done(ok, err) {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      s.onload = null;
      s.onerror = null;
      if (ok) onLoad(s);
      else onFail(err || new Error("Script load failed"), s);
    }
    s.type = "text/javascript";
    s.async = false;
    s.onload = function () { done(true); };
    s.onerror = function () { done(false, new Error("Script error: " + url)); };
    timer = setTimeout(function () { done(false, new Error("Script timeout: " + url)); }, timeoutMs);
    s.src = url;
    (document.head || document.documentElement || document.body).appendChild(s);
  }

  /* Executa código já verificado (inline: roda de forma síncrona ao ser inserido) */
  function injectCode(code, label) {
    var s = document.createElement("script");
    s.type = "text/javascript";
    s.__saimoSource = label;
    s.text = code + "\n//# sourceURL=saimo-tv-ota.js";
    (document.head || document.documentElement || document.body).appendChild(s);
    return s;
  }

  /* ---------- Cache IndexedDB da última versão boa ---------- */
  function idbOpen(cb) {
    var idb = null;
    try { idb = window.indexedDB || window.webkitIndexedDB || null; } catch (e) { idb = null; }
    if (!idb) { cb(null); return; }
    var called = false;
    function once(db) { if (!called) { called = true; cb(db); } }
    try {
      var req = idb.open(IDB_NAME, 1);
      req.onupgradeneeded = function () {
        try { req.result.createObjectStore(IDB_STORE); } catch (e) {}
      };
      req.onsuccess = function () { once(req.result); };
      req.onerror = function () { once(null); };
      setTimeout(function () { once(null); }, 2500);
    } catch (e) { once(null); }
  }

  function cacheGet(cb) {
    idbOpen(function (db) {
      if (!db) { cb(null); return; }
      var called = false;
      function once(v) { if (!called) { called = true; try { db.close(); } catch (e) {} cb(v); } }
      try {
        var r = db.transaction(IDB_STORE, "readonly").objectStore(IDB_STORE).get(IDB_KEY);
        r.onsuccess = function () {
          var v = r.result;
          once(v && v.code && v.tag && isSha(v.sha256) ? v : null);
        };
        r.onerror = function () { once(null); };
      } catch (e) { once(null); }
    });
  }

  function cacheWrite(value, cb) {
    idbOpen(function (db) {
      if (!db) { if (cb) cb(false); return; }
      try {
        var tx = db.transaction(IDB_STORE, "readwrite");
        var st = tx.objectStore(IDB_STORE);
        if (value) st.put(value, IDB_KEY); else st["delete"](IDB_KEY);
        tx.oncomplete = function () { try { db.close(); } catch (e) {} if (cb) cb(true); };
        tx.onerror = function () { try { db.close(); } catch (e) {} if (cb) cb(false); };
      } catch (e) { if (cb) cb(false); }
    });
  }

  /* ---------- Carregamento ---------- */
  function loadLocalFallback(mode, reason) {
    STATE.mode = mode || "local";
    STATE.activeVersion = CONFIG.baseVersion;
    STATE.activeBuild = CONFIG.baseBuild;
    STATE.activeTag = "v" + CONFIG.baseVersion + "-b" + CONFIG.baseBuild;
    STATE.sourceMirror = "local";
    STATE.status = reason || "local";
    clearSplash();
    appendScript(CONFIG.localScript, 15000, function () {}, function () {});
  }

  /* Tenta a última versão OTA boa guardada no cache; senão, a versão local do .ipk */
  function loadCachedOrLocal(mode, reason) {
    var badTag = storageGet(BAD_TAG_KEY);
    cacheGet(function (cached) {
      if (
        cached &&
        cached.tag !== badTag &&
        compareVerBuild(cached.version, cached.build, CONFIG.baseVersion, CONFIG.baseBuild) > 0 &&
        sha256Hex(cached.code) === String(cached.sha256).toLowerCase()
      ) {
        STATE.cacheTag = cached.tag;
        runVerifiedCode(cached, cached.code, "cache", true, reason);
        return;
      }
      if (cached && compareVerBuild(cached.version, cached.build, CONFIG.baseVersion, CONFIG.baseBuild) <= 0) {
        cacheWrite(null);
      }
      loadLocalFallback(mode, reason);
    });
  }

  function runVerifiedCode(meta, code, mirrorName, fromCache, reason, label) {
    setSplash("Saimo TV v" + meta.version + " · iniciando atualização OTA...");
    var otaBootError = false;
    function onBootError() {
      if (!window.__saimoTVIniciado) otaBootError = true;
    }
    if (window.addEventListener) window.addEventListener("error", onBootError);

    try {
      injectCode(code, label || (mirrorName + ":" + meta.tag));
    } catch (e) {
      otaBootError = true;
      logError("OTA " + meta.tag + ": " + (e && e.message ? e.message : e));
    }

    var checks = 0;
    var verifyTimer = setInterval(function () {
      checks++;
      if (window.__saimoTVIniciado) {
        clearInterval(verifyTimer);
        if (window.removeEventListener) window.removeEventListener("error", onBootError);
        clearSplash();
        STATE.mode = fromCache ? "ota-cache" : "ota";
        STATE.activeVersion = meta.version;
        STATE.activeBuild = meta.build;
        STATE.activeTag = meta.tag;
        STATE.sourceMirror = mirrorName;
        STATE.notes = meta.notes || "";
        STATE.status = fromCache ? ("cache" + (reason ? ":" + reason : "")) : "active";
        storageSet(LAST_GOOD_KEY, JSON.stringify({
          version: meta.version,
          build: meta.build,
          tag: meta.tag,
          notes: meta.notes || "",
          preferMirror: fromCache ? "github-pages" : mirrorName
        }));
        if (!fromCache) {
          cacheWrite({
            version: meta.version,
            build: meta.build,
            tag: meta.tag,
            notes: meta.notes || "",
            sha256: String(meta.sha256).toLowerCase(),
            code: code,
            savedAt: Date.now()
          }, function (ok) { STATE.cacheTag = ok ? meta.tag : STATE.cacheTag; });
        }
        return;
      }
      if (otaBootError || checks >= 18) {
        clearInterval(verifyTimer);
        if (window.removeEventListener) window.removeEventListener("error", onBootError);
        logError("OTA " + meta.tag + " não iniciou (" + (otaBootError ? "erro" : "tempo esgotado") + ") — rollback");
        storageSet(BAD_TAG_KEY, meta.tag);
        storageRemove(LAST_GOOD_KEY);
        if (fromCache) cacheWrite(null);
        STATE.mode = "local-rollback";
        STATE.status = "rollback-from-" + meta.tag;
        if (window.__SAIMO_OTA_NO_RELOAD__) {
          loadLocalFallback("local-rollback", "rollback-from-" + meta.tag);
        } else {
          try { window.location.reload(); } catch (e) { loadLocalFallback("local-rollback", "rollback"); }
        }
      }
    }, 150);
  }

  function tryDownloadCandidate(meta, urls, idx) {
    if (idx >= urls.length) {
      logError("Download OTA " + meta.tag + " falhou em todos os espelhos (hash: " + STATE.hashCheck + ")");
      loadCachedOrLocal("local-fallback", "remote-download-failed");
      return;
    }
    var url = urls[idx];
    var mirrorName = url.indexOf("jsdelivr") >= 0 ? "jsdelivr" : "github-pages";
    setSplash("Saimo TV v" + meta.version + " · baixando atualização OTA...");
    xhrGetText(url, 25000, function (err, text) {
      if (err || !text) {
        tryDownloadCandidate(meta, urls, idx + 1);
        return;
      }
      var got = sha256Hex(text);
      if (got !== String(meta.sha256).toLowerCase()) {
        STATE.hashCheck = "divergente (" + mirrorName + ")";
        logError("SHA-256 divergente em " + mirrorName + " para " + meta.tag);
        tryDownloadCandidate(meta, urls, idx + 1);
        return;
      }
      STATE.hashCheck = "ok";
      runVerifiedCode(meta, text, mirrorName, false, "", url);
    });
  }

  function startRemote(meta, preferSectigo) {
    var pagesScript = CONFIG.pagesBase + "/saimo-tv.js?v=" + encodeURIComponent(meta.tag);
    var jsdelivrScript = CONFIG.jsdelivrTagPrefix + encodeURIComponent(meta.tag) + "/ota/saimo-tv.js";
    var urls = preferSectigo ? [jsdelivrScript, pagesScript] : [pagesScript, jsdelivrScript];
    tryDownloadCandidate(meta, urls, 0);
  }

  function handleManifestResult(meta, preferSectigo) {
    if (!meta || !meta.version || !meta.tag) {
      loadCachedOrLocal("local-offline", "offline-fallback");
      return;
    }

    var cmp = compareVerBuild(meta.version, meta.build, CONFIG.baseVersion, CONFIG.baseBuild);
    STATE.latestVersion = meta.version;
    STATE.latestBuild = meta.build;
    STATE.latestTag = meta.tag;

    if (cmp <= 0) {
      cacheWrite(null);
      loadLocalFallback("local", "up-to-date");
      return;
    }

    var badTag = storageGet(BAD_TAG_KEY);
    if (badTag && badTag === meta.tag) {
      loadCachedOrLocal("local-rollback", "skipped-bad-" + meta.tag);
      return;
    }

    function withHash(m) {
      if (!isSha(m.sha256)) {
        STATE.hashCheck = "sem hash no manifest";
        logError("Manifest de " + m.tag + " sem SHA-256: OTA ignorado por segurança");
        loadCachedOrLocal("local", "no-hash");
        return;
      }
      cacheGet(function (cached) {
        if (cached && cached.tag === m.tag && String(cached.sha256).toLowerCase() === String(m.sha256).toLowerCase() &&
            sha256Hex(cached.code) === String(m.sha256).toLowerCase()) {
          STATE.hashCheck = "ok (cache)";
          STATE.cacheTag = cached.tag;
          runVerifiedCode(m, cached.code, "cache", true, "");
          return;
        }
        startRemote(m, preferSectigo);
      });
    }

    if (isSha(meta.sha256)) {
      withHash(meta);
      return;
    }
    // Ex.: descoberta via GitHub API (sem hash) -> busca o manifest daquela tag no jsDelivr
    xhrGetJson(CONFIG.jsdelivrTagPrefix + encodeURIComponent(meta.tag) + "/ota/manifest.json", 4000, function (err, data) {
      if (!err && data && data.tag === meta.tag) meta.sha256 = String(data.sha256 || "");
      withHash(meta);
    });
  }

  function manifestMeta(d) {
    return {
      version: String(d.version),
      build: Number(d.build) || 1,
      tag: String(d.tag),
      notes: String(d.notes || ""),
      sha256: String(d.sha256 || "").toLowerCase()
    };
  }

  function discoverRemoteManifest() {
    var ts = Date.now();
    // 1. GitHub Pages (sem atraso de cache)
    xhrGetJson(CONFIG.pagesBase + "/manifest.json?t=" + ts, 4000, function (err1, data1) {
      if (!err1 && data1 && data1.version && data1.tag) {
        handleManifestResult(manifestMeta(data1), false);
        return;
      }

      // 2. GitHub API Releases Latest (Sectigo CA - aceito em todas as LG 2017)
      xhrGetJson(CONFIG.apiLatest, 4000, function (err2, data2) {
        if (!err2 && data2 && data2.tag_name) {
          var parsed = parseTag(data2.tag_name);
          if (parsed) {
            handleManifestResult({
              version: parsed.version,
              build: parsed.build,
              tag: parsed.tag,
              notes: String(data2.body || ""),
              sha256: ""
            }, true);
            return;
          }
        }

        // 3. jsDelivr @main manifest (Sectigo CA - sem limite da GitHub API)
        xhrGetJson(CONFIG.jsdelivrMainManifest, 4000, function (err3, data3) {
          if (!err3 && data3 && data3.version && data3.tag) {
            handleManifestResult(manifestMeta(data3), true);
            return;
          }

          // 4. Tudo falhou -> última versão boa do cache, ou a local
          loadCachedOrLocal("local-offline", "offline-fallback");
        });
      });
    });
  }

  /* ---------- Tela de diagnóstico (Vermelho, Verde, Amarelo, Azul) ---------- */
  var DIAG_SEQ = [403, 404, 405, 406];
  var diagPos = 0, diagLastKey = 0, diagEl = null;

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function closeDiag() {
    try { if (diagEl && diagEl.parentNode) diagEl.parentNode.removeChild(diagEl); } catch (e) {}
    diagEl = null;
  }

  function renderDiag(serviceInfo) {
    if (!diagEl) return;
    var cached = STATE.cacheTag || "(vazio)";
    var rows = [
      ["Modo", STATE.mode],
      ["Situação", STATE.status],
      ["Versão ativa", STATE.activeTag + " (" + STATE.sourceMirror + ")"],
      ["Versão do .ipk", "v" + STATE.baseVersion + "-b" + STATE.baseBuild + " · loader r" + CONFIG.loaderRevision],
      ["Última publicada", STATE.latestTag || "(não consultada)"],
      ["Hash SHA-256", STATE.hashCheck],
      ["Cache OTA", cached],
      ["Tag marcada como ruim", storageGet(BAD_TAG_KEY) || "(nenhuma)"],
      ["Saimo Connect", serviceInfo
        ? (serviceInfo.name + " · ID " + String(serviceInfo.id || "").slice(0, 8) + " · celulares autorizados: " + (serviceInfo.trustedCount != null ? serviceInfo.trustedCount : "?"))
        : "serviço não respondeu"]
    ];
    var html = "<div style='font-size:30px;font-weight:bold;color:#4fe3d0;margin-bottom:14px'>Saimo TV · Diagnóstico</div><table style='border-collapse:collapse;width:100%'>";
    for (var i = 0; i < rows.length; i++) {
      html += "<tr><td style='padding:4px 18px 4px 0;color:rgba(255,255,255,.65);white-space:nowrap'>" + esc(rows[i][0]) +
        "</td><td style='padding:4px 0'>" + esc(rows[i][1]) + "</td></tr>";
    }
    html += "</table><div style='margin-top:16px;color:rgba(255,255,255,.65)'>Últimos erros:</div><div style='font-family:monospace;font-size:17px;line-height:1.4;max-height:220px;overflow:hidden'>";
    if (!errLog.length) html += "(nenhum)";
    for (var k = errLog.length - 1; k >= 0; k--) html += esc(errLog[k]) + "<br>";
    html += "</div><div style='margin-top:16px;color:rgba(255,255,255,.55);font-size:18px'>OK ou Voltar fecha · Vermelho limpa os erros · Verde esquece os celulares autorizados</div>";
    diagEl.innerHTML = html;
  }

  function openDiag() {
    if (diagEl || !document.body) return;
    diagEl = document.createElement("div");
    diagEl.id = "saimo-ota-diag";
    diagEl.style.cssText =
      "position:fixed;left:60px;top:50px;right:60px;z-index:100000;background:rgba(8,11,18,0.96);" +
      "border:2px solid #4fe3d0;border-radius:14px;padding:26px 32px;color:#fff;font-family:sans-serif;" +
      "font-size:21px;line-height:1.35;box-shadow:0 10px 40px rgba(0,0,0,.7)";
    document.body.appendChild(diagEl);
    renderDiag(null);
    xhrGetJson(CONFIG.serviceInfo, 1500, function (err, info) { renderDiag(err ? null : info); });
  }

  function onDiagKey(ev) {
    var code = ev.keyCode || ev.which || 0;
    if (diagEl) {
      if (code === 403) {
        errLog = []; storageRemove(ERRLOG_KEY); renderDiag(null);
        xhrGetJson(CONFIG.serviceInfo, 1500, function (err, info) { renderDiag(err ? null : info); });
      } else if (code === 404) {
        xhrGetJson(CONFIG.serviceReset, 1500, function () {
          xhrGetJson(CONFIG.serviceInfo, 1500, function (err, info) { renderDiag(err ? null : info); });
        });
      }
      else if (code === 461 || code === 27 || code === 13 || code === 8) closeDiag();
      try { ev.preventDefault(); ev.stopPropagation(); } catch (e) {}
      return;
    }
    var now = Date.now();
    if (now - diagLastKey > 4000) diagPos = 0;
    if (code === DIAG_SEQ[diagPos]) {
      diagPos++;
      diagLastKey = now;
      if (diagPos === DIAG_SEQ.length) { diagPos = 0; openDiag(); }
    } else {
      diagPos = code === DIAG_SEQ[0] ? 1 : 0;
      diagLastKey = now;
    }
  }
  if (window.addEventListener) window.addEventListener("keydown", onDiagKey, true);
  window.__saimoOtaDiag = openDiag;

  function startOtaBoot() {
    setSplash("Saimo TV · verificando atualizações...");
    discoverRemoteManifest();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startOtaBoot);
  } else {
    startOtaBoot();
  }
})();
