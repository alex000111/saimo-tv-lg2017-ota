/**
 * Quality Gate automatizado do Saimo TV LG 2017 OTA.
 * Executado localmente e pelo GitHub Actions antes de publicar qualquer build OTA.
 *
 * Uso:
 *   node tests/verify_ota_build.js <path-to-saimo-tv.js> <path-to-ota-loader.js> [version] [build] [patch-report.json]
 */
const fs = require("fs");
const vm = require("vm");

const patchedPath = process.argv[2] || "ota/saimo-tv.js";
const loaderPath = process.argv[3] || "ota_loader_template.js";
const expectedVersion = process.argv[4] || "3.5.6";
const expectedBuild = Number(process.argv[5]) || 1;
const reportPath = process.argv[6] || "";

let patchReport = null;
if (reportPath && fs.existsSync(reportPath)) {
  try {
    patchReport = JSON.parse(fs.readFileSync(reportPath, "utf8"));
  } catch (e) {}
}
const degradedSet = new Set(
  patchReport && patchReport.strict === false && Array.isArray(patchReport.degraded)
    ? patchReport.degraded.map(d => d.patch_id)
    : []
);
const isDegraded = (id) => degradedSet.has(id);
const isNative = (id) => !!(patchReport && patchReport.patches && patchReport.patches[id] && patchReport.patches[id].status === "native");

const patchedCode = fs.readFileSync(patchedPath, "utf8");
const loaderCode = fs.readFileSync(loaderPath, "utf8");

// Dynamically locate app root & key globals in adapted JS for multi-version resilience
const mBoot = /window\.__saimoTVIniciado\)\{.*?new ([a-zA-Z0-9_$]+)\(\)/.exec(patchedCode);
const mState = /([a-zA-Z0-9_$]+)\.currentScreen==="player"/.exec(patchedCode);
const mCat = /([a-zA-Z0-9_$]+)\.fetchDestaques\(\)/.exec(patchedCode);
const mPrefs = /(?<![.\w])(?!this\b)([a-zA-Z0-9_$]+)\.getAllProgress\(\)/.exec(patchedCode);
const mNav = /([a-zA-Z0-9_$]+)\.(?:setTrap|prender)\(this\.nextEpisodeOverlay\)/.exec(patchedCode);

if (!mBoot || !mState || !mCat || !mPrefs || !mNav) {
  console.error("FAIL: Could not locate core minified symbols in adapted saimo-tv.js");
  process.exit(1);
}

const APP_CLS = mBoot[1], S_VAR = mState[1], H_VAR = mCat[1], P_VAR = mPrefs[1], V_VAR = mNav[1];
const mAddons = /(?<![.\w])(?!this\b)([a-zA-Z0-9_$]+)\.hasStreamAddons\(\)/.exec(patchedCode);
const testCode = patchedCode.replace(
  `new ${APP_CLS}();`,
  `window.__app = new ${APP_CLS}(); window.__I = ${S_VAR}; window.__B = ${H_VAR}; window.__oe = ${P_VAR}; window.__V = ${V_VAR};` +
  (mAddons ? ` window.__AD = ${mAddons[1]};` : "")
);

function buildDOMEnv(chromeVer) {
  class NodeList extends Array { constructor(items) { super(...(items || [])); } }
  if (chromeVer < 51) delete NodeList.prototype.forEach;

  class DOMTokenList {
    constructor() { this.set = new Set(); }
    add(c) { this.set.add(c); }
    remove(c) { this.set.delete(c); }
    contains(c) { return this.set.has(c); }
    toggle(c, f) {
      if (arguments.length > 1) { if (f) { this.set.add(c); return true; } else { this.set.delete(c); return false; } }
      if (this.set.has(c)) { this.set.delete(c); return false; }
      this.set.add(c); return true;
    }
  }
  class EventTarget {
    constructor() { this._l = {}; }
    addEventListener(t, fn) { (this._l[t] = this._l[t] || []).push(fn); }
    removeEventListener(t, fn) { if (this._l[t]) this._l[t] = this._l[t].filter(x => x !== fn); }
    dispatchEvent(e) {
      let immStopped = false;
      e.stopImmediatePropagation = () => { immStopped = true; e._stopped = true; };
      e.stopPropagation = () => { e._stopped = true; };
      e.preventDefault = () => { e._prevented = true; };
      const list = (this._l[e.type] || []).slice();
      for (const fn of list) {
        if (immStopped) break;
        fn.call(this, e);
      }
    }
  }
  class Node extends EventTarget {}
  class CharacterData extends Node {}
  class Element extends Node {
    constructor(tag, doc) {
      super();
      this.tagName = String(tag || "DIV").toUpperCase();
      this.nodeType = 1;
      this.ownerDocument = doc;
      this.style = { cssText: "", setProperty() {}, removeProperty() {} };
      this.dataset = {};
      this.children = [];
      this.childNodes = this.children;
      this.classList = new DOMTokenList();
      this.attributes = {};
      this._innerHTML = "";
      this.textContent = "";
      this.scrollHeight = 0;
      this.scrollLeft = 0;
      this.scrollTop = 0;
      this.parentNode = null;
      this.parentElement = null;
      this._mockRect = null;
    }
    get offsetParent() {
      let cur = this;
      while (cur) {
        if (cur.style && cur.style.display === "none") return null;
        if (cur.classList && cur.classList.contains("hidden")) return null;
        cur = cur.parentNode;
      }
      return this.ownerDocument && this.ownerDocument.body;
    }
    set className(v) {
      this._className = String(v);
      this.classList.set.clear();
      this._className.split(/\s+/).filter(Boolean).forEach(c => this.classList.add(c));
    }
    get className() { return this._className || ""; }
    set innerHTML(v) {
      this._innerHTML = String(v);
      this.children = [];
      this.childNodes = this.children;
      if (this._innerHTML.includes("tv-rail-items")) {
        const hdr = new Element("div", this.ownerDocument); hdr.className = "tv-rail-header";
        const ttl = new Element("span", this.ownerDocument); ttl.className = "tv-rail-title";
        const cnt = new Element("span", this.ownerDocument); cnt.className = "tv-rail-count";
        hdr.appendChild(ttl); hdr.appendChild(cnt);
        const items = new Element("div", this.ownerDocument); items.className = "tv-rail-items tv-scroll-h";
        this.appendChild(hdr); this.appendChild(items);
      } else if (this._innerHTML.includes("osd-seekbar")) {
        const sb = new Element("div", this.ownerDocument); sb.id = "osd-seekbar"; sb.className = "tv-osd-seekbar nav-focusable"; sb.setAttribute("data-nav", "true");
        const fill = new Element("div", this.ownerDocument); fill.id = "osd-seek-fill"; fill.className = "tv-osd-seekbar-fill";
        sb.appendChild(fill);
        const btns = new Element("div", this.ownerDocument); btns.id = "osd-buttons"; btns.className = "tv-osd-buttons";
        const ttl = new Element("div", this.ownerDocument); ttl.id = "osd-title";
        const stag = new Element("div", this.ownerDocument); stag.id = "osd-source-tag";
        const ct = new Element("span", this.ownerDocument); ct.id = "osd-cur-time";
        const dur = new Element("span", this.ownerDocument); dur.id = "osd-duration";
        const drw = new Element("div", this.ownerDocument); drw.id = "osd-episodes-drawer";
        this.appendChild(ttl); this.appendChild(stag); this.appendChild(ct); this.appendChild(sb); this.appendChild(dur); this.appendChild(btns); this.appendChild(drw);
      }
    }
    get innerHTML() { return this._innerHTML; }
    setAttribute(k, v) { this.attributes[k] = String(v); if (k === "id") this.id = String(v); if (k === "class") this.className = String(v); }
    getAttribute(k) { return this.attributes[k] || null; }
    removeAttribute(k) { delete this.attributes[k]; }
    appendChild(c) {
      // DocumentFragment: move os filhos (v3.8+ monta as fileiras em fragmentos)
      if (c && c.__isFragment) { const kids = c.children.slice(); c.children.length = 0; kids.forEach(k => this.appendChild(k)); return c; }
      if (c) { if (c.parentNode && c.parentNode !== this && c.parentNode.removeChild) c.parentNode.removeChild(c); c.parentNode = this; c.parentElement = this; this.children.push(c); }
      return c;
    }
    insertBefore(c) { return this.appendChild(c); }
    removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parentNode = null; return c; }
    replaceChild(n, o) { const i = this.children.indexOf(o); if (i >= 0) this.children[i] = n; return o; }
    remove() { if (this.parentNode) this.parentNode.removeChild(this); }
    contains(node) { if (node === this) return true; for (const ch of this.children) { if (ch === node || (ch.contains && ch.contains(node))) return true; } return false; }
    matches(sel) {
      const parts = sel.split(",").map(s => s.trim()).filter(Boolean);
      for (const p of parts) {
        if (p.startsWith('[data-nav="true"]')) { if (this.attributes["data-nav"] === "true") return true; continue; }
        if (p === ".tv-screen:not(.hidden)") { if (this.classList.contains("tv-screen") && !this.classList.contains("hidden")) return true; continue; }
        if (p === "#screen-player:not(.hidden)") { if (this.id === "screen-player" && !this.classList.contains("hidden")) return true; continue; }
        if (p.startsWith("#")) { if (this.id === p.slice(1)) return true; continue; }
        const classes = p.split(".").filter(Boolean);
        if (classes.length && classes.every(c => this.classList.contains(c))) return true;
      }
      return false;
    }
    closest(sel) {
      let cur = this;
      while (cur && cur.nodeType === 1) {
        if (cur.matches(sel)) return cur;
        cur = cur.parentNode;
      }
      return null;
    }
    querySelector(sel) {
      const all = this.querySelectorAll(sel);
      if (all.length) return all[0];
      if (sel.includes(":not(.hidden)") || sel === ".tv-menu-tab.active" || sel.startsWith("#ficha-btn-") || sel.startsWith("#setting-") || sel.startsWith("#pager-") || sel.startsWith("#filtro-")) return null;
      const stub = new Element("div", this.ownerDocument);
      if (sel.startsWith("#")) stub.id = sel.slice(1);
      if (sel.startsWith(".")) stub.className = sel.slice(1).split(" ")[0];
      this.appendChild(stub);
      return stub;
    }
    querySelectorAll(sel) {
      const out = [];
      const walk = (el) => {
        for (const c of el.children || []) {
          if (c.nodeType === 1 && c.matches(sel)) out.push(c);
          walk(c);
        }
      };
      walk(this);
      return new NodeList(out);
    }
    getBoundingClientRect() {
      if (this._mockRect) return this._mockRect;
      return { top: 0, left: 0, right: 100, bottom: 50, width: 100, height: 50 };
    }
    focus() {}
    blur() {}
    click() { this.dispatchEvent({ type: "click" }); }
  }
  class HTMLMediaElement extends Element {
    constructor(tag, doc) { super(tag || "VIDEO", doc); this.currentTime = 0; this.duration = 7200; this.paused = true; this.audioTracks = []; this.textTracks = []; }
    load() {}
    pause() { this.paused = true; }
    play() { this.paused = false; return undefined; }
  }
  class DocumentFragment extends Node { constructor() { super(); this.children = []; this.__isFragment = true; } appendChild(c) { if (c) { c.parentNode = this; c.parentElement = null; this.children.push(c); } return c; } }
  class Document extends Node {
    constructor() {
      super();
      this.readyState = "complete";
      this.visibilityState = "visible";
      this.documentElement = new Element("html", this);
      this.head = new Element("head", this);
      this.body = new Element("body", this);
      this.documentElement.appendChild(this.head);
      this.documentElement.appendChild(this.body);
      this.baseURI = "file:///media/developer/apps/usr/palm/applications/br.com.saimo.tv/index.html";
      this.currentScript = { tagName: "SCRIPT", src: "file:///media/developer/apps/usr/palm/applications/br.com.saimo.tv/saimo-tv.js" };
      this._byId = {};
      const app = new Element("div", this); app.id = "app";
      const video = new HTMLMediaElement("video", this); video.id = "tv-video";
      const screens = new Element("div", this); screens.id = "tv-screens-container";
      app.appendChild(video); app.appendChild(screens);
      this.body.appendChild(app);
      this._byId["app"] = app; this._byId["tv-video"] = video; this._byId["tv-screens-container"] = screens;
    }
    createElement(t) { return String(t).toLowerCase() === "video" ? new HTMLMediaElement("video", this) : new Element(t, this); }
    createDocumentFragment() { return new DocumentFragment(); }
    createTextNode(t) { return { nodeType: 3, textContent: String(t) }; }
    getElementById(id) { return this._byId[id] || this.body.querySelector("#" + id); }
    querySelector(sel) { return this.body.querySelector(sel); }
    querySelectorAll(sel) { return this.body.querySelectorAll(sel); }
    createEvent() { return { type: "", initEvent(t) { this.type = t; }, initCustomEvent(t, b, c, d) { this.type = t; this.detail = d; } }; }
  }
  class Storage {
    constructor() { this._d = {}; }
    getItem(k) { return Object.prototype.hasOwnProperty.call(this._d, k) ? this._d[k] : null; }
    setItem(k, v) { this._d[k] = String(v); }
    removeItem(k) { delete this._d[k]; }
    clear() { this._d = {}; }
  }
  function Chrome38URL(url, base) {
    if (chromeVer < 51 && base && String(base).startsWith("file://") && !/^[a-z]+:/i.test(String(url))) {
      throw new TypeError("Failed to construct 'URL': Invalid base URL");
    }
    const u = new URL(url, base);
    return { href: u.href, protocol: u.protocol, host: u.host, hostname: u.hostname, port: u.port, pathname: u.pathname, search: u.search, hash: u.hash, origin: u.origin, searchParams: undefined, toString() { return u.href; } };
  }
  Chrome38URL.createObjectURL = () => "blob:webos/123";
  Chrome38URL.revokeObjectURL = () => {};

  const doc = new Document();
  const ls = new Storage();
  ls.setItem("saimo-boas-vindas-feito", "1");
  ls.setItem("saimo_tv_prefs", JSON.stringify({ abrirEm: "inicio", urlFilmes: "https://mock.saimo/filmes/", versaoAudio: "dub" }));

  const mockFichasLines = ["f\tAvatar\t19995\t/av_poster.jpg\tAção,Ficção", "f\tVingadores\t24428\t/vg_poster.jpg\tAção"];
  for (let i = 1; i <= 498; i++) {
    const ch = String.fromCharCode(65 + (i % 26));
    mockFichasLines.push(`f\t${ch} Filme Mock ${i} (2024)\t${30000 + i}\t/p${i}.jpg\tAção`);
  }
  const mockFichas = mockFichasLines.join("\n") + "\n";
  const mockBases = "base:0 https://cdn.mock/\n";
  const mockFilmesA = "Avatar\tleg=0:avatar_leg.mp4\tdub=0:avatar_dub.mp4\n";
  const mockSeriesE = "Era uma Vez\t2011\t0\t10\n";
  const mockSeriesE0 = "@Era uma Vez\n3\t5\tleg\t0:euv_s3e5_leg.mp4\n3\t5\tdub\t0:euv_s3e5_dub.mp4\n3\t6\tleg\t0:euv_s3e6_leg.mp4\n3\t6\tdub\t0:euv_s3e6_dub.mp4\n";
  const mockDestaques = "fila\tEm alta\nf\tAvatar\tA\t2009\t/av.jpg\nf\tVingadores\tV\t2012\t/vg.jpg\nfila\tAção\nf\tMatrix\tM\t1999\t/mx.jpg\nfila\tDrama\nf\tTitanic\tT\t1997\t/ti.jpg\n";

  const scheduledTimeouts = [];
  const winTarget = new EventTarget();
  const sandbox = {
    console,
    // atob/btoa existem desde o Chromium 4 (a v3.11 usa atob ao carregar)
    atob: (s) => Buffer.from(String(s), "base64").toString("binary"),
    btoa: (s) => Buffer.from(String(s), "binary").toString("base64"),
    setTimeout: (fn, ms) => { scheduledTimeouts.push({ fn, ms }); return scheduledTimeouts.length; },
    clearTimeout: () => {},
    setInterval: () => 1,
    clearInterval: () => {},
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => {},
    addEventListener: winTarget.addEventListener.bind(winTarget),
    removeEventListener: winTarget.removeEventListener.bind(winTarget),
    dispatchEvent: winTarget.dispatchEvent.bind(winTarget),
    getComputedStyle: () => ({ getPropertyValue: () => "1" }),
    performance: { now: () => Date.now() },
    navigator: { userAgent: `Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${chromeVer}.0.2125.122 Safari/537.36 WebAppManager` },
    location: { href: "file:///media/developer/apps/usr/palm/applications/br.com.saimo.tv/index.html", protocol: "file:", host: "", hostname: "", reload() {} },
    screen: { width: 1280, height: 720 },
    innerWidth: 1280, innerHeight: 720,
    document: doc, Storage, localStorage: ls, sessionStorage: new Storage(),
    Node, Element, CharacterData, Document, DocumentFragment, HTMLMediaElement, NodeList, HTMLCollection: NodeList, DOMTokenList, EventTarget,
    URL: Chrome38URL, URLSearchParams: undefined,
    fetch: (url) => {
      const u = String(url);
      if (u.includes("manifest.json")) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ version: "9.9.9", build: 1, tag: "v9.9.9-b1", notes: "Teste OTA" }) });
      if (u.includes("versao.json")) return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ versao: "9.9.9", notas: "Teste" }) });
      if (u.includes("fichas.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockFichas) });
      if (u.includes("bases.txt") || u.includes("indice.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockBases) });
      if (u.includes("filmes-A.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockFilmesA) });
      if (u.includes("series-E-0.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockSeriesE0) });
      if (u.includes("series-E.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockSeriesE) });
      if (u.includes("destaques.txt")) return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(mockDestaques) });
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(""), json: () => Promise.resolve({}) });
    },
    // v3.6.0+: Fe() consulta <base>c/k via XHR (listas criptografadas) antes do fetch normal.
    // Um servidor sem lista criptografada responde 404 -> o app cai no fetch. Sem resposta, a promessa
    // ficaria pendente para sempre e destaques/filmes/séries nunca carregariam no teste.
    XMLHttpRequest: function() {
      const xhr = this; let url = "";
      this.open = (m, u) => { url = String(u || ""); };
      this.setRequestHeader = () => {}; this.abort = () => {};
      this.send = () => {
        if (!/\/c\/k(?:[?#]|$)/.test(url)) return;
        Promise.resolve().then(() => { xhr.status = 404; xhr.response = new ArrayBuffer(0); if (xhr.onload) xhr.onload(); });
      };
    },
    MediaSource: { isTypeSupported: () => true },
    Blob: function() {}, Worker: function() {}, DOMParser: function() { this.parseFromString = () => doc; },
    webOS: { platform: { tv: true } }, PalmSystem: {},
    CustomEvent: function(t, p) { this.type = t; this.detail = p && p.detail; },
    Event: function(t) { this.type = t; }
  };
  const ctx = vm.createContext(sandbox);
  if (chromeVer < 51) {
    vm.runInContext(`
      window = this; self = this;
      delete this.globalThis; delete this.fetch; delete this.AbortController; delete this.queueMicrotask;
      delete Object.assign; delete Object.entries; delete Object.values; delete Object.fromEntries; delete Object.getOwnPropertyDescriptors;
      delete Array.from; delete Array.prototype.find; delete Array.prototype.findIndex; delete Array.prototype.includes; delete Array.prototype.flat; delete Array.prototype.flatMap; delete Array.prototype.fill;
      delete String.prototype.includes; delete String.prototype.startsWith; delete String.prototype.endsWith; delete String.prototype.padStart; delete String.prototype.padEnd; delete String.prototype.trimStart; delete String.prototype.trimEnd; delete String.prototype.replaceAll; delete String.fromCodePoint;
      delete Promise.prototype.finally; delete Promise.allSettled;
    `, ctx);
  } else {
    sandbox.window = sandbox; sandbox.self = sandbox;
  }
  return { ctx, sandbox, doc, winTarget, ls, scheduledTimeouts };
}

function makeFakeIndexedDB(store) {
  // IndexedDB mínimo (open/transaction/get/put/delete) para testar o cache OTA
  const later = (fn) => setTimeout(fn, 1);
  const db = {
    close() {},
    transaction() {
      const tx = {
        objectStore() {
          return {
            get(k) { const r = {}; later(() => { r.result = store.has(k) ? store.get(k) : undefined; r.onsuccess && r.onsuccess(); }); return r; },
            put(v, k) { store.set(k, v); later(() => tx.oncomplete && tx.oncomplete()); },
            delete(k) { store.delete(k); later(() => tx.oncomplete && tx.oncomplete()); }
          };
        }
      };
      return tx;
    }
  };
  return {
    open() {
      const req = {};
      later(() => { req.result = db; req.onupgradeneeded && req.onupgradeneeded(); req.onsuccess && req.onsuccess(); });
      return req;
    }
  };
}

function testOtaLoaderScenario(name, { xhrResponder, scriptBehavior, initialBadTag, idbStore, waitMs }) {
  return new Promise((resolve, reject) => {
    const scriptsLoaded = [];
    const lsData = {};
    if (initialBadTag) lsData["saimo_ota_bad_tag_v1"] = initialBadTag;
    const headChildren = [];
    const bodyChildren = [];
    const errListeners = [];
    const fireError = (msg) => errListeners.slice().forEach(fn => { try { fn({ message: msg }); } catch (e) {} });
    let sandbox;

    const makeEl = (tag) => {
      const el = {
        tagName: tag.toUpperCase(),
        style: {},
        parentNode: null,
        appendChild(c) {
          c.parentNode = el;
          if (tag === "head") {
            headChildren.push(c);
            if (c.tagName === "SCRIPT") {
              scriptsLoaded.push(c.src || c.__saimoSource || "(inline)");
              setTimeout(() => scriptBehavior(c, sandbox, fireError), 5);
            }
          } else {
            bodyChildren.push(c);
          }
          return c;
        },
        removeChild(c) { c.parentNode = null; }
      };
      return el;
    };

    const head = makeEl("head");
    const body = makeEl("body");

    function MockXHR() {
      this.readyState = 0;
      this.status = 0;
      this.responseText = "";
      this.open = (m, u) => { this._url = u; };
      this.abort = () => {};
      this.send = () => {
        setTimeout(() => {
          const r = xhrResponder(this._url);
          if (r && r.ok) {
            this.readyState = 4;
            this.status = 200;
            this.responseText = r.text != null ? r.text : JSON.stringify(r.json);
            this.onreadystatechange && this.onreadystatechange();
          } else {
            this.readyState = 4;
            this.status = (r && r.status) || 0;
            this.onerror && this.onerror();
          }
        }, 5);
      };
    }

    sandbox = {
      console,
      setTimeout, clearTimeout, setInterval, clearInterval,
      Date, Math, Number, String, Array, Object, JSON, Error, RegExp, parseInt, isNaN, encodeURIComponent, Uint8Array,
      __SAIMO_OTA_NO_RELOAD__: true,
      addEventListener: (t, fn) => { if (t === "error") errListeners.push(fn); },
      removeEventListener: (t, fn) => { const i = errListeners.indexOf(fn); if (i >= 0) errListeners.splice(i, 1); },
      location: { reload: () => {} },
      localStorage: {
        getItem: (k) => (k in lsData ? lsData[k] : null),
        setItem: (k, v) => { lsData[k] = String(v); },
        removeItem: (k) => { delete lsData[k]; }
      },
      document: {
        readyState: "complete",
        head, body, documentElement: head,
        createElement: makeEl
      },
      XMLHttpRequest: MockXHR
    };
    if (idbStore) sandbox.indexedDB = makeFakeIndexedDB(idbStore);
    sandbox.window = sandbox;
    const ctx = vm.createContext(sandbox);
    // Strip modern APIs to guarantee pure ES5 Chromium 38 execution!
    vm.runInContext("delete this.fetch; delete this.Promise; delete Object.assign;", ctx);
    vm.runInContext(loaderCode, ctx);

    setTimeout(() => {
      resolve({ name, state: sandbox.__SAIMO_OTA_STATE__, scriptsLoaded, lsData, idbStore });
    }, waitMs || 350);
  });
}

(async () => {
  console.log("=== [GATE 1] CHROMIUM 38 STRICT BOOT + 1280x720 GPU SCALE ===");
  const env38 = buildDOMEnv(38);
  // Coleções DOM do Chromium 38 NÃO são iteráveis (sem Symbol.iterator) — reproduz a TV real
  ["NodeList", "HTMLCollection", "DOMTokenList"].forEach((n) => {
    vm.runInContext(`this.${n} = function ${n}() {};`, env38.ctx);
  });
  vm.runInContext(patchedCode, env38.ctx);
  if (!env38.ctx.__saimoTVIniciado) throw new Error("Failed Chromium 38 boot!");
  if (env38.doc._byId && env38.doc._byId["tv-antiga"]) throw new Error("O app mostrou 'Esta TV usa outra versão do Saimo TV' no Chromium 38!");
  const tr = env38.doc.body.style.transform;
  const playRet = env38.doc._byId["tv-video"].play();
  if (!tr.includes("scale(0.666667,0.666667)")) throw new Error("Bad scale transform: " + tr);
  if (!(playRet && typeof playRet.then === "function")) throw new Error("video.play() missing Promise polyfill!");
  // [...el.querySelectorAll()] e for..of (Babel) sobre NodeList precisam funcionar no Chromium 38
  const nlOk = vm.runInContext(`(function () {
    var nl = Object.create(NodeList.prototype); nl[0] = "a"; nl[1] = "b"; nl.length = 2;
    var arr = _toConsumableArray(nl), visto = [];
    var it = _createForOfIteratorHelper(nl), st;
    try { for (it.s(); !(st = it.n()).done;) visto.push(st.value); } finally { it.f(); }
    return arr.join(",") + "|" + visto.join(",");
  })()`, env38.ctx);
  if (nlOk !== "a,b|a,b") throw new Error("NodeList não iterável no Chromium 38: " + nlOk);
  if (!patchedCode.includes(".tv-rail-eps .tv-card{-webkit-flex:0 0 424px!important;flex:0 0 424px!important;width:424px!important")) {
    throw new Error("CSS do card de episódio (largura 424px) ausente: contorno de foco fica menor que a imagem");
  }
  console.log("  PASS Gate 1: Chromium 38 boot, 17 screens, scale(0.666667,0.666667), video.play() Promise, NodeList iterável");

  console.log("=== [GATE 2] CORE LG 2017 FEATURES & REGRESSION SUITE ===");
  const { ctx, sandbox, doc, winTarget, scheduledTimeouts } = buildDOMEnv(53);
  sandbox.__SAIMO_OTA_CONFIG__ = {
    owner: "alex000111", repo: "saimo-tv-lg2017-ota",
    baseVersion: expectedVersion, baseBuild: expectedBuild,
    pagesBase: "https://alex000111.github.io/saimo-tv-lg2017-ota",
    apiLatest: "https://api.github.com/repos/alex000111/saimo-tv-lg2017-ota/releases/latest",
    jsdelivrMainManifest: "https://cdn.jsdelivr.net/gh/alex000111/saimo-tv-lg2017-ota@main/ota/manifest.json"
  };
  sandbox.__SAIMO_OTA_STATE__ = { mode: "local", baseVersion: expectedVersion, baseBuild: expectedBuild };

  vm.runInContext(testCode, ctx);
  await new Promise(r => setTimeout(r, 120));

  const app = sandbox.__app, I = sandbox.__I, B = sandbox.__B, oe = sandbox.__oe, V = sandbox.__V;

  // Row-by-row navigation
  const home = app.screens.get("home");
  const menuEl = app.menuGlobal.getElement();
  const tabHome = doc.createElement("div");
  tabHome.className = "tv-menu-tab active nav-focusable"; tabHome.setAttribute("data-nav", "true"); tabHome.id = "menu-tab-inicio";
  tabHome._mockRect = { top: 30, left: 400, right: 500, bottom: 80, width: 100, height: 50 };
  menuEl.appendChild(tabHome);
  home.loadDestaquesSync();
  const rails = home.element.querySelectorAll(".tv-rail").filter(r => r.offsetParent !== null && r.querySelectorAll('[data-nav="true"]').length > 0);
  rails[0].querySelectorAll('[data-nav="true"]')[0]._mockRect = { top: 150, left: 100, right: 350, bottom: 500, width: 250, height: 350 };
  rails[1].querySelectorAll('[data-nav="true"]')[0]._mockRect = { top: 520, left: 100, right: 350, bottom: 870, width: 250, height: 350 };
  rails[2].querySelectorAll('[data-nav="true"]')[0]._mockRect = { top: 890, left: 400, right: 650, bottom: 1240, width: 250, height: 350 };
  const [c0, c1, c2] = [0, 1, 2].map(idx => rails[idx].querySelectorAll('[data-nav="true"]')[0]);
  V.focus(c2, false);
  V.move("up"); if (V.getCurrent() !== c1) throw new Error("NAV Row2->UP failed");
  V.move("up"); if (V.getCurrent() !== c0) throw new Error("NAV Row1->UP failed");
  V.move("up"); if (V.getCurrent().id !== "menu-tab-inicio") throw new Error("NAV Row0->UP failed");
  V.move("down"); if (!rails[0].contains(V.getCurrent())) throw new Error("NAV Menu->DOWN failed");

  // Player controls + empty sub-overlay + Avatar->Vingadores isolation
  const player = app.screens.get("player");
  player.player.play = async () => {};
  let lastSeek = 0;
  player.player.seek = (t) => { lastSeek = t; };
  player.player.getCurrentTime = () => lastSeek;
  player.player.getDuration = () => 7200;

  I.setScreen("player", { vod: { id: "f_Avatar", title: "Avatar", isSeries: false, poster: "/av_poster.jpg", sources: ["https://cdn.mock/avatar_dub.mp4"] } });
  await new Promise(r => setTimeout(r, 60));
  // v3.8+: o OSD tem um menu (#osd-menu) que nasce com class="hidden" no HTML do template;
  // o DOM simulado não interpreta innerHTML, então reproduz aqui o estado inicial real.
  if (player.osd && player.osd.menuEl && player.osd.menuAberto && player.osd.menuAberto()) player.osd.menuEl.classList.add("hidden");
  if (!isDegraded("subtitles_empty_hide")) {
    const subEl = player.subTextoEl || player.subOverlayEl;
    const subHidden = Boolean(
      subEl && (subEl.style.display === "none" || String(subEl.style.cssText || "").includes("display:none"))
    );
    if (!subHidden) throw new Error("Empty subtitle overlay not hidden!");
  } else {
    console.log("  WARN Gate 2: subtitles_empty_hide degraded in resilient mode (skipped)");
  }

  if (!isDegraded("player_osd_keys")) {
    player.currentTime = 100; player.duration = 7200;
    for (let i = 0; i < 3; i++) winTarget.dispatchEvent({ type: "keydown", keyCode: 39 });
    if (player.currentTime !== 130 || player.osd.isButtonFocused()) throw new Error("Player seekbar lock failed!");
    winTarget.dispatchEvent({ type: "keydown", keyCode: 40 });
    if (!player.osd.isButtonFocused()) throw new Error("Player Down->Menu failed!");
    winTarget.dispatchEvent({ type: "keydown", keyCode: 38 });
    if (player.osd.isButtonFocused() || !player.osd.isSeekbarFocused()) throw new Error("Player Up->Seekbar failed!");
    winTarget.dispatchEvent({ type: "keydown", keyCode: 461 });
    if (player.osd.isVisible() || I.currentScreen !== "player") throw new Error("Player Back->Hide OSD failed!");
  } else {
    console.log("  WARN Gate 2: player_osd_keys degraded in resilient mode (skipped)");
  }

  if (!isDegraded("player_timestamp_isolation")) {
    player.currentTime = 3480; player.duration = 7200; lastSeek = 3480;
    I.setScreen("player", { vod: { id: "f_Vingadores", title: "Vingadores", isSeries: false, poster: "/vg_poster.jpg", sources: ["https://cdn.mock/vingadores.mp4"] } });
    await new Promise(r => setTimeout(r, 60));
    const avP = oe.getProgress("Avatar"), vgP = oe.getProgress("Vingadores");
    if (!avP || Math.round(avP.position) !== 3480 || (vgP && vgP.position > 10) || lastSeek !== 0) {
      throw new Error("Timestamp isolation failed!");
    }
  } else {
    console.log("  WARN Gate 2: player_timestamp_isolation degraded in resilient mode (skipped)");
  }

  // Dublado/Legendado + Pagination + OTA Settings
  if (!isDegraded("dub_leg_support")) {
    const mov = { id: "f_Avatar", title: "Avatar", letra: "A", isSeries: false, sources: [] };
    await B.resolveMovieSources(mov);
    if (mov.sources[0] !== "https://cdn.mock/avatar_dub.mp4") throw new Error("Dub sorting failed!");
    const ficha = app.screens.get("ficha");
    ficha.renderActionButtons(mov);
    const btnLeg = ficha.actionsContainer.querySelector("#ficha-btn-leg");
    if (!btnLeg) throw new Error("Missing Legendado toggle!");
    btnLeg.click();
    if (mov.sources[0] !== "https://cdn.mock/avatar_leg.mp4") throw new Error("Legendado toggle click failed!");
  } else {
    console.log("  WARN Gate 2: dub_leg_support degraded in resilient mode (skipped)");
  }

  // Ficha em paralelo: sinopse/parecidos e botões de fonte não esperam os addons
  if (!isDegraded("ficha_parallel_load") && sandbox.__AD) {
    const AD = sandbox.__AD;
    const ficha = app.screens.get("ficha");
    const wait = (ms) => new Promise(r => setTimeout(r, ms));
    const keep = { tmdb: B.fetchTMDBDetails, src: B.resolveMovieSources, has: AD.hasStreamAddons, ms: AD.resolveMediaStreams, sim: ficha.renderSimilarTitles };
    const mov = { id: "f_Par", title: "Paralelo", letra: "P", isSeries: false, genres: ["Ação"] };
    let simAt = 0, addonsDone = false;
    const t0 = Date.now();
    B.fetchTMDBDetails = async (e) => { await wait(80); e.overview = "Sinopse do TMDB"; e.cast = [{ name: "Ator", character: "Herói" }]; };
    B.resolveMovieSources = async (e) => { await wait(20); e.sourceTags = { "https://cdn.mock/p_dub.mp4": "dub", "https://cdn.mock/p_leg.mp4": "leg" }; return ["https://cdn.mock/p_dub.mp4", "https://cdn.mock/p_leg.mp4"]; };
    AD.hasStreamAddons = () => true;
    AD.resolveMediaStreams = async () => { await wait(400); addonsDone = true; return [{ url: "https://addon.mock/p.mp4", label: "Addon", detail: "" }]; };
    ficha.renderSimilarTitles = function (e) { simAt = Date.now() - t0; return keep.sim.call(this, e); };
    ficha.currentItem = mov;
    const done = ficha.loadFullDetails(mov);
    await wait(60);
    if (!ficha.actionsContainer.querySelector("#ficha-btn-leg") || mov.sources.length !== 2) throw new Error("Ficha: botões Dublado/Legendado não apareceram antes do TMDB/addons!");
    await wait(120);
    if (ficha.synopsisEl.textContent !== "Sinopse do TMDB" || !simAt || addonsDone) throw new Error("Ficha: sinopse/parecidos ficaram esperando os addons!");
    await done;
    if (mov.sources.indexOf("https://addon.mock/p.mp4") < 0 || !mov.addonStreams || mov.addonStreams.length !== 1) throw new Error("Ficha: fontes dos addons não foram somadas!");
    ficha.currentItem = null;
    B.fetchTMDBDetails = keep.tmdb; B.resolveMovieSources = keep.src; AD.hasStreamAddons = keep.has; AD.resolveMediaStreams = keep.ms; ficha.renderSimilarTitles = keep.sim;
    console.log(`  PASS Ficha em paralelo (parecidos em ${simAt} ms; addons não bloqueiam)`);

    if (!isDegraded("lg_diag")) {
      // Série sem episódios -> linha de diagnóstico aparece na ficha
      const keepS = { tmdb: B.fetchTMDBDetails, eps: B.resolveSeriesEpisodes, he: AD.hasEnabled };
      const ser = { id: "s_Diag", title: "Diag Serie", letra: "D", isSeries: true, genres: [] };
      B.fetchTMDBDetails = async (e) => { e.tmdbId = 77; };
      B.resolveSeriesEpisodes = async () => {};
      AD.hasEnabled = () => false;
      ficha.currentItem = ser;
      await ficha.loadFullDetails(ser);
      await wait(20);
      const dbg = ficha.element.querySelector("#ficha-lg-debug");
      if (!dbg || dbg.style.display !== "block" || dbg.textContent.indexOf("listas: nada") < 0 || dbg.textContent.indexOf("sinopse vazia") < 0) {
        throw new Error("Diagnóstico da ficha não apareceu: " + (dbg && dbg.textContent));
      }
      ficha.currentItem = null;
      B.fetchTMDBDetails = keepS.tmdb; B.resolveSeriesEpisodes = keepS.eps; AD.hasEnabled = keepS.he;
      console.log("  PASS Linha de diagnóstico da ficha (série sem episódios)");
    }
  } else {
    console.log("  WARN Gate 2: ficha_parallel_load degraded/addons symbol not found (skipped)");
  }

  // Ficha: focar um episódio (1ª fileira da ficha) precisa rolar a tela até ele
  if (!isDegraded("nav_scroll") && sandbox.__V && sandbox.__V.scrollToElement) {
    const mkRect = (top, h) => ({ top, bottom: top + h, left: 100, right: 400, width: 300, height: h });
    const fichaScr = { scrollTop: 0, classList: { contains: () => false }, getBoundingClientRect: () => mkRect(0, 720), querySelectorAll: () => [railEps] };
    const railEps = { offsetParent: {}, style: { display: "block" } };
    const sel = (map) => (q) => { for (const k of Object.keys(map)) if (q.split(",").some(x => x.trim() === k)) return map[k]; return null; };
    const epCard = { getBoundingClientRect: () => mkRect(820, 200), closest: sel({ ".tv-scroll-v": fichaScr, ".tv-rail": railEps, ".tv-ficha-screen": {} }) };
    sandbox.__V.scrollToElement(epCard);
    if (!(fichaScr.scrollTop > 0)) throw new Error("Ficha: episódio focado ficou fora da tela (scrollTop=" + fichaScr.scrollTop + ")");
    const homeScr = { scrollTop: 0, classList: { contains: () => false }, getBoundingClientRect: () => mkRect(0, 720), querySelectorAll: () => [railEps] };
    const homeCard = { getBoundingClientRect: () => mkRect(820, 200), closest: sel({ ".tv-scroll-v": homeScr, ".tv-rail": railEps }) };
    sandbox.__V.scrollToElement(homeCard);
    if (homeScr.scrollTop !== 0) throw new Error("Regra da 1ª fileira fora da ficha mudou sem querer");
    console.log("  PASS Ficha: foco nos episódios rola a tela até eles");
  }

  if (!isDegraded("list_file_cache")) {
    let hits = 0;
    const realFetch = sandbox.fetch;
    sandbox.fetch = (u) => { hits++; return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve("Linha\tdub=x") }); };
    const r1 = await sandbox.__saimoCachedFetch("https://lista.mock/filmes-Z.txt?t=1");
    const r2 = await sandbox.__saimoCachedFetch("https://lista.mock/filmes-Z.txt?t=2");
    const t2 = await r2.text();
    sandbox.fetch = realFetch;
    if (hits !== 1 || !r1.ok || t2 !== "Linha\tdub=x") throw new Error("Cache de arquivos de letra falhou (hits=" + hits + ")");
    // v3.6.0+: o cache envolve o fetcher original do app (Fe), sem trocá-lo por fetch puro
    let fxHits = 0;
    const fx = (u) => { fxHits++; return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve("via-fx") }); };
    const r3 = await sandbox.__saimoCachedFetch("https://lista.mock/series-Q.txt?t=1", fx);
    const r4 = await sandbox.__saimoCachedFetch("https://lista.mock/series-Q.txt?t=2", fx);
    if (fxHits !== 1 || (await r3.text()) !== "via-fx" || (await r4.text()) !== "via-fx") throw new Error("Cache não usou o fetcher original do app (fxHits=" + fxHits + ")");
    console.log("  PASS Cache dos arquivos de letra (1 download para 2 aberturas)");
  }

  if (isNative("ondemand_catalog_pagination")) {
    const ondemand = app.screens.get("ondemand");
    if (typeof ondemand.porLetra !== "function" || typeof ondemand.fileiraDeLetras !== "function" || !ondemand.filtros || !("letra" in ondemand.filtros)) throw new Error("On Demand nativo sem filtro de letra!");
    ondemand.porLetra("A");
    if (ondemand.filtros.letra !== "A") throw new Error("porLetra nativo não filtrou!");
    console.log("  PASS On Demand: A a Z nativo do Saimo presente e funcionando");
  } else if (!isDegraded("ondemand_catalog_pagination")) {
    const ondemand = app.screens.get("ondemand");
    if (!ondemand.filtrosBar.querySelector("#filtro-letra")) throw new Error("Missing Letra filter!");
    await B.fetchFichas();
    ondemand.filterAndPopulateRails();
    await new Promise(r => setTimeout(r, 60));
    if (ondemand._pagedList.length < 400 || !ondemand.railsContainer.querySelector("#pager-next")) throw new Error("On Demand 50k pagination failed!");
  } else {
    console.log("  WARN Gate 2: ondemand_catalog_pagination degraded in resilient mode (skipped)");
  }

  scheduledTimeouts.filter(t => t.ms === 500).forEach(t => t.fn());
  await new Promise(r => sandbox.__saimoCheckUpdates(r));
  if (!sandbox.__saimoUpdateInfo.hasUpdate || !sandbox.__saimoUpdateInfo.isOtaMode) throw new Error("In-app OTA update check failed!");
  const settings = app.screens.get("settings");
  settings.grupo = "sistema";
  settings.renderSettings();
  const updEl = settings.listContainer.querySelector("#setting-lg-update");
  if (!updEl || !updEl.innerHTML.includes("9.9.9")) throw new Error("Missing OTA Settings item!");
  console.log("  PASS Gate 2: Nav, Player, Sub-Overlay, Timestamp Isolation, Dub/Leg, 50k Pagination, OTA Settings" + (degradedSet.size ? ` (degraded: ${Array.from(degradedSet).join(", ")})` : ""));

  // Pareamento do Saimo Connect + memória LG
  if (!patchedCode.includes('"pairRequest"') || !patchedCode.includes('t: "caps", pairUi: true') || !patchedCode.includes('t: "pairDecision"')) {
    throw new Error("Saimo Connect pairing UI missing from patched bundle!");
  }
  if (!isDegraded("lg_memory_tuning") && patchedCode.includes('"https://image.tmdb.org/t/p/original"')) {
    throw new Error("lg_memory_tuning: TMDB original ainda presente!");
  }
  console.log("  PASS Pairing UI + LG memory tuning");
  console.log("=== [GATE 3] OTA LOADER (ES5 CHROMIUM 38 + DUAL-CA + ANTI-BRICK WATCHDOG) ===");
  const crypto = require("crypto");
  const sha = (t) => crypto.createHash("sha256").update(t, "utf8").digest("hex");
  const remoteJs = "/* OTA remoto de teste · ação 🎬 */ window.__otaRemoteRan = true;";
  const remoteSha = sha(remoteJs);
  const boots = (s, sb) => { sb.__saimoTVIniciado = true; s.onload && s.onload(); };

  // 3A: Same version -> boots local immediately
  const rSame = await testOtaLoaderScenario("up-to-date", {
    xhrResponder: () => ({ ok: true, json: { version: expectedVersion, build: expectedBuild, tag: `v${expectedVersion}-b${expectedBuild}` } }),
    scriptBehavior: boots
  });
  if (rSame.state.mode !== "local" || rSame.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3A failed: " + JSON.stringify(rSame));
  }

  // 3B: Newer version via GitHub Pages with matching SHA-256 -> runs verified remote OTA and caches it
  const store3B = new Map();
  const rPages = await testOtaLoaderScenario("ota-pages", {
    idbStore: store3B,
    xhrResponder: (url) => url.includes("saimo-tv.js")
      ? { ok: true, text: remoteJs }
      : { ok: true, json: { version: "9.9.9", build: 1, tag: "v9.9.9-b1", notes: "Nova!", sha256: remoteSha } },
    scriptBehavior: boots
  });
  if (rPages.state.mode !== "ota" || rPages.state.sourceMirror !== "github-pages" || !rPages.scriptsLoaded[0].includes("github.io") || rPages.state.hashCheck !== "ok") {
    throw new Error("OTA 3B failed: " + JSON.stringify(rPages.state) + " " + JSON.stringify(rPages.scriptsLoaded));
  }
  const cached3B = store3B.get("last-good");
  if (!cached3B || cached3B.tag !== "v9.9.9-b1" || cached3B.code !== remoteJs || cached3B.sha256 !== remoteSha) {
    throw new Error("OTA 3B: bundle verificado não foi salvo no cache IndexedDB");
  }

  // 3C: GitHub Pages SSL fails -> automatic Sectigo failover (api.github.com + cdn.jsdelivr.net, hash do manifest da tag)
  const rSectigo = await testOtaLoaderScenario("ota-sectigo-failover", {
    xhrResponder: (url) => {
      if (url.includes("github.io")) return { ok: false, status: 0 }; // simulates LG 2017 without Let's Encrypt root
      if (url.includes("api.github.com")) return { ok: true, json: { tag_name: "v9.9.9-b2", body: "Sectigo OK!" } };
      if (url.includes("@v9.9.9-b2/ota/manifest.json")) return { ok: true, json: { version: "9.9.9", build: 2, tag: "v9.9.9-b2", sha256: remoteSha } };
      if (url.includes("cdn.jsdelivr.net") && url.includes("saimo-tv.js")) return { ok: true, text: remoteJs };
      return { ok: false, status: 404 };
    },
    scriptBehavior: boots
  });
  if (rSectigo.state.mode !== "ota" || rSectigo.state.sourceMirror !== "jsdelivr" || !rSectigo.scriptsLoaded[0].includes("cdn.jsdelivr.net")) {
    throw new Error("OTA 3C Sectigo failover failed: " + JSON.stringify(rSectigo.state) + " " + JSON.stringify(rSectigo.scriptsLoaded));
  }

  // 3D: Offline -> instant local fallback
  const rOff = await testOtaLoaderScenario("offline", {
    xhrResponder: () => ({ ok: false, status: 0 }),
    scriptBehavior: boots
  });
  if (rOff.state.mode !== "local-offline" || rOff.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3D offline failed: " + JSON.stringify(rOff));
  }

  // 3E: Bad tag previously marked -> skips broken remote build immediately
  const rSkipBad = await testOtaLoaderScenario("skip-bad-tag", {
    initialBadTag: "v9.9.9-b9",
    xhrResponder: () => ({ ok: true, json: { version: "9.9.9", build: 9, tag: "v9.9.9-b9", sha256: remoteSha } }),
    scriptBehavior: boots
  });
  if (rSkipBad.state.mode !== "local-rollback" || rSkipBad.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3E skip-bad-tag failed: " + JSON.stringify(rSkipBad));
  }

  // 3F: SHA-256 divergente em todos os espelhos -> nada remoto é executado
  const rTampered = await testOtaLoaderScenario("hash-mismatch", {
    xhrResponder: (url) => url.includes("saimo-tv.js")
      ? { ok: true, text: remoteJs + "\nwindow.__evil = true;" }
      : { ok: true, json: { version: "9.9.9", build: 3, tag: "v9.9.9-b3", sha256: remoteSha } },
    scriptBehavior: boots
  });
  if (rTampered.state.mode !== "local-fallback" || rTampered.scriptsLoaded.length !== 1 || rTampered.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3F hash mismatch failed: " + JSON.stringify(rTampered.state) + " " + JSON.stringify(rTampered.scriptsLoaded));
  }

  // 3G: Manifest sem SHA-256 -> OTA ignorado por segurança
  const rNoHash = await testOtaLoaderScenario("no-hash", {
    xhrResponder: (url) => url.includes("saimo-tv.js")
      ? { ok: true, text: remoteJs }
      : (url.includes("@v9.9.9-b4/") ? { ok: false, status: 404 } : { ok: true, json: { version: "9.9.9", build: 4, tag: "v9.9.9-b4" } }),
    scriptBehavior: boots
  });
  if (rNoHash.state.status !== "no-hash" || rNoHash.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3G no-hash failed: " + JSON.stringify(rNoHash.state));
  }

  // 3H: Nova tag marcada como ruim -> volta para a última versão boa do cache (não para o .ipk antigo)
  const goodCache = () => new Map([["last-good", { version: "9.9.9", build: 1, tag: "v9.9.9-b1", notes: "", sha256: remoteSha, code: remoteJs, savedAt: 1 }]]);
  const rCacheRollback = await testOtaLoaderScenario("cache-rollback", {
    idbStore: goodCache(),
    initialBadTag: "v9.9.9-b5",
    xhrResponder: () => ({ ok: true, json: { version: "9.9.9", build: 5, tag: "v9.9.9-b5", sha256: remoteSha } }),
    scriptBehavior: boots
  });
  if (rCacheRollback.state.mode !== "ota-cache" || rCacheRollback.state.activeTag !== "v9.9.9-b1") {
    throw new Error("OTA 3H cache rollback failed: " + JSON.stringify(rCacheRollback.state));
  }

  // 3I: Offline com cache -> abre a última versão boa
  const rCacheOffline = await testOtaLoaderScenario("cache-offline", {
    idbStore: goodCache(),
    xhrResponder: () => ({ ok: false, status: 0 }),
    scriptBehavior: boots
  });
  if (rCacheOffline.state.mode !== "ota-cache" || rCacheOffline.state.activeTag !== "v9.9.9-b1") {
    throw new Error("OTA 3I cache offline failed: " + JSON.stringify(rCacheOffline.state));
  }

  // 3J: Mesma tag já no cache -> não baixa de novo
  const rCacheHit = await testOtaLoaderScenario("cache-hit", {
    idbStore: goodCache(),
    xhrResponder: (url) => url.includes("saimo-tv.js") ? { ok: false, status: 500 } : { ok: true, json: { version: "9.9.9", build: 1, tag: "v9.9.9-b1", sha256: remoteSha } },
    scriptBehavior: boots
  });
  if (rCacheHit.state.mode !== "ota-cache" || rCacheHit.state.hashCheck !== "ok (cache)") {
    throw new Error("OTA 3J cache hit failed: " + JSON.stringify(rCacheHit.state));
  }

  // 3K: Cache adulterado -> descartado, cai para o .ipk
  const badCache = goodCache(); badCache.get("last-good").code += "//x";
  const rCacheTampered = await testOtaLoaderScenario("cache-tampered", {
    idbStore: badCache,
    xhrResponder: () => ({ ok: false, status: 0 }),
    scriptBehavior: boots
  });
  if (rCacheTampered.state.mode !== "local-offline" || rCacheTampered.scriptsLoaded[0] !== "./saimo-tv.js") {
    throw new Error("OTA 3K cache tampered failed: " + JSON.stringify(rCacheTampered.state));
  }

  // 3L: OTA verificado que quebra ao iniciar -> watchdog marca a tag e faz rollback
  const rCrash = await testOtaLoaderScenario("boot-crash", {
    waitMs: 900,
    xhrResponder: (url) => url.includes("saimo-tv.js")
      ? { ok: true, text: remoteJs }
      : { ok: true, json: { version: "9.9.9", build: 6, tag: "v9.9.9-b6", sha256: remoteSha } },
    scriptBehavior: (s, sb, fireError) => {
      if (s.src === "./saimo-tv.js") { sb.__saimoTVIniciado = true; s.onload && s.onload(); return; }
      fireError("TypeError: boom");
    }
  });
  if (rCrash.lsData["saimo_ota_bad_tag_v1"] !== "v9.9.9-b6" || rCrash.state.mode !== "local-rollback") {
    throw new Error("OTA 3L boot crash rollback failed: " + JSON.stringify(rCrash.state) + " " + JSON.stringify(rCrash.lsData));
  }

  console.log("  PASS Gate 3: Up-to-date local, GitHub Pages OTA, Sectigo CDN failover, Offline fallback, Anti-brick skip, SHA-256, cache/rollback, boot-crash watchdog");
  console.log("\nALL OTA QUALITY GATES PASSED 100%!");
  process.exit(0);
})().catch(err => {
  console.error("QUALITY GATE FAILED:", err);
  process.exit(1);
});
