"""Burn Thai subtitles onto rendered PNG frames and encode final MP4 via FFmpeg pipe.

Uses macOS native CoreText/AppKit (via `osascript -l JavaScript`) to pre-render each unique
Thai caption into a transparent RGBA overlay once, ensuring accurate Thai vowel/tone shaping
(no Pillow libraqm dotted-circle artifacts), then composites frames directly into FFmpeg stdin.

Usage:
    ./roblox-story/.venv/bin/python roblox-story/scripts/compose_video.py
"""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FRAMES = BASE_DIR / "frames"
DEFAULT_AUDIO = BASE_DIR / "audio" / "voice.mp3"
DEFAULT_TIMINGS = BASE_DIR / "audio" / "word_timings.json"
DEFAULT_OUTPUT = BASE_DIR / "output" / "final_roblox.mp4"
DEFAULT_FONT_NAME = "Thonburi-Bold"
DEFAULT_FONT_FILE = Path("/System/Library/Fonts/Thonburi.ttc")

JXA_RENDER_SCRIPT = r"""
ObjC.import("AppKit");
ObjC.import("Foundation");

function readJson(path) {
  var data = $.NSData.dataWithContentsOfFile($(path));
  var str = $.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding);
  return JSON.parse(ObjC.unwrap(str));
}

function makeAttrs(font, para, strokeWidth, fgColor, strokeColor) {
  var attrs = $.NSMutableDictionary.dictionary;
  attrs.setObjectForKey(font, $.NSFontAttributeName);
  attrs.setObjectForKey(para, $.NSParagraphStyleAttributeName);
  if (fgColor) attrs.setObjectForKey(fgColor, $.NSForegroundColorAttributeName);
  if (strokeColor) {
    attrs.setObjectForKey(strokeColor, $.NSStrokeColorAttributeName);
    attrs.setObjectForKey($(strokeWidth), $.NSStrokeWidthAttributeName);
  }
  return attrs;
}

function run(argv) {
  var spec = readJson(argv[0]);
  var width = spec.width;
  var height = spec.height;
  var fontSize = spec.fontSize;
  var maxTextWidth = width * 0.84;
  var padX = width * 0.04;
  var padY = height * 0.014;
  var centerY = height * 0.22; // macOS AppKit origin is bottom-left

  var font = $.NSFont.fontWithNameSize($(spec.fontName), fontSize);
  if (!font || font.isNil()) {
    font = $.NSFont.boldSystemFontOfSize(fontSize);
  }

  var para = $.NSMutableParagraphStyle.alloc.init;
  para.setAlignment($.NSTextAlignmentCenter);
  para.setLineBreakMode($.NSLineBreakByWordWrapping);
  para.setLineSpacing(fontSize * 0.14);

  var white = $.NSColor.whiteColor;
  var black = $.NSColor.blackColor;
  var pillFill = $.NSColor.colorWithCalibratedRedGreenBlueAlpha(0.0, 0.0, 0.0, 0.62);

  var strokeAttrs = makeAttrs(font, para, 11.0, null, black);
  var fillAttrs = makeAttrs(font, para, 0.0, white, null);
  var options = $.NSStringDrawingUsesLineFragmentOrigin;

  for (var i = 0; i < spec.items.length; i++) {
    var item = spec.items[i];
    var nsText = $.NSString.stringWithString($(item.text));
    var bounds = nsText.boundingRectWithSizeOptionsAttributes(
      $.NSMakeSize(maxTextWidth, height * 0.4),
      options,
      fillAttrs
    );

    var textW = Math.ceil(bounds.size.width) + 6;
    var textH = Math.ceil(bounds.size.height) + 8;
    var textX = (width - textW) / 2.0;
    var textY = centerY - textH / 2.0;

    var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
      null, width, height, 8, 4, true, false, $.NSCalibratedRGBColorSpace, 0, 0
    );
    var ctx = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);
    $.NSGraphicsContext.saveGraphicsState;
    $.NSGraphicsContext.setCurrentContext(ctx);

    $.NSColor.clearColor.set;
    $.NSRectFill($.NSMakeRect(0, 0, width, height));

    var pillRect = $.NSMakeRect(
      textX - padX,
      textY - padY,
      textW + padX * 2,
      textH + padY * 2
    );
    var radius = height * 0.018;
    var pillPath = $.NSBezierPath.bezierPathWithRoundedRectXRadiusYRadius(pillRect, radius, radius);
    pillFill.set;
    pillPath.fill;

    var drawRect = $.NSMakeRect(textX, textY, textW, textH);
    nsText.drawWithRectOptionsAttributes(drawRect, options, strokeAttrs);
    nsText.drawWithRectOptionsAttributes(drawRect, options, fillAttrs);

    ctx.flushGraphics;
    $.NSGraphicsContext.restoreGraphicsState;

    var pngData = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
    pngData.writeToFileAtomically($(item.outPath), true);
  }
}
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Overlay Thai captions and encode MP4 via FFmpeg.")
    parser.add_argument("--frames-dir", type=Path, default=DEFAULT_FRAMES, help="Directory with frame_XXXX.png")
    parser.add_argument("--audio", type=Path, default=DEFAULT_AUDIO, help="Narration MP3 path")
    parser.add_argument("--timings", type=Path, default=DEFAULT_TIMINGS, help="Path to word_timings.json")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output MP4 path")
    parser.add_argument("--font-name", default=DEFAULT_FONT_NAME, help="macOS CoreText font PostScript name")
    return parser.parse_args()


def collect_captions(timings: dict) -> list[dict]:
    """Flatten caption entries from all shots."""
    captions: list[dict] = []
    for shot in timings.get("shots", []):
        for cap in shot.get("captions", []):
            text = cap.get("text", "").strip()
            if text:
                captions.append(
                    {
                        "text": text,
                        "start": float(cap["start"]),
                        "end": float(cap["end"]),
                    }
                )
    return captions


def find_active_caption(captions: list[dict], timestamp: float) -> str:
    for cap in captions:
        if cap["start"] <= timestamp <= cap["end"]:
            return cap["text"]
    return ""


def render_caption_overlays_macos(
    unique_texts: list[str],
    width: int,
    height: int,
    font_name: str,
) -> dict[str, Image.Image]:
    """Render each unique caption once using macOS CoreText/AppKit for accurate Thai shaping."""
    font_size = max(24, int(width * 0.072))
    with tempfile.TemporaryDirectory(prefix="thai_subs_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        jxa_path = tmp_path / "render_subs.js"
        spec_path = tmp_path / "spec.json"
        jxa_path.write_text(JXA_RENDER_SCRIPT, encoding="utf-8")

        items = []
        for idx, text in enumerate(unique_texts):
            out_file = tmp_path / f"cap_{idx:04d}.png"
            items.append({"index": idx, "text": text, "outPath": str(out_file)})

        spec = {
            "width": width,
            "height": height,
            "fontName": font_name,
            "fontSize": font_size,
            "items": items,
        }
        spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

        result = subprocess.run(
            ["osascript", "-l", "JavaScript", str(jxa_path), str(spec_path)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"CoreText JXA subtitle rendering failed:\n{result.stderr.strip()}")

        overlays: dict[str, Image.Image] = {}
        for item in items:
            with Image.open(item["outPath"]) as overlay_img:
                overlays[item["text"]] = overlay_img.convert("RGBA").copy()
        return overlays


def render_caption_overlays_pillow(unique_texts: list[str], width: int, height: int) -> dict[str, Image.Image]:
    """Fallback renderer for non-macOS systems where CoreText/osascript is unavailable."""
    font_size = max(24, int(width * 0.072))
    stroke_width = max(3, int(width * 0.007))
    font = ImageFont.truetype(str(DEFAULT_FONT_FILE), size=font_size, index=0)
    overlays: dict[str, Image.Image] = {}
    for text in unique_texts:
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        center_x, center_y = width // 2, int(height * 0.78)
        bbox = draw.textbbox((center_x, center_y), text, font=font, anchor="mm", stroke_width=stroke_width)
        pad_x, pad_y = int(width * 0.04), int(height * 0.012)
        draw.rounded_rectangle(
            (bbox[0] - pad_x, bbox[1] - pad_y, bbox[2] + pad_x, bbox[3] + pad_y),
            radius=int(height * 0.018),
            fill=(0, 0, 0, 155),
        )
        draw.text(
            (center_x, center_y),
            text,
            font=font,
            anchor="mm",
            fill=(255, 255, 255, 255),
            stroke_width=stroke_width,
            stroke_fill=(0, 0, 0, 255),
        )
        overlays[text] = overlay
    return overlays


def compose_video(
    frames_dir: Path,
    audio_path: Path,
    timings_path: Path,
    output_path: Path,
    font_name: str,
) -> None:
    timings = json.loads(timings_path.read_text(encoding="utf-8"))
    fps = int(timings.get("fps", 30))
    total_frames = int(timings["total_frames"])
    captions = collect_captions(timings)

    first_frame = frames_dir / "frame_0001.png"
    if not first_frame.exists():
        raise FileNotFoundError(f"Missing rendered frame: {first_frame}")
    if not audio_path.exists():
        raise FileNotFoundError(f"Missing audio file: {audio_path}")

    with Image.open(first_frame) as probe_img:
        width, height = probe_img.size

    unique_texts = list(dict.fromkeys(cap["text"] for cap in captions))
    if shutil.which("osascript"):
        overlays = render_caption_overlays_macos(unique_texts, width, height, font_name)
        renderer_label = f"macOS CoreText ({font_name})"
    else:
        overlays = render_caption_overlays_pillow(unique_texts, width, height)
        renderer_label = "Pillow fallback"

    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-i",
        str(audio_path),
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-shortest",
        str(output_path),
    ]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame_idx in range(1, total_frames + 1):
            frame_path = frames_dir / f"frame_{frame_idx:04d}.png"
            if not frame_path.exists():
                raise FileNotFoundError(f"Missing frame: {frame_path}")
            timestamp = (frame_idx - 1) / fps
            caption = find_active_caption(captions, timestamp)
            with Image.open(frame_path) as img:
                if caption:
                    rgb = Image.alpha_composite(img.convert("RGBA"), overlays[caption]).convert("RGB")
                else:
                    rgb = img.convert("RGB")
                proc.stdin.write(rgb.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass

    stderr_output = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    return_code = proc.wait()
    if return_code != 0:
        raise RuntimeError(f"FFmpeg failed (code {return_code}):\n{stderr_output[-1500:]}")

    size_mb = output_path.stat().st_size / (1024 * 1024)
    print(
        f"Created {output_path} ({width}x{height}, {total_frames} frames @ {fps}fps, "
        f"{size_mb:.2f} MB, {len(unique_texts)} captions via {renderer_label})"
    )


if __name__ == "__main__":
    args = parse_args()
    compose_video(args.frames_dir, args.audio, args.timings, args.output, args.font_name)
