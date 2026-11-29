"""
registry.py — model yuvasini cozer ve rol atamalarini yonetir.

KOD TABANINDA MODEL ADI SABIT YAZILMAZ. Roller buradan okur.
Model degistirmek = buradaki yuvayi degistirmek (kod degisikligi degil).

MANIFEST: models/MANIFEST.yaml (modeller/MODEL_CARD zorunlu)
ROLLER   : llm/roles.yaml
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "models" / "MANIFEST.yaml"
ROLES = Path(__file__).resolve().parent / "roles.yaml"


def _load_yaml(path: Path) -> dict:
    """Yaml dosyasini okur. PyYAML yoksa minimal cozumleyici kullanilir.

    Neden: cekirdek katman harici bagimlilik istemez (pyproject `core` grubu).
    Bu yuzden PyYAML varsa o, yoksa bu cozumleyici kullanilir.
    """
    try:
        import yaml  # type: ignore
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except ImportError:
        return _mini_yaml(path.read_text(encoding="utf-8"))


def _mini_yaml(text: str) -> dict:
    """Indentasyona dayali minimal YAML (liste + skaler + ic harita).

    MANIFEST.yaml ve roles.yaml bu bicimde tutulur: girinti 2 bosluk,
    anahtar: deger, '- ' ile listeler. Karma sema/anchor YOK.
    """
    root: dict = {}
    stack: list[tuple[int, Any]] = [(-1, root)]

    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1] if stack else root

        if line.startswith("- "):
            item = line[2:].strip()
            if not isinstance(parent, list):
                continue
            parent.append(_scalar(item))
            continue

        if ":" in line:
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip()
            if val == "":
                nxt: dict | list = {}
                parent[key] = nxt
                stack.append((indent, nxt))
            else:
                parent[key] = _scalar(val)
    return root


def _scalar(s: str) -> Any:
    s = s.strip().rstrip(",")
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [_scalar(x) for x in inner.split(",")] if inner else []
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    low = s.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "none", "~"):
        return None
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        pass
    return s


@dataclass
class RoleSpec:
    """Bir rolun model + sampling + token butcesi + sema atamasi."""

    role_id: str
    slot: str
    temperature: float
    top_p: float
    num_predict: int
    schema_name: str | None
    surfaces: list[str]
    output_schema: str | None = None
    # baglanti hatasinda devreye giren yedek slot; tek ad veya sirali liste:
    #   fallback_slot: glm-5.3
    #   fallback_slot: [glm-5.3, nemotron-550b]
    fallback_slot: str | list[str] | None = None
    race_slots: list[str] | None = None

    def request_kwargs(self) -> dict:
        return {"temperature": self.temperature, "top_p": self.top_p,
                "num_predict": self.num_predict}


class Registry:
    """Yuva ve rol atamalarinin tek okuma noktasi."""

    def __init__(self, manifest_path: Path = MANIFEST,
                 roles_path: Path = ROLES):
        self.manifest = _load_yaml(manifest_path)
        self.roles_raw = _load_yaml(roles_path)
        self._cache: dict[str, Any] = {}

    # -------------------------------------------------------------- slotlar
    def slots(self) -> list[dict]:
        slots = self.manifest.get("slots") or []
        return slots if isinstance(slots, list) else [slots]

    def slot(self, slot_id: str) -> dict | None:
        for s in self.slots():
            if s.get("id") == slot_id:
                return s
        return None

    def active_slots(self) -> list[dict]:
        return [s for s in self.slots() if s.get("status") == "active"]

    # ---------------------------------------------------------------- roller
    def roles(self) -> dict:
        r = self.roles_raw.get("roles")
        return r if isinstance(r, dict) else {}

    def role(self, role_id: str) -> RoleSpec | None:
        cfg = self.roles().get(role_id)
        if not isinstance(cfg, dict):
            return None
        # REINMANN_DEFAULT_SLOT ispatci yuvalarini yonetir; REINMANN_MULTI_MODEL=1 iken
        # hakem ve formalist/onarim yuvalari ayri ailelerde kalir, formatcilar dusunme modeline zorlanmaz.
        multi_model = os.environ.get("REINMANN_MULTI_MODEL", "").strip().lower() in ("1", "true", "yes", "on")
        if role_id in ("R:FORMATTER", "R:CLAIM_EXTRACTOR") or (
            multi_model
            and role_id
            in (
                "R:ADVERSARY",
                "R:ADVERSARIAL_AUDITOR",
                "R:SKEPTIC",
                "R:VERIFIER",
                "R:PROOF_ENGINEER",
                "R:FORMALIZER",
                "R:REPORTER",
            )
        ):
            slot = cfg.get("slot", "") or os.environ.get("REINMANN_DEFAULT_SLOT", "")
        else:
            slot = os.environ.get("REINMANN_DEFAULT_SLOT") or cfg.get("slot", "")
        return RoleSpec(
            role_id=role_id,
            slot=slot,
            temperature=float(cfg.get("temperature", 0.2)),
            top_p=float(cfg.get("top_p", 1.0)),
            num_predict=int(cfg.get("num_predict", 700)),
            schema_name=cfg.get("schema"),
            surfaces=list(cfg.get("surfaces") or []),
            output_schema=cfg.get("output_schema") or cfg.get("schema"),
            fallback_slot=cfg.get("fallback_slot"),
            race_slots=list(cfg.get("race_slots") or []) or None,
        )

    # ------------------------------------------------------------ saglayici
    def _create_from_slot(self, slot_id: str):
        """Slot tanimindan model ornegi uretir. Fallback sarmalamasi YOK.

        SAGLAYICI SECIMI KODDA DEGIL, SLOTTA (INV-23)
          - provider: ollama / openai_compatible -> OllamaModel veya
              VLLMModel (taban adres zinciri asagida; yerel Ollama
              davranisi AYNEN korunur)
          - provider: vllm    -> VLLMModel    (Kaggle T4, bu oturum)
          - provider: nvidia  -> NvidiaNimModel (NVIDIA Integrate / Nemotron)
          - provider yok      -> ollama (geri uyumlu varsayilan)
        """
        s = self.slot(slot_id)
        if s is None:
            return None
        raw = str(s.get("provider") or "ollama").lower()
        provider = "ollama" if raw in ("openai_compatible", "") else raw
        model_id = (s.get("served_name") or s.get("ollama_name")
                    or s.get("id", ""))

        if provider == "vllm":
            from .providers.vllm_http import VLLMModel
            return VLLMModel(
                model_id=model_id,
                url=str(s.get("endpoint")
                        or os.environ.get("REINMANN_VLLM_URL",
                                          "http://localhost:8000")),
                family=s.get("family") or "qwen3_5",
                max_context=int(s.get("context_tokens", 16384)),
            )
        if provider in ("nvidia", "nvidia_nim"):
            from .providers.nvidia_nim import NvidiaNimModel
            # Derin dusunen yuvalar (glm-5.3) tek cagriyi 15-25 dakikada
            # tamamlar; 180 sn'lik varsayilan onu keser. Yuvada `timeout`
            # verilirse o gecerli, yoksa NVIDIA_TIMEOUT ortam degiskeni,
            # yoksa 180 sn (geri uyum).
            slot_timeout = s.get("timeout")
            if slot_timeout is None:
                slot_timeout = os.environ.get("NVIDIA_TIMEOUT")
            timeout = int(slot_timeout) if slot_timeout not in (None, "") else 180
            # Tamamlama tavani da yuvadan gelir (buyuk baglamli, uzun
            # turetme yapan yuvalar 16384'u asmali).
            slot_ceiling = s.get("max_num_predict")
            slot_rpm = s.get("max_rpm")
            return NvidiaNimModel(
                model_id=model_id,
                base_url=str(s.get("endpoint")
                             or os.environ.get("NVIDIA_BASE_URL",
                                               "https://integrate.api.nvidia.com/v1")),
                api_key=str(s.get("api_key")
                            or os.environ.get("NVIDIA_API_KEY", "")),
                family=s.get("family") or "nemotron",
                max_context=int(s.get("context_tokens", 16384)),
                max_concurrency=int(s.get("max_concurrency", 8)),
                timeout=timeout,
                max_num_predict=int(slot_ceiling) if slot_ceiling else 16384,
                max_rpm=int(slot_rpm) if slot_rpm not in (None, "") else None,
            )
        if provider in ("openrouter", "open_router"):
            from .providers.openrouter import OpenRouterModel
            slot_ceiling = s.get("max_num_predict")
            return OpenRouterModel(
                model_id=model_id,
                base_url=str(s.get("endpoint") or os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")),
                api_key=str(s.get("api_key") or os.environ.get("OPENROUTER_API_KEY", "")).strip(),
                family=s.get("family") or provider,
                max_context=int(s.get("context_tokens", 65536)),
                max_concurrency=int(s.get("max_concurrency", 4)),
                max_num_predict=int(slot_ceiling) if slot_ceiling else 8192, timeout=int(s.get("timeout", 90)),
            )

        # ollama / openai_compatible — geri-uyumlu TABAN ADRES ZINCIRI
        #   1) slot base_url_env -> ortam degiskeni (Kaggle TPU tuneli:
        #      KAGGLE_TPU_BASE_URL oturum basina DEGISIR — koda gomulmez)
        #   2) slot base_url veya OPENAI_BASE_URL
        #   3) varsayilan yerel Ollama: http://localhost:11434/v1
        env_url = str(s.get("base_url_env") or "")
        url = ((os.environ.get(env_url) if env_url else None)
               or s.get("base_url")
               or os.environ.get("OPENAI_BASE_URL")
               or "http://localhost:11434/v1")
        url = str(url).rstrip("/")
        env_key = str(s.get("api_key_env") or "")
        api_key = ((os.environ.get(env_key) if env_key else None)
                   or s.get("api_key")
                   or os.environ.get("OPENAI_API_KEY")
                   or "ollama")

        if ":11434" in url:
            # Yerel Ollama — laptop davranisi AYNEN korunur (72/72 test).
            from .providers.ollama import OllamaModel
            base = url[:-3] if url.endswith("/v1") else url
            return OllamaModel(
                model_id=model_id,
                url=base,
                family="qwen3_5",
                max_context=int(s.get("context_tokens", 16384)),
            )
        # Uzak OpenAI-uyumlu sunucu (Kaggle TPU vLLM + Cloudflare tuneli).
        # KAGGLE_TPU_BASE_URL ".../v1" ile gelir (OpenAI goreni);
        # VLLMModel yolu kendisi ekler -> sonda /v1 KIRPILIR.
        from .providers.vllm_http import VLLMModel
        return VLLMModel(
            model_id=model_id,
            url=url[:-3] if url.endswith("/v1") else url,
            family=s.get("family") or "qwen3_8",
            max_context=int(s.get("context_tokens", 16384)),
            api_key=str(api_key),
        )

    def model(self, role_id: str):
        """Role ait model ornegini dondurur. Yoksa None.

        Model YUVASI degismiyor: "calistir" komutu, yuva kimligi, bellek
        ve kabiliteler ayni kalir. Yalnizca SAGLAYICI degisir (INV-23).

        YEDEK (FALLBACK) ZINCIRI
          roles.yaml'da fallback_slot tanimliysa model, FallbackModel
          (primary, secondary) olarak sarmalanir. Birincil slot BAGLANTI
          hatasi verirse (ConnectionError / Timeout / 502 / tunel kapali)
          yedek devreye girer; icerik hatalari (TRUNCATED, SCHEMA_INVALID)
          YEDEKLEMEZ — onlar ajan katmaninin retry politikasina aittir.

        INV-13 (PROVENANCE)
          FallbackModel.family / .model_id FIILEN cevap ureten modeli
          gosterir; basarili yanitlarin notes alanina FALLBACK kaydi
          dusulur. Zarf birincil TPU adini degil gercek ureticiyi tasir.
        """
        spec = self.role(role_id)
        if spec is None:
            return None
        primary_slot = spec.slot
        s = self.slot(primary_slot)
        if s is None:
            return None

        # Onbellek anahtari: slotlar + cozulen taban adres (tunel her
        # oturumda degisir; ayni surecten yeni URL gelirse model yeniden
        # kurulur).
        url_part = ""
        if s.get("base_url_env"):
            url_part = os.environ.get(str(s.get("base_url_env")), "") or ""
        key = f"{primary_slot}|{spec.race_slots or ''}|{spec.fallback_slot or ''}|{url_part}"
        cache_slot_key = f"model:{key}"
        if cache_slot_key in self._cache:
            return self._cache[cache_slot_key]
        if self._cache.get("model_key") == key and "model" in self._cache:
            return self._cache["model"]

        if spec.race_slots and not os.environ.get("REINMANN_DEFAULT_SLOT"):
            from .providers.race import RaceModel
            candidates = []
            for rs in spec.race_slots:
                rm = self._create_from_slot(rs)
                if rm is not None:
                    candidates.append((rs, rm))
            if not candidates:
                return None
            m = RaceModel(candidates) if len(candidates) > 1 else candidates[0][1]
        else:
            m = self._create_from_slot(primary_slot)
            if m is None:
                return None

        # Yedek zinciri: tek ad veya sirali liste, saga dogru denenir.
        fbs = spec.fallback_slot
        if isinstance(fbs, str):
            fbs = [fbs] if fbs else []
        fbs = [x for x in (fbs or []) if x and x != primary_slot]
        if fbs:
            from .providers.fallback import FallbackModel
            sec = None
            for fb in reversed(fbs):
                fm = self._create_from_slot(fb)
                if fm is None:
                    continue
                sec = fm if sec is None else FallbackModel(
                    fm, sec, fb, "chain")
            if sec is not None:
                m = FallbackModel(m, sec, primary_slot, " -> ".join(fbs))
        self._cache[cache_slot_key] = m
        self._cache["model"] = m
        self._cache["model_key"] = key
        return m

    # --------------------------------------------------------------- sema
    def schema(self, name: str | None) -> dict | None:
        """Rol semasini cozer. sema dosyasi: src/reinmann/agents/schemas/"""
        if not name:
            return None
        p = Path(__file__).resolve().parent.parent / "agents" / "schemas" / f"{name}.json"
        if not p.exists():
            return None
        import json
        return json.loads(p.read_text(encoding="utf-8"))


_registry: Registry | None = None


def get_registry() -> Registry:
    global _registry
    if _registry is None:
        _registry = Registry()
    return _registry
