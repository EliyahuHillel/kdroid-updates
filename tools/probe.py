#!/usr/bin/env python3
"""
One-off check: which addresses Waze uses for its voice, to see whether the filter's Waze ad blocking (subdomains
ads*, social, wig*, dexter, sdk) hits one of them. Writes apps/_probe.json; publishes nothing.
"""
import io, json, os, re, time, zipfile, importlib.util
spec = importlib.util.spec_from_file_location("m", os.path.join(os.path.dirname(__file__), "mirror.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
PKG = "com.waze"
HOST = re.compile(rb"[A-Za-z0-9*_.-]{1,60}\.waze\.(?:com|co\.il)[A-Za-z0-9_/.?=&%:{}$-]{0,80}")
VOICE = re.compile(rb"[\x20-\x7e]{0,60}(?:tts|voice_?prompt|prompts?/|TextToSpeech|texttospeech)[\x20-\x7e]{0,80}", re.I)
OTHER = re.compile(rb"https?://[A-Za-z0-9.-]+\.[a-z]{2,}[\x21-\x7e]{0,80}")


WORDS = re.compile(rb"dexter|(?<![A-Za-z])wig(?![A-Za-z])|tts_?gateway|ttsgw|VoiceServer|voice_server|gateway", re.I)
STR = re.compile(rb"[\x20-\x7e]{4,300}")


def near(data, where, out):
    """the strings around each mention (what the address is used for)"""
    if not re.search(rb"dexter|ttsgw|tts_?gateway|VoiceServer|(?<![A-Za-z])wig(?![A-Za-z])", data, re.I): return
    st = [x.decode("ascii", "ignore") for x in STR.findall(data)]
    for i, t in enumerate(st):
        if re.search(r"dexter|ttsgw|tts_?gateway|VoiceServer|voice_server|(?<![A-Za-z])wig(?![A-Za-z])", t, re.I) and len(out["near"]) < 120:
            out["near"].append({"in": where, "s": [x[:200] for x in st[max(0, i - 4):i + 5]]})


def scan(data, where, out):
    near(data, where, out)
    for tag, d in (("", data), ("u16", data.replace(b"\x00", b"") if where.endswith((".arsc", ".xml")) else b"")):
        for h in HOST.findall(d): out["waze"].setdefault(h.decode("ascii", "ignore"), where)
        for h in OTHER.findall(d):
            s = h.decode("ascii", "ignore")
            if re.search("tts|voice|speech|prompt", s, re.I): out["voice_urls"].setdefault(s, where)
        if len(out["voice"]) < 900:
            for h in VOICE.findall(d): out["voice"].setdefault(h.decode("ascii", "ignore").strip(), where)


def walk(z, prefix, out):
    for n in z.namelist():
        if n.endswith("/"): continue
        b = z.read(n)
        if b[:2] == b"PK" and n.endswith((".apk", ".zip", ".jar")): walk(zipfile.ZipFile(io.BytesIO(b)), prefix + n + "!", out); continue
        if re.search(r"\.(png|webp|jpg|mp3|ogg|ttf|otf|wav|bin)$", n): continue
        scan(b, prefix + n, out)


out = {"checkedAt": time.time(), "pkg": PKG, "waze": {}, "voice_urls": {}, "voice": {}, "near": []}
for kind in ("XAPK", "APK"):
    try:
        data = m.get(f"https://d.apkpure.com/b/{kind}/{PKG}?version=latest", binary=True)
        if data[:2] == b"PK":
            out["kind"] = kind; out["size"] = len(data); walk(zipfile.ZipFile(io.BytesIO(data)), "", out); break
    except Exception as e:
        out["err"] = str(e)[:200]
os.makedirs("apps", exist_ok=True)
json.dump(out, open("apps/_probe.json", "w"), ensure_ascii=False, indent=1)
print({k: len(v) for k, v in out.items() if isinstance(v, dict)}, out.get("err"))
