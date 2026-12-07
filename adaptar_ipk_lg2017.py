#!/usr/bin/env python3
"""
Adaptador universal e resiliente do Saimo TV (.ipk) para Smart TVs LG antigas
(2016-2019 / webOS 3.0, 3.5, 4.0, 4.5 / Chromium 38-53).

Compatível com v3.3.5, v3.5.6 e futuras atualizações oficiais (detecção automática
de identificadores minificados do Rollup/Vite).

Uso:
    python adaptar_ipk_lg2017.py SaimoTV-LG.ipk [SaimoTV-LG-2017-webOS35.ipk]
"""
import sys
import os
import re
import io
import json
import tarfile

DIR_HERE = os.path.dirname(os.path.abspath(__file__))
POLYFILL_REF = os.path.join(DIR_HERE, "polyfill_header.js")
SERVICE_JS_REF = os.path.join(DIR_HERE, "saimo_service.js")
OTA_LOADER_REF = os.path.join(DIR_HERE, "ota_loader_template.js")


def detect_symbols(code):
    """Auto-detect minified global variable names so patches survive future Vite builds."""
    syms = {}

    m = re.search(r'([a-zA-Z0-9_$]+)\.currentScreen==="player"', code)
    syms["STATE"] = m.group(1) if m else "I"

    m = re.search(r'([a-zA-Z0-9_$]+)\.fetchDestaques\(\)', code)
    syms["CAT"] = m.group(1) if m else "B"

    m = re.search(r'(?<![.\w])(?!this\b)([a-zA-Z0-9_$]+)\.getAllProgress\(\)', code)
    syms["PREFS"] = m.group(1) if m else "oe"

    m = re.search(r'\{key:"focusFirstItem",value:function focusFirstItem\(\)\{[^}]+&&([a-zA-Z0-9_$]+)\.focus\(', code)
    if not m:
        m = re.search(r'([a-zA-Z0-9_$]+)\.setTrap\(this\.nextEpisodeOverlay\)', code)
    syms["NAV"] = m.group(1) if m else "V"

    m = re.search(r'var ([a-zA-Z0-9_$]+)=\{nomeDoAparelho:', code)
    syms["BRIDGE"] = m.group(1) if m else "RT"

    m = re.search(r'new ([a-zA-Z0-9_$]+)\("Continuar assistindo"', code)
    syms["RAIL"] = m.group(1) if m else "ke"

    m = re.search(r'function ([a-zA-Z0-9_$]+)\(\)\{if\(!window\.__saimoTVIniciado\)', code)
    syms["BOOT_FN"] = m.group(1) if m else "tp"

    m = re.search(r'function ([a-zA-Z0-9_$]+)\(\)\{[^}]{0,350}document\.documentElement\.style\.zoom=[^}]+\}', code)
    syms["ZOOM_FN"] = m.group(1) if m else "un"

    m = re.search(r'([a-zA-Z0-9_$]+)\(this,"chaveAtual",""\);', code)
    syms["DEF_PROP"] = m.group(1) if m else "T"

    m = re.search(r'var ([a-zA-Z0-9_$]+)="principal"', code)
    syms["PROF_DEFAULT"] = m.group(1) if m else '"principal"'

    m = re.search(r'([a-zA-Z0-9_$]+)\.hasStreamAddons\(\)', code)
    syms["ADDONS"] = m.group(1) if m else "pe"

    m = re.search(
        r'([a-zA-Z0-9_$]+)=\(\([a-zA-Z0-9_$]+=[a-zA-Z0-9_$]+==null\?void 0:[a-zA-Z0-9_$]+\.episodes\)==null\?void 0:[a-zA-Z0-9_$]+\['
        + re.escape(syms["STATE"])
        + r'\.currentEpisodeIndex\]\)',
        code,
    )
    syms["EP_VAR"] = m.group(1) if m else "L"

    return syms


def build_saimo_connect_bridge(syms, app_version, ota_build=1):
    S = syms["STATE"]
    H = syms["CAT"]
    EE = syms["PREFS"]
    W = syms["NAV"]
    BB = syms["BRIDGE"]
    PDEF = syms["PROF_DEFAULT"]

    return f"""
function __initSaimoConnectLG() {{
  if (window.__saimoConnectLGIniciado) return;
  window.__saimoConnectLGIniciado = true;
  window.__SAIMO_LG2017_VERSION__ = "{app_version}";
  window.__SAIMO_LG2017_BUILD__ = {int(ota_build)};

  /* Automatic update check (OTA repo when OTA loader is active, else official GitHub releases) */
  window.__saimoUpdateInfo = {{
    current: "{app_version}",
    currentBuild: {int(ota_build)},
    latest: null,
    latestBuild: null,
    hasUpdate: false,
    isOtaMode: Boolean(window.__SAIMO_OTA_CONFIG__),
    notas: "",
    checked: false
  }};

  window.__saimoFormatUpdateStatus = function() {{
    var ui = window.__saimoUpdateInfo || {{ current: "{app_version}", currentBuild: {int(ota_build)}, hasUpdate: false, checked: false }};
    var otaCfg = window.__SAIMO_OTA_CONFIG__;
    var otaSt = window.__SAIMO_OTA_STATE__;
    if (otaCfg) {{
      if (ui.hasUpdate) {{
        return "Nova v" + ui.latest + " pronta! OK para aplicar agora (OTA)";
      }}
      if (otaSt && otaSt.mode === "ota") {{
        return "v" + ui.current + " \\xB7 OTA ativo \\u2713 (Base IPK v" + otaSt.baseVersion + ")";
      }}
      if (otaSt && otaSt.mode === "local-offline") {{
        return "v" + ui.current + " \\xB7 Modo offline (OTA volta com internet)";
      }}
      return ui.checked
        ? ("v" + ui.current + " \\xB7 Atualizado via OTA \\u2713 (OK para checar)")
        : ("v" + ui.current + " \\xB7 OTA ativado (OK para checar)");
    }}
    return ui.hasUpdate
      ? ("Nova vers\\xE3o " + ui.latest + " dispon\\xEDvel! Rode Atualizar_SaimoTV_LG2017.bat no PC")
      : (ui.checked ? ("v" + ui.current + " \\xB7 Atualizado \\u2713") : ("v" + ui.current + " \\xB7 OK para checar"));
  }};

  window.__saimoCheckUpdates = function(cb) {{
    try {{
      var cur = String("{app_version}").trim();
      var curBuild = {int(ota_build)};
      var cmpVB = function(vA, bA, vB, bB) {{
        var pa = String(vA || "0").replace(/^v/i, "").split("-")[0].split(".").map(Number);
        var pb = String(vB || "0").replace(/^v/i, "").split("-")[0].split(".").map(Number);
        for (var k = 0; k < Math.max(pa.length, pb.length); k++) {{
          var va = pa[k] || 0, vb = pb[k] || 0;
          if (va !== vb) return va > vb ? 1 : -1;
        }}
        var nbA = Number(bA) || 0, nbB = Number(bB) || 0;
        if (nbA !== nbB) return nbA > nbB ? 1 : -1;
        return 0;
      }};

      var applyResult = function(lat, latBuild, notas, isOta) {{
        if (lat) {{
          var hasUpd = cmpVB(lat, latBuild, cur, curBuild) > 0;
          window.__saimoUpdateInfo = {{
            current: cur,
            currentBuild: curBuild,
            latest: lat,
            latestBuild: latBuild,
            hasUpdate: hasUpd,
            isOtaMode: isOta,
            notas: String(notas || ""),
            checked: true
          }};
          if (hasUpd && !window.__saimoUpdateToastShown) {{
            window.__saimoUpdateToastShown = true;
            try {{
              var toast = document.createElement("div");
              toast.id = "saimo-lg-update-toast";
              toast.style.cssText = "position:absolute;right:48px;bottom:40px;z-index:9999;pointer-events:none;background:rgba(14,20,32,0.95);border:2px solid #4fe3d0;color:#fff;padding:18px 26px;border-radius:14px;font-size:24px;line-height:1.35;box-shadow:0 8px 30px rgba(0,0,0,0.65);max-width:760px;";
              toast.innerHTML = isOta
                ? ("<strong style='color:#4fe3d0'>Atualiza\\xE7\\xE3o OTA pronta: v" + lat + "</strong><br>Reinicie o app (ou pressione OK em <b>Ajustes \\u2192 Sistema \\u2192 Atualiza\\xE7\\xF5es</b>).")
                : ("<strong style='color:#4fe3d0'>Atualiza\\xE7\\xE3o dispon\\xEDvel: v" + lat + "</strong><br>Execute <b>Atualizar_SaimoTV_LG2017.bat</b> no PC para atualizar.");
              document.body && document.body.appendChild(toast);
              setTimeout(function() {{ if (toast.parentNode) toast.parentNode.removeChild(toast); }}, 9000);
            }} catch (et) {{}}
          }}
        }} else {{
          window.__saimoUpdateInfo.checked = true;
        }}
        if (typeof cb === "function") cb(window.__saimoUpdateInfo);
      }};

      var otaCfg = window.__SAIMO_OTA_CONFIG__;
      if (otaCfg && otaCfg.pagesBase) {{
        fetch(otaCfg.pagesBase + "/manifest.json?t=" + Date.now())
          .then(function(r) {{ return r.ok ? r.json() : null; }})
          .then(function(d) {{
            if (d && d.version) {{
              applyResult(String(d.version).trim(), Number(d.build) || 1, d.notes || "", true);
              return;
            }}
            return fetch(otaCfg.apiLatest)
              .then(function(r2) {{ return r2.ok ? r2.json() : null; }})
              .then(function(d2) {{
                var m = d2 && d2.tag_name && /^v?(\\d+\\.\\d+\\.\\d+)(?:-b(\\d+))?/.exec(String(d2.tag_name));
                if (m) {{
                  applyResult(m[1], m[2] ? parseInt(m[2], 10) : 1, d2.body || "", true);
                  return;
                }}
                return fetch(otaCfg.jsdelivrMainManifest)
                  .then(function(r3) {{ return r3.ok ? r3.json() : null; }})
                  .then(function(d3) {{
                    if (d3 && d3.version) applyResult(String(d3.version).trim(), Number(d3.build) || 1, d3.notes || "", true);
                    else applyResult(null, 0, "", true);
                  }});
              }});
          }})
          .catch(function() {{ applyResult(null, 0, "", true); }});
      }} else {{
        fetch("https://github.com/SaimoTV/saimo-downloads/releases/latest/download/versao.json?t=" + Date.now())
          .then(function(r) {{ return r.ok ? r.json() : null; }})
          .then(function(d) {{
            if (d && d.versao) applyResult(String(d.versao).trim(), 1, d.notas || "", false);
            else applyResult(null, 0, "", false);
          }})
          .catch(function() {{ applyResult(null, 0, "", false); }});
      }}
    }} catch (e) {{}}
  }};
  setTimeout(function() {{ window.__saimoCheckUpdates(); }}, 9000);

  /* LG QuickStart+ wakeup check: re-check OTA when TV wakes from standby */
  var lastWakeCheck = Date.now();
  function onTvResumeCheckOta() {{
    var now = Date.now();
    if (now - lastWakeCheck < 5 * 60 * 1000) return;
    lastWakeCheck = now;
    if (window.__SAIMO_OTA_CONFIG__ && window.__saimoCheckUpdates) {{
      window.__saimoCheckUpdates(function(ui) {{
        if (ui && ui.hasUpdate && typeof window.__saimoOpenOtaPrompt === "function") {{
          var scr = ({S} && {S}.currentScreen) || "home";
          if (scr !== "player" && scr !== "live") {{
            window.__saimoOpenOtaPrompt(ui.latest);
          }}
        }}
      }});
    }}
  }}
  document.addEventListener("visibilitychange", function() {{
    if (document.visibilityState === "visible") onTvResumeCheckOta();
  }});
  document.addEventListener("webOSRelaunch", onTvResumeCheckOta);

  var ws = null;
  var lastCmdHash = "";
  var lastCmdTime = 0;

  function buildCurrentState() {{
    var v = document.getElementById("tv-video");
    var scr = ({S} && {S}.currentScreen) || "home";
    var mode = scr === "live" ? "live" : (scr === "player" ? "vod" : "idle");
    var playing = Boolean(v && !v.paused && mode !== "idle");
    var title = "";
    var subtitle = "";
    var channel = "";
    if (mode === "live" && {S}.currentChannel) {{
      channel = {S}.currentChannel.name || "";
      title = channel;
    }} else if (mode === "vod" && {S}.currentVOD) {{
      title = {S}.currentVOD.title || "";
      if ({S}.currentVOD.isSeries) {{
        subtitle = "T" + (({S}.currentSeasonIndex || 0) + 1) + " E" + (({S}.currentEpisodeIndex || 0) + 1);
      }}
    }}
    return {{
      t: "state",
      mode: mode,
      playing: playing,
      screen: scr,
      multi: false,
      tvAudio: true,
      phoneAudio: false,
      volume: v ? Math.round((v.volume != null ? v.volume : 1) * 100) : 100,
      muted: Boolean(v && v.muted),
      title: title,
      subtitle: subtitle,
      channel: channel,
      pos: v && v.currentTime ? Math.round(v.currentTime) : 0,
      dur: v && v.duration && isFinite(v.duration) ? Math.round(v.duration) : 0
    }};
  }}

  function pushStateToService() {{
    var st = buildCurrentState();
    if (ws && ws.readyState === 1) {{
      try {{ ws.send(JSON.stringify(st)); }} catch (e) {{}}
    }}
  }}

  function fireKey(keyCode) {{
    try {{
      var ev;
      if (typeof KeyboardEvent === "function") {{
        try {{
          ev = new KeyboardEvent("keydown", {{ bubbles: true, cancelable: true, keyCode: keyCode, which: keyCode }});
        }} catch (e1) {{}}
      }}
      if (!ev) {{
        ev = document.createEvent("Events");
        ev.initEvent("keydown", true, true);
      }}
      try {{
        Object.defineProperty(ev, "keyCode", {{ get: function() {{ return keyCode; }} }});
        Object.defineProperty(ev, "which", {{ get: function() {{ return keyCode; }} }});
      }} catch (e2) {{
        ev.keyCode = keyCode;
        ev.which = keyCode;
      }}
      window.dispatchEvent(ev);
    }} catch (e) {{}}
  }}

  function findActiveInput() {{
    var act = document.activeElement;
    if (act && (act.tagName === "INPUT" || act.tagName === "TEXTAREA")) return act;
    var cur = {W} && {W}.getCurrent && {W}.getCurrent();
    if (cur && (cur.tagName === "INPUT" || cur.tagName === "TEXTAREA")) return cur;
    var scrEl = document.querySelector(".tv-screen:not(.hidden)");
    if (scrEl) {{
      var inp = scrEl.querySelector("input, textarea");
      if (inp) return inp;
    }}
    return null;
  }}

  function triggerInputEvents(inp) {{
    if (!inp) return;
    try {{ inp.dispatchEvent(new Event("input", {{ bubbles: true }})); }} catch (e) {{}}
    try {{ inp.dispatchEvent(new Event("change", {{ bubbles: true }})); }} catch (e) {{}}
  }}

  function handleRemoteKey(rawCode) {{
    var code = String(rawCode || "").toUpperCase();
    if (code === "UP") {{ fireKey(38); }}
    else if (code === "DOWN") {{ fireKey(40); }}
    else if (code === "LEFT") {{ fireKey(37); }}
    else if (code === "RIGHT") {{ fireKey(39); }}
    else if (code === "OK" || code === "ENTER") {{ fireKey(13); }}
    else if (code === "BACK") {{ fireKey(461); }}
    else if (code === "HOME") {{ {S}.setScreen("home"); }}
    else if (code === "MENU") {{
      var tab = document.querySelector(".tv-menu-tab.active") || document.querySelector(".tv-menu-tab");
      if (tab && {W} && {W}.focus) {W}.focus(tab);
    }}
    else if (code === "CH_UP") {{
      if ({S}.currentScreen !== "live") {S}.setScreen("live");
      else fireKey(427);
    }}
    else if (code === "CH_DOWN") {{
      if ({S}.currentScreen !== "live") {S}.setScreen("live");
      else fireKey(428);
    }}
    else if (code === "PLAY" || code === "PAUSE" || code === "PLAYPAUSE") {{
      var v = document.getElementById("tv-video");
      if (v) {{ v.paused ? v.play() : v.pause(); }}
    }}
    else if (code === "DEL") {{
      var inp = findActiveInput();
      if (inp && inp.value) {{
        inp.value = inp.value.slice(0, -1);
        triggerInputEvents(inp);
      }}
    }}
    else if (code === "CLEAR") {{
      var inp2 = findActiveInput();
      if (inp2) {{
        inp2.value = "";
        triggerInputEvents(inp2);
      }}
    }}
    else if (/^[0-9]$/.test(code)) {{
      fireKey(48 + parseInt(code, 10));
    }}
    setTimeout(pushStateToService, 100);
  }}

  function handlePlayVodOrMedia(msg) {{
    var rawTitle = String(msg.title || msg.titulo || "Vídeo").trim();
    var cleanTitle = rawTitle.replace(/\\s*[-·]\\s*T\\d+\\s*E\\d+.*$/i, "").trim() || rawTitle;
    var seasonNum = Number(msg.temporada || msg.season) || 0;
    var epNum = Number(msg.episodio || msg.episode) || 0;
    var isSeries = Boolean(msg.isSeries || seasonNum > 0 || epNum > 0 || msg.tipo === "s");
    if (isSeries && seasonNum <= 0) seasonNum = 1;
    if (isSeries && epNum <= 0) epNum = 1;

    var directUrl = String(msg.url || (msg.fonte && msg.fonte.url) || "").trim();
    var letter = String(msg.letter || msg.letra || (cleanTitle ? cleanTitle.charAt(0).toUpperCase() : "A")).trim();
    var startTime = Number(msg.startTime || msg.pos) || 0;

    var pool = ({H} && {H}.getSearchPool && {H}.getSearchPool()) || [];
    var existing = pool.find(function(item) {{
      return item && item.title && (item.title.toLowerCase() === cleanTitle.toLowerCase());
    }});

    var vod = existing ? Object.assign({{}}, existing) : {{
      id: msg.key || ("vod_" + cleanTitle),
      title: cleanTitle,
      year: String(msg.year || msg.ano || ""),
      letra: letter,
      isSeries: isSeries,
      sources: [],
      seasons: []
    }};
    vod.isSeries = isSeries;
    if (letter && !vod.letra) vod.letra = letter;
    var castPoster = String(msg.poster || msg.capa || msg.image || msg.thumb || "").trim();
    if (castPoster && !vod.poster) vod.poster = castPoster;
    if (!vod.poster && {H} && {H}.fichasMap) {{
      var _fm = {H}.fichasMap.get(cleanTitle);
      if (_fm && _fm.poster) vod.poster = _fm.poster;
    }}

    if (startTime > 30 && cleanTitle && {EE} && {EE}.saveProgress) {{
      try {{
        var _sp = {{
          title: cleanTitle,
          position: startTime,
          duration: Math.max(startTime + 600, 3600),
          percent: 10,
          updatedAt: Date.now()
        }};
        if (vod.poster) _sp.poster = vod.poster;
        if (isSeries) {{ _sp.season = seasonNum; _sp.episode = epNum; }}
        {EE}.saveProgress(_sp);
      }} catch (e) {{}}
    }}

    if (directUrl && !isSeries) {{
      vod.sources = [directUrl];
      {S}.currentVariantIndex = 0;
      {S}.setScreen("player", {{ vod: vod }});
      setTimeout(pushStateToService, 300);
      return;
    }}

    if (isSeries && {H} && {H}.resolveSeriesEpisodes) {{
      if (vod.seasons && vod.seasons.length <= 1 && (!vod.seasons[0] || !vod.seasons[0].episodes || vod.seasons[0].episodes.length <= 1)) {{
        vod.seasons = [];
      }}
      {H}.resolveSeriesEpisodes(vod).then(function() {{
        var seasons = vod.seasons || [];
        if (seasons.length === 0 && directUrl) {{
          vod.seasons = [{{
            seasonNumber: seasonNum,
            episodes: [{{
              episodeNumber: epNum,
              title: "Episódio " + epNum,
              sources: [directUrl]
            }}]
          }}];
          {S}.currentSeasonIndex = 0;
          {S}.currentEpisodeIndex = 0;
          {S}.currentVariantIndex = 0;
          {S}.setScreen("player", {{ vod: vod }});
          setTimeout(pushStateToService, 300);
          return;
        }}
        var sIdx = seasons.findIndex(function(s) {{ return Number(s.seasonNumber) === seasonNum; }});
        if (sIdx < 0) sIdx = Math.max(0, Math.min(seasonNum - 1, seasons.length - 1));
        var eps = (seasons[sIdx] && seasons[sIdx].episodes) || [];
        var eIdx = eps.findIndex(function(ep) {{ return Number(ep.episodeNumber) === epNum; }});
        if (eIdx < 0) eIdx = Math.max(0, Math.min(epNum - 1, eps.length - 1));
        if (directUrl && eps[eIdx]) {{
          eps[eIdx].sources = [directUrl].concat((eps[eIdx].sources || []).filter(function(u) {{ return u !== directUrl; }}));
        }}
        {S}.currentSeasonIndex = Math.max(0, sIdx);
        {S}.currentEpisodeIndex = Math.max(0, eIdx);
        {S}.currentVariantIndex = 0;
        {S}.setScreen("player", {{ vod: vod }});
        setTimeout(pushStateToService, 300);
      }}).catch(function() {{
        if (directUrl) {{
          vod.seasons = [{{
            seasonNumber: seasonNum,
            episodes: [{{
              episodeNumber: epNum,
              title: "Episódio " + epNum,
              sources: [directUrl]
            }}]
          }}];
          {S}.currentSeasonIndex = 0;
          {S}.currentEpisodeIndex = 0;
        }} else {{
          {S}.currentSeasonIndex = Math.max(0, seasonNum - 1);
          {S}.currentEpisodeIndex = Math.max(0, epNum - 1);
        }}
        {S}.currentVariantIndex = 0;
        {S}.setScreen("player", {{ vod: vod }});
      }});
    }} else {{
      {S}.currentVariantIndex = 0;
      {S}.setScreen("player", {{ vod: vod }});
      setTimeout(pushStateToService, 300);
    }}
  }}

  function handleCommand(msg) {{
    if (!msg || typeof msg !== "object") return;
    var now = Date.now();
    var h = JSON.stringify(msg);
    if (h === lastCmdHash && now - lastCmdTime < 120) return;
    lastCmdHash = h;
    lastCmdTime = now;

    var t = String(msg.t || "");
    if (t === "key") {{
      handleRemoteKey(msg.code || msg.key);
    }} else if (/^(UP|DOWN|LEFT|RIGHT|OK|ENTER|BACK|HOME|MENU|CH_UP|CH_DOWN|DEL|CLEAR|PLAY|PAUSE)$/i.test(t)) {{
      handleRemoteKey(t);
    }} else if (t === "playVod" || t === "playMedia") {{
      handlePlayVodOrMedia(msg);
    }} else if (t === "playPause") {{
      var v = document.getElementById("tv-video");
      if (v) {{ v.paused ? v.play() : v.pause(); }}
      setTimeout(pushStateToService, 100);
    }} else if (t === "seek") {{
      var v2 = document.getElementById("tv-video");
      if (v2) {{
        if (typeof msg.delta === "number") v2.currentTime = Math.max(0, (v2.currentTime || 0) + msg.delta);
        else if (typeof msg.set === "number") v2.currentTime = Math.max(0, msg.set);
        else if (typeof msg.pos === "number") v2.currentTime = Math.max(0, msg.pos);
      }}
      setTimeout(pushStateToService, 100);
    }} else if (t === "volume") {{
      var v3 = document.getElementById("tv-video");
      if (v3) {{
        if (typeof msg.mute === "boolean") v3.muted = msg.mute;
        if (typeof msg.set === "number") v3.volume = Math.max(0, Math.min(1, msg.set / 100));
        else if (typeof msg.delta === "number") v3.volume = Math.max(0, Math.min(1, (v3.volume || 1) + msg.delta / 100));
      }}
      setTimeout(pushStateToService, 100);
    }} else if (t === "text") {{
      var val = msg.value != null ? String(msg.value) : (msg.text != null ? String(msg.text) : "");
      var inp = findActiveInput();
      if (!inp) {{
        {S}.setScreen("search");
        setTimeout(function() {{
          var sInp = findActiveInput();
          if (sInp) {{ sInp.value = val; triggerInputEvents(sInp); }}
        }}, 100);
      }} else {{
        inp.value = val;
        triggerInputEvents(inp);
      }}
    }} else if (t === "activeScreen") {{
      var scrMap = ["home", "live", "ondemand", "guide", "events", "radios", "search", "favorites", "settings"];
      var target = msg.screen || (typeof msg.idx === "number" ? scrMap[msg.idx] : null);
      if (target) {S}.setScreen(target);
      setTimeout(pushStateToService, 150);
    }} else if (t === "tune") {{
      var chQuery = String(msg.channel || "").toLowerCase().trim();
      var ensureCh = ({S}.channels && {S}.channels.length > 0) ? Promise.resolve({S}.channels) : {H}.fetchChannels().then(function(list) {{ {S}.channels = list; return list; }});
      ensureCh.then(function(list) {{
        var found = list.find(function(c) {{
          return (c.name && c.name.toLowerCase() === chQuery) || String(c.number) === chQuery;
        }}) || list.find(function(c) {{
          return c.name && c.name.toLowerCase().indexOf(chQuery) >= 0;
        }}) || (typeof msg.idx === "number" ? list[msg.idx] : null);
        if (found) {S}.setScreen("live", {{ channel: found }});
        else {S}.setScreen("live");
        setTimeout(pushStateToService, 300);
      }});
    }} else if (t === "dados") {{
      try {{
        var profId = (localStorage.getItem("saimo-perfil-ativo") || {PDEF});
        if ({BB} && {BB}.juntarNoPerfil) {BB}.juntarNoPerfil(profId, msg);
        if (msg.listas && {BB} && {BB}.aplicarListas) {BB}.aplicarListas(msg.listas);
        if ((msg.addons || msg.debrid) && {BB} && {BB}.aplicarAddons) {BB}.aplicarAddons(msg);
        if ({BB} && {BB}.avisarTelas) {BB}.avisarTelas();
      }} catch (e) {{}}
    }}
  }}

  function startLunaService() {{
    try {{
      var BridgeClass = window.WebOSServiceBridge || window.PalmServiceBridge;
      if (typeof BridgeClass === "function") {{
        var bridge = new BridgeClass();
        window.__saimoLunaBridge = bridge;
        bridge.onservicecallback = function(resStr) {{
          try {{
            var res = typeof resStr === "string" ? JSON.parse(resStr) : resStr;
            if (res && res.ip) {{
              window.__SAIMO_CONNECT_URL__ = "http://" + res.ip + ":" + (res.port || 8999) + "/addons";
            }}
            if (res && res.event === "command" && res.payload) {{
              handleCommand(res.payload);
            }}
          }} catch (e) {{}}
        }};
        bridge.call("luna://br.com.saimo.tv.service/start", JSON.stringify({{ subscribe: true }}));
      }}
    }} catch (e) {{}}
  }}

  function connectLocalWs() {{
    if (typeof WebSocket !== "function") return;
    try {{
      if (ws && (ws.readyState === 0 || ws.readyState === 1)) return;
      ws = new WebSocket("ws://127.0.0.1:8999/?role=tv");
      ws.onopen = function() {{ pushStateToService(); }};
      ws.onmessage = function(evt) {{
        try {{ handleCommand(JSON.parse(evt.data)); }} catch (e) {{}}
      }};
      ws.onclose = function() {{ ws = null; }};
      ws.onerror = function() {{}};
    }} catch (e) {{}}
  }}

  startLunaService();
  setTimeout(connectLocalWs, 800);
  setInterval(function() {{
    if (!ws || ws.readyState > 1) {{
      startLunaService();
      connectLocalWs();
    }} else {{
      pushStateToService();
    }}
  }}, 4000);

  if ({S} && {S}.on) {{
    {S}.on("screen-changed", function() {{ setTimeout(pushStateToService, 100); }});
  }}
}}
"""


def patch_js_code(code, polyfill_header, app_version="3.5.6", ota_build=1):
    if "SAIMO TV - LG webOS 3.0/3.5/4.0" in code:
        print("[SKIP] saimo-tv.js já parece adaptado.")
        return code

    syms = detect_symbols(code)
    S = syms["STATE"]
    H = syms["CAT"]
    EE = syms["PREFS"]
    W = syms["NAV"]
    RAIL = syms["RAIL"]
    BOOT = syms["BOOT_FN"]
    ZOOM = syms["ZOOM_FN"]
    DP = syms["DEF_PROP"]
    EP_VAR = syms["EP_VAR"]
    print(f"[INFO] Símbolos detectados: STATE={S}, CAT={H}, PREFS={EE}, NAV={W}, RAIL={RAIL}, ZOOM={ZOOM}, BOOT={BOOT}, DEF_PROP={DP}, EP_VAR={EP_VAR}")

    # 1. Replace Vite new URL("fonts/...", ...).href and img/fundo.jpg in CSS
    code = re.sub(r"""['"]\+new URL\("fonts/Roboto-Regular\.ttf",[^)]+\)\.href\+['"]""", "./fonts/Roboto-Regular.ttf", code)
    code = re.sub(r"""['"]\+new URL\("fonts/Roboto-Medium\.ttf",[^)]+\)\.href\+['"]""", "./fonts/Roboto-Medium.ttf", code)
    code = re.sub(r"""['"]\+new URL\("img/fundo\.jpg",[^)]+\)\.href\+['"]""", "./img/fundo.jpg", code)

    # 2. Separate html & body for GPU transform: scale(sx, sy) on 1280x720 webOS 3.5 viewport
    code = code.replace(
        "body,html{width:1920px;height:1080px;overflow:hidden;",
        "html{width:100%;height:100%;overflow:hidden;background:#070709}body{position:absolute;top:0;left:0;width:1920px;height:1080px;overflow:hidden;-webkit-transform-origin:0 0;transform-origin:0 0;"
    )
    code = code.replace("position:fixed", "position:absolute")
    code = code.replace('position:"fixed"', 'position:"absolute"')

    # 3. Replace zoom function (Bs / un) with GPU-accelerated body transform scale(sx, sy)
    zoom_pat = r'function ' + re.escape(ZOOM) + r'\(\)\{[^}]{0,400}document\.documentElement\.style\.zoom=[^}]+\}'
    new_zoom = (
        f'function {ZOOM}(){{'
        'var r=arguments.length>0&&arguments[0]!==undefined?arguments[0]:window;'
        'var docEl=document.documentElement;'
        'if(docEl){docEl.style.zoom="";docEl.style.width="100%";docEl.style.height="100%";docEl.style.overflow="hidden";}'
        'var e=r.innerWidth||(docEl&&docEl.clientWidth)||(r.screen&&r.screen.width)||1280;'
        'var t=r.innerHeight||(docEl&&docEl.clientHeight)||(r.screen&&r.screen.height)||720;'
        'if(e===1920&&r.screen&&r.screen.width&&r.screen.width<1920)e=r.screen.width;'
        'if(t===1080&&r.screen&&r.screen.height&&r.screen.height<1080)t=r.screen.height;'
        'var sx=Math.max(0.4,Math.min(4,e/1920)),sy=Math.max(0.4,Math.min(4,t/1080));'
        'window.__saimoScaleX=sx;window.__saimoScaleY=sy;window.__saimoScale=Math.min(sx,sy);'
        'var b=document.body;'
        'if(b){'
        'b.style.zoom="";b.style.position="absolute";b.style.top="0px";b.style.left="0px";'
        'b.style.width="1920px";b.style.height="1080px";b.style.overflow="hidden";'
        'var tr="scale("+sx.toFixed(6)+","+sy.toFixed(6)+")";'
        'b.style.webkitTransformOrigin="0 0";b.style.transformOrigin="0 0";'
        'b.style.webkitTransform=tr;b.style.transform=tr;'
        '}'
        '}'
    )
    code, n = re.subn(zoom_pat, lambda _m: new_zoom, code, count=1)
    assert n == 1, "Falha ao adaptar função de escala/zoom!"
    print("[OK] Escala GPU 1280x720 (transform: scale) aplicada.")

    # 4. Deterministic Row-by-Row Smart TV Navigation (W/V.move) + Scale-aware scrollToElement
    move_pat = r'\{key:"move",value:function move\(e\)\{var [a-zA-Z0-9_$]+=this;if\(!this\.currentElement\)\{.*?return n\?\(this\.focus\(n\),!0\):!1;\}\}'
    new_move = (
        '{key:"move",value:function move(e){'
        'var _this10=this;'
        'if(!this.currentElement){var o=this.getFocusables();return o.length>0?(this.focus(o[0]),!0):!1;}'
        'var t=this.currentElement.getAttribute("data-nav-".concat(e));'
        'if(t){if(t==="none")return!0;var _o6=document.getElementById(t);if(_o6)return this.focus(_o6),!0;}'
        'var _isVis=function(el){return!!(el&&el.offsetParent!==null&&(!el.closest||!el.closest(".hidden"))&&el.style.display!=="none"&&el.style.visibility!=="hidden");};'
        'var _navIn=function(container){'
        'var all=container.querySelectorAll(\'[data-nav="true"]:not([disabled]):not([data-nav-disabled="true"])\');'
        'var out=[];for(var k=0;k<all.length;k++){if(_isVis(all[k]))out.push(all[k]);}return out;'
        '};'
        'var _pickBestX=function(items,curX){'
        'if(!items||!items.length)return null;'
        'var vw=(window.innerWidth||1280);'
        'var best=null,bestD=1/0,inViewBest=null,inViewD=1/0;'
        'for(var k=0;k<items.length;k++){'
        'var r=_this10.getRect(items[k]);'
        'var d=Math.abs(r.center.x-curX);'
        'if(d<bestD){bestD=d;best=items[k];}'
        'if(r.x+r.width>10&&r.x<vw-10&&d<inViewD){inViewD=d;inViewBest=items[k];}'
        '}'
        'return inViewBest||best||items[0];'
        '};'
        'if(!this.trapContainer){'
        'var _scr=document.querySelector(".tv-screen:not(.hidden)");'
        'var _menu=document.querySelector(".tv-menu-global");'
        'var _menuOpen=!!(_menu&&_menu.style.display!=="none"&&_isVis(_menu));'
        'var _curRect=this.getRect(this.currentElement);'
        'var _ROW_SEL=".tv-rail, .tv-category-chips, .tv-filtros, .tv-ondemand-pager, .tv-ficha-actions, .tv-osd-buttons";'
        'if(_menuOpen&&_menu.contains(this.currentElement)){'
        'var _mItems=_navIn(_menu);var _mi=_mItems.indexOf(this.currentElement);'
        'if(e==="left"){if(_mi>0)this.focus(_mItems[_mi-1]);return!0;}'
        'if(e==="right"){if(_mi>=0&&_mi+1<_mItems.length)this.focus(_mItems[_mi+1]);return!0;}'
        'if(e==="up")return!0;'
        'if(e==="down"&&_scr){'
        'var _allRows=_scr.querySelectorAll(_ROW_SEL);'
        'for(var _r0=0;_r0<_allRows.length;_r0++){'
        'if(!_isVis(_allRows[_r0]))continue;'
        'var _ri0=_navIn(_allRows[_r0]);'
        'if(_ri0.length){this.focus(_pickBestX(_ri0,_curRect.center.x));return!0;}'
        '}'
        'var _sItems=_navIn(_scr);'
        'if(_sItems.length){this.focus(_sItems[0]);return!0;}'
        'return!0;'
        '}'
        '}'
        'var _curRow=this.currentElement.closest&&this.currentElement.closest(_ROW_SEL);'
        'if(_curRow){'
        'var _rowItems=_navIn(_curRow);var _idx=_rowItems.indexOf(this.currentElement);'
        'if(e==="left"){if(_idx>0)this.focus(_rowItems[_idx-1]);return!0;}'
        'if(e==="right"){if(_idx>=0&&_idx+1<_rowItems.length)this.focus(_rowItems[_idx+1]);return!0;}'
        'if((e==="up"||e==="down")&&_scr){'
        'var _rawRows=_scr.querySelectorAll(_ROW_SEL);var _rows=[];'
        'for(var _rk=0;_rk<_rawRows.length;_rk++){'
        'if(!_isVis(_rawRows[_rk]))continue;'
        'if(_navIn(_rawRows[_rk]).length>0)_rows.push(_rawRows[_rk]);'
        '}'
        'var _rIdx=_rows.indexOf(_curRow);'
        'if(_rIdx>=0){'
        'if(e==="up"){'
        'if(_rIdx>0){'
        'var _prevItems=_navIn(_rows[_rIdx-1]);'
        'if(_prevItems.length){this.focus(_pickBestX(_prevItems,_curRect.center.x));return!0;}'
        '}else if(_menuOpen){'
        'var _mTab=_menu.querySelector(".tv-menu-tab.active");'
        'var _mAll=_navIn(_menu);'
        'var _mTarget=(_mTab&&_isVis(_mTab))?_mTab:_pickBestX(_mAll,_curRect.center.x);'
        'if(_mTarget){this.focus(_mTarget);return!0;}'
        '}'
        'return!0;'
        '}'
        'if(e==="down"){'
        'if(_rIdx+1<_rows.length){'
        'var _nextItems=_navIn(_rows[_rIdx+1]);'
        'if(_nextItems.length){this.focus(_pickBestX(_nextItems,_curRect.center.x));return!0;}'
        '}'
        'return!0;'
        '}'
        '}'
        '}'
        '}'
        '}'
        'var i=this.getRect(this.currentElement);'
        'var _allCand=this.getFocusables().filter(function(o){return o!==_this10.currentElement;});'
        'var _menuEl=document.querySelector(".tv-menu-global");'
        'var _scrCand=!this.trapContainer&&_menuEl?_allCand.filter(function(o){return!_menuEl.contains(o);}):_allCand;'
        'var _findClosest=function(list){'
        'var best=null,bestD=1/0;'
        'for(var k=0;k<list.length;k++){'
        'var l=_this10.getRect(list[k]);'
        'if(!_this10.isInDirection(i,l,e))continue;'
        'var c=_this10.calculateDistance(i,l,e);'
        'if(c<bestD){bestD=c;best=list[k];}'
        '}'
        'return best;'
        '};'
        'var n=_findClosest(_scrCand);'
        'if(!n&&e==="up"&&!this.trapContainer&&_menuEl&&_menuEl.style.display!=="none"){'
        'var _mt=_menuEl.querySelector(".tv-menu-tab.active");'
        'n=(_mt&&_isVis(_mt))?_mt:_findClosest(_allCand);'
        '}'
        'return n?(this.focus(n),!0):!1;'
        '}}'
    )
    code, n = re.subn(move_pat, lambda _m: new_move, code, count=1)
    assert n == 1, "Falha ao adaptar navegação W/V.move!"
    print("[OK] Navegação determinística fileira-por-fileira aplicada.")

    # Scale-aware scrollToElement (Rollup-proof: handles v3.3.5, v3.5.6, v3.5.9 & future builds!)
    scroll_pat = r'\{key:"scrollToElement",value:function scrollToElement\(e\)\{.*?[a-zA-Z0-9_$]+\.scrollTop=[a-zA-Z0-9_$]+;\}\}\}'
    new_scroll = (
        '{key:"scrollToElement",value:function scrollToElement(e){'
        'var _scX=(this.escala?this.escala():1)*(window.__saimoScaleX||1);'
        'var _scY=(this.escala?this.escala():1)*(window.__saimoScaleY||1);'
        'var i=e.closest(".tv-rail-items, .tv-scroll-h, .tv-category-chips");'
        'if(i){var o=i.getBoundingClientRect(),l=e.getBoundingClientRect();i.scrollLeft=Math.max(0,i.scrollLeft+(l.left-o.left-(o.width/2-l.width/2))/_scX);}'
        'var s=e.closest(".tv-screen-scroll, .tv-scroll-v, .tv-escolha-lista");'
        'if(s&&s.classList.contains("com-hero")){'
        'var _row=e.closest(".tv-rail, .tv-category-chips, .tv-filtros, .tv-ondemand-pager, .tv-radio-linha, .tv-eventos-linha")||e;'
        'var _topAnchor=s.getBoundingClientRect().top+10;'
        'var _targetTop=s.scrollTop+(_row.getBoundingClientRect().top-_topAnchor)/_scY;'
        'if(e.closest(".tv-category-chips, .tv-filtros"))_targetTop=0;'
        's.scrollTop=Math.max(0,_targetTop);'
        '}else if(s){'
        'var _o10=s.getBoundingClientRect(),_l7=e.getBoundingClientRect();'
        'var _c1=s.scrollTop+(_l7.top-_o10.top-(_o10.height/2-_l7.height/2))/_scY;'
        'var _rail=e.closest(".tv-rail");var _firstRail=null;'
        'var _rails=s.querySelectorAll(".tv-rail");'
        'for(var _ri=0;_ri<_rails.length;_ri++){if(_rails[_ri].offsetParent!==null&&_rails[_ri].style.display!=="none"){_firstRail=_rails[_ri];break;}}'
        'if(e.closest(".tv-category-chips, .tv-filtros")||(_rail&&_rail===_firstRail)||_c1<260)_c1=0;'
        's.scrollTop=Math.max(0,_c1);'
        '}'
        '}}'
    )
    code, n1 = re.subn(scroll_pat, lambda _m: new_scroll, code, count=1)
    assert n1 == 1, "Falha ao adaptar scrollToElement!"
    print("[OK] scrollToElement com escala GPU + .com-hero aplicado.")

    # 5. Player OSD: 2.5s auto-hide on seek, 6s when browsing bottom buttons; 1-click Down from video -> bottom menu; Back hides OSD first
    osd_show_pat = r'this\.hideTimer=setTimeout\(function\(\)\{([a-zA-Z0-9_$]+)\.hide\(\);\},5e3\);'
    code, n = re.subn(
        osd_show_pat,
        r'this.hideTimer=setTimeout(function(){\1.hide();},this.isButtonFocused&&this.isButtonFocused()?6000:2500);',
        code,
        count=1
    )
    if n:
        print("[OK] Timer do OSD ajustado (2.5s na barra / 6s nos botões).")

    # Smooth v3.5.6 player Down/Up/Back keys: Down opens directly into bottom menu, Up hides OSD from seekbar, Back hides OSD before leaving to Ficha
    v356_player_keys = 'if(l)e.preventDefault(),e.stopPropagation(),this.osd.show(),!u||!h&&!f?this.osd.focusSeekbar():h&&this.osd.focusFirstButton();else if(a)e.preventDefault(),e.stopPropagation(),this.osd.show(),(!u||!h&&!f||f)&&this.osd.focusSeekbar();'
    new_v356_player_keys = 'if(l)e.preventDefault(),e.stopPropagation(),this.osd.show(),this.osd.focusFirstButton();else if(a)e.preventDefault(),e.stopPropagation(),f?(this.osd.show(),this.osd.focusSeekbar()):u?this.osd.hide():(this.osd.show(),this.osd.focusSeekbar());'
    if v356_player_keys in code:
        code = code.replace(v356_player_keys, new_v356_player_keys, 1)
        code = code.replace(
            f':d&&(e.preventDefault(),{S}.setScreen("ficha"));',
            f':d&&(e.preventDefault(),e.stopPropagation(),e.stopImmediatePropagation(),u?this.osd.hide():{S}.setScreen("ficha"));',
            1
        )
        print("[OK] Controle do Player v3.5.6 aprimorado (Baixo -> menu direto, Cima/Voltar -> fecha barra).")

    # 6. Hide empty #tv-sub-overlay (no permanent black stripe across movies/series!)
    code, n_sub = re.subn(
        r'(this\.subOverlayEl\.style\.cssText="position:absolute; left:8%; right:8%; "\.concat\(.*?" white-space:pre-line;"\));',
        r'\1.concat(this.subOverlayEl.textContent?"":" display:none;");',
        code,
        count=1
    )
    assert n_sub == 1, "Falha ao adaptar aplicarEstiloDaLegenda!"
    code = code.replace(
        'this.currentExtSubIndex=-1,this.subOverlayEl.textContent="";',
        'this.currentExtSubIndex=-1,this.subOverlayEl.textContent="",this.subOverlayEl.style.display="none";',
        1
    )
    code, _ = re.subn(
        r'([a-zA-Z0-9_$]+)\.subOverlayEl\.textContent!==a&&\(\1\.subOverlayEl\.textContent=a\);',
        r'\1.subOverlayEl.textContent!==a&&(\1.subOverlayEl.textContent=a,\1.subOverlayEl.style.display=a?"block":"none");',
        code,
        count=1
    )
    print("[OK] Faixa preta vazia de legenda (#tv-sub-overlay) corrigida.")

    # 7. Timestamp isolation in PlayerScreen (Avatar 58:00 -> Vingadores 00:00) + Auto-next cast support
    code = code.replace(
        f'{DP}(this,"chaveAtual","");{DP}(this,"tituloAtual","");',
        f'{DP}(this,"chaveAtual","");{DP}(this,"tituloAtual","");{DP}(this,"playingVod",null);{DP}(this,"playingSeasonIdx",0);{DP}(this,"playingEpisodeIdx",0);',
        1
    )
    code = code.replace(
        'case 0:this.aplicarEstiloDaLegenda(),this.element.classList.remove("hidden");',
        'case 0:clearInterval(this.saveProgressTimer);this.saveProgressTimer=null;this.currentTime=0;this.duration=0;this.isPlaying=!1;this.playingVod=null;this.aplicarEstiloDaLegenda(),this.element.classList.remove("hidden");',
        1
    )
    # Patch resume case (store playingVod, reset currentTime before seek check, seek(0) if no own progress)
    case21_pat = r'(case \d+:[a-zA-Z0-9_$]+\.esconder\(\);)(.*?)(this\.player\.seek\([a-zA-Z0-9_$]+\.position\)\)),this\.isPlaying=!0,this\.startProgressTracker\(\);'
    m21 = re.search(case21_pat, code)
    assert m21, "Falha ao encontrar bloco de retomada do PlayerScreen!"
    code = code[:m21.start()] + (
        m21.group(1)
        + f'this.playingVod=e;this.playingSeasonIdx={S}.currentSeasonIndex;this.playingEpisodeIdx={S}.currentEpisodeIndex;'
        + 'this.currentTime=0;this.duration=0;var _didSeek=!1;'
        + m21.group(2)
        + m21.group(3).replace('this.player.seek(', '(_didSeek=!0,this.player.seek(') + ')'
        + ';if(!_didSeek){try{if(this.player.getCurrentTime()>5)this.player.seek(0);}catch(_sk){}}'
        + 'this.isPlaying=!0,this.startProgressTracker();'
    ) + code[m21.end():]

    # Patch PlayerScreen.leave() to clear playingVod & currentTime AFTER saving progress
    leave_pat = r'(clearInterval\(this\.saveProgressTimer\),this\.saveCurrentProgress\(\),)(this\.player\.stop\(\))'
    code, n_lv = re.subn(
        leave_pat,
        r'clearInterval(this.saveProgressTimer),this.saveProgressTimer=null,this.saveCurrentProgress(),this.playingVod=null,this.currentTime=0,this.duration=0,this.isPlaying=!1,\2',
        code,
        count=1
    )
    assert n_lv == 1, "Falha ao adaptar PlayerScreen.leave()!"

    # Patch PlayerScreen.saveCurrentProgress() + dadosDoAddon() + numerosDoEpisodio() to use this.playingVod (NEVER L/I.currentVOD!) + persist poster!
    save_pat = r'\{key:"saveCurrentProgress",value:function saveCurrentProgress\(\)\{.*?\}\},\{key:"(dadosDoAddon|aplicarEstiloDaLegenda)"'
    m_save = re.search(save_pat, code)
    assert m_save, "Falha ao encontrar saveCurrentProgress!"
    old_save_body = m_save.group(0)
    new_save_body = old_save_body
    new_save_body = new_save_body.replace(
        f'if(!{S}.currentVOD||this.currentTime<10)return;',
        'var _pv=this.playingVod;if(!_pv||this.currentTime<10||!this.duration||this.duration<=0)return;'
    )
    new_save_body = new_save_body.replace(f'{S}.currentVOD', '_pv')
    new_save_body = new_save_body.replace(f'{S}.currentSeasonIndex', 'this.playingSeasonIdx')
    new_save_body = new_save_body.replace(f'{S}.currentEpisodeIndex', 'this.playingEpisodeIdx')
    new_save_body = new_save_body.replace(
        'updatedAt:Date.now()',
        'updatedAt:Date.now(),poster:_pv.poster||""'
    )
    code = code[:m_save.start()] + new_save_body + code[m_save.end():]

    # Also ensure dadosDoAddon() and numerosDoEpisodio() respect this.playingVod during leave()
    code, _ = re.subn(
        r'(\{key:"dadosDoAddon",value:function dadosDoAddon\(\)\{var e=)' + re.escape(S) + r'\.currentVOD;',
        r'\1this.playingVod||' + S + r'.currentVOD;',
        code,
        count=1
    )
    num_ep_pat = r'\{key:"numerosDoEpisodio",value:function numerosDoEpisodio\(\)\{[^}]+\}\}'
    new_num_ep = (
        '{key:"numerosDoEpisodio",value:function numerosDoEpisodio(){'
        f'var _v=this.playingVod||{S}.currentVOD,_si=this.playingVod?this.playingSeasonIdx:{S}.currentSeasonIndex,_ei=this.playingVod?this.playingEpisodeIdx:{S}.currentEpisodeIndex;'
        'var e=_v&&_v.seasons&&_v.seasons[_si],t=e&&e.episodes&&e.episodes[_ei];'
        'return[(e&&e.seasonNumber)||_si+1,(t&&t.episodeNumber)||_ei+1];'
        '}}'
    )
    code, _ = re.subn(num_ep_pat, new_num_ep, code, count=1)

    # Patch playNextEpisode + case 3 _autoAdvanceTarget (for single-episode Saimo Connect cast objects!)
    play_next_pat = r'\{key:"playNextEpisode",value:function playNextEpisode\(\)\{[^}]+\}\}'
    new_play_next = (
        '{key:"playNextEpisode",value:function playNextEpisode(){'
        'clearInterval(this.saveProgressTimer);this.saveProgressTimer=null;'
        'this.playingVod=null;this.currentTime=0;this.duration=0;'
        f'var _v={S}.currentVOD;'
        f'if(_v&&_v.title&&{EE}&&{EE}.removeProgress){{try{{{EE}.removeProgress(_v.title);}}catch(_e){{}}}}'
        'if(_v&&_v.isSeries){'
        f'var _ss=_v.seasons||[],_curS=_ss[{S}.currentSeasonIndex]||_ss[0],_eps=(_curS&&_curS.episodes)||[];'
        f'var _curSNum=(_curS&&_curS.seasonNumber)||({S}.currentSeasonIndex+1);'
        f'var _curEp=_eps[{S}.currentEpisodeIndex]||_eps[0],_curENum=(_curEp&&_curEp.episodeNumber)||({S}.currentEpisodeIndex+1);'
        'if(_ss.length<=1&&_eps.length<=1){_v.seasons=[];_v._autoAdvanceTarget={season:_curSNum,episode:_curENum+1};}'
        f'else if({S}.currentEpisodeIndex+1<_eps.length){{{S}.currentEpisodeIndex++;}}'
        f'else if({S}.currentSeasonIndex+1<_ss.length){{{S}.currentSeasonIndex++;{S}.currentEpisodeIndex=0;}}'
        f'else{{{S}.currentEpisodeIndex++;}}'
        f'}}else{{{S}.currentEpisodeIndex++;}}'
        f'{S}.currentVariantIndex=0,this.enter();'
        '}}'
    )
    code, n_pn = re.subn(play_next_pat, lambda _m: new_play_next, code, count=1)
    assert n_pn == 1, "Falha ao adaptar playNextEpisode!"

    case3_pat = r'(case \d+:)([a-zA-Z0-9_$]+=\(\([a-zA-Z0-9_$]+=e\.seasons\)==null\?void 0:[a-zA-Z0-9_$]+\[' + re.escape(S) + r'\.currentSeasonIndex\]\))'
    new_case3_prefix = (
        r'\1if(e._autoAdvanceTarget&&Array.isArray(e.seasons)&&e.seasons.length>0){'
        'var _tgt=e._autoAdvanceTarget;e._autoAdvanceTarget=null;'
        'var _sIdx=e.seasons.findIndex(function(x){return Number(x.seasonNumber)===Number(_tgt.season);});'
        'if(_sIdx<0)_sIdx=Math.max(0,Math.min(Number(_tgt.season)-1,e.seasons.length-1));'
        'var _sEps=(e.seasons[_sIdx]&&e.seasons[_sIdx].episodes)||[];'
        'var _eIdx=_sEps.findIndex(function(x){return Number(x.episodeNumber)===Number(_tgt.episode);});'
        f'if(_eIdx>=0){{{S}.currentSeasonIndex=_sIdx;{S}.currentEpisodeIndex=_eIdx;}}'
        f'else if(_sIdx+1<e.seasons.length){{{S}.currentSeasonIndex=_sIdx+1;{S}.currentEpisodeIndex=0;}}'
        f'else{{{S}.currentSeasonIndex=_sIdx;{S}.currentEpisodeIndex=Math.min(_tgt.episode-1,Math.max(0,_sEps.length-1));}}'
        r'}\2'
    )
    code, n_c3 = re.subn(case3_pat, new_case3_prefix, code, count=1)
    assert n_c3 == 1, "Falha ao adaptar case 3 _autoAdvanceTarget!"
    print("[OK] Isolamento de minutagem (playingVod) + avanço automático de episódio aplicados.")

    # 8. Dublado / Legendado version parsing, sorting, FichaScreen toggles, Source Modal badges, and Settings option
    VERSION_HELPERS_JS = (
        'window.__saimoNormTag=function(rawTag,urlOrLabel){'
        'var s=String(rawTag||"").trim().toLowerCase();'
        'if(s==="dub"||s.indexOf("dub")>=0||s.indexOf("pt-br")>=0||s.indexOf("pt_br")>=0||s.indexOf("portug")>=0||s.indexOf("nacional")>=0)return"dub";'
        'if(s==="leg"||s.indexOf("leg")>=0||s.indexOf("sub")>=0||s.indexOf("orig")>=0)return"leg";'
        'var u=String(urlOrLabel||"").toLowerCase();'
        'if(/\\b(dublado|dub|pt-br|ptbr|nacional)\\b/.test(u))return"dub";'
        'if(/\\b(legendado|leg|dual|subbed)\\b/.test(u)&&!/\\bdub/.test(u))return"leg";'
        'return"";'
        '};'
        'window.__saimoSortSources=function(urls,tagMap,pref){'
        'if(!Array.isArray(urls)||urls.length<=1)return urls||[];'
        'var want=pref==="leg"?"leg":"dub";'
        'var first=[],mid=[],rest=[];'
        'for(var k=0;k<urls.length;k++){'
        'var u=urls[k],tg=window.__saimoNormTag(tagMap&&tagMap[u],u);'
        'if(tg===want)first.push(u);else if(!tg)mid.push(u);else rest.push(u);'
        '}'
        'return first.concat(mid,rest);'
        '};'
        'window.__saimoDetectVersions=function(vod){'
        'var hasDub=!1,hasLeg=!1;'
        'var checkMap=function(m){if(!m)return;Object.keys(m).forEach(function(k){var t=window.__saimoNormTag(m[k],k);if(t==="dub")hasDub=!0;else if(t==="leg")hasLeg=!0;});};'
        'if(vod){'
        'checkMap(vod.sourceTags);'
        'if(Array.isArray(vod.addonStreams)){vod.addonStreams.forEach(function(a){var t=window.__saimoNormTag((a&&a.label)+" "+(a&&a.detail),a&&a.url);if(t==="dub")hasDub=!0;else if(t==="leg")hasLeg=!0;});}'
        'if(Array.isArray(vod.seasons)){vod.seasons.forEach(function(s){(s&&s.episodes||[]).forEach(function(ep){checkMap(ep&&ep.sourceTags);});});}'
        '}'
        'return{hasDub:hasDub,hasLeg:hasLeg};'
        '};'
        'window.__saimoApplyVersionToVod=function(vod,pref){'
        'if(!vod)return;'
        'var p=pref==="leg"?"leg":"dub";'
        'if(Array.isArray(vod.sources)&&vod.sources.length>1){vod.sources=window.__saimoSortSources(vod.sources,vod.sourceTags,p);}'
        'if(Array.isArray(vod.seasons)){vod.seasons.forEach(function(s){(s&&s.episodes||[]).forEach(function(ep){if(ep&&Array.isArray(ep.sources)&&ep.sources.length>1){ep.sources=window.__saimoSortSources(ep.sources,ep.sourceTags,p);}});});}'
        '};'
        'window.__saimoLabelForSource=function(u,idx,tagMap,addonOpt){'
        'var tg=window.__saimoNormTag((tagMap&&tagMap[u])||(addonOpt&&((addonOpt.label||"")+" "+(addonOpt.detail||""))),u);'
        'var vName=tg==="dub"?"Dublado":(tg==="leg"?"Legendado":"");'
        'var vBadge=tg==="dub"?"DUB":(tg==="leg"?"LEG":"");'
        'if(addonOpt){return{url:u,label:addonOpt.label+(vName&&String(addonOpt.label||"").toLowerCase().indexOf(vName.toLowerCase())<0?" \\xB7 "+vName:""),detail:addonOpt.detail,badge:vBadge||addonOpt.badge||addonOpt.addonName};}'
        'return{url:u,label:"Fonte "+(idx+1)+(vName?" \\xB7 "+vName:""),detail:vName?("Vers\\xE3o "+vName):"Stream direto",badge:vBadge||"HD"};'
        '};'
    )
    code = code.replace(f'var {H}=function(){{', VERSION_HELPERS_JS + f'var {H}=function(){{', 1)

    # Parse dub= / leg= tags in resolveMovieSources (supports BOTH v3.5.9+ quality-sorted AND v3.3.5/v3.5.6!)
    mov_res_v359_pat = (
        r'([a-zA-Z0-9_$]+)=\[\];(_iterator\d+)=_createForOfIteratorHelper\(([a-zA-Z0-9_$]+)\);'
        r'try\{for\(\2\.s\(\);!\((_step\d+)=\2\.n\(\)\)\.done;\)\{'
        r'([a-zA-Z0-9_$]+)=\4\.value;'
        r'([a-zA-Z0-9_$]+)=\5\.substring\(\5\.indexOf\("="\)\+1\)\.split\(","\)(.*?);'
        r'\1\.push\.apply\(\1,_toConsumableArray\(\6\)\);'
        r'\}\}catch\(err\)\{\2\.e\(err\);\}finally\{\2\.f\(\);\}return (_context\d+)\.a\(2,\(e\.sources=\1,\1\)\);'
    )
    code, n_mr = re.subn(
        mov_res_v359_pat,
        lambda m: (
            f'{m.group(1)}=[];e.sourceTags=e.sourceTags||{{}};'
            f'{m.group(2)}=_createForOfIteratorHelper({m.group(3)});'
            f'try{{for({m.group(2)}.s();!({m.group(4)}={m.group(2)}.n()).done;){{'
            f'{m.group(5)}={m.group(4)}.value;'
            f'var _mTag={m.group(5)}.substring(0,{m.group(5)}.indexOf("=")).trim().toLowerCase();'
            f'{m.group(6)}={m.group(5)}.substring({m.group(5)}.indexOf("=")+1).split(","){m.group(7)};'
            f'if(_mTag){m.group(6)}.forEach(function(_u){{e.sourceTags[_u]=_mTag;}});'
            f'{m.group(1)}.push.apply({m.group(1)},_toConsumableArray({m.group(6)}));'
            f'}}}}catch(err){{{m.group(2)}.e(err);}}finally{{{m.group(2)}.f();}}'
            f'{m.group(1)}=window.__saimoSortSources({m.group(1)},e.sourceTags,({EE}.getPrefs().versaoAudio||"dub"));'
            f'return {m.group(8)}.a(2,(e.sources={m.group(1)},{m.group(1)}));'
        ),
        code,
        count=1
    )
    if n_mr == 0:
        mov_res_pat = r'u=\[\];for\(h=1;h<c\.length;h\+\+\)\{f=c\[h\]\.trim\(\),p=f\.indexOf\("="\);if\(p>0\)\{m=f\.substring\(p\+1\)\.split\(","\);(_iterator\d+)=_createForOfIteratorHelper\(m\);try\{for\(\1\.s\(\);!\((_step\d+)=\1\.n\(\)\)\.done;\)\{g=\2\.value;y=this\.montarUrl\(g,t\);y&&u\.push\(y\);\}\}catch\(err\)\{\1\.e\(err\);\}finally\{\1\.f\(\);\}\}\}return (_context\d+)\.a\(2,\(e\.sources=u,u\)\);'
        code, n_mr = re.subn(
            mov_res_pat,
            r'u=[];e.sourceTags=e.sourceTags||{};for(h=1;h<c.length;h++){f=c[h].trim(),p=f.indexOf("=");if(p>0){var _mTag=f.substring(0,p).trim().toLowerCase();m=f.substring(p+1).split(",");\1=_createForOfIteratorHelper(m);try{for(\1.s();!(\2=\1.n()).done;){g=\2.value;y=this.montarUrl(g,t);if(y){u.push(y);if(_mTag)e.sourceTags[y]=_mTag;}}}catch(err){\1.e(err);}finally{\1.f();}}}u=window.__saimoSortSources(u,e.sourceTags,(' + EE + r'.getPrefs().versaoAudio||"dub"));return \3.a(2,(e.sources=u,u));',
            code,
            count=1
        )
    assert n_mr == 1, "Falha ao adaptar resolveMovieSources (dub/leg)!"

    # Parse col[2] (dub/leg) in resolveSeriesEpisodes
    ser_res_pat = r'([a-zA-Z0-9_$]+)=parseInt\(([a-zA-Z0-9_$]+)\[0\]\.trim\(\),10\)\|\|1,([a-zA-Z0-9_$]+)=parseInt\(\2\[1\]\.trim\(\),10\)\|\|1,([a-zA-Z0-9_$]+)=\2\[3\]\.split\(","\),([a-zA-Z0-9_$]+)=\[\];(_iterator\d+)=_createForOfIteratorHelper\(\4\);try\{for\(\6\.s\(\);!\((_step\d+)=\6\.n\(\)\)\.done;\)\{([a-zA-Z0-9_$]+)=\7\.value;([a-zA-Z0-9_$]+)=this\.montarUrl\(\8,t\);\9&&\5\.push\(\9\);\}\}catch\(err\)\{\6\.e\(err\);\}finally\{\6\.f\(\);\}([a-zA-Z0-9_$]+)\.has\(\1\)\|\|\10\.set\(\1,new Map\(\)\),\10\.get\(\1\)\.has\(\3\)\?\([a-zA-Z0-9_$]+=\10\.get\(\1\)\.get\(\3\)\.sources\)\.push\.apply\([a-zA-Z0-9_$]+,\5\):\10\.get\(\1\)\.set\(\3,\{title:"Epis\\xF3dio "\.concat\(\3\),sources:\5\}\);'
    code, n_sr = re.subn(
        ser_res_pat,
        r'\1=parseInt(\2[0].trim(),10)||1,\3=parseInt(\2[1].trim(),10)||1;var _epVTag=(\2[2]||"").trim().toLowerCase();\4=\2[3].split(","),\5=[];\6=_createForOfIteratorHelper(\4);try{for(\6.s();!(\7=\6.n()).done;){\8=\7.value;\9=this.montarUrl(\8,t);\9&&\5.push(\9);}}catch(err){\6.e(err);}finally{\6.f();}\10.has(\1)||\10.set(\1,new Map());if(\10.get(\1).has(\3)){var _exEp=\10.get(\1).get(\3);_exEp.sourceTags=_exEp.sourceTags||{};\5.forEach(function(_u){_exEp.sources.push(_u);if(_epVTag)_exEp.sourceTags[_u]=_epVTag;});}else{var _stMap={};\5.forEach(function(_u){if(_epVTag)_stMap[_u]=_epVTag;});\10.get(\1).set(\3,{title:"Epis\\xF3dio ".concat(\3),sources:\5,sourceTags:_stMap});}',
        code,
        count=1
    )
    assert n_sr == 1, "Falha ao adaptar resolveSeriesEpisodes (dub/leg)!"

    ser_push_pat = r'([a-zA-Z0-9_$]+)\.push\(\{episodeNumber:([a-zA-Z0-9_$]+),title:([a-zA-Z0-9_$]+)\.title,sources:\3\.sources\}\);'
    code, n_sp = re.subn(
        ser_push_pat,
        r'var _sSorted=window.__saimoSortSources(\3.sources,\3.sourceTags,(' + EE + r'.getPrefs().versaoAudio||"dub"));\1.push({episodeNumber:\2,title:\3.title,sources:_sSorted,sourceTags:\3.sourceTags||{}});',
        code,
        count=1
    )
    assert n_sp == 1, "Falha ao adaptar sort de episódios por versão!"

    # Re-render action buttons in FichaScreen after series episodes resolve
    code, _ = re.subn(
        r'(this\.renderSeasonsAndEpisodes\(e\)(?:,this\.buscarImagensDaTemporada\(e,this\.currentSeasonIdx\))?;)',
        r'\1this.renderActionButtons(e);',
        code,
        count=1
    )

    # Upgrade FichaScreen.renderActionButtons with Dublado / Legendado toggles + DUB/LEG source modal labels
    ficha_act_pat = r'\{key:"renderActionButtons",value:function renderActionButtons\(e\)\{var [a-zA-Z0-9_$]+=this;this\.actionsContainer\.innerHTML="";.*?W\.focus\(s\);\},10\);\}\}'
    ficha_act_pat2 = r'\{key:"renderActionButtons",value:function renderActionButtons\(e\)\{var [a-zA-Z0-9_$]+=this;this\.actionsContainer\.innerHTML="";.*?' + re.escape(W) + r'\.focus\(s\);\},10\);\}\}'
    new_ficha_actions = (
        '{key:"renderActionButtons",value:function renderActionButtons(e){'
        'var _this251=this;this.actionsContainer.innerHTML="";'
        f'var _pref=({EE}.getPrefs().versaoAudio||"dub")==="leg"?"leg":"dub";'
        'window.__saimoApplyVersionToVod(e,_pref);'
        'var _vers=window.__saimoDetectVersions(e);'
        'var _vLbl=_vers.hasDub&&_vers.hasLeg?(_pref==="leg"?" (Legendado)":" (Dublado)"):(_vers.hasDub?" (Dublado)":(_vers.hasLeg?" (Legendado)":""));'
        f'var t={EE}.getProgress(e.title),i=t&&t.position>30,s=document.createElement("div");'
        's.className="tv-btn primary nav-focusable",s.setAttribute("data-nav","true"),s.id="ficha-btn-play";'
        'var n=e.isSeries&&t!=null&&t.season&&t!=null&&t.episode?"T".concat(t.season,"E").concat(t.episode," \\xB7 "):"";'
        's.innerHTML=i?"Continuar (".concat(n).concat(Math.round(t.position/60)," min)").concat(_vLbl):n?"Continuar (".concat(n.replace(" \\xB7 ",""),")").concat(_vLbl):"Assistir".concat(_vLbl);'
        's.addEventListener("click",function(){'
        f'window.__saimoApplyVersionToVod(e,({EE}.getPrefs().versaoAudio||"dub"));'
        f'{S}.currentVariantIndex=0;'
        'if(e.isSeries&&_this251.indicesDoProgresso){var _idx=_this251.indicesDoProgresso(e);' + f'{S}.currentSeasonIndex=_idx[0];{S}.currentEpisodeIndex=_idx[1];' + '}'
        'else if(e&&e.isSeries&&t&&t.season&&t.episode){'
        'var _ss=e.seasons||[];var _si=_ss.findIndex(function(x){return Number(x.seasonNumber)===Number(t.season);});'
        'if(_si<0)_si=Math.max(0,Math.min(Number(t.season)-1,_ss.length-1));'
        'var _eps=(_ss[_si]&&_ss[_si].episodes)||[];var _ei=_eps.findIndex(function(x){return Number(x.episodeNumber)===Number(t.episode);});'
        'if(_ei<0)_ei=Math.max(0,Math.min(Number(t.episode)-1,_eps.length-1));'
        f'{S}.currentSeasonIndex=Math.max(0,_si);{S}.currentEpisodeIndex=Math.max(0,_ei);'
        '}'
        f'{S}.setScreen("player",{{vod:e}});'
        '});'
        'this.actionsContainer.appendChild(s);'
        'if(_vers.hasDub&&_vers.hasLeg){'
        'var _mkVer=function(code,label,btnId){'
        'var b=document.createElement("div");var active=_pref===code;'
        'b.className="tv-btn nav-focusable"+(active?" tv-btn-ver-active":"");'
        'b.setAttribute("data-nav","true");b.id=btnId;b.innerHTML=(active?"\\u2713 ":"")+label;'
        'b.addEventListener("click",function(){'
        f'{EE}.savePrefs({{versaoAudio:code}});'
        'window.__saimoApplyVersionToVod(e,code);_this251.renderActionButtons(e);'
        f'setTimeout(function(){{var nb=document.getElementById(btnId);nb&&{W}.focus(nb);}},20);'
        '});'
        '_this251.actionsContainer.appendChild(b);'
        '};'
        '_mkVer("dub","Dublado","ficha-btn-dub");_mkVer("leg","Legendado","ficha-btn-leg");'
        '}'
        f'var o={EE}.getFavoriteVOD().has(e.title),l=document.createElement("div");'
        'l.className="tv-btn nav-focusable",l.setAttribute("data-nav","true"),l.id="ficha-btn-fav",'
        'l.innerHTML=o?"Nos favoritos":"Favoritar",'
        f'l.addEventListener("click",function(){{var d={EE}.toggleFavoriteVOD(e.title,{{tipo:e.isSeries?"s":"f",ano:String(e.year||"")}});l.innerHTML=d?"Nos favoritos":"Favoritar";}}),'
        'this.actionsContainer.appendChild(l);'
        'var c=e.sources&&e.sources.length||0;'
        'if(c>0){'
        'var _d111=document.createElement("div");'
        '_d111.className="tv-btn nav-focusable",_d111.setAttribute("data-nav","true"),_d111.id="ficha-btn-sources",'
        '_d111.innerHTML="Fontes (".concat(c,")"),'
        '_d111.addEventListener("click",function(){'
        'var u=(e.sources||[]).map(function(h,f){var m;var p=(m=e.addonStreams)==null?void 0:m.find(function(g){return g.url===h;});return window.__saimoLabelForSource(h,f,e.sourceTags,p);});'
        f'_this251.sourceModal.open(e.title,u,0,function(h){{{S}.currentVariantIndex=h,{S}.setScreen("player",{{vod:e}});}});'
        '}),this.actionsContainer.appendChild(_d111);'
        '}'
        f'this.ligarNavegacao(),setTimeout(function(){{var d={W}.getCurrent();(!d||!_this251.element.contains(d)||_this251.actionsContainer.contains(d)||!document.body.contains(d))&&{W}.focus(s);}},10);'
        '}}'
    )
    code, n_fa = re.subn(ficha_act_pat2, lambda _m: new_ficha_actions, code, count=1)
    assert n_fa == 1, "Falha ao adaptar FichaScreen.renderActionButtons!"

    # Sort sources by versaoAudio in PlayerScreen series & movie cases + show Dublado/Legendado in OSD & openSources
    code, n_p5 = re.subn(
        r'(case \d+:)this\.buildActiveSources\(([a-zA-Z0-9_$]+),([a-zA-Z0-9_$]+)\);(_context\d+\.n=\d+;)break;',
        lambda m: (
            f'{m.group(1)}this.activeTagMap=(typeof {EP_VAR}!=="undefined"&&{EP_VAR}&&{EP_VAR}.sourceTags)||e.sourceTags||{{}};'
            f'{m.group(2)}=window.__saimoSortSources({m.group(2)},this.activeTagMap,({EE}.getPrefs().versaoAudio||"dub"));'
            f'this.buildActiveSources({m.group(2)},{m.group(3)});{m.group(4)}break;'
        ),
        code,
        count=1
    )
    assert n_p5 == 1, "Falha ao adaptar PlayerScreen (series sources)!"
    code, n_p9 = re.subn(
        r'(case \d+:)this\.buildActiveSources\(e\.sources\|\|\[\],([a-zA-Z0-9_$]+)\);',
        lambda m: (
            f'{m.group(1)}this.activeTagMap=e.sourceTags||{{}};'
            f'this.buildActiveSources(window.__saimoSortSources(e.sources||[],this.activeTagMap,({EE}.getPrefs().versaoAudio||"dub")),{m.group(2)});'
        ),
        code,
        count=1
    )
    assert n_p9 == 1, "Falha ao adaptar PlayerScreen (movie sources)!"

    code, _ = re.subn(
        r'this\.osd\.setInfo\(([a-zA-Z0-9_$]+),"Fonte "\.concat\(' + re.escape(S) + r'\.currentVariantIndex\+1," de "\)\.concat\(Math\.max\(1,this\.activeSources\.length\)\)\)',
        lambda m: (
            f'this.osd.setInfo({m.group(1)},(function(_self){{'
            f'var _u=_self.activeSources[Math.min({S}.currentVariantIndex,Math.max(0,_self.activeSources.length-1))];'
            f'var _tg=window.__saimoNormTag(_self.activeTagMap&&_self.activeTagMap[_u],_u);'
            f'var _vp=_tg==="dub"?"Dublado \\xB7 ":(_tg==="leg"?"Legendado \\xB7 ":"");'
            f'return _vp+"Fonte "+({S}.currentVariantIndex+1)+" de "+Math.max(1,_self.activeSources.length);'
            f'}})(this))'
        ),
        code,
        count=1
    )
    open_src_pat = r'\{key:"openSources",value:function openSources\(\)\{.*?\}\},\{key:"switchEpisode"'
    new_open_src = (
        '{key:"openSources",value:function openSources(){'
        'var _this267=this;var i;if(this.activeSources.length===0)return;'
        f'var e=((i={S}.currentVOD)==null?void 0:i.title)||"Título",'
        't=this.activeSources.map(function(s,n){return window.__saimoLabelForSource(s,n,_this267.activeTagMap,_this267.activeSourceOptions[n]);});'
        f'this.sourceModal.open(e,t,{S}.currentVariantIndex,function(s){{var n;_this267.userPickedVariantExplicitly=!0,_this267.preferredBingeGroup=(n=_this267.activeSourceOptions[s])==null?void 0:n.bingeGroup,{S}.currentVariantIndex=s,_this267.enter();}});'
        '}},{key:"switchEpisode"'
    )
    code, n_os = re.subn(open_src_pat, lambda _m: new_open_src, code, count=1)
    assert n_os == 1, "Falha ao adaptar PlayerScreen.openSources!"

    # Add "Versão padrão" & "Atualizações (LG 2017)" to SettingsScreen!
    code, n_set = re.subn(
        r'i\("audio-inteligente","Áudio Inteligente \(Normalização de Volume\)",',
        f'i("versao-audio","Versão padrão de filmes e séries",(e.versaoAudio||"dub")==="leg"?"Legendado":"Dublado",function(){{{EE}.savePrefs({{versaoAudio:(e.versaoAudio||"dub")==="leg"?"dub":"leg"}});}}),'
        'i("audio-inteligente","Áudio Inteligente (Normalização de Volume)",',
        code,
        count=1
    )
    assert n_set == 1, "Falha ao adicionar opção Dublado/Legendado em Ajustes!"

    upd_item_js = (
        ',i("lg-update","Atualizações OTA (LG 2017)",'
        '(window.__saimoFormatUpdateStatus?window.__saimoFormatUpdateStatus():"v' + app_version + ' · OK para checar"),'
        'function(){'
        'if(window.__SAIMO_OTA_CONFIG__&&window.__saimoUpdateInfo&&window.__saimoUpdateInfo.hasUpdate){try{window.location.reload();}catch(_r){}return;}'
        'window.__saimoCheckUpdates&&window.__saimoCheckUpdates(function(){try{var _el=document.querySelector("#setting-lg-update .tv-settings-item-value");if(_el&&window.__saimoFormatUpdateStatus)_el.textContent=window.__saimoFormatUpdateStatus();}catch(_e){}});'
        '})'
    )
    code, n_upd = re.subn(
        r'(i\("sobre-versao","Versão","[^"]+",function\(\)\{\}\))',
        lambda m: m.group(1) + upd_item_js,
        code,
        count=1
    )
    if n_upd == 0:
        code, n_upd = re.subn(
            r'(t\("Perfis"\);)',
            lambda m: 't("Atualizações (LG 2017)");' + upd_item_js.lstrip(",") + ';' + m.group(1),
            code,
            count=1
        )
    assert n_upd == 1, "Falha ao adicionar verificador de atualizações em Ajustes!"
    print("[OK] Seletor Dublado/Legendado + Verificador de Atualizações adicionados em Ajustes.")

    # 8b. Upgrade official Saimo update modal (wc) to trigger 1-click OTA reload instead of telling user to download manually!
    wc_modal_pat = (
        r'([a-zA-Z0-9_$]+)\|\|\(\1=new ([a-zA-Z0-9_$]+)\(\),document\.body\.appendChild\(\1\.getElement\(\)\)\);'
        r'e=[a-zA-Z0-9_$]+\.isTizen\?"saimo-tv\.com\.br/samsung":"saimo-tv\.com\.br/lg";'
        r'\1\.abrir\("Saimo TV "\.concat\(r," dispon\\xEDvel \(voc\\xEA tem a [^"]+\)\. Para atualizar, baixe em "\)\.concat\(e,"[^"]+"\),'
        r'\[\{rotulo:"Entendi",marcada:!0,aoEscolher:function aoEscolher\(\)\{\}\},'
        r'\{rotulo:"Não avisar desta versão",marcada:!1,aoEscolher:function aoEscolher\(\)\{try\{localStorage\.setItem\(([a-zA-Z0-9_$]+),r\);\}catch\(t\)\{\}\}\}\]\);'
    )
    code, n_wc = re.subn(
        wc_modal_pat,
        lambda m: (
            f'var _openOtaModal=function(_ver){{'
            f'{m.group(1)}||({m.group(1)}=new {m.group(2)}(),document.body.appendChild({m.group(1)}.getElement()));'
            f'{m.group(1)}.abrir("Saimo TV v"+_ver+" pronto para atualizar automaticamente (OTA)! Seus favoritos, listas e perfis continuam salvos.",['
            f'{{rotulo:"Atualizar agora (OTA)",marcada:!0,aoEscolher:function(){{try{{window.location.reload();}}catch(_e){{}}}}}},'
            f'{{rotulo:"Depois",marcada:!1,aoEscolher:function(){{}}}},'
            f'{{rotulo:"Não avisar desta versão",marcada:!1,aoEscolher:function(){{try{{localStorage.setItem({m.group(3)},_ver);}}catch(_e){{}}}}}}'
            f']);}};'
            f'window.__saimoOpenOtaPrompt=_openOtaModal;'
            f'if(window.__SAIMO_OTA_CONFIG__){{'
            f'if(window.__saimoCheckUpdates){{window.__saimoCheckUpdates(function(_ui){{if(_ui&&_ui.hasUpdate)_openOtaModal(_ui.latest);}});}}'
            f'}}else{{'
            f'{m.group(1)}||({m.group(1)}=new {m.group(2)}(),document.body.appendChild({m.group(1)}.getElement()));'
            f'{m.group(1)}.abrir("Saimo TV "+r+" disponível (você tem a {app_version}). Para atualizar, execute Atualizar_SaimoTV_LG2017.bat no PC.",['
            f'{{rotulo:"Entendi",marcada:!0,aoEscolher:function(){{}}}},'
            f'{{rotulo:"Não avisar desta versão",marcada:!1,aoEscolher:function(){{try{{localStorage.setItem({m.group(3)},r);}}catch(_e){{}}}}}}'
            f']);}}'
        ),
        code,
        count=1
    )
    if n_wc == 1:
        print("[OK] Modal oficial de atualização convertido para 1 clique OTA ('Atualizar agora (OTA)').")

    # 9. Preload fichas.txt on boot + Continuar assistindo posters (saved poster + fichas + TMDB fallback)
    code, n_boot = re.subn(
        re.escape(H) + r'\.fetchDestaques\(\)\.catch\(function\(\)\{\}\),',
        f'{H}.fetchDestaques().catch(function(){{}}),{H}.fetchFichas().then(function(f){{if(f&&f.length){{{S}.vodItems=f;{S}.emit("fichas-prontas");}}}}).catch(function(){{}}),',
        code,
        count=1
    )
    assert n_boot == 1, "Falha ao adicionar pré-carregamento de fichas.txt no boot!"

    # Refresh Home Continue Watching when fichas-prontas arrives
    code, _ = re.subn(
        r'(' + re.escape(S) + r'\.on\("listas-mudaram",e\)(?:,' + re.escape(S) + r'\.on\("conta-sincronizou",function\(\)\{[a-zA-Z0-9_$]+\.renderContinueWatching\(\);\}\))?);',
        r'\1,' + S + r'.on("fichas-prontas",function(){try{var _h=document.getElementById("screen-home");_h&&!_h.classList.contains("hidden")&&' + S + r'.emit("conta-sincronizou");}catch(_e){}});',
        code,
        count=1
    )

    # Preserve cached poster in ST / Ob (account sync) with dynamic previous-progress var capture
    code, _ = re.subn(
        r'(var ([a-zA-Z0-9_$]+)=[a-zA-Z0-9_$]+\[[a-zA-Z0-9_$]+\];\2&&[^;]+?updatedAt:([a-zA-Z0-9_$]+),tipo:([a-zA-Z0-9_$]+)\?"s":"f")',
        r'\1,poster:(\2&&\2.poster)||""',
        code,
        count=1
    )

    # Upgrade HomeScreen.renderContinueWatching to always resolve posters (s.poster -> capaDe/fichas -> TMDB live lookup)
    cw_pat = r'\{key:"renderContinueWatching",value:function renderContinueWatching\(\)\{.*?this\.continueRail\.setCards\(i\);\}\}'
    new_cw = (
        '{key:"renderContinueWatching",value:function renderContinueWatching(){'
        'var _this227=this;'
        f'var e={EE}.getAllProgress(),t=Object.values(e).sort(function(s,n){{return n.updatedAt-s.updatedAt;}});'
        'if(t.length===0){this.continueRail.getElement().style.display="none";return;}'
        'this.continueRail.getElement().style.display="block";'
        'var _normT=function(str){return String(str||"").replace(/\\s*\\(\\d{4}\\)\\s*$/,"").trim().toLowerCase();};'
        f'var _pool=({S}.vodItems&&{S}.vodItems.length?{S}.vodItems:({H}.vodCache&&{H}.vodCache.length?{H}.vodCache:{H}.getDestaquesFlat()))||[];'
        f'var _dest={H}.getDestaquesFlat()||[];'
        'var _findVod=function(s){'
        'var tLow=String(s.title||"").trim().toLowerCase(),tBase=_normT(s.title);'
        'var f=_pool.find(function(a){return a&&a.title&&a.title.toLowerCase()===tLow;})'
        '||_dest.find(function(a){return a&&a.title&&a.title.toLowerCase()===tLow;})'
        '||_pool.find(function(a){return a&&a.title&&_normT(a.title)===tBase;})'
        '||_dest.find(function(a){return a&&a.title&&_normT(a.title)===tBase;});'
        f'if(!f&&{H}.fichasMap){{var fm={H}.fichasMap.get(s.title);if(fm)f={{id:"ficha_"+s.title,title:s.title,isSeries:s.tipo?s.tipo==="s":!!(s.season&&s.episode),poster:fm.poster||"",tmdbId:fm.tmdbId,genres:fm.genres||[],letra:s.letra||""}};}}'
        'return f||null;'
        '};'
        'var _missing=[];'
        'var i=t.map(function(s){'
        'var _cid="cont_"+encodeURIComponent(s.title);'
        'var _m=_findVod(s);'
        f'var _img=s.poster||({H}.capaDe&&{H}.capaDe(s.title))||(_m&&_m.poster)||"";'
        'if(!_img)_missing.push({s:s,cid:_cid,m:_m});'
        'var _pct=Number.isFinite(s.percent)?Math.round(s.percent):0;'
        'return{'
        'id:_cid,title:s.title,image:_img||void 0,'
        'subtitle:s.episodeTitle||(s.season&&s.episode?"T"+s.season+" E"+s.episode+" \\xB7 "+_pct+"%":(_pct>0?_pct+"% assistido":"Continuar assistindo")),'
        'progressPercent:_pct,badge:_pct+"%",badgeColor:"#00e3ff",'
        'onClick:function onClick(){'
        'var n=_findVod(s);'
        'n||(n={id:"saved_"+s.title,title:s.title,isSeries:s.tipo?s.tipo==="s":!!(s.season&&s.episode),poster:_img,letra:s.letra||"",genres:[],sources:s.url?[s.url]:void 0});'
        's.tmdbId&&!n.tmdbId&&(n.tmdbId=s.tmdbId);s.imdbId&&!n.imdbId&&(n.imdbId=s.imdbId);s.addonMetaId&&!n.addonMetaId&&(n.addonMetaId=s.addonMetaId);s.addonType&&!n.addonType&&(n.addonType=s.addonType);'
        f'{S}.setScreen("ficha",{{vod:n}});'
        '},'
        'onFocus:function onFocus(){'
        '_this227.heroBanner.setDefault(s.title,"Continuar assistindo \\xB7 "+_pct+"% conclu\\xEDdo",s.episodeTitle?s.episodeTitle+". OK para retomar \\xB7 Bot\\xE3o VERMELHO ou \\xD7 para remover.":"OK para retomar \\xB7 Bot\\xE3o VERMELHO ou \\xD7 para remover da lista.",_img||(_m&&_m.backdrop)||"");'
        '},'
        'onRemove:function onRemove(){'
        f'{EE}.removeProgress(s.title),_this227.renderContinueWatching();'
        f'var n=_this227.continueRail.getFirstCard();n?{W}.focus(n):_this227.focusFirstItem();'
        '}'
        '};'
        '});'
        'this.continueRail.setCards(i);'
        f'if(_missing.length>0&&{H}&&{H}.fetchTMDBDetails){{'
        '_missing.slice(0,8).forEach(function(item){'
        'var _tmp=item.m?Object.assign({},item.m):{id:"tmdb_"+item.s.title,title:item.s.title,isSeries:item.s.tipo?item.s.tipo==="s":!!(item.s.season&&item.s.episode),poster:"",genres:[]};'
        f'{H}.fetchTMDBDetails(_tmp).then(function(){{'
        'if(_tmp.poster){'
        f'try{{var _all={EE}.getAllProgress();if(_all[item.s.title]){{_all[item.s.title].poster=_tmp.poster;localStorage.setItem({EE}.PROGRESS_KEY,JSON.stringify(_all));}}}}catch(_e){{}}'
        'var _card=document.getElementById("card-"+item.cid);'
        'if(_card){var _wrap=_card.querySelector(".tv-card-poster-wrap");var _ph=_wrap&&_wrap.querySelector(".tv-card-placeholder");if(_ph){var _im=document.createElement("img");_im.className="tv-card-img";_im.src=_tmp.poster;_im.alt="";_im.onerror=function(){this.style.display="none";};_wrap.replaceChild(_im,_ph);}}'
        '}'
        '}).catch(function(){});'
        '});'
        '}'
        '}}'
    )
    code, n_cw = re.subn(cw_pat, lambda _m: new_cw, code, count=1)
    assert n_cw == 1, "Falha ao adaptar renderContinueWatching!"
    print("[OK] Capas do Continuar assistindo (fichas + salvo + TMDB) aplicadas.")

    # 10. Full 50,000+ Catalog Pagination & Letra A-Z filter in OnDemandScreen + Search cap + Addon/TMDB discovery
    code, n_f1 = re.subn(
        r'(' + re.escape(DP) + r'\(this,"filtros",\{genero:"",)',
        r'\1letra:"",',
        code,
        count=1
    )
    assert n_f1 == 1, "Falha ao adicionar campo letra nos filtros do OnDemand!"
    code, _ = re.subn(
        r'(' + re.escape(DP) + r'\(this,"geracao",0\);)',
        r'\1' + DP + '(this,"_pagedList",[]);' + DP + '(this,"_pagedLabel","");' + DP + '(this,"_pagedPage",0);' + DP + '(this,"_pagedWrap",null);',
        code,
        count=1
    )

    filtrando_pat = r'(\{key:"filtrando",value:function filtrando\(\)\{var e=this\.filtros;return!!e\.genero\|\|)([^}]+\}\})'
    filtrando_extra_methods = (
        '{key:"escolherLetra",value:function escolherLetra(){'
        'var _self=this;'
        'var _letters=["","A","B","C","D","E","F","G","H","I","J","K","L","M","N","O","P","Q","R","S","T","U","V","W","X","Y","Z","#"];'
        'this.abrirEscolha("Letra inicial","letra",_letters.map(function(ch){'
        'return{rotulo:ch?("Letra "+ch):"Todas",marcada:_self.filtros.letra===ch,aplicar:function(){_self.filtros.letra=ch;}};'
        '}));'
        '}},'
        '{key:"renderPagedCatalog",value:function renderPagedCatalog(list,labelPrefix,page,appendTarget){'
        'var _self=this;var _perPage=120,_rowSize=24;'
        'var _total=list.length;var _totalPages=Math.max(1,Math.ceil(_total/_perPage));'
        'var _p=Math.max(0,Math.min(page||0,_totalPages-1));'
        'this._pagedList=list;this._pagedLabel=labelPrefix;this._pagedPage=_p;'
        'var _wrap=appendTarget;'
        'if(!_wrap){'
        'if(this._pagedWrap&&this._pagedWrap.parentNode)this._pagedWrap.parentNode.removeChild(this._pagedWrap);'
        '_wrap=document.createElement("div");_wrap.className="tv-ondemand-paged-wrap";'
        'this.railsContainer.appendChild(_wrap);this._pagedWrap=_wrap;'
        '}else{_wrap.innerHTML="";}'
        'var _start=_p*_perPage,_end=Math.min(_total,_start+_perPage);'
        'var _slice=list.slice(_start,_end);var _firstRailCard=null;'
        'for(var _idx=0;_idx<_slice.length;_idx+=_rowSize){'
        'var _title=_idx===0?(labelPrefix+" \\xB7 "+_total.toLocaleString("pt-BR")+" t\\xEDtulos (P\\xE1gina "+(_p+1)+" de "+_totalPages+" \\xB7 "+(_start+1)+"\\u2013"+_end+")"):(labelPrefix+" \\xB7 "+(_start+_idx+1)+"\\u2013"+Math.min(_end,_start+_idx+_rowSize));'
        f'var _rail=new {RAIL}(_title,!1);'
        'var _cards=this.mapCards(_slice.slice(_idx,_idx+_rowSize)).map(function(c,ci){return Object.assign({},c,{id:"pg_"+_p+"_"+(_idx+ci)+"_"+c.id});});'
        '_rail.setCards(_cards);_wrap.appendChild(_rail.getElement());'
        'if(!_firstRailCard)_firstRailCard=_rail.getFirstCard();'
        '}'
        'if(_totalPages>1){'
        'var _pager=document.createElement("div");_pager.className="tv-ondemand-pager";'
        'var _makeBtn=function(id,text,primary,targetPage){'
        'var b=document.createElement("div");b.className="tv-btn nav-focusable"+(primary?" primary":"");'
        'b.setAttribute("data-nav","true");b.id=id;b.textContent=text;'
        'b.addEventListener("click",function(){'
        'var _fc=_self.renderPagedCatalog(_self._pagedList,_self._pagedLabel,targetPage,_wrap);'
        f'if(_fc)setTimeout(function(){{{W}.focus(_fc);}},30);'
        '});return b;'
        '};'
        'if(_p>0){'
        'if(_p>=10)_pager.appendChild(_makeBtn("pager-prev10","\\u23EA Voltar 10 p\\xE1ginas",!1,Math.max(0,_p-10)));'
        '_pager.appendChild(_makeBtn("pager-prev","\\u25C0 P\\xE1gina anterior ("+_p+" de "+_totalPages+")",!1,_p-1));'
        '}'
        'var _info=document.createElement("span");_info.className="tv-ondemand-pager-info";'
        '_info.textContent="P\\xE1gina "+(_p+1)+" de "+_totalPages+" \\xB7 "+_total.toLocaleString("pt-BR")+" t\\xEDtulos";'
        '_pager.appendChild(_info);'
        'if(_p+1<_totalPages){'
        '_pager.appendChild(_makeBtn("pager-next","Pr\\xF3xima p\\xE1gina ("+(_p+2)+" de "+_totalPages+") \\u25B6",!0,_p+1));'
        'if(_p+10<_totalPages)_pager.appendChild(_makeBtn("pager-next10","Pular +10 p\\xE1ginas \\u23E9",!1,Math.min(_totalPages-1,_p+10)));'
        '}'
        '_wrap.appendChild(_pager);'
        '}'
        'return _firstRailCard;'
        '}}'
    )
    code, n_fm = re.subn(
        filtrando_pat,
        lambda m: m.group(1) + '!!e.letra||' + m.group(2) + ',' + filtrando_extra_methods,
        code,
        count=1
    )
    assert n_fm == 1, "Falha ao adicionar paginação e filtro de Letra no OnDemand!"

    # Add Letra chip to renderFiltros & reset letra in limpar
    code, n_rf = re.subn(
        r'(\{id:"genero",rotulo:"G\\xEAnero: "\.concat\(e\.genero\|\|"Todos"\),ativo:!!e\.genero,abrir:function abrir\(\)\{return ([a-zA-Z0-9_$]+)\.escolherGenero\(\);\}\},)',
        r'\1{id:"letra",rotulo:"Letra: ".concat(e.letra||"Todas"),ativo:!!e.letra,abrir:function abrir(){return \2.escolherLetra();}},',
        code,
        count=1
    )
    assert n_rf == 1, "Falha ao adicionar botão Letra em renderFiltros!"
    code, _ = re.subn(r'(\.filtros=\{genero:"",)', r'\1letra:"",', code, count=1)

    # Filter by letra inside mostrarResultados
    code, n_lf = re.subn(
        r'if\(!([a-zA-Z0-9_$]+)\.poster\|\|i\.genero&&!\1\.genres\.includes\(i\.genero\)\)return!1;',
        r'if(!\1.poster||i.genero&&!\1.genres.includes(i.genero)||i.letra&&\1.letra!==i.letra)return!1;',
        code,
        count=1
    )
    assert n_lf == 1, "Falha ao aplicar filtro de letra em mostrarResultados!"

    # Replace 240-item cap in mostrarResultados with full paginated catalog
    res_slice_pat = r'(case \d+:)[a-zA-Z0-9_$]+=([a-zA-Z0-9_$]+)\.length;\2=\2\.slice\(0,[a-zA-Z0-9_$]+\*[a-zA-Z0-9_$]+\);for\([^}]+\}'
    code, n_rs = re.subn(res_slice_pat, r'\1this.renderPagedCatalog(\2,"Resultados",0);', code, count=1)
    assert n_rs == 1, "Falha ao remover limite de 240 itens em mostrarResultados!"

    # Replace 35-item A-Z rail in filterAndPopulateRails with full 50k+ paginated catalog
    az_pat = r'var s=Array\.from\(i\.values\(\)\);if\(s\.length>0\)\{var [a-zA-Z0-9_$]+=s\.slice\(0,35\)\.sort\(function\(o,l\)\{return o\.title\.localeCompare\(l\.title\);\}\),[a-zA-Z0-9_$]+=new ' + re.escape(RAIL) + r'\("Explorar de A a Z",!1\);[^}]+\}'
    m_fp = re.search(r'\{key:"filterAndPopulateRails",value:function filterAndPopulateRails\(\)\{var ([a-zA-Z0-9_$]+)=this;', code)
    fp_this = m_fp.group(1) if m_fp else "_this245"
    new_az = (
        'var _curGen=this.geracao,_curTab=this.currentFilter;'
        'var _mountFull=function(allItems){'
        f'if(_curGen!=={fp_this}.geracao||_curTab!=={fp_this}.currentFilter)return;'
        'var _filtered=allItems.filter(function(it){return it&&it.poster&&(_curTab==="todos"?true:(_curTab==="filmes"?!it.isSeries:it.isSeries));});'
        'var _seen=new Set();'
        '_filtered=_filtered.filter(function(it){var k=(it.isSeries?"s|":"f|")+(it.tmdbId||it.title.replace(/\\s*\\(\\d{4}\\)\\s*$/,"").toLowerCase());if(_seen.has(k))return!1;_seen.add(k);return!0;});'
        'if(_filtered.length>0){'
        f'{fp_this}.heroBanner.setDefault("On Demand",_filtered.length.toLocaleString("pt-BR")+" t\\xEDtulos dispon\\xEDveis \\xB7 Filmes \\xB7 S\\xE9ries \\xB7 Animes \\xB7 Doramas \\xB7 Kids","Use os filtros acima (G\\xEAnero, Letra A\\u2013Z, Ano, Ordem) ou navegue pelas p\\xE1ginas do cat\\xE1logo completo abaixo.");'
        f'if({H}.detalhesProntos()){{_filtered.sort(function(a,b){{var da={H}.detalheDe(a),db={H}.detalheDe(b);return((db&&db.popularidade)||0)-((da&&da.popularidade)||0);}});}}'
        'var _lbl=_curTab==="filmes"?"Cat\\xE1logo completo de Filmes":(_curTab==="series"?"Cat\\xE1logo completo de S\\xE9ries":"Cat\\xE1logo completo");'
        f'{fp_this}.renderPagedCatalog(_filtered,_lbl,0);'
        '}'
        '};'
        f'Promise.all([{H}.fetchFichas(),{H}.fetchDetalhes().catch(function(){{return new Map();}})]).then(function(_res){{'
        f'var _items=_res[0]||[];if(_items.length>0){{{S}.vodItems=_items;_mountFull(_items);}}'
        'else{var s=Array.from(i.values());if(s.length>0)_mountFull(s);}'
        '}).catch(function(){});'
    )
    code, n_az = re.subn(az_pat, lambda _m: new_az, code, count=1)
    assert n_az == 1, "Falha ao habilitar catálogo completo paginado em filterAndPopulateRails!"

    # Replace 35-item A-Z rail in mostrarCategoria with full paginated category catalog
    cat_tail_pat = r'h=_toConsumableArray\(l\)\.sort\(function\(f,p\)\{return f\.title\.localeCompare\(p\.title\);\}\)\.slice\(0,35\);c\.push\(\{titulo:"Explorar de A a Z",itens:h\}\);(.*?)(case \d+:)return (_context\d+)\.a\(2\);'
    code, n_ct = re.subn(
        cat_tail_pat,
        lambda m: m.group(1) + m.group(2) + 'this.renderPagedCatalog(l,"Cat\\xE1logo completo ("+e+")",0);return ' + m.group(3) + '.a(2);',
        code,
        count=1
    )
    assert n_ct == 1, "Falha ao habilitar catálogo completo paginado em mostrarCategoria!"

    # Search cap 25 -> 80 & Addon/TMDB discovery expansion
    code, _ = re.subn(r'vodRail\.setCards\(([a-zA-Z0-9_$]+)\.slice\(0,25\)\.map\(', r'vodRail.setCards(\1.slice(0,80).map(', code, count=1)
    code = code.replace('i.length<4', 'i.length<8')
    code, _ = re.subn(r'metas\.slice\(0,24\)\.map\(', 'metas.slice(0,60).map(', code, count=1)
    code, _ = re.subn(
        r't=([a-zA-Z0-9_$]+)\+e\.path\+"\?api_key="\+([a-zA-Z0-9_$]+)\+"&language=pt-BR&page=1";(_context\d+)\.n=1;return ([a-zA-Z0-9_$]+)\(t,8e3\);case 1:i=\3\.v;s=i\.ok&&i\.data&&_typeof\(i\.data\)=="object"&&Array\.isArray\(i\.data\.results\)\?i\.data\.results:\[\];',
        r't=[1,2,3].map(function(pg){return \4(\1+e.path+"?api_key="+\2+"&language=pt-BR&page="+pg,8e3).catch(function(){return{ok:!1};});});\3.n=1;return Promise.all(t);case 1:i=\3.v;s=[];i.forEach(function(r0){if(r0&&r0.ok&&r0.data&&Array.isArray(r0.data.results))s=s.concat(r0.data.results);});',
        code,
        count=1
    )
    print("[OK] Catálogo completo (50 mil+ paginado + filtro Letra A-Z + Busca 80 + TMDB 60) aplicado.")

    # 11. Static CSS var(--...) fallbacks for Chromium 38 + Chrome 38/53-safe .com-hero & UI polish CSS
    def resolve_vars(val):
        return re.sub(r'var\(--[a-zA-Z0-9\-_]+\s*,\s*([^)]+)\)', lambda m: m.group(1).strip(), val)

    def replace_css_var_decl(match):
        prop = match.group(1)
        val = match.group(2)
        resolved = resolve_vars(val)
        return f"{prop}:{resolved};{prop}:{val}"

    code, var_count = re.subn(
        r'([a-zA-Z\-]+)\s*:\s*([^;{}]*var\(--[^;{}]+)',
        replace_css_var_decl,
        code
    )
    print(f"[OK] {var_count} declarações CSS var(--...) protegidas com fallback estático.")

    EXTRA_UI_CSS = (
        "#tv-sub-overlay:empty{display:none!important;background:transparent!important;padding:0!important}"
        ".tv-menu-global{background:-webkit-linear-gradient(top,#0b0e14 75%,rgba(11,14,20,0.88) 90%,rgba(11,14,20,0) 100%)!important;background:linear-gradient(180deg,#0b0e14 75%,rgba(11,14,20,0.88) 90%,rgba(11,14,20,0) 100%)!important;z-index:100!important}"
        ".tv-screen>.tv-hero-banner{position:absolute!important;top:110px!important;left:0!important;width:100%!important;height:270px!important;padding:12px 112px 8px!important;justify-content:flex-start!important;z-index:20!important}"
        ".tv-screen-scroll.com-hero{position:absolute!important;top:384px!important;left:0!important;right:0!important;bottom:0!important;height:696px!important;padding-top:10px!important;overflow-y:hidden!important;-webkit-clip-path:none!important;clip-path:none!important}"
        ".tv-hero-title{font-size:52px!important;line-height:64px!important;margin-bottom:4px!important}"
        ".tv-hero-meta{font-size:26px!important;line-height:36px!important;margin-bottom:6px!important}"
        ".tv-hero-synopsis{font-size:24px!important;line-height:34px!important;max-height:68px!important}"
        ".tv-ondemand-pager{display:flex;align-items:center;justify-content:center;padding:24px 70px 60px;flex-wrap:wrap}"
        ".tv-ondemand-pager>*+*{margin-left:20px}"
        ".tv-ondemand-pager-info{font-size:24px;color:rgba(255,255,255,.78);padding:0 12px}"
        ".tv-osd-seekbar.nav-focused{height:14px!important;box-shadow:0 0 0 3px rgba(79,227,208,.85),0 0 18px rgba(0,227,255,.55)!important;background:rgba(255,255,255,.28)!important}"
        ".tv-osd-seekbar.nav-focused .tv-osd-seekbar-fill{background:#4fe3d0!important}"
        ".tv-btn-ver-active{border:3px solid #4fe3d0!important;color:#4fe3d0!important;background:rgba(79,227,208,.14)!important}"
        ".tv-btn-ver-active.nav-focused{background:#fff!important;color:#0b0e14!important;border-color:#fff!important}"
        ".tv-category-chips{flex-wrap:nowrap!important;overflow:hidden!important}"
        ".tv-filtros{padding:0 70px 20px!important}"
    )
    if "/*$vite$:1*/" in code:
        code = code.replace("/*$vite$:1*/", EXTRA_UI_CSS + "/*$vite$:1*/", 1)
    else:
        code = code.replace(".sem-gap .tv-conta>*+*{margin-left:70px}", ".sem-gap .tv-conta>*+*{margin-left:70px}" + EXTRA_UI_CSS, 1)

    code = code.replace("position:absolute;inset:0;", "position:absolute;top:0;right:0;bottom:0;left:0;inset:0;")

    # 12. Inject Saimo Connect Receiver Bridge + Auto-Update Checker right before boot entry function
    bridge_js = build_saimo_connect_bridge(syms, app_version, ota_build=ota_build)
    boot_anchor = f"function {BOOT}(){{"
    assert boot_anchor in code, f"Não foi possível encontrar {boot_anchor}!"
    code = code.replace(
        boot_anchor,
        "\n" + bridge_js + "\n" + boot_anchor + "try{setTimeout(__initSaimoConnectLG,500);}catch(_e){}",
        1
    )
    print(f"[OK] Saimo Connect (:8999) + Verificador de Atualizações injetados em {BOOT}().")

    return polyfill_header + code


def make_ar_member(name, data, mtime=1795227080):
    hdr = f"{name:<16}{mtime:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode("ascii")
    assert len(hdr) == 60
    pad = b"\n" if len(data) % 2 == 1 else b""
    return hdr + data + pad


def render_ota_loader(ota_owner, ota_repo, base_version, base_build=1):
    with open(OTA_LOADER_REF, "r", encoding="utf-8") as f:
        tpl = f.read()
    return (
        tpl.replace("__OTA_OWNER__", str(ota_owner).strip())
        .replace("__OTA_REPO__", str(ota_repo).strip())
        .replace("__BASE_VERSION__", str(base_version).strip())
        .replace("__BASE_BUILD__", str(int(base_build)))
    )


def adapt_ipk(input_ipk, output_ipk=None, save_js_to=None, ota_owner=None, ota_repo=None, ota_build=1):
    if output_ipk is None:
        base, _ = os.path.splitext(input_ipk)
        output_ipk = base + "-2017-webOS35.ipk"

    with open(POLYFILL_REF, "r", encoding="utf-8") as f:
        polyfill_header = f.read()
    with open(SERVICE_JS_REF, "rb") as f:
        service_js_bytes = f.read()

    ota_enabled = bool(ota_owner and ota_repo)

    members = {}
    with open(input_ipk, "rb") as f:
        magic = f.read(8)
        if magic != b"!<arch>\n":
            raise ValueError("Arquivo não é um pacote .ipk (ar archive) válido.")
        while True:
            hdr = f.read(60)
            if not hdr or len(hdr) < 60:
                break
            name = hdr[:16].decode("ascii", errors="ignore").strip().rstrip("/")
            size = int(hdr[48:58].decode("ascii").strip())
            data = f.read(size)
            if size % 2 == 1:
                f.read(1)
            members[name] = data

    # First pass: read app version from appinfo.json
    app_version = "3.5.6"
    with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"]), mode="r:gz") as probe_tf:
        for member in probe_tf.getmembers():
            if member.isfile() and member.name.endswith("appinfo.json"):
                info = json.loads(probe_tf.extractfile(member).read().decode("utf-8"))
                app_version = str(info.get("version", app_version))
                break
    print(f"[INFO] Versão oficial detectada no IPK: v{app_version} (build={ota_build}, OTA={'ON' if ota_enabled else 'OFF'})")

    services_json_bytes = (json.dumps({
        "id": "br.com.saimo.tv.service",
        "description": "Saimo Connect Local Receiver Service",
        "services": [{
            "name": "br.com.saimo.tv.service",
            "description": "Saimo Connect Local Receiver Service",
            "public": True,
            "commands": [
                {"name": "start", "public": True},
                {"name": "state", "public": True}
            ]
        }]
    }, indent=2) + "\n").encode("utf-8")

    service_pkg_json_bytes = (json.dumps({
        "name": "br.com.saimo.tv.service",
        "version": app_version,
        "description": "Saimo Connect Local Receiver Service",
        "main": "saimo_service.js"
    }, indent=2) + "\n").encode("utf-8")

    app_dir_prefix = "usr/palm/applications/br.com.saimo.tv/"
    data_buf = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(members["data.tar.gz"]), mode="r:gz") as src_tf:
        with tarfile.open(fileobj=data_buf, mode="w:gz", format=src_tf.format) as dst_tf:
            for member in src_tf.getmembers():
                if member.isfile() and member.name.endswith("saimo-tv.js"):
                    app_dir_prefix = member.name[: -len("saimo-tv.js")]
                    raw_js = src_tf.extractfile(member).read().decode("utf-8")
                    patched_str = patch_js_code(raw_js, polyfill_header, app_version, ota_build=ota_build)
                    patched_js = patched_str.encode("utf-8")
                    if save_js_to:
                        os.makedirs(os.path.dirname(os.path.abspath(save_js_to)), exist_ok=True)
                        with open(save_js_to, "w", encoding="utf-8", newline="\n") as jf:
                            jf.write(patched_str)
                    member.size = len(patched_js)
                    dst_tf.addfile(member, io.BytesIO(patched_js))
                    print(f"[OK] {member.name} adaptado ({len(patched_js)} bytes)")
                elif member.isfile() and member.name.endswith("appinfo.json"):
                    raw_info = json.loads(src_tf.extractfile(member).read().decode("utf-8"))
                    raw_info["resolution"] = "1280x720"
                    raw_info.pop("uiRevision", None)
                    info_bytes = (json.dumps(raw_info, indent=2) + "\n").encode("utf-8")
                    member.size = len(info_bytes)
                    dst_tf.addfile(member, io.BytesIO(info_bytes))
                    print(f"[OK] {member.name} ajustado para 1280x720 (v{app_version})")
                elif member.isfile() and member.name.endswith("packageinfo.json"):
                    raw_pkg = json.loads(src_tf.extractfile(member).read().decode("utf-8"))
                    raw_pkg["services"] = ["br.com.saimo.tv.service"]
                    pkg_bytes = (json.dumps(raw_pkg, indent=2) + "\n").encode("utf-8")
                    member.size = len(pkg_bytes)
                    dst_tf.addfile(member, io.BytesIO(pkg_bytes))
                    print(f"[OK] {member.name} registrado com serviço br.com.saimo.tv.service")
                elif member.isfile() and member.name.endswith("index.html"):
                    raw_html = src_tf.extractfile(member).read().decode("utf-8")
                    patched_html_str = raw_html.replace("width=1920, height=1080", "width=device-width, height=device-height")
                    if ota_enabled:
                        patched_html_str = re.sub(
                            r'<script\s+(?:defer\s+)?src=["\']\.?/?saimo-tv\.js["\']\s*></script>',
                            '<script defer src="./ota-loader.js"></script>',
                            patched_html_str,
                            count=1,
                        )
                        assert "./ota-loader.js" in patched_html_str, "Falha ao injetar ota-loader.js no index.html!"
                    patched_html = patched_html_str.encode("utf-8")
                    member.size = len(patched_html)
                    dst_tf.addfile(member, io.BytesIO(patched_html))
                    print(f"[OK] {member.name} viewport ajustado" + (" + OTA loader ativado" if ota_enabled else ""))
                elif member.isfile():
                    extracted = src_tf.extractfile(member).read()
                    dst_tf.addfile(member, io.BytesIO(extracted))
                else:
                    dst_tf.addfile(member)

            if ota_enabled:
                ota_js_bytes = render_ota_loader(ota_owner, ota_repo, app_version, ota_build).encode("utf-8")
                ti_ota = tarfile.TarInfo(name=app_dir_prefix + "ota-loader.js")
                ti_ota.type = tarfile.REGTYPE
                ti_ota.mode = 0o644
                ti_ota.uid = 501
                ti_ota.gid = 20
                ti_ota.size = len(ota_js_bytes)
                ti_ota.mtime = 1795227080
                dst_tf.addfile(ti_ota, io.BytesIO(ota_js_bytes))
                print(f"[OK] ota-loader.js embutido (repo={ota_owner}/{ota_repo}, base=v{app_version}-b{ota_build})")

            for dname in ("usr/palm/services", "usr/palm/services/br.com.saimo.tv.service"):
                ti = tarfile.TarInfo(name=dname)
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o777
                ti.uid = 501
                ti.gid = 20
                ti.mtime = 1795227080
                dst_tf.addfile(ti)

            for fname, fbytes in (
                ("usr/palm/services/br.com.saimo.tv.service/services.json", services_json_bytes),
                ("usr/palm/services/br.com.saimo.tv.service/package.json", service_pkg_json_bytes),
                ("usr/palm/services/br.com.saimo.tv.service/saimo_service.js", service_js_bytes),
            ):
                ti = tarfile.TarInfo(name=fname)
                ti.type = tarfile.REGTYPE
                ti.mode = 0o644
                ti.uid = 501
                ti.gid = 20
                ti.size = len(fbytes)
                ti.mtime = 1795227080
                dst_tf.addfile(ti, io.BytesIO(fbytes))
            print("[OK] Serviço Node.js Saimo Connect (:8999) embutido no IPK")

    ipk_bytes = (
        b"!<arch>\n"
        + make_ar_member("debian-binary", members.get("debian-binary", b"2.0\n"))
        + make_ar_member("control.tar.gz", members["control.tar.gz"])
        + make_ar_member("data.tar.gz", data_buf.getvalue())
    )

    os.makedirs(os.path.dirname(os.path.abspath(output_ipk)), exist_ok=True)
    with open(output_ipk, "wb") as f:
        f.write(ipk_bytes)
    print(f"[SUCESSO] Novo pacote v{app_version} gerado em: {output_ipk} ({len(ipk_bytes)} bytes)")
    return app_version


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Adaptador universal do Saimo TV (.ipk) para LG 2017 (webOS 3.5)")
    parser.add_argument("input_ipk", help="Caminho do SaimoTV-LG.ipk oficial")
    parser.add_argument("output_ipk", nargs="?", default=None, help="Caminho do .ipk adaptado de saída")
    parser.add_argument("save_js_to", nargs="?", default=None, help="Caminho opcional para salvar saimo-tv.js")
    parser.add_argument("--ota-owner", default=None, help="Usuário/organização GitHub para OTA automático")
    parser.add_argument("--ota-repo", default=None, help="Nome do repositório GitHub para OTA automático")
    parser.add_argument("--ota-build", type=int, default=1, help="Número de build OTA (padrão: 1)")
    args = parser.parse_args()
    adapt_ipk(
        args.input_ipk,
        args.output_ipk,
        args.save_js_to,
        ota_owner=args.ota_owner,
        ota_repo=args.ota_repo,
        ota_build=args.ota_build,
    )
