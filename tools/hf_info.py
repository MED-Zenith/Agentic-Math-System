import json
import subprocess
import sys

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"


def curl(url: str) -> str:
    return subprocess.run(
        ["curl.exe", "-sL", "--max-time", "90", url],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout


print("=" * 70)
print("HF modeli:", REPO)
print("=" * 70)

raw = curl(f"https://huggingface.co/api/models/{REPO}?blobs=true")
try:
    d = json.loads(raw)
except json.JSONDecodeError:
    print("API CEVABI PARSE EDILEMEDI (ilk 300):")
    print(raw[:300])
    sys.exit(1)

if "error" in d:
    print("HATA:", d["error"])
    sys.exit(1)

print("model_type   :", d.get("modelType"))
print("pipeline     :", d.get("pipeline_tag"))
print("library      :", d.get("library_name"))
print("gated        :", d.get("gated"))
print("downloads    :", d.get("downloads"))
print("lastModified :", d.get("lastModified"))
print("-" * 70)
print(f"{'dosya':<48}{'MB':>10}")
print("-" * 70)

total = 0
files = []
for f in d.get("siblings", []):
    name = f["rfilename"]
    size = f.get("size") or 0
    files.append((name, size))
    total += size
    print(f"{name:<48}{size / 1048576:>10.1f}")

print("-" * 70)
print(f"{'TOPLAM':<48}{total / 1073741824:>9.2f} GB")
print()
print("base_model:", d.get("cardData", {}).get("base_model"))
print("license   :", d.get("cardData", {}).get("license"))
print("tags      :", d.get("tags", [])[:8])
