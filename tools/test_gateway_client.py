"""
tools/test_gateway_client.py — Simple test client for Kaggle AI Gateway
"""
import argparse
import openai


def test_gateway(base_url: str, model: str = "gemini", prompt: str = "Turkce kisa bir siir yaz."):
    client = openai.OpenAI(base_url=f"{base_url.rstrip('/')}/v1", api_key="dummy")

    print(f"📡 Baglanti kuruluyor: {base_url}/v1")
    print(f"🤖 Model: {model}")
    print(f"📝 Prompt: {prompt}\n")

    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=250,
        stream=True,
    )

    print("--- Model Cevabi (Streaming) ---")
    for chunk in response:
        if chunk.choices and chunk.choices[0].delta.content:
            print(chunk.choices[0].delta.content, end="", flush=True)
    print("\n--------------------------------")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Gateway URL (local or cloudflare)")
    parser.add_argument("--model", default="gemini", help="Model name or alias")
    parser.add_argument("--prompt", default="1 cumle ile kuantum fiziğini açıkla.", help="Prompt")
    args = parser.parse_args()

    test_gateway(args.url, args.model, args.prompt)
