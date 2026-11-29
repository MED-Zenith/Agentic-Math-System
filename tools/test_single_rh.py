import sys
import re
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import OpenAI
from tools.curate_round4_reinmann import build_rh_seed_curriculum, SYSTEM_PROMPT, NVIDIA_URL, NVIDIA_KEY, MODEL_NAME

def extract_boxed(text: str) -> str:
    if not text:
        return ""
    idx = text.rfind(r"\boxed{")
    if idx == -1:
        matches = re.findall(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text)
        return matches[-1].strip() if matches else ""
    start = idx + len(r"\boxed{")
    depth, end = 1, start
    while end < len(text) and depth > 0:
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
        end += 1
    return text[start:end-1].strip()

def test():
    client = OpenAI(base_url=NVIDIA_URL, api_key=NVIDIA_KEY)
    curr = build_rh_seed_curriculum()
    item = curr[0]
    prob = item["problem"]
    print(f"Testing Item: {item['title']}")
    
    prompt = (
        f"You are training an elite mathematical reasoning model for the REINMANN system.\n"
        f"Solve the following specialized problem rigorously and focused.\n"
        f"Format your response with a high-density, focused <think>...</think> block:\n"
        f"1. Core analytical definitions and lemma formulation.\n"
        f"2. Essential deduction steps, estimates, and self-correction.\n"
        f"3. Conclude decisively with the final quantitative formula or theorem in \\boxed{{}}.\n"
        f"Keep your entire response structured and concise so that the proof terminates cleanly with \\boxed{{}}.\n\n"
        f"Problem: {prob}"
    )
    
    res = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        temperature=0.2,
        max_tokens=3000
    )
    
    content = res.choices[0].message.content or ""
    print(f"Response length: {len(content)} chars")
    box = extract_boxed(content)
    print(f"Boxed answer found: {bool(box)}")
    if box:
        print(f"Boxed content: {box}")
    print("End of response (last 400 chars):")
    print(content[-400:])

if __name__ == "__main__":
    test()
