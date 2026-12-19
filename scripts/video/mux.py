#!/usr/bin/env python3
"""Turn a screen recording (var/video/raw/<id>) plus segment narration into the final judge video.

    .venv-video/bin/python scripts/video/mux.py [--voice say|doubao] 00 01 ...   (no ids = every recorded video)

--voice re-dubs an existing recording with another narration (e.g. after enabling Doubao TTS) without recording
again: segments whose new narration is longer hold their last frame; shorter ones leave a short pause.

For each narration segment the recorded screen and the spoken audio start together. If the narration is longer
than what was recorded, the last frame of that segment is held; long real waits that the recorder marked
(e.g. image generation) are shown fast-forwarded with an on-screen label giving the real elapsed time.
Captions are burned into a 70 px band under the 1600×830 recording (1600×900, H.264 + AAC) and also written as SRT.
Output: evidence/video/<file>.mp4 / .srt, plus evidence/video/index.json (durations, sizes, SHA-256).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "var/video/raw"
OUT = ROOT / "evidence/video"
NARR = json.loads((ROOT / "scripts/video/narration.json").read_text("utf-8"))
FPS = 25
BAND = 70
FONT_DIR = "/System/Library/Fonts"
FONT = "Hiragino Sans GB"
FONT_FILE = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FF_MIN, FF_TARGET = 10.0, 7.0  # waits longer than FF_MIN seconds are compressed to about FF_TARGET seconds
TAIL = 0.45                     # silence kept after each narration segment


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def run(args: list[str]) -> None:
    subprocess.run([ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def probe_dur(p: Path) -> float:
    out = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def chunks(text: str, limit: int = 33) -> list[str]:
    parts = [p for p in re.split(r"(?<=[。！？；])", text) if p.strip()]
    out: list[str] = []
    for p in parts:
        p = p.strip()
        while len(p) > limit:
            cut = max((m.end() for m in re.finditer(r"[，、：,]", p[: limit + 1]) if m.end() >= limit * 0.45), default=limit)
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return [re.sub(r"[，、；：,]$", "", c) for c in out]


def ts_srt(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def ts_ass(t: float) -> str:
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_escape(s: str) -> str:
    return s.replace("\\", "＼").replace("{", "（").replace("}", "）")


def build(vid: str, voice: str | None = None) -> dict:
    meta = next(v for v in NARR["videos"] if v["id"] == vid)
    texts = dict(meta["segments"])
    tl = json.loads((RAW / vid / "timeline.json").read_text("utf-8"))
    provider = voice or tl["provider"]
    amani = json.loads((ROOT / f"var/video/audio/{provider}/manifest.json").read_text("utf-8"))
    audio = amani["videos"][vid]
    voice_label = amani.get("voiceLabel") or amani.get("voice") or provider
    tag = "AI 合成旁白\\N豆包 " + amani["voice"].split(":")[0] if provider == "doubao" else "合成旁白\\NmacOS 本机语音"
    W, H = tl["viewport"]["width"], tl["viewport"]["height"]
    segs, frames = tl["segments"], tl["frames"]
    work = ROOT / f"var/video/work/{vid}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    t0, t_end = segs[0]["start"], segs[-1]["end"]

    # 1) frames → constant-rate source clip starting at the first segment
    lst = []
    idx = max([i for i, f in enumerate(frames) if f["t"] <= t0] or [0])
    use = frames[idx:]
    for i, f in enumerate(use):
        a = max(f["t"], t0)
        b = use[i + 1]["t"] if i + 1 < len(use) else t_end
        if b <= a:
            continue
        lst.append(f"file '{RAW / vid / f['f']}'\nduration {b - a:.4f}")
    lst.append(f"file '{RAW / vid / use[-1]['f']}'")
    (work / "frames.txt").write_text("\n".join(lst) + "\n", "utf-8")
    src = work / "src.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(work / "frames.txt"), "-vf", f"scale={W}:{H}:flags=lanczos:out_range=tv,format=yuv420p",
         "-fps_mode", "cfr", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "14", str(src)])

    # 2) per-segment pieces: normal / fast-forward / held last frame
    pieces: list[Path] = []
    placed: list[tuple[str, float, float]] = []  # (segment key, output start, audio duration)
    t_out = 0.0
    for i, s in enumerate(segs):
        a = s["start"] - t0
        b = (segs[i + 1]["start"] if i + 1 < len(segs) else s["end"]) - t0
        ranges: list[tuple[float, float, float]] = []  # (start, end, speed)
        ff = s.get("ff")
        if ff and ff[1] - ff[0] > FF_MIN:
            fa, fb = max(ff[0] - t0, a), min(ff[1] - t0, b)
            k = max(1.0, (fb - fa) / FF_TARGET)
            if fa > a:
                ranges.append((a, fa, 1.0))
            ranges.append((fa, fb, k))
            if b > fb:
                ranges.append((fb, b, 1.0))
        else:
            ranges.append((a, b, 1.0))
        vlen = sum((e - st) / k for st, e, k in ranges)
        adur = audio[s["key"]]["dur"]
        hold = max(0.0, adur + TAIL - vlen)
        for j, (st, e, k) in enumerate(ranges):
            p = work / f"p{i:02d}{j}.mp4"
            vf = []
            if k > 1.0:
                real = int(round(e - st))
                vf += [f"setpts=PTS/{k:.4f}", f"fps={FPS}",
                       f"drawtext=fontfile='{FONT_FILE}':text='快进 ×{k:.0f} · 实际用时 {real} 秒':x=w-tw-28:y=24:fontsize=26:fontcolor=white:box=1:boxcolor=0xe8632b@0.92:boxborderw=12"]
            if j == len(ranges) - 1 and hold > 0:
                vf.append(f"tpad=stop_mode=clone:stop_duration={hold:.3f}")
            args = ["-ss", f"{st:.3f}", "-t", f"{e - st:.3f}", "-i", str(src)]
            if vf:
                args += ["-vf", ",".join(vf)]
            run(args + ["-an", "-fps_mode", "cfr", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-pix_fmt", "yuv420p", str(p)])
            pieces.append(p)
        seg_len = vlen + hold
        placed.append((s["key"], t_out, adur))
        t_out += seg_len
    (work / "pieces.txt").write_text("".join(f"file '{p}'\n" for p in pieces), "utf-8")
    joined = work / "joined.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(work / "pieces.txt"), "-c", "copy", str(joined)])
    total = probe_dur(joined)

    # 3) narration track: each segment's audio at its segment's output start
    rate = 24000
    buf = bytearray(int((total + 1) * rate) * 2)
    for key, start, _ in placed:
        with wave.open(str(ROOT / audio[key]["file"])) as w:
            assert w.getframerate() == rate and w.getnchannels() == 1 and w.getsampwidth() == 2
            data = w.readframes(w.getnframes())
        off = int(start * rate) * 2
        buf[off: off + len(data)] = data
    voice = work / "voice.wav"
    with wave.open(str(voice), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(bytes(buf[: int(total * rate) * 2]))

    # 4) captions (proportional to characters within each segment's narration)
    srt, ass_ev, n = [], [], 1
    label = meta["label"]
    for key, start, adur in placed:
        cs = chunks(texts[key])
        tot = sum(len(c) for c in cs) or 1
        t = start
        for c in cs:
            d = adur * len(c) / tot
            srt.append(f"{n}\n{ts_srt(t)} --> {ts_srt(t + d)}\n{c}\n")
            ass_ev.append(f"Dialogue: 0,{ts_ass(t)},{ts_ass(t + d)},Cap,,0,0,0,,{{\\an5\\pos({W // 2},{H + BAND // 2})}}{ass_escape(c)}")
            n += 1
            t += d
    ass_ev.append(f"Dialogue: 1,{ts_ass(0)},{ts_ass(total)},Lbl,,0,0,0,,{{\\an4\\pos(22,{H + BAND // 2})}}{ass_escape(label)}")
    ass_ev.append(f"Dialogue: 1,{ts_ass(0)},{ts_ass(total)},Tag,,0,0,0,,{{\\an6\\pos({W - 20},{H + BAND // 2})}}{tag}")
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H + BAND}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{FONT},30,&H00F3FAFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Tag,{FONT},15,&H00A9B8C6,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,6,0,0,0,1
Style: Lbl,{FONT},20,&H002B63E8,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ass_ev) + "\n"
    (work / "cap.ass").write_text(ass, "utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"{meta['file']}.mp4"
    (OUT / f"{meta['file']}.srt").write_text("\n".join(srt), "utf-8")

    # 5) final: band + captions + AAC
    vf = f"pad={W}:{H + BAND}:0:0:color=0x2a221c,subtitles='{work / 'cap.ass'}':fontsdir='{FONT_DIR}'"
    run(["-i", str(joined), "-i", str(voice), "-vf", vf, "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
         "-color_range", "tv", "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-movflags", "+faststart", "-shortest", str(out)])
    dur = probe_dur(out)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    shutil.rmtree(work / "frames.txt", ignore_errors=True)
    print(f"{vid} → {out.relative_to(ROOT)}  {dur:.1f} s  {out.stat().st_size / 1e6:.1f} MB")
    return {"id": vid, "file": out.name, "srt": f"{meta['file']}.srt", "label": label, "durationS": round(dur, 1),
            "bytes": out.stat().st_size, "sha256": digest, "voice": provider, "voiceDetail": voice_label, "recordedAt": tl.get("recordedAt"), "notes": tl.get("notes", {})}


def main() -> int:
    args = sys.argv[1:]
    voice = None
    if args[:1] == ["--voice"]:
        voice, args = args[1], args[2:]
    ids = args or sorted(p.name for p in RAW.iterdir() if (p / "timeline.json").exists())
    idx_path = OUT / "index.json"
    index = json.loads(idx_path.read_text("utf-8")) if idx_path.exists() else {}
    for vid in ids:
        index[vid] = build(vid, voice)
    OUT.mkdir(parents=True, exist_ok=True)
    idx_path.write_text(json.dumps(dict(sorted(index.items())), ensure_ascii=False, indent=1), "utf-8")
    write_readme(dict(sorted(index.items())))
    return 0


def write_readme(index: dict) -> None:
    voices = {"say": "合成语音 · macOS 本机", "doubao": "AI 合成语音 · 豆包"}
    rows = []
    for v in index.values():
        verdicts = "，".join(f"{k.replace('verdict-', '')} {x}" for k, x in v.get("notes", {}).items() if k.startswith("verdict-")) or "—"
        m, s = divmod(int(round(v["durationS"])), 60)
        rows.append(f"| {v['label']} | `{v['file']}` | {m}:{s:02d} | {v['bytes'] / 1e6:.1f} MB | {voices.get(v['voice'], v['voice'])}（{v.get('voiceDetail', '')}） | {verdicts} | `{v['sha256'][:16]}…` |")
    (OUT / "README.md").write_text(
        "# 评委演示视频（本机实机录屏）\n\n"
        "由 `scripts/sp video` 生成（做法见 [scripts/video/README.md](../../scripts/video/README.md)）。mp4 不入库，本目录只保留字幕 `.srt`、"
        "`index.json` 与本表；重新生成后哈希会变。「本次判定」是录制时评委专页单题实测的真实结果，不是老师打分。\n\n"
        "| 视频 | 文件 | 时长 | 大小 | 配音 | 本次判定 | SHA-256 |\n| --- | --- | --- | --- | --- | --- | --- |\n" + "\n".join(rows) + "\n", "utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
