"""
tools/kaggle_model_client.py — Kaggle GPU Tünel İstemcisi ve Sağlık Testi
"""
import argparse
import json
import time
import requests

NTFY_CHANNEL = "reinmann_muhafz_t4"


def wait_for_tunnel_url(channel: str = NTFY_CHANNEL, timeout: int = 300) -> str:
    """ntfy.sh kanalından Cloudflare tünel URL'sini bekler."""
    print(f"📡 Kaggle GPU tünel URL'si bekleniyor (Kanal: https://ntfy.sh/{channel})...")
    start = time.time()
    url = None

    while time.time() - start < timeout:
        try:
            # En son yayınlanan mesajı raw formatta oku
            resp = requests.get(f"https://ntfy.sh/{channel}/raw", timeout=10)
            if resp.status_code == 200 and "trycloudflare.com" in resp.text:
                # Son satırdaki URL'yi al
                lines = [l.strip() for l in resp.text.strip().splitlines() if "trycloudflare.com" in l]
                if lines:
                    url = lines[-1]
                    break
        except Exception as e:
            pass
        time.sleep(3)

    if not url:
        raise TimeoutError(f"Tunel URL'si {timeout} saniye icinde alinamadi!")

    print(f"[TUNNEL] Tunel URL'si alindi: {url}")
    return url


def test_health(tunnel_url: str):
    print(f"\n[HEALTH] Saglik kontrolu yapiliyor: {tunnel_url}/health ...")
    resp = requests.get(f"{tunnel_url}/health", timeout=20)
    print("Yanit:", resp.json())
    return resp.json()


def send_chat_completion(tunnel_url: str, prompt: str, temperature: float = 0.2, max_tokens: int = 512):
    print(f"\n[REQUEST] Istek gonderiliyor (Kaggle Qwen2.5-Math-7B-Instruct)...")
    print(f"Istem: {prompt}\n")

    payload = {
        "model": "Qwen/Qwen2.5-Math-7B-Instruct",
        "messages": [
            {"role": "system", "content": "You are a professional mathematician."},
            {"role": "user", "content": prompt}
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    start = time.time()
    resp = requests.post(f"{tunnel_url}/v1/chat/completions", json=payload, timeout=90)
    elapsed = time.time() - start

    if resp.status_code == 200:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        tokens = data.get("usage", {}).get("completion_tokens", 0)
        tok_s = (tokens / elapsed) if elapsed > 0 else 0
        print(f"[SUCCESS] Basarili yanit ({elapsed:.2f} sn, {tokens} token, {tok_s:.2f} tok/s):")
        print("----------------------------------------------------------------------")
        print(content)
        print("----------------------------------------------------------------------")
        return content
    else:
        print(f"[ERROR] Hata ({resp.status_code}):", resp.text)
        return None


def main():
    parser = argparse.ArgumentParser(description="Kaggle Model Client")
    parser.add_argument("--url", help="Doğrudan Cloudflare tünel URL'si", default=None)
    parser.add_argument("--wait", action="store_true", help="ntfy.sh kanalından bekle")
    parser.add_argument("--prompt", help="Gönderilecek matematik sorusu",
                        default="Riemann zeta fonksiyonunun xi(s) formundaki simetri denklemini yaz ve açıkla.")
    args = parser.parse_args()

    url = args.url
    if not url or args.wait:
        url = wait_for_tunnel_url()

    test_health(url)
    send_chat_completion(url, args.prompt)


if __name__ == "__main__":
    main()
