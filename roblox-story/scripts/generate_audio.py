"""Generate narration audio, word/shot timing JSON, and ASS subtitles for roblox-story.

Usage:
    ./roblox-story/.venv/bin/python roblox-story/scripts/generate_audio.py
"""

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = BASE_DIR / "shot_list.json"
DEFAULT_OUT_DIR = BASE_DIR / "audio"

DEFAULT_VOICE = "th-TH-NiwatNeural"
DEFAULT_RATE = "+12%"
DEFAULT_FPS = 30
DEFAULT_SUB_FONT = "Thonburi"


def is_ascii_word(text: str) -> bool:
    return any(ch.isascii() and ch.isalnum() for ch in text)


def join_tokens(tokens: list[str]) -> str:
    cleaned = [t.strip() for t in tokens if t.strip()]
    if not cleaned:
        return ""
    parts = [cleaned[0]]
    for prev, curr in zip(cleaned, cleaned[1:]):
        sep = " " if (is_ascii_word(prev) or is_ascii_word(curr)) else ""
        parts.append(sep + curr)
    return "".join(parts)


def probe_duration(media_path: Path) -> float:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(result.stdout.strip())


async def synthesize_shot(text: str, out_path: Path, voice: str, rate: str) -> list[dict]:
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    boundaries: list[dict] = []
    with out_path.open("wb") as audio_file:
        async for event in communicate.stream():
            if event["type"] == "audio":
                audio_file.write(event["data"])
            elif event["type"] in ("WordBoundary", "SentenceBoundary"):
                start = event["offset"] / 10_000_000
                dur = event["duration"] / 10_000_000
                boundaries.append(
                    {
                        "type": event["type"],
                        "text": event["text"],
                        "local_start": round(start, 3),
                        "local_end": round(start + dur, 3),
                    }
                )
    return boundaries


def build_captions(shot: dict, words: list[dict], start_offset: float, duration: float) -> list[dict]:
    word_events = [w for w in words if w["type"] == "WordBoundary" and w["text"].strip()]
    if len(word_events) >= 3:
        captions: list[dict] = []
        for idx in range(0, len(word_events), 4):
            group = word_events[idx : idx + 4]
            text = join_tokens([w["text"] for w in group])
            start = start_offset + group[0]["local_start"]
            end = start_offset + group[-1]["local_end"]
            if end <= start:
                end = start + 0.35
            captions.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
        return captions

    chunks = shot.get("caption_chunks") or [shot["text"]]
    weights = [max(len(c), 1) for c in chunks]
    total_weight = sum(weights)
    cursor = start_offset
    captions = []
    for chunk, weight in zip(chunks, weights):
        dur = duration * (weight / total_weight)
        captions.append({"text": chunk, "start": round(cursor, 3), "end": round(cursor + dur, 3)})
        cursor += dur
    return captions


def format_ass_time(seconds: float) -> str:
    cs = max(int(round(seconds * 100)), 0)
    hours, rem = divmod(cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    secs, centis = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def write_ass(captions: list[dict], out_path: Path, sub_font: str) -> None:
    header = f"""[Script Info]
Title: Roblox 3D Story Subtitles
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{sub_font},78,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,60,60,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for cap in captions:
        start = format_ass_time(cap["start"])
        end = format_ass_time(cap["end"])
        text = cap["text"].replace("\n", "\\N")
        lines.append(
            f"Dialogue: 0,{start},{end},Default,,0,0,0,,"
            f"{{\\fscx108\\fscy108\\t(0,90,\\fscx100\\fscy100)}}{text}\n"
        )
    out_path.write_text("".join(lines), encoding="utf-8")


def concat_audio(files: list[Path], shots_dir: Path, out_path: Path) -> None:
    concat_list = shots_dir / "concat.txt"
    concat_list.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in files), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:a",
            "libmp3lame",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-b:a",
            "192k",
            str(out_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def run(input_path: Path, out_dir: Path, timings_name: str, write_ass_file: bool) -> None:
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    voice_output = out_dir / "voice.mp3"
    timings_output = out_dir / timings_name
    subs_output = out_dir / "subs.ass"

    cfg = json.loads(input_path.read_text(encoding="utf-8"))
    voice = cfg.get("voice", DEFAULT_VOICE)
    rate = cfg.get("rate", DEFAULT_RATE)
    fps = int(cfg.get("fps", DEFAULT_FPS))
    sub_font = cfg.get("sub_font", DEFAULT_SUB_FONT)

    shot_files: list[Path] = []
    timed_shots: list[dict] = []
    all_captions: list[dict] = []
    cursor = 0.0

    for shot in cfg["shots"]:
        out_path = shots_dir / f"shot_{shot['id']:02d}.mp3"
        boundaries = await synthesize_shot(shot["text"], out_path, voice=voice, rate=rate)
        duration = probe_duration(out_path)
        start = round(cursor, 3)
        end = round(cursor + duration, 3)

        words = [
            {
                "type": b["type"],
                "text": b["text"],
                "start": round(start + b["local_start"], 3),
                "end": round(start + b["local_end"], 3),
                "local_start": b["local_start"],
                "local_end": b["local_end"],
            }
            for b in boundaries
        ]
        captions = build_captions(shot, words, start, duration)

        timed_shots.append(
            {
                **shot,
                "start": start,
                "end": end,
                "duration": round(duration, 3),
                "start_frame": round(start * fps) + 1,
                "end_frame": round(end * fps),
                "words": words,
                "captions": captions,
            }
        )
        all_captions.extend(captions)
        shot_files.append(out_path)
        cursor += duration

    concat_audio(shot_files, shots_dir, voice_output)
    total_duration = round(probe_duration(voice_output), 3)
    total_frames = int(round(total_duration * fps))

    payload = {
        "title": cfg.get("title", ""),
        "voice": voice,
        "rate": rate,
        "fps": fps,
        "total_duration": total_duration,
        "total_frames": total_frames,
        "shots": timed_shots,
    }
    timings_output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if write_ass_file:
        write_ass(all_captions, subs_output, sub_font=sub_font)

    print(
        f"Generated {len(timed_shots)} shots | voice={voice} rate={rate} | "
        f"total={total_duration:.2f}s ({total_frames} frames) -> {voice_output}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Roblox TTS audio, timings JSON, and ASS subs.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--timings-name", default="word_timings.json")
    parser.add_argument("--no-ass", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    cli = parse_args()
    asyncio.run(run(cli.input, cli.out_dir, cli.timings_name, not cli.no_ass))
