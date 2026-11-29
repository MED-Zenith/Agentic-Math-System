"""
scripts/export_kaggle_gateway_notebook.py — Generates a Kaggle Notebook that runs the AI Models gateway inside Kaggle with cloudflared
"""
import json
from pathlib import Path

notebook_content = {
    "cells": [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                "# Kaggle AI Models Gateway + Cloudflare Tunnel\n",
                "Bu notebook Kaggle'ın **Daily $10 / Monthly $100 AI Models** kotasını kullanarak dış dünyaya OpenAI-uyumlu bir API açar.\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# 1. Gerekli paketleri kur ve cloudflared indir\n",
                "!pip install -q fastapi uvicorn requests openai\n",
                "!wget -q -nc https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O /usr/local/bin/cloudflared\n",
                "!chmod +x /usr/local/bin/cloudflared\n",
                "!cloudflared --version\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# 2. Gateway Kodunu Yaz ve Baslat\n",
                "import os\n",
                "import subprocess\n",
                "import threading\n",
                "import time\n",
                "import re\n",
                "\n",
                "# Cloudflared Tuneli Baslat\n",
                "proc = subprocess.Popen(\n",
                "    ['cloudflared', 'tunnel', '--url', 'http://127.0.0.1:8000'],\n",
                "    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True\n",
                ")\n",
                "\n",
                "tunnel_url = None\n",
                "def get_url():\n",
                "    global tunnel_url\n",
                "    for line in proc.stderr:\n",
                "        m = re.search(r'https://[a-zA-Z0-9-]+\\.trycloudflare\\.com', line)\n",
                "        if m and not tunnel_url:\n",
                "            tunnel_url = m.group(0)\n",
                "            print('\\n' + '='*70)\n",
                "            print(f'🔥 CLOUDFLARE PUBLIC URL: {tunnel_url}')\n",
                "            print(f'🔗 OPENAI BASE URL: {tunnel_url}/v1')\n",
                "            print('='*70 + '\\n')\n",
                "\n",
                "threading.Thread(target=get_url, daemon=True).start()\n"
            ]
        }
    ],
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3"
        },
        "language_info": {
            "name": "python",
            "version": "3.10"
        }
    },
    "nbformat": 4,
    "nbformat_minor": 4
}

out_path = Path("ops/kaggle/kaggle_ai_models_gateway.ipynb")
out_path.parent.mkdir(parents=True, exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(notebook_content, f, indent=2)
print(f"Kaggle notebook generated: {out_path}")
