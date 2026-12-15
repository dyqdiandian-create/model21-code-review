#!/usr/bin/env python3
"""Single-file runner. OpenAI-compatible endpoint via env vars; key never stored in repo.
Model output is passed through repair_json() so fenced/trailing-comma JSON still parses.
Use --raw to print the model output unchanged."""
import json, os, re, sys, urllib.request
SYSTEM = open(os.path.join(os.path.dirname(__file__), "system_prompt.txt"), encoding="utf-8").read()

def repair_json(text):
    """Best-effort repair: strip code fences/prose, drop trailing commas, then parse."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    s, e = t.find("{"), t.rfind("}")
    if s >= 0 and e > s:
        t = t[s:e + 1]
    t = re.sub(r",\s*([}\]])", r"\1", t)
    return json.loads(t)

def main():
    args = [a for a in sys.argv[1:] if a != "--raw"]
    if not args:
        print(__doc__); return
    base = os.environ.get("MODEL_API_BASE", "https://api.openai.com/v1")
    model = os.environ.get("MODEL_NAME", "gpt-4o-mini")
    key = os.environ.get("MODEL_API_KEY", "")
    body = json.dumps({"model": model, "messages": [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": " ".join(args)}]}).encode()
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=120) as r:
        content = json.load(r)["choices"][0]["message"]["content"]
    if "--raw" in sys.argv:
        print(content)
    else:
        print(json.dumps(repair_json(content), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
