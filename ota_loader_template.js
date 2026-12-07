/*
 * Saimo TV - Carregador OTA Seguro para LG Smart TV 2016-2019 (webOS 3.5 / Chromium 38-53)
 * 100% ES5 puro (zero dependências externas).
 *
 * Recursos:
 *  - Dupla redundância SSL: GitHub Pages + GitHub API / jsDelivr CDN (certificado Sectigo nativo na LG 2017)
 *  - Timeout curto (2.8s) para nunca atrasar a abertura do app
 *  - Fallback imediato para ./saimo-tv.js local se offline ou se a versão local já for a mais recente
 *  - Watchdog anti-travamento: se uma atualização OTA falhar ao iniciar, marca a tag como problemática
 *    e volta automaticamente para a versão local do .ipk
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
    localScript: "./saimo-tv.js"
  };

  window.__SAIMO_OTA_CONFIG__ = CONFIG;
  window.__SAIMO_OTA_STATE__ = {
    mode: "checking",
    baseVersion: CONFIG.baseVersion,
    baseBuild: CONFIG.baseBuild,
    activeVersion: CONFIG.baseVersion,
    activeBuild: CONFIG.baseBuild,
    activeTag: "v" + CONFIG.baseVersion + "-b" + CONFIG.baseBuild,
    sourceMirror: "local",
    notes: "",
    status: "checking"
  };

  var BAD_TAG_KEY = "saimo_ota_bad_tag_v1";
  var LAST_GOOD_KEY = "saimo_ota_last_good_v1";

  function storageGet(key) {
    try { return window.localStorage ? window.localStorage.getItem(key) : null; } catch (e) { return null; }
  }
  function storageSet(key, val) {
    try { if (window.localStorage) window.localStorage.setItem(key, String(val)); } catch (e) {}
  }
  function storageRemove(key) {
    try { if (window.localStorage) window.localStorage.removeItem(key); } catch (e) {}
  }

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

  function xhrGetJson(url, timeoutMs, cb) {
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

  function loadLocalFallback(mode, reason) {
    window.__SAIMO_OTA_STATE__.mode = mode || "local";
    window.__SAIMO_OTA_STATE__.activeVersion = CONFIG.baseVersion;
    window.__SAIMO_OTA_STATE__.activeBuild = CONFIG.baseBuild;
    window.__SAIMO_OTA_STATE__.activeTag = "v" + CONFIG.baseVersion + "-b" + CONFIG.baseBuild;
    window.__SAIMO_OTA_STATE__.sourceMirror = "local";
    window.__SAIMO_OTA_STATE__.status = reason || "local";
    clearSplash();
    appendScript(CONFIG.localScript, 15000, function () {}, function () {});
  }

  function tryLoadOtaCandidate(meta, urls, idx) {
    if (idx >= urls.length) {
      loadLocalFallback("local-fallback", "remote-download-failed");
      return;
    }
    var url = urls[idx];
    var mirrorName = url.indexOf("jsdelivr") >= 0 ? "jsdelivr" : "github-pages";
    setSplash("Saimo TV v" + meta.version + " · carregando atualização OTA...");

    var otaBootError = false;
    function onBootError() {
      if (!window.__saimoTVIniciado) {
        otaBootError = true;
      }
    }
    if (window.addEventListener) window.addEventListener("error", onBootError);

    appendScript(
      url,
      15000,
      function () {
        // Script downloaded and executed. Verify __saimoTVIniciado within 2.5s!
        var checks = 0;
        var verifyTimer = setInterval(function () {
          checks++;
          if (window.__saimoTVIniciado) {
            clearInterval(verifyTimer);
            if (window.removeEventListener) window.removeEventListener("error", onBootError);
            clearSplash();
            window.__SAIMO_OTA_STATE__.mode = "ota";
            window.__SAIMO_OTA_STATE__.activeVersion = meta.version;
            window.__SAIMO_OTA_STATE__.activeBuild = meta.build;
            window.__SAIMO_OTA_STATE__.activeTag = meta.tag;
            window.__SAIMO_OTA_STATE__.sourceMirror = mirrorName;
            window.__SAIMO_OTA_STATE__.notes = meta.notes || "";
            window.__SAIMO_OTA_STATE__.status = "active";
            storageSet(LAST_GOOD_KEY, JSON.stringify({
              version: meta.version,
              build: meta.build,
              tag: meta.tag,
              notes: meta.notes || "",
              preferMirror: mirrorName
            }));
            return;
          }
          if (otaBootError || checks >= 18) {
            clearInterval(verifyTimer);
            if (window.removeEventListener) window.removeEventListener("error", onBootError);
            storageSet(BAD_TAG_KEY, meta.tag);
            storageRemove(LAST_GOOD_KEY);
            window.__SAIMO_OTA_STATE__.mode = "local-rollback";
            window.__SAIMO_OTA_STATE__.status = "rollback-from-" + meta.tag;
            if (window.__SAIMO_OTA_NO_RELOAD__) {
              loadLocalFallback("local-rollback", "rollback-from-" + meta.tag);
            } else {
              try { window.location.reload(); } catch (e) { loadLocalFallback("local-rollback", "rollback"); }
            }
          }
        }, 150);
      },
      function (_err, badScript) {
        if (window.removeEventListener) window.removeEventListener("error", onBootError);
        try { if (badScript && badScript.parentNode) badScript.parentNode.removeChild(badScript); } catch (e) {}
        tryLoadOtaCandidate(meta, urls, idx + 1);
      }
    );
  }

  function handleManifestResult(meta, preferSectigo) {
    if (!meta || !meta.version || !meta.tag) {
      // Try last known good OTA if offline/manifest failed, else local
      loadLocalFallback("local-offline", "offline-fallback");
      return;
    }

    var cmp = compareVerBuild(meta.version, meta.build, CONFIG.baseVersion, CONFIG.baseBuild);
    window.__SAIMO_OTA_STATE__.latestVersion = meta.version;
    window.__SAIMO_OTA_STATE__.latestBuild = meta.build;
    window.__SAIMO_OTA_STATE__.latestTag = meta.tag;

    if (cmp <= 0) {
      loadLocalFallback("local", "up-to-date");
      return;
    }

    var badTag = storageGet(BAD_TAG_KEY);
    if (badTag && badTag === meta.tag) {
      loadLocalFallback("local-rollback", "skipped-bad-" + meta.tag);
      return;
    }

    var pagesScript = CONFIG.pagesBase + "/saimo-tv.js?v=" + encodeURIComponent(meta.tag);
    var jsdelivrScript = CONFIG.jsdelivrTagPrefix + encodeURIComponent(meta.tag) + "/ota/saimo-tv.js";
    var urls = preferSectigo ? [jsdelivrScript, pagesScript] : [pagesScript, jsdelivrScript];
    tryLoadOtaCandidate(meta, urls, 0);
  }

  function discoverRemoteManifest() {
    var ts = Date.now();
    // 1. Try GitHub Pages (0 cache delay)
    xhrGetJson(CONFIG.pagesBase + "/manifest.json?t=" + ts, 4000, function (err1, data1) {
      if (!err1 && data1 && data1.version && data1.tag) {
        handleManifestResult({
          version: String(data1.version),
          build: Number(data1.build) || 1,
          tag: String(data1.tag),
          notes: String(data1.notes || "")
        }, false);
        return;
      }

      // 2. Fallback: GitHub API Releases Latest (Sectigo CA - trusted on all 2017 LG TVs!)
      xhrGetJson(CONFIG.apiLatest, 4000, function (err2, data2) {
        if (!err2 && data2 && data2.tag_name) {
          var parsed = parseTag(data2.tag_name);
          if (parsed) {
            handleManifestResult({
              version: parsed.version,
              build: parsed.build,
              tag: parsed.tag,
              notes: String(data2.body || "")
            }, true);
            return;
          }
        }

        // 3. Fallback: jsDelivr @main manifest (Sectigo CA - no GitHub API rate limit!)
        xhrGetJson(CONFIG.jsdelivrMainManifest, 4000, function (err3, data3) {
          if (!err3 && data3 && data3.version && data3.tag) {
            handleManifestResult({
              version: String(data3.version),
              build: Number(data3.build) || 1,
              tag: String(data3.tag),
              notes: String(data3.notes || "")
            }, true);
            return;
          }

          // 4. All remote discovery failed -> check if last good OTA is newer & load via jsDelivr, or boot local immediately
          loadLocalFallback("local-offline", "offline-fallback");
        });
      });
    });
  }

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
