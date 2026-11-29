"""
tools/kaggle_ai_gateway.py — Kaggle AI Models (Daily $10 / Monthly $100 Quota) OpenAI-Compatible API Gateway
Exposes Kaggle's hosted frontier models via local HTTP and Cloudflare Quick Tunnel (trycloudflare.com).
"""

import argparse
import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Dict, List, Optional

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("kaggle_ai_gateway")

# Known active models on Kaggle Model Proxy
KNOWN_MODELS = {
    "google/gemini-3-flash-preview": {
        "name": "Gemini 3 Flash Preview",
        "aliases": ["gemini-3-flash", "gemini-flash", "gemini"],
    },
    "google/gemini-3.1-flash-lite-preview": {
        "name": "Gemini 3.1 Flash-Lite Preview",
        "aliases": ["gemini-3.1-flash-lite", "gemini-flash-lite"],
    },
    "google/gemini-3.5-flash-lite": {
        "name": "Gemini 3.5 Flash-Lite",
        "aliases": ["gemini-3.5-flash-lite"],
    },
    "google/gemini-3.6-flash": {
        "name": "Gemini 3.6 Flash",
        "aliases": ["gemini-3.6-flash"],
    },
    "anthropic/claude-sonnet-5@default": {
        "name": "Claude Sonnet 5",
        "aliases": ["claude-sonnet-5", "claude-sonnet", "claude"],
    },
    "deepseek-ai/deepseek-r1-0528": {
        "name": "DeepSeek-R1",
        "aliases": ["deepseek-r1", "r1"],
    },
    "openai/gpt-5.4-nano-2026-03-17": {
        "name": "GPT-5.4 nano",
        "aliases": ["gpt-5.4-nano", "gpt-nano", "nano"],
    },
    "openai/gpt-oss-120b": {
        "name": "GPT-OSS 120B",
        "aliases": ["gpt-oss-120b", "oss-120b"],
    },
    "qwen/qwen3-next-80b-a3b-instruct": {
        "name": "Qwen 3 Next 80B Instruct",
        "aliases": ["qwen3-next-80b", "qwen-next", "qwen"],
    },
}

# Build reverse alias mapping
ALIAS_MAP: Dict[str, str] = {}
for full_slug, info in KNOWN_MODELS.items():
    ALIAS_MAP[full_slug.lower()] = full_slug
    for alias in info["aliases"]:
        ALIAS_MAP[alias.lower()] = full_slug


class KaggleTokenManager:
    """Manages authentication with Kaggle and automatic renewal of Model Proxy tokens."""

    def __init__(self):
        self._lock = threading.Lock()
        self.api = None
        self.base_url: Optional[str] = None
        self.token: Optional[str] = None
        self.expiry_time: Optional[datetime] = None
        self._init_api()

    def _init_api(self):
        try:
            from kaggle.api.kaggle_api_extended import KaggleApi

            api = KaggleApi()
            api.authenticate()
            self.api = api
            logger.info("Kaggle API successfully authenticated.")
        except Exception as e:
            logger.error(f"Kaggle API authentication failed: {e}")
            raise RuntimeError(
                "Could not authenticate with Kaggle. Make sure ~/.kaggle/kaggle.json exists or "
                "KAGGLE_USERNAME and KAGGLE_KEY are set."
            ) from e

    def get_token_and_base_url(self, force_refresh: bool = False) -> tuple[str, str]:
        with self._lock:
            now = datetime.now(timezone.utc)
            needs_refresh = (
                force_refresh
                or self.token is None
                or self.base_url is None
                or (self.expiry_time is not None and (self.expiry_time - now).total_seconds() < 300)
            )

            if needs_refresh:
                logger.info("Fetching / refreshing Kaggle Model Proxy credentials...")
                env_vars = self.api._fetch_model_proxy_env(source="auth")
                self.base_url = env_vars["MODEL_PROXY_URL"].rstrip("/") + "/openapi"
                self.token = env_vars["MODEL_PROXY_API_KEY"]
                exp_str = env_vars.get("MODEL_PROXY_EXPIRY_TIME", "")
                if exp_str:
                    try:
                        self.expiry_time = datetime.fromisoformat(exp_str.replace("Z", "+00:00"))
                    except Exception:
                        self.expiry_time = None
                logger.info(f"Token refreshed. Base URL: {self.base_url}. Expiry: {exp_str}")

            return self.token, self.base_url

    def get_quotas(self) -> Dict[str, Any]:
        """Fetch real-time quota balances (Daily and Monthly AI Models quota)."""
        try:
            with self.api.build_kaggle_client() as kaggle:
                quotas = kaggle.models.model_proxy_api_client.get_model_proxy_quotas()
                if hasattr(quotas, "to_dict"):
                    return quotas.to_dict()
                elif isinstance(quotas, str):
                    return json.loads(quotas)
                elif hasattr(quotas, "quota_balances") or hasattr(quotas, "quotaBalances"):
                    # protobuf or model
                    from google.protobuf.json_format import MessageToDict
                    return MessageToDict(quotas)
                return json.loads(str(quotas))
        except Exception as e:
            logger.warning(f"Could not retrieve quota information: {e}")
            return {"error": str(e)}


token_mgr = KaggleTokenManager()
app = FastAPI(title="Kaggle AI Models OpenAI-Compatible Gateway", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def index():
    return {
        "status": "online",
        "service": "Kaggle AI Models Gateway",
        "description": "OpenAI-compatible proxy routing requests to Kaggle's hosted model proxy ($10/day, $100/mo quota).",
        "endpoints": {
            "chat_completions": "/v1/chat/completions",
            "models": "/v1/models",
            "quota": "/v1/quota",
            "health": "/health",
        },
    }


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.get("/v1/quota")
def get_quota():
    """Returns current real-time Kaggle AI Models quota usage."""
    raw = token_mgr.get_quotas()
    balances = raw.get("quotaBalances") or raw.get("quota_balances", [])
    
    summary = []
    for b in balances:
        period = b.get("refillPeriod") or b.get("refill_period")
        used = b.get("quotaUsed", b.get("quota_used", 0.0))
        allowed = b.get("totalQuotaAllowed", b.get("total_quota_allowed", 0.0))
        refill = b.get("refillTime") or b.get("refill_time")
        summary.append({
            "period": period,
            "used_usd": round(float(used), 4),
            "allowed_usd": round(float(allowed), 2),
            "remaining_usd": round(max(0.0, float(allowed) - float(used)), 4),
            "refill_time": refill,
        })

    return {
        "quotas": summary,
        "raw": raw,
    }


@app.get("/v1/models")
def list_models():
    """Returns OpenAI-compatible model listing."""
    models_data = []
    now = int(time.time())

    # Add canonical models
    for slug, info in KNOWN_MODELS.items():
        models_data.append({
            "id": slug,
            "object": "model",
            "created": now,
            "owned_by": "kaggle",
            "display_name": info["name"],
            "aliases": info["aliases"],
        })
        # Add friendly aliases as distinct model entries for IDE autocompletion
        for alias in info["aliases"]:
            models_data.append({
                "id": alias,
                "object": "model",
                "created": now,
                "owned_by": "kaggle",
                "display_name": f"{info['name']} (alias)",
                "root": slug,
            })

    return {"object": "list", "data": models_data}


def resolve_model_name(requested_model: str) -> str:
    cleaned = requested_model.strip().lower()
    if cleaned in ALIAS_MAP:
        return ALIAS_MAP[cleaned]
    # Fallback to requested model name if not in map (allows testing any new Kaggle models)
    return requested_model


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    raw_model = body.get("model", "gemini-3-flash")
    target_model = resolve_model_name(raw_model)
    body["model"] = target_model
    stream = body.get("stream", False)

    logger.info(f"Incoming request: model='{raw_model}' -> resolved='{target_model}' (stream={stream})")

    token, base_url = token_mgr.get_token_and_base_url()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    url = f"{base_url}/chat/completions"

    if stream:
        return StreamingResponse(
            stream_proxy(url, headers, body),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
    else:
        resp = requests.post(url, headers=headers, json=body, timeout=120)
        
        # If token expired unexpectedly, retry once with forced refresh
        if resp.status_code in (401, 403):
            logger.warning("Received 401/403 from Kaggle Model Proxy, refreshing token and retrying...")
            token, base_url = token_mgr.get_token_and_base_url(force_refresh=True)
            headers["Authorization"] = f"Bearer {token}"
            url = f"{base_url}/chat/completions"
            resp = requests.post(url, headers=headers, json=body, timeout=120)

        if resp.status_code != 200:
            logger.error(f"Kaggle Model Proxy returned {resp.status_code}: {resp.text}")
            return Response(
                content=resp.text,
                status_code=resp.status_code,
                media_type="application/json",
            )

        resp_json = resp.json()
        return JSONResponse(content=resp_json)


async def stream_proxy(url: str, headers: Dict[str, str], body: Dict[str, Any]) -> AsyncGenerator[bytes, None]:
    """Streams Server-Sent Events (SSE) chunks from Kaggle Model Proxy back to client."""
    try:
        with requests.post(url, headers=headers, json=body, stream=True, timeout=120) as r:
            if r.status_code != 200:
                err_text = r.text
                logger.error(f"Streaming error from proxy: {r.status_code} - {err_text}")
                yield f"data: {json.dumps({'error': err_text})}\n\n".encode("utf-8")
                yield b"data: [DONE]\n\n"
                return

            for chunk in r.iter_lines():
                if chunk:
                    yield chunk + b"\n\n"
    except Exception as e:
        logger.error(f"Stream exception: {e}")
        yield f"data: {json.dumps({'error': str(e)})}\n\n".encode("utf-8")
        yield b"data: [DONE]\n\n"


class CloudflareTunnel:
    """Manages the background cloudflared tunnel process."""

    def __init__(self, port: int):
        self.port = port
        self.proc: Optional[subprocess.Popen] = None
        self.public_url: Optional[str] = None
        self._stop_event = threading.Event()

    def start(self, timeout: int = 30) -> Optional[str]:
        cmd = ["cloudflared", "tunnel", "--url", f"http://127.0.0.1:{self.port}"]
        logger.info(f"Starting cloudflared tunnel for port {self.port}...")

        try:
            self.proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except FileNotFoundError:
            logger.error("cloudflared executable was not found on PATH.")
            return None

        # Cloudflared outputs tunnel URL to stderr
        start_time = time.time()
        url_pattern = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")

        def monitor_stream(pipe):
            for line in pipe:
                if self._stop_event.is_set():
                    break
                match = url_pattern.search(line)
                if match and not self.public_url:
                    self.public_url = match.group(0)
                    logger.info(f"Cloudflare Tunnel URL established: {self.public_url}")

        t_err = threading.Thread(target=monitor_stream, args=(self.proc.stderr,), daemon=True)
        t_out = threading.Thread(target=monitor_stream, args=(self.proc.stdout,), daemon=True)
        t_err.start()
        t_out.start()

        while time.time() - start_time < timeout:
            if self.public_url:
                return self.public_url
            if self.proc.poll() is not None:
                logger.error(f"cloudflared exited unexpectedly with code {self.proc.returncode}")
                return None
            time.sleep(0.5)

        logger.warning(f"cloudflared tunnel URL not detected within {timeout}s")
        return None

    def stop(self):
        self._stop_event.set()
        if self.proc:
            logger.info("Stopping cloudflared tunnel...")
            try:
                self.proc.terminate()
                self.proc.wait(timeout=3)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None


def print_banner(local_url: str, tunnel_url: Optional[str]):
    print("\n" + "=" * 76)
    print(" 🚀 KAGGLE AI MODELS (DAILY $10 / MONTHLY $100) GATEWAY ONLINE!")
    print("=" * 76)
    print(f" 📍 Yerel Endpoint        : {local_url}")
    if tunnel_url:
        print(f" 🌐 Cloudflare Public URL : {tunnel_url}")
        print(f" 🔗 OpenAI Base URL       : {tunnel_url}/v1")
    else:
        print(" ⚠️ Cloudflare tüneli başlatılamadı veya devre dışı bırakıldı.")
    print("-" * 76)
    print(" 🤖 Kullanılabilir Popüler Modeller:")
    print("    - google/gemini-3-flash-preview   (Kısa ad: gemini-3-flash, gemini)")
    print("    - anthropic/claude-sonnet-5@default (Kısa ad: claude-sonnet, claude)")
    print("    - deepseek-ai/deepseek-r1-0528     (Kısa ad: deepseek-r1, r1)")
    print("    - google/gemini-3.6-flash          (Kısa ad: gemini-3.6-flash)")
    print("    - qwen/qwen3-next-80b-a3b-instruct (Kısa ad: qwen)")
    print("    - openai/gpt-5.4-nano-2026-03-17   (Kısa ad: gpt-nano)")
    print("    - openai/gpt-oss-120b              (Kısa ad: gpt-oss-120b)")
    print("-" * 76)
    print(" 📊 Canlı Kota Sorgulama:")
    target_base = tunnel_url or local_url
    print(f"    curl {target_base}/v1/quota")
    print("-" * 76)
    print(" 💻 Örnek cURL Çağrısı:")
    print(f"    curl {target_base}/v1/chat/completions \\")
    print("      -H \"Content-Type: application/json\" \\")
    print("      -d '{\"model\": \"gemini\", \"messages\": [{\"role\": \"user\", \"content\": \"Merhaba!\"}]}'")
    print("-" * 76)
    print(" 🐍 Python (openai SDK) Kullanımı:")
    print("    import openai")
    print(f"    client = openai.OpenAI(base_url=\"{target_base}/v1\", api_key=\"dummy\")")
    print("    res = client.chat.completions.create(model=\"gemini\", messages=[{\"role\":\"user\",\"content\":\"Selam!\"}])")
    print("    print(res.choices[0].message.content)")
    print("=" * 76 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Kaggle AI Models Gateway with Cloudflare Tunnel")
    parser.add_argument("--host", default="127.0.0.1", help="Host interface (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port to listen on (default: 8000)")
    parser.add_argument("--no-tunnel", action="store_true", help="Do not start cloudflared tunnel")
    args = parser.parse_args()

    # Pre-fetch token and quota to verify connectivity before starting
    try:
        token_mgr.get_token_and_base_url()
        quotas = token_mgr.get_quotas()
        logger.info(f"Initial quota check successful: {json.dumps(quotas.get('quotaBalances', quotas))}")
    except Exception as e:
        logger.error(f"Failed initial Kaggle check: {e}")
        sys.exit(1)

    tunnel = None
    tunnel_url = None
    if not args.no_tunnel:
        tunnel = CloudflareTunnel(args.port)
        tunnel_url = tunnel.start()

    local_url = f"http://{args.host}:{args.port}"
    print_banner(local_url, tunnel_url)

    config = uvicorn.Config(app=app, host=args.host, port=args.port, log_level="warning")
    server = uvicorn.Server(config)

    try:
        server.run()
    finally:
        if tunnel:
            tunnel.stop()


if __name__ == "__main__":
    main()
