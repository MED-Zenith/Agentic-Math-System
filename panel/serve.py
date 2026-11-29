"""
panel/serve.py — Reinmann canlı panel (localhost).

MIMARI KURAL (KIRILAMAZ)
  Panel HIC BIR SEY YAZMAZ. Yalnizca olay log'unu OKUR ve bir
  gorunum sunar. Boylece:
    - INV-04 (durumun tek yazma yolu graph/fold.py) bozulmaz
    - panel olmasa da sistem calisir
    - panel bir gorunumdur, veri kaynagi DEGILDIR

  Bu docs/60'in ayrimiyla uyumludur: panel SLO/operasyonel
  gostergedir ("sistem ayakta mi"), ilerleme metrigi DEGILDIR
  ("arastirma ilerledi mi").

  Ilerleme metrikleri (K:kernel_check_rate vb) panelde AYRI bir
  bolumde gosterilir ve bunlar graph/fold.py'nin ciktisindan gelir.

NASIL CALISIR
  1) Bir orkestrator (panel/orchestrator.py) ajanlari gercekten
     calistirir ve olaylari JSONL log'una yazar.
  2) Bu sunucu log'u izler (tail -f gibi), degisikligi tarayiciya
     SSE ile akitir.
  3) Tarayici: ajan kutulari + kenar (oklar) + sagda canli log.

  Sunucu yeniden baslatilsa bile log'daki tum gecmis gorunur
  (olay gundemi kalicidir; panel degildir).

Kullanim:
    python panel/serve.py            # 8765 portunda
    panel/baslat.bat                 # cift tikla -> acilir
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Log dizini gecersiz kilinabilir. Testler (tools/panel_check.py) bunu
# gecici bir dizine yonlendirir: hem sunucu hem orkestrator ayni
# yeri izler, kullaniciyunun gercek panel gunlugu test dalgasiyla
# KIRLETILMEZ. OLCULEN SIZINTI: testler --sadece dalgalari gercek
# gunluge yaziyordu ve panelde faAl aktivite gibi gorunuyordu.
LOG_DIR = Path(os.environ.get(
    "REINMANN_PANEL_LOG_DIR", str(ROOT / "panel" / "log")))
EVENT_LOG = LOG_DIR / "events.jsonl"
PORT = int(os.environ.get("REINMANN_PANEL_PORT", "8765"))

# Rol -> kutu konumu (duzen) ve gosterim rengi
#
# KUTU_GENISLIK olcusunden kenar cizilir; SVG ve div ayni olcuyu
# kullanir. STAGE_W x STAGE_H bir "sahne"dir; sayfa genisligine
# gore asagi olceklenir (bkz. fit()). Boylece Orchestrator dahil
# HER KUTU her ekranda gorunur — sabit piksel yerlesimi 1024
# pencerede kutu ve oklari ekran disina atiyordu.
KUTU_W, KUTU_H = 240, 96
STAGE_W, STAGE_H = 800, 600

ROLES = [
    {"id": "ORCHESTRATOR", "label": "Orchestrator",
     "x": 280, "y": 20, "color": "#ffa726",
     "desc": "Kim kimi tetikler", "impl": True},
    {"id": "R:MATHEMATICIAN", "label": "Matematikci",
     "x": 20, "y": 160, "color": "#4c8dff",
     "desc": "Ispat adimlari uretir", "impl": True},
    {"id": "R:PROOF_ENGINEER", "label": "Kanit Muhendisi",
     "x": 280, "y": 160, "color": "#ab47bc",
     "desc": "Lean paketi yazar", "impl": False},
    {"id": "R:ADVERSARY", "label": "Karitici",
     "x": 540, "y": 160, "color": "#ff7043",
     "desc": "Saldirir, karsi ornek arar", "impl": True},
    {"id": "R:PROOF_CHECKER", "label": "Cekirdek Denetleyici",
     "x": 280, "y": 310, "color": "#26a69a",
     "desc": "Lean cekirdegini calistirir", "impl": True},
    {"id": "R:SKEPTIC", "label": "Supheci",
     "x": 540, "y": 310, "color": "#ec407a",
     "desc": "Itiraz eder", "impl": False},
    {"id": "R:VERIFIER", "label": "Dogrulayici",
     "x": 20, "y": 310, "color": "#66bb6a",
     "desc": "Paketi dogrular", "impl": False},
]

# Kenarlar: [kaynak, hedef]
EDGES = [
    ["ORCHESTRATOR", "R:MATHEMATICIAN"],
    ["ORCHESTRATOR", "R:ADVERSARY"],
    ["R:MATHEMATICIAN", "R:PROOF_ENGINEER"],
    ["R:MATHEMATICIAN", "R:ADVERSARY"],
    ["R:PROOF_ENGINEER", "R:PROOF_CHECKER"],
    ["R:PROOF_CHECKER", "R:SKEPTIC"],
    ["R:ADVERSARY", "R:SKEPTIC"],
    ["R:VERIFIER", "R:PROOF_CHECKER"],
    ["R:SKEPTIC", "R:PROOF_ENGINEER"],
]

_clients: list[queue.Queue] = []
_lock = threading.Lock()
_last_offset = 0


def broadcast(msg: dict) -> None:
    with _lock:
        dead = []
        for q in _clients:
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(q)
        for d in dead:
            _clients.remove(d)


def read_events_from(offset: int) -> tuple[list[dict], int]:
    """Log'un offset'ten sonrasini oku. (olaylar, yeni offset)"""
    if not EVENT_LOG.exists():
        return [], offset
    out = []
    try:
        with open(EVENT_LOG, "r", encoding="utf-8") as fh:
            fh.seek(offset)
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:  # noqa: BLE001
                    out.append({"raw": line[:400]})
            return out, fh.tell()
    except Exception:  # noqa: BLE001
        return out, offset


def tailer() -> None:
    """Log'u izler; yeni satirlari yayinlar. Kayit tutmaz."""
    global _last_offset
    while True:
        evs, _last_offset = read_events_from(_last_offset)
        for e in evs:
            broadcast({"type": "event", "data": e})
        time.sleep(0.7)


def snapshot() -> dict:
    """Panel acilirken tam durum: gecmis + ajan durumlari."""
    global _last_offset
    if EVENT_LOG.exists():
        size = EVENT_LOG.stat().st_size
        evs, _last_offset = read_events_from(0)
    else:
        size, evs = 0, []
    return {
        "roles": ROLES,
        "edges": EDGES,
        "events": evs[-400:],
        "total": len(evs),
        "log_exists": EVENT_LOG.exists(),
        "log_bytes": size,
    }


PAGE = r"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<title>Reinmann — canli panel</title>
<style>
* { box-sizing: border-box; }
body { margin:0; background:#0d1117; color:#c9d1d9;
       font:13px/1.5 ui-monospace,Consolas,monospace; }
#hd { padding:10px 16px; border-bottom:1px solid #30363d;
      display:flex; align-items:center; gap:16px; }
#hd b { color:#58a6ff; font-size:15px; }
.stat { color:#8b949e; }
.stat b { color:#c9d1d9; }
#wrap { display:flex; height:calc(100vh - 78px); }
#left { flex:1; overflow:hidden; position:relative; }
#stage { position:absolute; left:0; top:0; width:800px; height:600px;
         transform-origin:0 0; }
#right { width:390px; min-width:390px; border-left:1px solid #30363d;
         display:flex; flex-direction:column; }
#log { flex:1; overflow-y:auto; overflow-x:hidden; padding:6px 12px;
       font-size:12px; }
.le { padding:3px 0; border-bottom:1px solid #161b22;
      overflow-wrap:anywhere; word-break:break-word; line-height:1.45; }
.le .t { color:#484f58; margin-right:6px; }
.le .r { font-weight:600; }
.le .m { color:#8b949e; }
.le.hata .m { color:#ff7b72; }
.le.uyari .m { color:#ffa657; }
.le.durum { background:#11161d; }
.le.durum .m { color:#c9d1d9; }
.box { position:absolute; width:240px; height:96px; padding:8px 11px;
       border:2px solid #30363d; border-radius:9px;
       background:#161b22; transition:transform .18s, box-shadow .25s;
       overflow:hidden; }
.box .nm { font-weight:700; font-size:13px; margin-bottom:2px; }
.box .ds { color:#8b949e; font-size:10.5px; line-height:1.3; }
.box .st { margin-top:4px; font-size:9.5px; color:#484f58; }
.box.off { opacity:.5; border-style:dashed; }
.box.live { box-shadow:0 0 0 2px currentColor, 0 0 26px currentColor;
            transform:scale(1.06); z-index:5; }
.box.ok  { border-color:#238636; }
.box.warn{ border-color:#d29922; }
.box.err { border-color:#da3633; }
svg { position:absolute; left:0; top:0; pointer-events:none; }
#prog { display:flex; gap:18px; padding:7px 16px; border-bottom:1px solid #30363d;
        background:#11161d; font-size:11.5px; color:#8b949e; flex-wrap:wrap; }
#prog b { color:#c9d1d9; }
#prog .k { color:#58a6ff; }
#legend { padding:6px 12px; border-top:1px solid #30363d;
          color:#8b949e; font-size:10.5px; }
.pill { padding:1px 6px; border-radius:9px; background:#21262d; }
</style></head><body>
<div id="hd">
  <b>Reinmann</b>
  <span class="stat">canli panel</span>
  <span class="stat">olay: <b id="ne">0</b></span>
  <span class="stat">son durum: <b id="ns">-</b></span>
  <span class="stat" id="cn"></span>
</div>
<div id="prog">
  <span class="k">ILERLEME (graph/fold.py ciktisi)</span>
  <span>dugum: <b id="p1">0</b></span>
  <span>PROPOSED: <b id="p2">0</b></span>
  <span>KERNEL_CHECKED: <b id="p3">0</b></span>
  <span>olum mektubu: <b id="p4">0</b></span>
  <span>log: <b id="nb">0</b> bayt</span>
</div>
<div id="wrap">
  <div id="left">
   <div id="stage">
    <svg id="sv" width="800" height="600"></svg>
    <div id="boxes"></div>
   </div>
  </div>
  <div id="right">
    <div id="log"></div>
    <div id="legend">
      <span class="pill">canli</span> islem yapan
      &nbsp;<span class="pill">cekirdek</span> Lean onayi
      &nbsp; kesikli = henuz uygulanmadi
    </div>
  </div>
</div>
<script>
const ROLES = __ROLES__, EDGES = __EDGES__;
const byId = Object.fromEntries(ROLES.map(r => [r.id, r]));
const live = {};              // rol -> kalan sn
const st   = {};              // rol -> {n, son_t, son_kind}
// OLCULEN HATA: kutu rengi TUM gecmise bakip kaliciydi. 23:09'daki
// tek bir PARSE_ERROR, sonraki basarili turlardan sonra da kutuyu
// kirmizi birakiyordu. Bu "su an kotu" degil, "bir kez kotuydu"
// demektir — panel CANLI oldugu icin pencere kullanilir.
// PENCERE 45 sn: bu sure icinde yeni olay yoksa kutu nötr olur.
const PENCERE_SN = 45;
let nowSn = () => performance.now() / 1000;
let es = 0, eski = null;

const boxes = document.getElementById('boxes');
ROLES.forEach(r => {
  const d = document.createElement('div');
  d.className = 'box' + (r.impl ? '' : ' off');
  d.id = 'b_' + r.id;
  d.style.cssText = `left:${r.x}px;top:${r.y}px;color:${r.color}`;
  d.innerHTML = `<div class="nm" style="color:${r.color}">${r.label}</div>
    <div class="ds">${r.desc}</div>
    <div class="st" id="s_${r.id}">${r.id}${r.impl ? '' : ' — BOS'}</div>`;
  boxes.appendChild(d);
});

// Sahneyi sol alana sigdir. Kutu genisligi sabit; sahne olceklenir.
const stage = document.getElementById('stage');
function fit() {
  const L = document.getElementById('left');
  const s = Math.min(1, (L.clientWidth - 16) / 800);
  stage.style.transform = `scale(${s})`;
  stage.style.left = Math.max(0, (L.clientWidth - 800 * s) / 2) + 'px';
}
addEventListener('resize', fit); fit();

const sv = document.getElementById('sv');
function edges() {
  let s = '<defs><marker id="a" markerWidth="8" markerHeight="8" '
        + 'refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" '
        + 'fill="#4c5560"/></marker></defs>';
  EDGES.forEach(([a, b]) => {
    const A = byId[a], B = byId[b];
    if (!A || !B) return;
    const x1 = A.x + 240, y1 = A.y + 48, x2 = B.x, y2 = B.y + 48;
    const mx = (x1 + x2) / 2;
    s += `<path d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}" `
       + `fill="none" stroke="#30363d" stroke-width="1.8" `
       + `marker-end="url(#a)"/>`;
  });
  sv.innerHTML = s;
}
edges();

const logEl = document.getElementById('log');
function log(e) {
  const t = e.t || new Date().toLocaleTimeString();
  const r = e.role || '-';
  const m = e.msg || e.event_type || '';
  const d = document.createElement('div');
  // hata = sistem bozuldu (kirmizi)   uyari = model yanit vermedi (turuncu)
  // Bu ikisi KARIŞTIRILAMAZ: "model şemaya uymadi" bir sistem
  // hatasi DEGILDIR; panelde kirmizi gostermek itiraz edilebilir.
  d.className = 'le ' + (e.kind || 'olay');
  const c = byId[r] ? byId[r].color : '#8b949e';
  d.innerHTML = `<span class="t">${t}</span>`
    + `<span class="r" style="color:${c}">${r.replace('R:','')}</span> `
    + `<span class="m">${m}</span>`;
  logEl.appendChild(d);
  while (logEl.children.length > 400) logEl.removeChild(logEl.firstChild);
  logEl.scrollTop = logEl.scrollHeight;
}

function fire(role, kind) {
  const d = document.getElementById('b_' + role);
  if (!d) return;
  live[role] = 3.0;
  if (!st[role]) st[role] = {n: 0, son_t: 0, son_kind: ''};
  st[role].n++;
  st[role].son_t = nowSn();
  st[role].son_kind = kind || '';
  const s = document.getElementById('s_' + role);
  if (s) s.textContent = role + '  ·  ' + st[role].n + ' islem'
                     + (kind === 'hata' ? '  ·  SON HATA'
                        : kind === 'uyari' ? '  ·  SON UYARI' : '');
}
function renkle() {
  const t = nowSn();
  for (const id of Object.keys(byId)) {
    const d = document.getElementById('b_' + id);
    if (!d || live[id]) continue;
    const s = st[id];
    const yeni = s && (t - s.son_t) < PENCERE_SN;
    d.classList.remove('ok', 'warn', 'err');
    if (!s) continue;
    if (!yeni) d.classList.add('ok');            // eski: nötr/iyi
    else if (s.son_kind === 'hata')  d.classList.add('err');
    else if (s.son_kind === 'uyari') d.classList.add('warn');
    else d.classList.add('ok');
  }
}
function tick() {
  for (const k in live) {
    live[k] -= 0.5;
    const d = document.getElementById('b_' + k);
    if (!d) continue;
    if (live[k] <= 0) { delete live[k]; d.classList.remove('live'); }
    else d.classList.add('live');
  }
  renkle();
  requestAnimationFrame(tick);
}
tick();

// graph/fold.py'nin gercek ciktisini gosterir (docs/60 ayrimi:
// bu ILERLEME olcumudur, yukaridaki log operasyonel kayittir).
function prog(d) {
  if (!d) return;
  document.getElementById('p1').textContent = d.dugum ?? 0;
  document.getElementById('p2').textContent = d.proposed ?? 0;
  document.getElementById('p3').textContent = d.checked ?? 0;
  document.getElementById('p4').textContent = d.olum ?? 0;
}

function evt(e) {
  es++;
  document.getElementById('ne').textContent = es;
  log(e);
  if (e.role) fire(e.role, e.kind);
  if (e.kind === 'durum' || e.kind === 'graph') {
    document.getElementById('ns').textContent = e.msg || '-';
  }
  if (e.kind === 'graph') prog(e.data);
}

const es_ = new EventSource('/stream');
es_.onmessage = m => evt(JSON.parse(m.data));
es_.onopen = () => document.getElementById('cn').textContent = '● bagli';
es_.onerror = () => document.getElementById('cn').textContent = '○ kesildi';

fetch('/api/state').then(r => r.json()).then(s => {
  s.events.forEach(evt);
  document.getElementById('nb').textContent = s.log_bytes;
  const durum = s.events.filter(e => e.kind === 'durum' || e.kind === 'graph');
  if (durum.length) {
    document.getElementById('ns').textContent =
      durum[durum.length - 1].msg || '-';
  }
});
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    # SSE baglantisi yillarca acik kalir. Tek is parcacikli HTTPServer
    # OLUYSA /stream handler'i sonsuza kadar tek yuvayi kirletir ve
    # /api/state zaman asimina ugrar. OLCULEN HATA (2026-09-30):
    # sayfa "olay: 0" gosteriyordu ama log 5822 bayt'ti — sunucu
    # veriyi gondermiyordu, sayfa bos gosteriyordu.
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):  # sessiz
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/":
            html = (PAGE.replace("__ROLES__", json.dumps(ROLES))
                        .replace("__EDGES__", json.dumps(EDGES)))
            return self._send(200, html, "text/html; charset=utf-8")
        if self.path.startswith("/api/state"):
            return self._send(200, json.dumps(snapshot(), default=str))
        if self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q: queue.Queue = queue.Queue(maxsize=2000)
            with _lock:
                _clients.append(q)
            try:
                self.wfile.write(b": baglandi\n\n")
                self.wfile.flush()
                while True:
                    try:
                        m = q.get(timeout=15)
                        self.wfile.write(
                            f"data: {json.dumps(m, default=str)}\n\n"
                            .encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")   # canlilik
                        self.wfile.flush()
            # Tarayici sekmeyi kapatir. Windows'ta uc cesit hata
            # geliyor ve HEPSI normaldir:
            #   10054 connection reset, 10053 connection aborted,
            #   10055 output on closed socket.
            # OLCULEN HATA: yalnizca iki cesidi yakalaninca sunucu
            # 15 sn'de bir traceback basip hicbir paneli koyuyordu.
            except OSError:
                pass
            finally:
                with _lock:
                    if q in _clients:
                        _clients.remove(q)
        # Tarayici favicon.ico ister; bu bir hata DEGILDIR ve
        # 404 yazarken tarayici baglantiyi kapatirsa sunucu
        # cokmemelidir (eski surumde traceback basiyordu).
        try:
            self._send(404, '{"hata":1}')
        except OSError:
            pass

    def do_POST(self):
        # Panel YAZMAZ. Buraya POST gelmesi bir hatadir ve reddedilir.
        self._send(405, '{"hata":"panel yazmaz; olay log tek yazma yoludur"}')


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 68)
    print("Reinmann panel")
    print("=" * 68)
    print(f"  adres   : http://localhost:{PORT}")
    print(f"  log     : {EVENT_LOG}")
    print(f"  log var : {EVENT_LOG.exists()}")
    print("\n  Ctrl+C ile kapat. Tarayiciyi acmak icin baslat.bat")
    print("=" * 68)
    threading.Thread(target=tailer, daemon=True).start()
    # Threading zorunlu: her SSE istemcisi kendi is parcacigini alir.
    # Tek is parcacikli HTTPServer'da bir tarayici sekmesi acmak
    # tum paneli kilitler (bkz. H.protocol_version notu).
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    if "--ac" in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(
            f"http://localhost:{PORT}")).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nkapatiliyor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
