#!/usr/bin/env python3
"""Narration audio for the judge videos: one WAV per segment of scripts/video/narration.json.

    .venv-video/bin/python scripts/video/tts.py --provider doubao   # 豆包语音合成（火山引擎 doubao-seed-tts-3.0）
    .venv-video/bin/python scripts/video/tts.py --provider doubao --probe 你好   # 1 次短句探测
    .venv-video/bin/python scripts/video/tts.py --provider say      # macOS 本机中文语音（免费，初版用）

Doubao settings come only from the process environment or the git-ignored .env; the key is never printed:
  DOUBAO_TTS_API_KEY (sent as X-Api-Key)   DOUBAO_TTS_MODEL  default doubao-seed-tts-3.0
  DOUBAO_TTS_VOICE   default multi_female_kefunvsheng_v3_uranus_bigtts   DOUBAO_TTS_SPEED  default 1.0
Output: var/video/audio/<provider>/<video>/<segment>.wav + manifest.json (durations drive the screen recording).
Segments are cached by text + model + voice + speed, so re-running (or re-recording) never pays twice for the same audio.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NARRATION = ROOT / "scripts/video/narration.json"
OUT = ROOT / "var/video/audio"
CACHE = ROOT / "var/video/tts-cache"


def ffmpeg() -> str:
    import imageio_ffmpeg  # installed in .venv-video (see scripts/video/requirements.txt)
    return imageio_ffmpeg.get_ffmpeg_exe()


def env(name: str, default: str = "") -> str:
    if os.environ.get(name):
        return os.environ[name]
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text("utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip() or default
    return default


def spoken(text: str) -> str:
    """Read paths and code names naturally; captions keep the original text."""
    t = text.replace("/api/v1", " api v1 ").replace("scripts/sp", "scripts sp").replace(".ts", " 点 ts").replace(".py", " 点 py")
    t = t.replace("/", " ")
    return re.sub(r"\s+", " ", t).strip()


def to_wav(src: Path, dst: Path) -> None:
    subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "24000", "-sample_fmt", "s16", str(dst)], check=True)


def duration(wav_path: Path) -> float:
    with wave.open(str(wav_path)) as w:
        return w.getnframes() / float(w.getframerate())


class SayTTS:
    name = "say"

    def __init__(self) -> None:
        self.voice = os.environ.get("SAY_VOICE", "Tingting")
        self.rate = os.environ.get("SAY_RATE", "200")

    def key(self) -> str:
        return f"say:{self.voice}:{self.rate}"

    def label(self) -> str:
        return f"macOS say · {self.voice} · {self.rate} 字/分"

    def synth(self, text: str, dst: Path) -> None:
        aiff = dst.with_suffix(".aiff")
        subprocess.run(["say", "-v", self.voice, "-r", self.rate, "-o", str(aiff), text], check=True)
        to_wav(aiff, dst)
        aiff.unlink()


class DoubaoTTS:
    """豆包语音合成（火山引擎 voice.cn-beijing，doubao-seed-tts-3.0，流式 JSONL）。错误按 HTTP 状态与 event=error 原样报告，不重试。"""
    name = "doubao"
    URL = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice}/streaming"

    def __init__(self) -> None:
        self.api_key = env("DOUBAO_TTS_API_KEY")
        self.model = env("DOUBAO_TTS_MODEL", "doubao-seed-tts-3.0")
        self.voice = env("DOUBAO_TTS_VOICE", "multi_female_kefunvsheng_v3_uranus_bigtts")
        self.speed = float(env("DOUBAO_TTS_SPEED", "1.0"))
        if not self.api_key:
            sys.exit("豆包语音未配置：需要 DOUBAO_TTS_API_KEY（写在被 git 忽略的 .env，不要贴到聊天或提交）")

    def key(self) -> str:
        return f"{self.model}:{self.voice}:{self.speed:g}"

    def label(self) -> str:
        return f"{self.model} · {self.voice} · 语速 {self.speed:g}"

    def scrub(self, s: str) -> str:
        return s.replace(self.api_key, "***")

    def synth(self, text: str, dst: Path) -> None:
        headers = {"Content-Type": "application/json", "X-Api-Key": self.api_key, "X-Request-Id": str(uuid.uuid4())}
        body = {"text": text, "model_id": self.model, "output_format": {"format": "mp3", "sample_rate": 24000}, "enable_inline_tag": False}
        if self.speed != 1.0:
            body["voice_settings"] = {"speed": self.speed}
        req = urllib.request.Request(self.URL.format(voice=self.voice), data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            sys.exit(f"豆包语音 HTTP {e.code}：{self.scrub(e.read().decode('utf-8', 'replace'))[:300]}")
        audio, final, err = b"", False, None
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                line = line[5:].strip()
            if not line:
                continue
            try:
                j = json.loads(line)
            except ValueError:
                continue
            ev = j.get("event")
            if ev == "audio" and j.get("audio"):
                audio += base64.b64decode(j["audio"])
            elif ev == "final":
                final = True
            elif ev == "error":
                err = j.get("error") or {}
        if err is not None or not audio:
            e = err or {}
            sys.exit(f"豆包语音未返回音频（type={e.get('type')} code={e.get('code')} message={self.scrub(str(e.get('message')))} request_id={e.get('request_id')}，final={final}）")
        mp3 = dst.with_suffix(".mp3")
        mp3.write_bytes(audio)
        to_wav(mp3, dst)
        mp3.unlink()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["doubao", "say"], required=True)
    ap.add_argument("--only", help="comma-separated video ids, e.g. 00,03")
    ap.add_argument("--probe", help="synthesise just this short text once (to check the account) and report its duration")
    a = ap.parse_args()
    tts = DoubaoTTS() if a.provider == "doubao" else SayTTS()
    if a.probe:
        OUT.mkdir(parents=True, exist_ok=True)
        dst = OUT / f"probe-{tts.name}.wav"
        tts.synth(a.probe, dst)
        print(f"探测成功：{len(a.probe)} 字 → {duration(dst):.2f} s（{tts.label()}）；本次调用 1 次")
        return 0
    data = json.loads(NARRATION.read_text("utf-8"))
    only = set(a.only.split(",")) if a.only else None
    out_dir = OUT / tts.name
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {"provider": tts.name, "voice": tts.key(), "videos": {}}
    manifest.update(provider=tts.name, voice=tts.key(), voiceLabel=tts.label())
    CACHE.mkdir(parents=True, exist_ok=True)
    chars = calls = 0
    for v in data["videos"]:
        if only and v["id"] not in only:
            continue
        segs = {}
        for key, text in v["segments"]:
            speech = spoken(text)
            h = hashlib.sha256(f"{tts.key()}|{speech}".encode("utf-8")).hexdigest()[:20]
            cached = CACHE / f"{tts.name}-{h}.wav"
            if not cached.exists():
                tts.synth(speech, cached)
                calls += 1
                chars += len(speech)
            dst = out_dir / v["id"] / f"{key}.wav"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(cached.read_bytes())
            segs[key] = {"file": str(dst.relative_to(ROOT)), "dur": round(duration(dst), 3), "text": text}
        manifest["videos"][v["id"]] = segs
        print(f"{v['id']} {v['file']}: {len(segs)} 段，{sum(s['dur'] for s in segs.values()):.1f} s")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
    usage = manifest.setdefault("usage", {"calls": 0, "chars": 0})
    usage["calls"] += calls
    usage["chars"] += chars
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
    print(f"新合成 {calls} 段，{chars} 字（{tts.label()}）；累计 {usage['calls']} 次 / {usage['chars']} 字 → {manifest_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
