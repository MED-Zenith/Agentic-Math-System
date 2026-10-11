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
        )

    # ------------------------------------------------------------ saglayici
    def model(self, role_id: str):
        """Role ait model ornegini dondurur. Yoksa None.

        SAGLAYICI SECIMI KODDA DEGIL, SLOTTA
          OLCULEN IHLAL: burada OllamaModel FAZLA sabit yaziliydi.
          Bu, spec/resources.json ilkesinin ihlalidir: "politika
          donanimi bilmez; kabilite listesini bilir". Donanim
          (Ollama mu, vLLM mi) bir YAPILANDIRMA kararidir, kod
          degisikligi olmamalidir (INV-23).

          Cozum: slot sozlugunde `provider` alani okunur.
            - provider: ollama  -> OllamaModel  (laptop, mevcut davranis)
            - provider: vllm    -> VLLMModel    (Kaggle T4, bu oturum)
            - provider: nvidia  -> NvidiaNimModel (NVIDIA Integrate / Nemotron)
            - provider yok      -> ollama (geri uyumlu varsayilan)
          Kod degistir, yalnizca VARSAYILANI degistirme. Mevcut
          dagitimler bu yuzden ayni calisir.

          Model YUVASI degismiyor: "calistir" komutu, yuva kimligi,
          bellek ve kabiliteler ayni kalir. Yalnizca SULLEYICI degisir.
        """
        spec = self.role(role_id)
        if spec is None:
            return None
        s = self.slot(spec.slot)
        if s is None:
            return None

        # Saglayici secimi KODDA DEGIL, MANIFEST slot'unda.
        raw = str(s.get("provider") or "ollama").lower()
        provider = "ollama" if raw in ("openai_compatible", "") else raw
        model_id = (s.get("served_name") or s.get("ollama_name")
                    or s.get("id", ""))
        key = f"{provider}:{model_id}"
        if self._cache.get("model_key") == key:
            return self._cache.get("model")

        if provider == "vllm":
            from .providers.vllm_http import VLLMModel
            m = VLLMModel(
                model_id=model_id,
                url=str(s.get("endpoint")
                        or os.environ.get("REINMANN_VLLM_URL",
                                          "http://localhost:8000")),
                family=s.get("family") or "qwen3_5",
                max_context=int(s.get("context_tokens", 16384)),
            )
        elif provider in ("nvidia", "nvidia_nim"):
            from .providers.nvidia_nim import NvidiaNimModel
            m = NvidiaNimModel(
                model_id=model_id,
                base_url=str(s.get("endpoint")
                             or os.environ.get("NVIDIA_BASE_URL",
                                               "https://integrate.api.nvidia.com/v1")),
                api_key=str(s.get("api_key")
                            or os.environ.get("NVIDIA_API_KEY", "")),
                family=s.get("family") or "nemotron",
                max_context=int(s.get("context_tokens", 16384)),
                max_concurrency=int(s.get("max_concurrency", 8)),
            )
        elif provider in ("openrouter", "open_router"):
            from .providers.openrouter import OpenRouterModel
            m = OpenRouterModel(
                model_id=model_id,
                base_url=str(s.get("endpoint")
                             or os.environ.get("OPENROUTER_BASE_URL",
                                               "https://openrouter.ai/api/v1")),
                api_key=str(s.get("api_key")
                            or os.environ.get("OPENROUTER_API_KEY", "")),
                family=s.get("family") or "space_bunny",
                max_context=int(s.get("context_tokens", 65536)),
                max_concurrency=int(s.get("max_concurrency", 4)),
            )
        else:
            # ollama (varsayilan) — laptop davranisi degismedi
            from .providers.ollama import OllamaModel
            m = OllamaModel(
                model_id=model_id,
                family="qwen3_5",
                max_context=int(s.get("context_tokens", 16384)),
            )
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
