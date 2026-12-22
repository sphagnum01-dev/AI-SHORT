"""Generate narration audio and scene/caption timing JSON for motion-2d (HyperFrames).

Usage:
    ./motion-2d/.venv/bin/python motion-2d/scripts/generate_voice.py
"""

import argparse
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = ROOT / "script.json"
DEFAULT_OUT_DIR = ROOT / "assets" / "audio"
DEFAULT_TIMINGS_NAME = "timings.json"

DEFAULT_VOICE = "th-TH-NiwatNeural"
DEFAULT_RATE = "+14%"
DEFAULT_FPS = 30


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


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(out.stdout.strip())


async def synth_scene(text: str, out_path: Path, voice: str, rate: str) -> list[dict]:
    comm = edge_tts.Communicate(text, voice=voice, rate=rate, boundary="WordBoundary")
    boundaries: list[dict] = []
    with out_path.open("wb") as fp:
        async for ev in comm.stream():
            if ev["type"] == "audio":
                fp.write(ev["data"])
            elif ev["type"] == "WordBoundary":
                start = ev["offset"] / 10_000_000
                dur = ev["duration"] / 10_000_000
                boundaries.append(
                    {
                        "text": ev["text"],
                        "local_start": round(start, 3),
                        "local_end": round(start + dur, 3),
                    }
                )
    return boundaries


def group_captions(words: list[dict], scene_start: float, chunk_size: int = 4) -> list[dict]:
    caps: list[dict] = []
    for idx in range(0, len(words), chunk_size):
        group = words[idx : idx + chunk_size]
        text = join_tokens([w["text"] for w in group])
        if not text:
            continue
        start = round(scene_start + group[0]["local_start"], 3)
        end = round(scene_start + group[-1]["local_end"], 3)
        if end <= start:
            end = round(start + 0.35, 3)
        caps.append({"text": text, "start": start, "end": end})
    return caps


def concat_mp3(files: list[Path], out_dir: Path, final_path: Path) -> None:
    list_file = out_dir / "concat.txt"
    list_file.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in files), encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:a",
            "libmp3lame",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-b:a",
            "192k",
            str(final_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


async def run(input_path: Path, out_dir: Path, timings_name: str) -> None:
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(input_path.read_text(encoding="utf-8"))
    voice = cfg.get("voice", DEFAULT_VOICE)
    rate = cfg.get("rate", DEFAULT_RATE)
    fps = int(cfg.get("fps", DEFAULT_FPS))

    clip_files: list[Path] = []
    scenes_out: list[dict] = []
    all_captions: list[dict] = []
    cursor = 0.0

    for idx, scene in enumerate(cfg["scenes"], start=1):
        clip_path = clips_dir / f"scene_{idx:02d}.mp3"
        words = await synth_scene(scene["text"], clip_path, voice=voice, rate=rate)
        dur = probe_duration(clip_path)
        start = round(cursor, 3)
        end = round(cursor + dur, 3)
        caps = group_captions(words, start)

        scenes_out.append(
            {
                "id": scene["id"],
                "text": scene["text"],
                "start": start,
                "end": end,
                "duration": round(dur, 3),
                "captions": caps,
            }
        )
        all_captions.extend(caps)
        clip_files.append(clip_path)
        cursor += dur

    voice_path = out_dir / "voice.mp3"
    concat_mp3(clip_files, clips_dir, voice_path)
    total_dur = round(probe_duration(voice_path), 3)

    payload = {
        "title": cfg.get("title", ""),
        "fps": fps,
        "voice": voice,
        "rate": rate,
        "total_duration": total_dur,
        "scenes": scenes_out,
        "captions": all_captions,
    }
    timings_path = out_dir / timings_name
    timings_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Generated {len(scenes_out)} scenes | total={total_dur:.2f}s -> {voice_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HyperFrames narration MP3 and timings JSON.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--timings-name", default=DEFAULT_TIMINGS_NAME)
    args = parser.parse_args()
    asyncio.run(run(args.input, args.out_dir, args.timings_name))


if __name__ == "__main__":
    main()
