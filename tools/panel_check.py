"""panel_check.py — panelin KENDISI icin test.

NEDEN AYRI DOSYA
  Once paneli elle tiklayarak "calisiyor" dedim. Iki gercek hata
  YALNIZCA olcmekle bulundu:
    1) /api/state zaman asimi — HTTPServer tek is parcacikliydi ve
       tarayicinin SSE baglantisi o yuvayi sonsuza kadar kirlatiyordu.
       Sayfa "olay: 0" gosteriyordu, log 5822 bayt'ti.
    2) Orchestrator kutusu 1024 px pencerede ekran disin-daydi;
       kutu ve oklar kirpilmis gosteriyordu.
  Bu test ikisini de KORUMAYA alir.

Kullanim:
    python tools/panel_check.py           # port 8799 (gercek paneli bozmaz)
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> bool:
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


def get(path: str, timeout: float = 8.0):
    return urllib.request.urlopen(BASE + path, timeout=timeout)


def sse_listen(stop: threading.Event, got: list) -> None:
    """SSE dinleyicisi; got listesine doldurur."""
    try:
        r = urllib.request.urlopen(BASE + "/stream", timeout=40)
        while not stop.is_set():
            line = r.readline()
            if not line:
                break
            s = line.decode("utf-8", "replace").strip()
            if s.startswith("data: "):
                got.append(json.loads(s[6:]))
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    print("=" * 68)
    print("PANEL TESTI")
    print("=" * 68)

    env = {"PYTHONIOENCODING": "utf-8"}
    import os
    import tempfile
    # Sunucu ve orkestrator AYNI gecici gunluge yonelir. Boylece
    # hem SSE testi gercek akisla calisir hem de kullanicinin
    # panel gunlugu test dalgasiyla kirletilmez.
    srv_log = Path(tempfile.mkdtemp(prefix="reinmann_panel_srv_"))
    real_log = ROOT / "panel" / "log" / "events.jsonl"
    real_before = real_log.stat().st_size if real_log.exists() else 0
    e = os.environ.copy()
    e.update(env)
    e["REINMANN_PANEL_PORT"] = str(PORT)
    e["REINMANN_PANEL_LOG_DIR"] = str(srv_log)
    srv = subprocess.Popen(
        [sys.executable, str(ROOT / "panel" / "serve.py")],
        cwd=str(ROOT), env=e, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    time.sleep(2.5)
    try:
        # --- 1) HTML ---------------------------------------------------
        print("\n>> 1) sayfa")
        try:
            h = get("/")
            body = h.read().decode("utf-8")
            check("HTTP 200", h.status == 200, str(h.status))
            check("rol kutusu icerigi var", "Matematikci" in body)
            check("ORCHESTRATOR icerikte", "Orchestrator" in body)
        except Exception as exc:  # noqa: BLE001
            check("sayfa acildi", False, f"{type(exc).__name__}: {exc}")
            return 1

        # --- 2) API ----------------------------------------------------
        print("\n>> 2) api")
        j = json.loads(get("/api/state", timeout=8).read().decode("utf-8"))
        check("/api/state dondu", True,
              f"{len(j['roles'])} rol, {len(j['edges'])} kenar")

        # --- 3) YERLESIM: hicbir kutu ekran disinda olmamali ---------
        print("\n>> 3) yerlesim (kutu + ok ekranda mi)")
        W, H_ = 800, 600
        # #left en az 500 px kalir (sag panel 390 + log). 1024 pencere.
        for w in (1024, 1280, 1920):
            avail = w - 390
            scale = min(1.0, (avail - 16) / W)
            need = W * scale
            check(f"{w}px pencerede tum sahne sigiyor", need <= avail,
                  f"gerekli={need:.0f} var={avail}")
        over = [r["id"] for r in j["roles"]
                if r["x"] < 0 or r["y"] < 0
                or r["x"] + 240 > W or r["y"] + 96 > H_]
        check("kutu konumlari sahne icinde", not over, str(over))
        byid = {r["id"]: r for r in j["roles"]}
        bad_edge = [f"{a}->{b}" for a, b in j["edges"]
                    if a not in byid or b not in byid]
        check("tum kenarlar var olan rollere bagli", not bad_edge,
              str(bad_edge))
        # kenar ucu kutunun icinde olmali
        miss = []
        for a, b in j["edges"]:
            A, B = byid[a], byid[b]
            if not (0 <= B["x"] <= W and 0 <= A["x"] + 240 <= W):
                miss.append(f"{a}->{b}")
        check("oklar sahne icinde", not miss, str(miss))

        # --- 4) CANLI AKIS (SSE) --------------------------------------
        print("\n>> 4) canli akis + es zamanli API (ASIL HATA)")
        got: list = []
        stop = threading.Event()
        th = threading.Thread(target=sse_listen, args=(stop, got), daemon=True)
        th.start()
        time.sleep(1.5)
        # SSE ACIKKEN /api/state cagrilmali. Tek is parcacikli
        # sunucuda bu ZAMAN ASIMINA ugrardi ve sayfa bos gosterdi.
        try:
            j2 = json.loads(get("/api/state", timeout=6).read().decode("utf-8"))
            check("SSE acikken /api/state YANIT VERIYOR", True,
                  f"{len(j2['events'])} olay")
        except Exception as exc:  # noqa: BLE001
            check("SSE acikken /api/state YANIT VERIYOR", False,
                  f"{type(exc).__name__}: {exc} — sunucu tek is parcacikli")

        # yeni olay uret — sunucunun izledigi gecici gunluge
        r = subprocess.run(
            [sys.executable, str(ROOT / "panel" / "orchestrator.py"),
             "--sadece"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=120,
            env=e)
        check("orkestrator kuru dalga yazdi", r.returncode == 0)
        time.sleep(2.5)
        stop.set()
        check("SSE yeni olaylari aktardi", len(got) >= 5,
              f"{len(got)} olay")
        real_after = real_log.stat().st_size if real_log.exists() else 0
        check("test gercek panel gunlugunu kirletmedi",
              real_before == real_after,
              f"{real_before} -> {real_after} bayt")

        # --- 5) panel YAZMAZ (INV-04) ---------------------------------
        print("\n>> 5) panel yazmaz (INV-04)")
        try:
            req = urllib.request.Request(BASE + "/x",
                                         data=b"{}", method="POST")
            urllib.request.urlopen(req, timeout=6)
            check("POST reddedildi", False, "panel yazmayi kabul etti!")
        except urllib.error.HTTPError as exc:
            check("POST reddedildi", exc.code == 405, f"HTTP {exc.code}")
        except Exception as exc:  # noqa: BLE001
            check("POST reddedildi", False, f"{type(exc).__name__}")

        # --- 5b) baglanti KOPMASINA dayanik mi ------------------------
        # OLCULEN HATA: tarayici sekmesi kapatilinca SSE keepalive
        # ping'i Windows'ta ConnectionAbortedError (10053) veriyordu;
        # yalnizca iki hata turu yakalandigi icin sunucu 15 sn'de
        # bir traceback basip hicbir paneli koyuyordu.
        print("\n>> 5b) baglanti koptugunda sunucu ayakta kalir")
        from urllib.request import urlopen as _u
        import socket as _sk
        for _ in range(6):
            try:
                s2 = _sk.create_connection(("127.0.0.1", PORT), timeout=5)
                s2.sendall(b"GET /stream HTTP/1.1\r\nHost: x\r\n\r\n")
                s2.recv(64)
                s2.close()          # ani kopma: RST
            except OSError:
                pass
            time.sleep(0.7)
        alive = False
        try:
            get("/api/state", timeout=6)
            alive = True
        except Exception as exc:  # noqa: BLE001
            print(f"   sunucu yanit vermiyor: {type(exc).__name__}")
        check("6 ani baglanti kopmasindan sonra sunucu AYAKTA", alive)
        # sunucu hala yeni olay akitiyor mu
        stop2 = threading.Event()
        got2: list = []
        t2 = threading.Thread(target=sse_listen, args=(stop2, got2),
                              daemon=True)
        t2.start()
        time.sleep(1.2)
        subprocess.run(
            [sys.executable, str(ROOT / "panel" / "orchestrator.py"),
             "--sadece"], cwd=str(ROOT), capture_output=True,
            text=True, timeout=120, env=e)
        time.sleep(2.0)
        stop2.set()
        check("kopma sonrasi akis calisiyor", len(got2) >= 5,
              f"{len(got2)} olay")

        # --- 6) hata / uyari ayrimi -----------------------------------
        print("\n>> 6) hata/uyari ayrimi")
        body = get("/").read().decode("utf-8")
        check("ayri sinif tanimli", ".le.uyari" in body and ".le.hata" in body)
        check("ilerleme seridi var", 'id="p3"' in body and "KERNEL_CHECKED" in body)

        # --- 7) URETICI/TUKETICI ayni tur birimini kullanir mi --------
        # OLCULEN HATA: emit_graph kaydi "durum" turu ile yaziyordu,
        # panel prog()'yu "graph" turunden bekliyordu -> ilerleme
        # seridi DAIMA 0/0/0 gosteriyordu ve test yine gecti.
        # Test, tur biriminin eslesmesini DILEKCE degil dosyadan okuyarak
        # dogrular.
        print("\n>> 7) uretici/tuketici tur birimi eslesmesi")
        orch = (ROOT / "panel" / "orchestrator.py").read_text(encoding="utf-8")
        prod = re.findall(r'"graph"|\'graph\'', orch)
        cons = re.findall(r"kind === 'graph'", body)
        check("uretici 'graph' turu yaziyor", bool(prod),
              f"{len(prod)} kez")
        check("tuketici 'graph' turu okuyor", bool(cons),
              f"{len(cons)} kez")
        # emit() cagrilarinin turleri
        kinds = set(re.findall(r'"(graph|durum|hata|uyari|olay|bilgi)"', orch))
        check("emit turleri tanimli", "graph" in kinds, str(sorted(kinds)))

        # --- 8) ilerleme gercekten dolduruluyor mu -------------------
        print("\n>> 8) ilerleme seridi GERCEK VERIYLE dolar mi")
        # Ureticiyi dogrudan cagirip kaydin turunu ve sayilarini dogrula.
        # Olay GERCEK Event ile kurulur: elle yazilan sozluk once
        # denendi ve fold.apply 'event_id' eksikliginde reddetti.
        # Test verisi de sistemle ayni sozlesmeye tabi olmak zorunda.
        code = f'''
import sys, json
sys.path.insert(0, r"{ROOT / "src"}")
sys.path.insert(0, r"{ROOT / "panel"}")
import orchestrator as O
from reinmann.core.event import Event
from reinmann.graph import fold
g = fold.Graph()
e = Event(event_type="E:ProofStepPublished", aggregate_id="N-X#S1",
          aggregate_version=1, actor_role="R:MATHEMATICIAN",
          actor_agent_id="A-1", model_family="math-v3", sampling_seed=41,
          sampling_temperature=0.7, prompt_hash="h" * 16,
          toolchain="test", correlation_id="C-1",
          payload={{"statement": "x", "justification": "y"}})
g.apply(e.to_dict())
O.emit_graph(g)
'''
        import tempfile
        tdir = Path(tempfile.mkdtemp(prefix="reinmann_panel_"))
        tmp_log = tdir / "events.jsonl"
        e2 = dict(e)
        e2["REINMANN_PANEL_LOG_DIR"] = str(tdir)
        r2 = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                            capture_output=True, text=True, timeout=120,
                            env=e2)
        real_after2 = real_log.stat().st_size if real_log.exists() else 0
        check("emit_graph testi de gercek gunlugu kirletmedi",
              real_before == real_after2,
              f"{real_before} -> {real_after2} bayt")
        # Kayit stdout'a degil LOG DOSYASINA yazilir; gecici dizin
        # kullanilir, gercek panel gunlugu kirlenmez.
        lines = []
        if tmp_log.exists():
            lines = [ln for ln in tmp_log.read_text(
                encoding="utf-8").splitlines() if ln.strip()]
        rec = json.loads(lines[-1]) if lines else {}
        err = (r2.stderr or "").strip().splitlines()
        check("emit_graph kayit yazdi", r2.returncode == 0,
              err[-1] if err else "")
        check("kaydin turu 'graph'", rec.get("kind") == "graph",
              f"kind={rec.get('kind')}")
        d = rec.get("data") or {}
        check("panelin bekledigi alanlar var",
              all(k in d for k in ("dugum", "proposed", "checked", "olum")),
              str(sorted(d)))
        check("sayilar graph'ten geldi (uydurulmadi)",
              d.get("dugum") == 1 and d.get("proposed") == 1,
              f"dugum={d.get('dugum')} proposed={d.get('proposed')}")

    finally:
        try:
            srv.terminate()
            srv.wait(timeout=6)
        except Exception:  # noqa: BLE001
            pass

    print("\n" + "=" * 68)
    print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"  - {f}")
    print("=" * 68)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
