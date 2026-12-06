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

var SERVICE_ID = "br.com.saimo.tv.service";
var PORT = 8999;
var DEVICE_ID = "4a7d1a28-cd1c-4e58-814f-saimolg2017";
var DEVICE_NAME = "Saimo TV - LG Smart TV";
var WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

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
    } else {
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
        version: "3.3.5",
        port: PORT,
        multi: true,
        platform: "webos"
      });
      res.writeHead(200, {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": Buffer.byteLength(infoJson, "utf8")
      });
      res.end(infoJson);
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
      var html = '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Saimo Connect - LG TV</title><style>body{background:#0b0e14;color:#fff;font-family:sans-serif;padding:24px;max-width:480px;margin:0 auto}input,textarea,button{width:100%;padding:12px;margin:8px 0;border-radius:8px;border:1px solid #333;background:#141419;color:#fff;box-sizing:border-box}button{background:#4fe3d0;color:#070709;font-weight:bold;border:0;cursor:pointer}</style></head><body><h2>Saimo TV - LG Smart TV</h2><p>Envie um JSON Connect ou URL de Addon para a TV:</p><textarea id="j" rows="5" placeholder=\'{"t":"dados","addons":[...]}\'></textarea><button onclick="enviar()">Enviar para a TV</button><p id="msg"></p><script>function enviar(){var v=document.getElementById("j").value.trim();fetch("/addons",{method:"POST",body:v}).then(function(r){return r.json()}).then(function(d){document.getElementById("msg").textContent=d.ok?"Enviado com sucesso!":"Erro no formato JSON."})}</script></body></html>';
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
    var isTv = parsedUrl.query && parsedUrl.query.role === "tv";

    if (isTv) {
      tvClients.push(socket);
      socket.on("close", function() {
        var idx = tvClients.indexOf(socket);
        if (idx >= 0) tvClients.splice(idx, 1);
      });
      socket.on("error", function() {});
      attachWsParser(socket, true);
    } else {
      phoneClients.push(socket);
      socket.on("close", function() {
        var idx = phoneClients.indexOf(socket);
        if (idx >= 0) phoneClients.splice(idx, 1);
      });
      socket.on("error", function() {});
      attachWsParser(socket, false);
      wsSendJson(socket, { t: "welcome", id: DEVICE_ID, name: DEVICE_NAME });
      wsSendJson(socket, tvState);
      wsSendJson(socket, { t: "pedirDados" });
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
        if (p && p.t === "state") handleTvMessage(null, p);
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
