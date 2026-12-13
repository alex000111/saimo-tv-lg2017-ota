/* === SAIMO TV - LG webOS 3.0/3.5/4.0 (2016-2019 / Chromium 38-53) Compatibility Layer === */
(function(){
  var g = typeof window !== "undefined" ? window : (typeof self !== "undefined" ? self : this);
  if (typeof g.globalThis === "undefined") { try { g.globalThis = g; } catch(e) {} }

  /* 1. Object polyfills (Chrome 38 lacks Object.assign, Object.is, Object.entries, Object.values, Object.fromEntries, Object.getOwnPropertyDescriptors) */
  if (typeof Object.assign !== "function") {
    Object.assign = function(target) {
      if (target == null) throw new TypeError("Cannot convert undefined or null to object");
      var to = Object(target);
      for (var index = 1; index < arguments.length; index++) {
        var nextSource = arguments[index];
        if (nextSource != null) {
          for (var nextKey in nextSource) {
            if (Object.prototype.hasOwnProperty.call(nextSource, nextKey)) {
              to[nextKey] = nextSource[nextKey];
            }
          }
          if (Object.getOwnPropertySymbols) {
            var syms = Object.getOwnPropertySymbols(nextSource);
            for (var i = 0; i < syms.length; i++) {
              if (Object.prototype.propertyIsEnumerable.call(nextSource, syms[i])) {
                to[syms[i]] = nextSource[syms[i]];
              }
            }
          }
        }
      }
      return to;
    };
  }

  if (typeof Object.is !== "function") {
    Object.is = function(x, y) {
      if (x === y) return x !== 0 || 1 / x === 1 / y;
      return x !== x && y !== y;
    };
  }

  if (typeof Object.getOwnPropertyDescriptors !== "function") {
    Object.getOwnPropertyDescriptors = function(obj) {
      if (obj == null) throw new TypeError("Cannot convert undefined or null to object");
      var o = Object(obj);
      var out = {};
      var keys = Object.getOwnPropertyNames ? Object.getOwnPropertyNames(o) : Object.keys(o);
      if (Object.getOwnPropertySymbols) {
        keys = keys.concat(Object.getOwnPropertySymbols(o));
      }
      for (var i = 0; i < keys.length; i++) {
        var k = keys[i];
        var d = Object.getOwnPropertyDescriptor(o, k);
        if (d !== undefined) out[k] = d;
      }
      return out;
    };
  }

  if (typeof Object.entries !== "function") {
    Object.entries = function(obj) {
      var ownProps = Object.keys(Object(obj)), i = ownProps.length, resArray = new Array(i);
      while (i--) resArray[i] = [ownProps[i], obj[ownProps[i]]];
      return resArray;
    };
  }

  if (typeof Object.values !== "function") {
    Object.values = function(obj) {
      var ownProps = Object.keys(Object(obj)), i = ownProps.length, resArray = new Array(i);
      while (i--) resArray[i] = obj[ownProps[i]];
      return resArray;
    };
  }

  /* 2. Symbol safety */
  if (typeof g.Symbol === "function") {
    if (!Symbol.iterator) Symbol.iterator = Symbol("Symbol.iterator");
    if (!Symbol.toPrimitive) Symbol.toPrimitive = Symbol("Symbol.toPrimitive");
    if (!Symbol.toStringTag) Symbol.toStringTag = Symbol("Symbol.toStringTag");
  }

  /* 3. Array.from, Array.of, and Array.prototype methods (Chrome 38 lacks Array.from, .find, .findIndex, .fill, .includes, .flat, .flatMap) */
  if (typeof Array.from !== "function") {
    Array.from = function(arrayLike, mapFn, thisArg) {
      if (arrayLike == null) throw new TypeError("Array.from requires an array-like object - not null or undefined");
      var C = this;
      var items = Object(arrayLike);
      var hasMap = typeof mapFn === "function";
      var result = [];
      var symIter = typeof Symbol === "function" && Symbol.iterator;
      var iterFn = (symIter && items[symIter]) || items["@@iterator"];
      if (typeof iterFn === "function") {
        var iterator = iterFn.call(items), step, k = 0;
        while (!(step = iterator.next()).done) {
          result.push(hasMap ? mapFn.call(thisArg, step.value, k) : step.value);
          k++;
        }
        return result;
      }
      if (typeof items.forEach === "function" && (items instanceof Set || items instanceof Map)) {
        var idx = 0;
        if (items instanceof Map) {
          items.forEach(function(v, key) {
            var pair = [key, v];
            result.push(hasMap ? mapFn.call(thisArg, pair, idx++) : pair);
          });
        } else {
          items.forEach(function(v) {
            result.push(hasMap ? mapFn.call(thisArg, v, idx++) : v);
          });
        }
        return result;
      }
      var len = parseInt(items.length, 10) || 0;
      var A = typeof C === "function" ? Object(new C(len)) : new Array(len);
      for (var i = 0; i < len; i++) {
        var val = items[i];
        A[i] = hasMap ? mapFn.call(thisArg, val, i) : val;
      }
      A.length = len;
      return A;
    };
  }

  if (typeof Object.fromEntries !== "function") {
    Object.fromEntries = function(iter) {
      var obj = {};
      var arr = Array.isArray(iter) ? iter : Array.from(iter);
      for (var i = 0; i < arr.length; i++) {
        var pair = arr[i];
        if (pair != null) obj[pair[0]] = pair[1];
      }
      return obj;
    };
  }

  if (!Array.prototype.find) {
    Object.defineProperty(Array.prototype, "find", {
      configurable: true, writable: true,
      value: function(predicate, thisArg) {
        if (this == null) throw new TypeError("Array.prototype.find called on null or undefined");
        if (typeof predicate !== "function") throw new TypeError("predicate must be a function");
        var list = Object(this), length = list.length >>> 0;
        for (var i = 0; i < length; i++) {
          var value = list[i];
          if (predicate.call(thisArg, value, i, list)) return value;
        }
        return undefined;
      }
    });
  }

  if (!Array.prototype.findIndex) {
    Object.defineProperty(Array.prototype, "findIndex", {
      configurable: true, writable: true,
      value: function(predicate, thisArg) {
        if (this == null) throw new TypeError("Array.prototype.findIndex called on null or undefined");
        if (typeof predicate !== "function") throw new TypeError("predicate must be a function");
        var list = Object(this), length = list.length >>> 0;
        for (var i = 0; i < length; i++) {
          if (predicate.call(thisArg, list[i], i, list)) return i;
        }
        return -1;
      }
    });
  }

  if (!Array.prototype.includes) {
    Object.defineProperty(Array.prototype, "includes", {
      configurable: true, writable: true,
      value: function(searchElement, fromIndex) {
        var O = Object(this), len = parseInt(O.length, 10) || 0;
        if (len === 0) return false;
        var n = parseInt(fromIndex, 10) || 0;
        var k = Math.max(n >= 0 ? n : len - Math.abs(n), 0);
        while (k < len) {
          var currentElement = O[k];
          if (searchElement === currentElement || (searchElement !== searchElement && currentElement !== currentElement)) return true;
          k++;
        }
        return false;
      }
    });
  }

  if (!Array.prototype.fill) {
    Object.defineProperty(Array.prototype, "fill", {
      configurable: true, writable: true,
      value: function(value) {
        var O = Object(this), len = O.length >>> 0;
        var start = arguments[1], relativeStart = start >> 0;
        var k = relativeStart < 0 ? Math.max(len + relativeStart, 0) : Math.min(relativeStart, len);
        var end = arguments[2], relativeEnd = end === undefined ? len : end >> 0;
        var finalEnd = relativeEnd < 0 ? Math.max(len + relativeEnd, 0) : Math.min(relativeEnd, len);
        while (k < finalEnd) { O[k] = value; k++; }
        return O;
      }
    });
  }

  if (!Array.prototype.flat) {
    Object.defineProperty(Array.prototype, "flat", {
      configurable: true, writable: true,
      value: function(depth) {
        var d = depth === undefined ? 1 : Number(depth);
        var res = [];
        (function flatten(arr, dep) {
          for (var i = 0; i < arr.length; i++) {
            if (Array.isArray(arr[i]) && dep > 0) flatten(arr[i], dep - 1);
            else res.push(arr[i]);
          }
        })(this, d);
        return res;
      }
    });
  }

  if (!Array.prototype.flatMap) {
    Object.defineProperty(Array.prototype, "flatMap", {
      configurable: true, writable: true,
      value: function(fn, thisArg) {
        return Array.prototype.map.call(this, fn, thisArg).flat(1);
      }
    });
  }

  /* 4. String & Number & Math polyfills */
  if (!String.prototype.includes) {
    String.prototype.includes = function(search, start) {
      if (typeof start !== "number") start = 0;
      return start + search.length > this.length ? false : this.indexOf(search, start) !== -1;
    };
  }
  if (!String.prototype.startsWith) {
    String.prototype.startsWith = function(search, pos) {
      pos = !pos || pos < 0 ? 0 : +pos;
      return this.substring(pos, pos + search.length) === search;
    };
  }
  if (!String.prototype.endsWith) {
    String.prototype.endsWith = function(search, this_len) {
      if (this_len === undefined || this_len > this.length) this_len = this.length;
      return this.substring(this_len - search.length, this_len) === search;
    };
  }
  if (!String.prototype.padStart) {
    String.prototype.padStart = function(targetLength, padString) {
      targetLength = targetLength >> 0;
      padString = String(typeof padString !== "undefined" ? padString : " ");
      if (this.length >= targetLength || padString.length === 0) return String(this);
      targetLength = targetLength - this.length;
      while (padString.length < targetLength) padString += padString;
      return padString.slice(0, targetLength) + String(this);
    };
  }
  if (!String.prototype.padEnd) {
    String.prototype.padEnd = function(targetLength, padString) {
      targetLength = targetLength >> 0;
      padString = String(typeof padString !== "undefined" ? padString : " ");
      if (this.length >= targetLength || padString.length === 0) return String(this);
      targetLength = targetLength - this.length;
      while (padString.length < targetLength) padString += padString;
      return String(this) + padString.slice(0, targetLength);
    };
  }
  if (!String.prototype.trimStart) {
    String.prototype.trimStart = function() { return this.replace(/^[\s\uFEFF\xA0]+/, ""); };
  }
  if (!String.prototype.trimEnd) {
    String.prototype.trimEnd = function() { return this.replace(/[\s\uFEFF\xA0]+$/, ""); };
  }
  if (!String.prototype.repeat) {
    String.prototype.repeat = function(count) {
      var str = String(this);
      count = +count;
      if (count <= 0 || !isFinite(count)) return "";
      var res = "";
      for (var i = 0; i < count; i++) res += str;
      return res;
    };
  }
  if (!String.prototype.replaceAll) {
    String.prototype.replaceAll = function(search, replacement) {
      if (search instanceof RegExp) return this.replace(search, replacement);
      return this.split(String(search)).join(typeof replacement === "function" ? replacement(String(search)) : String(replacement));
    };
  }
  if (!String.fromCodePoint) {
    String.fromCodePoint = function() {
      var chars = [];
      for (var i = 0; i < arguments.length; i++) {
        var c = Number(arguments[i]);
        if (c <= 0xFFFF) chars.push(String.fromCharCode(c));
        else {
          c -= 0x10000;
          chars.push(String.fromCharCode((c >> 10) + 0xD800), String.fromCharCode((c % 0x400) + 0xDC00));
        }
      }
      return chars.join("");
    };
  }
  if (!String.prototype.normalize) {
    String.prototype.normalize = function() {
      return String(this)
        .replace(/[áàâãäå]/g, "a").replace(/[ÁÀÂÃÄÅ]/g, "A")
        .replace(/[éèêë]/g, "e").replace(/[ÉÈÊË]/g, "E")
        .replace(/[íìîï]/g, "i").replace(/[ÍÌÎÏ]/g, "I")
        .replace(/[óòôõö]/g, "o").replace(/[ÓÒÔÕÖ]/g, "O")
        .replace(/[úùûü]/g, "u").replace(/[ÚÙÛÜ]/g, "U")
        .replace(/[ç]/g, "c").replace(/[Ç]/g, "C")
        .replace(/[ñ]/g, "n").replace(/[Ñ]/g, "N");
    };
  }

  if (!Number.isFinite) Number.isFinite = function(v) { return typeof v === "number" && isFinite(v); };
  if (!Number.isNaN) Number.isNaN = function(v) { return typeof v === "number" && v !== v; };
  if (!Number.isInteger) Number.isInteger = function(v) { return typeof v === "number" && isFinite(v) && Math.floor(v) === v; };
  if (!Number.MAX_SAFE_INTEGER) Number.MAX_SAFE_INTEGER = 9007199254740991;
  if (!Number.MIN_SAFE_INTEGER) Number.MIN_SAFE_INTEGER = -9007199254740991;
  if (!Number.EPSILON) Number.EPSILON = 2.220446049250313e-16;
  if (!Number.isSafeInteger) Number.isSafeInteger = function(v) { return Number.isInteger(v) && Math.abs(v) <= Number.MAX_SAFE_INTEGER; };

  /* 5. Set & Map iterable constructor guarantee for early Chromium 38 */
  try {
    if (typeof g.Set === "function") {
      var _testSet = new g.Set([1]);
      if (_testSet.size !== 1) {
        var _OrigSet = g.Set;
        g.Set = function Set(iter) {
          var s = new _OrigSet();
          if (iter != null) {
            var arr = Array.isArray(iter) ? iter : Array.from(iter);
            for (var i = 0; i < arr.length; i++) s.add(arr[i]);
          }
          return s;
        };
        g.Set.prototype = _OrigSet.prototype;
      }
    }
    if (typeof g.Map === "function") {
      var _testMap = new g.Map([["a", 1]]);
      if (_testMap.size !== 1) {
        var _OrigMap = g.Map;
        g.Map = function Map(iter) {
          var m = new _OrigMap();
          if (iter != null) {
            var arr = Array.isArray(iter) ? iter : Array.from(iter);
            for (var i = 0; i < arr.length; i++) if (arr[i]) m.set(arr[i][0], arr[i][1]);
          }
          return m;
        };
        g.Map.prototype = _OrigMap.prototype;
      }
    }
  } catch (e) {}

  /* 6. Promise.prototype.finally & Promise.allSettled */
  if (typeof Promise !== "undefined") {
    if (!Promise.prototype.finally) {
      Promise.prototype.finally = function(cb) {
        var P = this.constructor || Promise;
        return this.then(
          function(v) { return P.resolve(typeof cb === "function" ? cb() : undefined).then(function() { return v; }); },
          function(r) { return P.resolve(typeof cb === "function" ? cb() : undefined).then(function() { throw r; }); }
        );
      };
    }
    if (!Promise.allSettled) {
      Promise.allSettled = function(promises) {
        return Promise.all(Array.from(promises).map(function(p) {
          return Promise.resolve(p).then(
            function(v) { return { status: "fulfilled", value: v }; },
            function(r) { return { status: "rejected", reason: r }; }
          );
        }));
      };
    }
  }

  /* 7. DOM polyfills: NodeList.prototype.forEach, classList.toggle(cls, force), Element methods */
  if (typeof g.NodeList !== "undefined" && g.NodeList.prototype && !g.NodeList.prototype.forEach) {
    g.NodeList.prototype.forEach = Array.prototype.forEach;
  }
  if (typeof g.HTMLCollection !== "undefined" && g.HTMLCollection.prototype && !g.HTMLCollection.prototype.forEach) {
    g.HTMLCollection.prototype.forEach = Array.prototype.forEach;
  }

  /* 7b. NodeList/HTMLCollection iteráveis (Chromium < 51): sem isso, [...el.querySelectorAll()] e
     for..of compilados pelo Babel lançam "Invalid attempt to spread non-iterable instance".
     Era o que impedia a ficha de ligar a navegação (temporadas/episódios eram pulados). */
  (function () {
    var esIter = function () {
      var self = this, i = 0;
      return {
        next: function () {
          return i < self.length ? { value: self[i++], done: false } : { value: undefined, done: true };
        }
      };
    };
    var hasSym = typeof g.Symbol === "function" && typeof g.Symbol.iterator !== "undefined";
    var arrIter = hasSym && Array.prototype[g.Symbol.iterator] ? Array.prototype[g.Symbol.iterator] : esIter;
    var nomes = ["NodeList", "HTMLCollection", "DOMTokenList", "NamedNodeMap", "FileList", "StyleSheetList", "CSSRuleList", "TouchList"];
    for (var k = 0; k < nomes.length; k++) {
      var C = g[nomes[k]];
      if (!C || !C.prototype) continue;
      try {
        if (hasSym && !C.prototype[g.Symbol.iterator]) {
          Object.defineProperty(C.prototype, g.Symbol.iterator, { value: arrIter, configurable: true, writable: true });
        }
        if (!C.prototype["@@iterator"]) {
          Object.defineProperty(C.prototype, "@@iterator", { value: esIter, configurable: true, writable: true });
        }
      } catch (e) {}
    }
  })();

  /* Ensure classList.toggle supports the 2nd boolean argument (force) */
  try {
    if (typeof document !== "undefined" && typeof g.DOMTokenList !== "undefined") {
      var _testEl = document.createElement("div");
      _testEl.classList.toggle("x", false);
      if (_testEl.classList.contains("x")) {
        var _origToggle = g.DOMTokenList.prototype.toggle;
        g.DOMTokenList.prototype.toggle = function(token, force) {
          if (arguments.length > 1) {
            if (force) { this.add(token); return true; }
            else { this.remove(token); return false; }
          }
          return _origToggle.call(this, token);
        };
      }
    }
  } catch (e) {}

  /* EventTarget addEventListener / removeEventListener options object support (Chrome 38 only accepts boolean useCapture) */
  try {
    var _supportsPassive = false;
    if (typeof g.addEventListener === "function") {
      var _opts = Object.defineProperty({}, "capture", { get: function() { _supportsPassive = true; return false; } });
      g.addEventListener("testPassive", null, _opts);
      g.removeEventListener("testPassive", null, _opts);
    }
    if (!_supportsPassive && typeof g.EventTarget !== "undefined") {
      var _origAdd = g.EventTarget.prototype.addEventListener;
      var _origRem = g.EventTarget.prototype.removeEventListener;
      if (_origAdd) {
        g.EventTarget.prototype.addEventListener = function(type, listener, options) {
          var useCapture = typeof options === "object" && options !== null ? Boolean(options.capture) : Boolean(options);
          return _origAdd.call(this, type, listener, useCapture);
        };
      }
      if (_origRem) {
        g.EventTarget.prototype.removeEventListener = function(type, listener, options) {
          var useCapture = typeof options === "object" && options !== null ? Boolean(options.capture) : Boolean(options);
          return _origRem.call(this, type, listener, useCapture);
        };
      }
    }
  } catch (e) {}

  /* 8. HTMLMediaElement.prototype.play() Promise wrapper (Chrome 38 returns undefined instead of Promise!) */
  try {
    if (typeof g.HTMLMediaElement !== "undefined" && g.HTMLMediaElement.prototype && g.HTMLMediaElement.prototype.play) {
      var _origVideoPlay = g.HTMLMediaElement.prototype.play;
      g.HTMLMediaElement.prototype.play = function() {
        try {
          var res = _origVideoPlay.apply(this, arguments);
          if (res && typeof res.then === "function") return res;
          return Promise.resolve();
        } catch (err) {
          return Promise.reject(err);
        }
      };
    }
  } catch (e) {}

  /* 9. URL & URLSearchParams polyfill for Chrome 38 (supports relative file:// URLs and .searchParams) */
  function SimpleSearchParams(searchStr) {
    this._map = {};
    this._order = [];
    var s = String(searchStr || "").replace(/^\?/, "");
    if (s) {
      var parts = s.split("&");
      for (var i = 0; i < parts.length; i++) {
        if (!parts[i]) continue;
        var eq = parts[i].indexOf("=");
        var k = eq >= 0 ? decodeURIComponent(parts[i].slice(0, eq)) : decodeURIComponent(parts[i]);
        var v = eq >= 0 ? decodeURIComponent(parts[i].slice(eq + 1)) : "";
        this.append(k, v);
      }
    }
  }
  SimpleSearchParams.prototype.append = function(k, v) {
    if (!(k in this._map)) this._order.push(k);
    this._map[k] = String(v);
    if (this._onUpdate) this._onUpdate();
  };
  SimpleSearchParams.prototype.set = function(k, v) {
    this.append(k, v);
  };
  SimpleSearchParams.prototype.get = function(k) {
    return (k in this._map) ? this._map[k] : null;
  };
  SimpleSearchParams.prototype.has = function(k) {
    return k in this._map;
  };
  SimpleSearchParams.prototype["delete"] = function(k) {
    delete this._map[k];
    var idx = this._order.indexOf(k);
    if (idx >= 0) this._order.splice(idx, 1);
    if (this._onUpdate) this._onUpdate();
  };
  SimpleSearchParams.prototype.toString = function() {
    var out = [];
    for (var i = 0; i < this._order.length; i++) {
      var k = this._order[i];
      if (k in this._map) out.push(encodeURIComponent(k) + "=" + encodeURIComponent(this._map[k]));
    }
    return out.join("&");
  };
  if (typeof g.URLSearchParams === "undefined") {
    g.URLSearchParams = SimpleSearchParams;
  }

  var _NativeURL = g.URL;
  var _needsURLWrap = false;
  try {
    var _uTest = new _NativeURL("fonts/Roboto.ttf", "file:///media/developer/apps/usr/palm/applications/br.com.saimo.tv/index.html");
    if (!_uTest.searchParams || !_uTest.href) _needsURLWrap = true;
  } catch (e) {
    _needsURLWrap = true;
  }

  if (_needsURLWrap) {
    var PatchedURL = function URL(url, base) {
      var raw = String(url || "");
      var full = raw;
      if (base !== undefined && !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(raw)) {
        var bStr = String(base || "");
        var bDir = bStr.split("?")[0].split("#")[0];
        var lastSlash = bDir.lastIndexOf("/");
        if (lastSlash >= 0) bDir = bDir.slice(0, lastSlash + 1);
        if (raw.indexOf("/") === 0) {
          var mOrigin = bStr.match(/^([a-zA-Z][a-zA-Z0-9+.-]*:\/\/[^/]+)/);
          full = (mOrigin ? mOrigin[1] : "file://") + raw;
        } else {
          full = bDir + raw.replace(/^\.\//, "");
        }
      }
      var hashIdx = full.indexOf("#");
      var hash = hashIdx >= 0 ? full.slice(hashIdx) : "";
      var noHash = hashIdx >= 0 ? full.slice(0, hashIdx) : full;
      var qIdx = noHash.indexOf("?");
      var search = qIdx >= 0 ? noHash.slice(qIdx) : "";
      var noQuery = qIdx >= 0 ? noHash.slice(0, qIdx) : noHash;
      var m = noQuery.match(/^([a-zA-Z][a-zA-Z0-9+.-]*:)\/\/([^/]*)(.*)$/);
      if (m) {
        this.protocol = m[1].toLowerCase();
        this.host = m[2];
        var colon = this.host.indexOf(":");
        this.hostname = colon >= 0 ? this.host.slice(0, colon) : this.host;
        this.port = colon >= 0 ? this.host.slice(colon + 1) : "";
        this.pathname = m[3] || "/";
        this.origin = this.protocol === "file:" ? "file://" : (this.protocol + "//" + this.host);
      } else {
        throw new TypeError("Invalid URL: " + String(url));
      }
      this.hash = hash;
      this.search = search;
      var self = this;
      this.searchParams = new SimpleSearchParams(search);
      this.searchParams._onUpdate = function() {
        var qs = self.searchParams.toString();
        self.search = qs ? ("?" + qs) : "";
        self.href = self.protocol + "//" + self.host + self.pathname + self.search + self.hash;
      };
      this.href = this.protocol + "//" + this.host + this.pathname + this.search + this.hash;
    };
    PatchedURL.prototype.toString = function() { return this.href; };
    if (_NativeURL && _NativeURL.createObjectURL) {
      PatchedURL.createObjectURL = function(b) { return _NativeURL.createObjectURL(b); };
    }
    if (_NativeURL && _NativeURL.revokeObjectURL) {
      PatchedURL.revokeObjectURL = function(u) { return _NativeURL.revokeObjectURL(u); };
    }
    g.URL = PatchedURL;
  }

  /* 10. Event & CustomEvent constructors */
  try {
    new g.Event("test");
  } catch (e) {
    var _CustomEvent = function(event, params) {
      params = params || { bubbles: false, cancelable: false, detail: undefined };
      var evt = document.createEvent("CustomEvent");
      evt.initCustomEvent(event, !!params.bubbles, !!params.cancelable, params.detail);
      return evt;
    };
    if (g.Event) _CustomEvent.prototype = g.Event.prototype;
    g.Event = _CustomEvent;
    g.CustomEvent = _CustomEvent;
  }
})();

