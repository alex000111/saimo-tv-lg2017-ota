/*
 * Saimo Connect Local Receiver Service for LG webOS TV (br.com.saimo.tv.service)
 * Compatible with legacy Node.js (v0.10 / v0.12 on webOS 3.x) up to modern Node.js.
 * Opens TCP/HTTP/WebSocket server on port 8999 so the Saimo TV mobile app discovers
 * "Saimo TV - LG Smart TV" on the local Wi-Fi network, casts VOD/live channels, and controls the TV.
 */
var http = require("http");
var crypto = require("crypto");
var urlModule = require("url");
var os = require("os");
var fs = require("fs");
var pathModule = require("path");

var SERVICE_ID = "br.com.saimo.tv.service";
var PORT = 8999;
var WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";
var DATA_DIRS = [__dirname, "/tmp"];
var IDENTITY_FILE = "saimo_device.json";
var TRUSTED_FILE = "saimo_trusted.json";

/* --- Arquivos de dados do serviço (pasta do serviço; /tmp como reserva) --- */
function readJsonFile(name) {
  for (var i = 0; i < DATA_DIRS.length; i++) {
    try {
      var raw = fs.readFileSync(pathModule.join(DATA_DIRS[i], name), "utf8");
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") return parsed;
    } catch (e) {}
  }
  return null;
}

function writeJsonFile(name, obj) {
  var data = JSON.stringify(obj);
  for (var i = 0; i < DATA_DIRS.length; i++) {
    try {
      fs.writeFileSync(pathModule.join(DATA_DIRS[i], name), data);
      return true;
    } catch (e) {}
  }
  return false;
}

function readServiceVersion() {
  try {
    var pkg = JSON.parse(fs.readFileSync(pathModule.join(__dirname, "package.json"), "utf8"));
    if (pkg && pkg.version) return String(pkg.version);
  } catch (e) {}
  return "0.0.0";
}

/* --- Identidade única por TV (antes era um ID fixo igual em todas as TVs) --- */
function newUuid() {
  var b;
  try { b = crypto.randomBytes(16); } catch (e) {
    b = crypto.createHash("md5").update(String(Date.now()) + Math.random() + os.hostname()).digest();
  }
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  var h = b.toString("hex");
  return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20, 32);
}

function loadIdentity() {
  var saved = readJsonFile(IDENTITY_FILE);
  if (saved && /^[0-9a-f-]{36}$/.test(String(saved.id || ""))) return saved;
  var ident = { id: newUuid(), createdAt: Date.now() };
  if (!writeJsonFile(IDENTITY_FILE, ident)) {
    // Sem onde gravar: ID estável derivado do aparelho (não muda entre reinícios)
    var seed = "";
    try { seed = os.hostname() + "|" + JSON.stringify(os.networkInterfaces()); } catch (e) { seed = String(Date.now()); }
    var h = crypto.createHash("sha1").update(seed).digest("hex");
    ident.id = h.slice(0, 8) + "-" + h.slice(8, 12) + "-4" + h.slice(13, 16) + "-a" + h.slice(17, 20) + "-" + h.slice(20, 32);
  }
  return ident;
}

var IDENTITY = loadIdentity();
var DEVICE_ID = IDENTITY.id;
var DEVICE_NAME = "Saimo TV - LG Smart TV (" + DEVICE_ID.slice(0, 4).toUpperCase() + ")";
var SERVICE_VERSION = readServiceVersion();

/* --- Pareamento: celulares novos só controlam a TV depois de aprovados no controle remoto --- */
var trusted = (readJsonFile(TRUSTED_FILE) || {}).ips || {};
var pendingPairs = {};   // ip -> { name, lastAsk }
var deniedUntil = {};    // ip -> timestamp
var pairUiAvailable = false; // vira true quando o app da TV avisa que sabe mostrar o pedido
var DENY_MS = 10 * 60 * 1000;
var ASK_AGAIN_MS = 30 * 1000;

function saveTrusted() {
  writeJsonFile(TRUSTED_FILE, { ips: trusted });
}

function normalizeIp(addr) {
  var a = String(addr || "");
  if (a.indexOf("::ffff:") === 0) a = a.slice(7);
  return a;
}

function isLoopback(ip) {
  return ip === "127.0.0.1" || ip === "::1" || ip === "localhost" || ip === getLocalIp();
}

function isAuthorized(ip) {
  if (isLoopback(ip)) return true;
  if (trusted[ip]) return true;
  // App da TV antigo (sem a tela de aprovação): mantém o comportamento anterior para não travar o uso
  return !pairUiAvailable;
}

function isDenied(ip) {
  var until = deniedUntil[ip];
  if (!until) return false;
  if (Date.now() > until) { delete deniedUntil[ip]; return false; }
  return true;
}

function requestPair(ip, name) {
  if (!pairUiAvailable || isDenied(ip) || trusted[ip]) return;
  var now = Date.now();
  var p = pendingPairs[ip];
  var gotNewName = p && name && !p.name;
  if (p && now - p.lastAsk < ASK_AGAIN_MS && !gotNewName) return;
  pendingPairs[ip] = { name: name || (p && p.name) || "", lastAsk: now };
  forwardToTv({ t: "pairRequest", ip: ip, name: pendingPairs[ip].name });
}

function applyPairDecision(msg) {
  var ip = normalizeIp(msg.ip);
  if (!ip) return;
  var pend = pendingPairs[ip];
  delete pendingPairs[ip];
  if (msg.allow) {
    trusted[ip] = { name: (pend && pend.name) || "", addedAt: Date.now() };
    delete deniedUntil[ip];
    saveTrusted();
    for (var i = 0; i < phoneClients.length; i++) {
      var s = phoneClients[i];
      if (s && s.__ip === ip) {
        var q = s.__queue || [];
        s.__queue = [];
        wsSendJson(s, tvState);
        for (var k = 0; k < q.length; k++) handlePhoneMessage(s, q[k]);
      }
    }
  } else {
    deniedUntil[ip] = Date.now() + DENY_MS;
    for (var j = phoneClients.length - 1; j >= 0; j--) {
      var sj = phoneClients[j];
      if (sj && sj.__ip === ip) {
        try { sj.end(encodeWsControlFrame(0x08)); } catch (e) {}
      }
    }
  }
}

function resetTrusted() {
  trusted = {};
  pendingPairs = {};
  deniedUntil = {};
  saveTrusted();
}

function trustedCount() {
  return Object.keys(trusted).length;
}

var tvState = {
  t: "state",
  mode: "idle",
  playing: false,
  screen: "home",
  multi: false,
  tvAudio: true,
  phoneAudio: false,
  volume: 100,
  muted: false,
  title: "",
  subtitle: "",
  channel: "",
  pos: 0,
  dur: 0
};

var phoneClients = [];
var tvClients = [];
var lunaSubscribers = [];

function getLocalIp() {
  try {
    var ifaces = os.networkInterfaces();
    var names = Object.keys(ifaces);
    for (var i = 0; i < names.length; i++) {
      var list = ifaces[names[i]] || [];
      for (var j = 0; j < list.length; j++) {
        var info = list[j];
        if (info && (info.family === "IPv4" || info.family === 4) && !info.internal && info.address !== "127.0.0.1") {
          return info.address;
        }
      }
    }
  } catch (e) {}
  return "192.168.1.100";
}

/* --- RFC 6455 WebSocket Frame Encoder / Decoder (Pure ES5 for Node 0.10+) --- */
function encodeWsTextFrame(str) {
  var payload = new Buffer(String(str), "utf8");
  var len = payload.length;
  var header;
  if (len < 126) {
    header = new Buffer(2);
    header[0] = 0x81;
    header[1] = len;
  } else if (len < 65536) {
    header = new Buffer(4);
    header[0] = 0x81;
    header[1] = 126;
    header[2] = (len >> 8) & 0xff;
    header[3] = len & 0xff;
  } else {
    header = new Buffer(10);
    header[0] = 0x81;
    header[1] = 127;
    header[2] = 0; header[3] = 0; header[4] = 0; header[5] = 0;
    header[6] = (len >>> 24) & 0xff;
    header[7] = (len >>> 16) & 0xff;
    header[8] = (len >>> 8) & 0xff;
    header[9] = len & 0xff;
  }
  return Buffer.concat([header, payload]);
}

function encodeWsControlFrame(opcode, payload) {
  var body = payload || new Buffer(0);
  var header = new Buffer(2);
  header[0] = 0x80 | (opcode & 0x0f);
  header[1] = body.length & 0x7f;
  return Buffer.concat([header, body]);
}

function wsSendJson(socket, obj) {
  if (!socket || !socket.writable) return;
  try {
    socket.write(encodeWsTextFrame(JSON.stringify(obj)));
  } catch (e) {}
}

function broadcastToPhones(obj) {
  for (var i = phoneClients.length - 1; i >= 0; i--) {
    var s = phoneClients[i];
    if (!s || !s.writable) {
      phoneClients.splice(i, 1);
    } else if (!s.__ip || isAuthorized(s.__ip)) {
      wsSendJson(s, obj);
    }
  }
}

function forwardToTv(obj) {
  for (var i = tvClients.length - 1; i >= 0; i--) {
    var s = tvClients[i];
    if (!s || !s.writable) {
      tvClients.splice(i, 1);
    } else {
      wsSendJson(s, obj);
    }
  }
  for (var j = lunaSubscribers.length - 1; j >= 0; j--) {
    var sub = lunaSubscribers[j];
    try {
      sub.respond({ returnValue: true, event: "command", payload: obj, ip: getLocalIp(), port: PORT });
    } catch (e) {
      lunaSubscribers.splice(j, 1);
    }
  }
}

function handlePhoneMessage(socket, msg) {
  if (!msg || typeof msg !== "object") return;
  var t = msg.t || "";
  if (t === "ping") {
    wsSendJson(socket, { t: "pong" });
    return;
  }
  var ip = socket && socket.__ip;
  if (ip && !isAuthorized(ip)) {
    if (t === "hello" || t === "getState") {
      if (t === "hello") wsSendJson(socket, { t: "welcome", id: DEVICE_ID, name: DEVICE_NAME });
      wsSendJson(socket, tvState);
    }
    socket.__queue = socket.__queue || [];
    if (t !== "getState") {
      socket.__queue.push(msg);
      if (socket.__queue.length > 30) socket.__queue.shift();
    }
    var nm = String(msg.name || msg.nome || msg.device || msg.aparelho || "").slice(0, 60);
    if (nm) socket.__name = nm;
    requestPair(ip, socket.__name || "");
    return;
  }
  if (t === "hello") {
    wsSendJson(socket, { t: "welcome", id: DEVICE_ID, name: DEVICE_NAME });
    wsSendJson(socket, tvState);
    wsSendJson(socket, { t: "pedirDados" });
    forwardToTv(msg);
    return;
  }
  if (t === "getState") {
    wsSendJson(socket, tvState);
    forwardToTv(msg);
    return;
  }
  forwardToTv(msg);
}

function handleTvMessage(socket, msg) {
  if (!msg || typeof msg !== "object") return;
  if (msg.t === "caps") {
    if (msg.pairUi) pairUiAvailable = true;
    return;
  }
  if (msg.t === "pairDecision") {
    applyPairDecision(msg);
    return;
  }
  if (msg.t === "pairReset") {
    resetTrusted();
    return;
  }
  if (msg.t === "state") {
    var keys = Object.keys(msg);
    for (var i = 0; i < keys.length; i++) {
      tvState[keys[i]] = msg[keys[i]];
    }
    tvState.t = "state";
    broadcastToPhones(tvState);
  } else if (msg.t === "textRequest" || msg.t === "textDone" || msg.t === "pedirDados") {
    broadcastToPhones(msg);
  }
}

function attachWsParser(socket, isTv) {
  var buf = new Buffer(0);
  socket.on("data", function(chunk) {
    buf = Buffer.concat([buf, chunk]);
    while (buf.length >= 2) {
      var b0 = buf[0];
      var b1 = buf[1];
      var opcode = b0 & 0x0f;
      var masked = (b1 & 0x80) !== 0;
      var len = b1 & 0x7f;
      var offset = 2;
      if (len === 126) {
        if (buf.length < 4) return;
        len = (buf[2] << 8) | buf[3];
        offset = 4;
      } else if (len === 127) {
        if (buf.length < 10) return;
        len = (buf[6] * 0x1000000) + ((buf[7] << 16) | (buf[8] << 8) | buf[9]);
        offset = 10;
      }
      var maskOffset = offset;
      if (masked) offset += 4;
      if (buf.length < offset + len) return;

      var payload = new Buffer(len);
      if (masked) {
        for (var i = 0; i < len; i++) {
          payload[i] = buf[offset + i] ^ buf[maskOffset + (i & 3)];
        }
      } else {
        buf.copy(payload, 0, offset, offset + len);
      }
      buf = buf.slice(offset + len);

      if (opcode === 0x08) {
        try { socket.end(encodeWsControlFrame(0x08)); } catch (e) {}
        return;
      } else if (opcode === 0x09) {
        try { socket.write(encodeWsControlFrame(0x0a, payload)); } catch (e) {}
      } else if (opcode === 0x01 || opcode === 0x00) {
        try {
          var text = payload.toString("utf8");
          var parsed = JSON.parse(text);
          if (isTv) handleTvMessage(socket, parsed);
          else handlePhoneMessage(socket, parsed);
        } catch (e) {}
      }
    }
  });
}

/* --- HTTP + WebSocket Server on 0.0.0.0:8999 --- */
var serverStarted = false;
function startHttpServer() {
  if (serverStarted) return;
  serverStarted = true;

  var server = http.createServer(function(req, res) {
    var parsedUrl = urlModule.parse(req.url || "/", true);
    var pathname = parsedUrl.pathname || "/";

    res.setHeader("Access-Control-Allow-Origin", "*");
    res.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS");
    res.setHeader("Access-Control-Allow-Headers", "*");
    res.setHeader("Cache-Control", "no-cache");

    if (req.method === "OPTIONS") {
      res.writeHead(204);
      res.end();
      return;
    }

    if (pathname === "/info") {
      var infoJson = JSON.stringify({
        app: "saimo-tv",
        id: DEVICE_ID,
        name: DEVICE_NAME,
        version: SERVICE_VERSION,
        port: PORT,
        multi: true,
        platform: "webos",
        pairing: pairUiAvailable,
        trustedCount: trustedCount()
      });
      res.writeHead(200, {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": Buffer.byteLength(infoJson, "utf8")
      });
      res.end(infoJson);
      return;
    }

    var reqIp = normalizeIp(req.connection && req.connection.remoteAddress);

    if (pathname === "/pair/reset") {
      if (!isLoopback(reqIp)) {
        res.writeHead(403, { "Content-Type": "application/json; charset=utf-8" });
        res.end(JSON.stringify({ ok: false }));
        return;
      }
      resetTrusted();
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ ok: true, trustedCount: 0 }));
      return;
    }

    if (pathname === "/addons" && req.method === "POST" && !isAuthorized(reqIp)) {
      requestPair(reqIp, "Navegador");
      res.writeHead(403, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({
        ok: false,
        pending: !isDenied(reqIp),
        erro: isDenied(reqIp)
          ? "A TV recusou este aparelho. Tente de novo em alguns minutos."
          : "Confirme este aparelho na TV (pedido na tela) e envie de novo."
      }));
      req.resume && req.resume();
      return;
    }

    if (pathname === "/addons" && req.method === "POST") {
      var bodyChunks = [];
      req.on("data", function(c) { bodyChunks.push(c); });
      req.on("end", function() {
        try {
          var bodyStr = Buffer.concat(bodyChunks).toString("utf8");
          var data = JSON.parse(bodyStr);
          forwardToTv(data);
          var okStr = JSON.stringify({ ok: true });
          res.writeHead(200, { "Content-Type": "application/json; charset=utf-8" });
          res.end(okStr);
        } catch (e) {
          res.writeHead(400, { "Content-Type": "application/json; charset=utf-8" });
          res.end(JSON.stringify({ ok: false }));
        }
      });
      return;
    }

    if (pathname === "/addons" && req.method === "GET") {
      var html = '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Saimo Connect - LG TV</title><style>body{background:#0b0e14;color:#fff;font-family:sans-serif;padding:24px;max-width:480px;margin:0 auto}input,textarea,button{width:100%;padding:12px;margin:8px 0;border-radius:8px;border:1px solid #333;background:#141419;color:#fff;box-sizing:border-box}button{background:#4fe3d0;color:#070709;font-weight:bold;border:0;cursor:pointer}</style></head><body><h2>Saimo TV - LG Smart TV</h2><p>Envie um JSON Connect ou URL de Addon para a TV:</p><textarea id="j" rows="5" placeholder=\'{"t":"dados","addons":[...]}\'></textarea><button onclick="enviar()">Enviar para a TV</button><p id="msg"></p><script>function enviar(){var v=document.getElementById("j").value.trim();fetch("/addons",{method:"POST",body:v}).then(function(r){return r.json()}).then(function(d){document.getElementById("msg").textContent=d.ok?"Enviado com sucesso!":(d.erro||"Erro no formato JSON.")})}</script></body></html>';
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end(html);
      return;
    }

    res.writeHead(404, { "Content-Length": 0 });
    res.end();
  });

  server.on("upgrade", function(req, socket, head) {
    var key = req.headers["sec-websocket-key"];
    if (!key) {
      socket.destroy();
      return;
    }
    var accept = crypto.createHash("sha1").update(key + WS_GUID).digest("base64");
    var headers = [
      "HTTP/1.1 101 Switching Protocols",
      "Upgrade: websocket",
      "Connection: Upgrade",
      "Sec-WebSocket-Accept: " + accept,
      "\r\n"
    ].join("\r\n");

    socket.setNoDelay(true);
    socket.write(headers);

    var parsedUrl = urlModule.parse(req.url || "/", true);
    var remoteIp = normalizeIp(socket.remoteAddress);
    // Só o próprio app da TV (loopback) pode se identificar como "tv"
    var isTv = parsedUrl.query && parsedUrl.query.role === "tv" && isLoopback(remoteIp);

    if (!isTv && isDenied(remoteIp)) {
      try { socket.end(encodeWsControlFrame(0x08)); } catch (e) {}
      return;
    }

    if (isTv) {
      tvClients.push(socket);
      socket.on("close", function() {
        var idx = tvClients.indexOf(socket);
        if (idx >= 0) tvClients.splice(idx, 1);
      });
      socket.on("error", function() {});
      attachWsParser(socket, true);
    } else {
      socket.__ip = remoteIp;
      socket.__queue = [];
      phoneClients.push(socket);
      socket.on("close", function() {
        var idx = phoneClients.indexOf(socket);
        if (idx >= 0) phoneClients.splice(idx, 1);
      });
      socket.on("error", function() {});
      attachWsParser(socket, false);
      wsSendJson(socket, { t: "welcome", id: DEVICE_ID, name: DEVICE_NAME });
      wsSendJson(socket, tvState);
      if (isAuthorized(remoteIp)) {
        wsSendJson(socket, { t: "pedirDados" });
      } else {
        requestPair(remoteIp, "");
      }
    }
  });

  server.on("error", function(err) {
    serverStarted = false;
  });

  server.listen(PORT, "0.0.0.0");
}

startHttpServer();

/* --- webOS Bus Registration (webos-service or legacy palmbus) --- */
try {
  var Service = require("webos-service");
  var svc = new Service(SERVICE_ID);

  if (svc.activityManager && svc.activityManager.create) {
    try { svc.activityManager.create("keepAlive", function() {}); } catch (e) {}
  }

  svc.register("start", function(message) {
    startHttpServer();
    if (message.isSubscription) {
      lunaSubscribers.push(message);
    }
    message.respond({
      returnValue: true,
      event: "started",
      ip: getLocalIp(),
      port: PORT,
      name: DEVICE_NAME
    });
  });

  svc.register("state", function(message) {
    var p = message.payload || {};
    handleTvMessage(null, p);
    message.respond({ returnValue: true });
  });
} catch (e) {
  try {
    var palmbus = require("palmbus");
    var handle = new palmbus.Handle(SERVICE_ID, false);
    handle.registerMethod("/", "start");
    handle.registerMethod("/", "state");
    handle.addListener("request", function(msg) {
      startHttpServer();
      try {
        var p = JSON.parse(msg.payload() || "{}");
        if (p && (p.t === "state" || p.t === "caps" || p.t === "pairDecision" || p.t === "pairReset")) handleTvMessage(null, p);
      } catch (err) {}
      msg.respond(JSON.stringify({
        returnValue: true,
        event: "started",
        ip: getLocalIp(),
        port: PORT,
        name: DEVICE_NAME
      }));
    });
  } catch (e2) {}
}

/* Keep Node event loop alive while server is running */
setInterval(function() {}, 30000);
