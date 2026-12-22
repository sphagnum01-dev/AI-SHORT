# AI Code-to-Video Pipeline

> แยกเป็น **2 โปรเจกต์อิสระจากกัน 100%** — ไม่มี `shared/` ก๊อปโฟลเดอร์ใดโฟลเดอร์หนึ่งไปรันเดี่ยวๆ ได้เลย

```text
shoty-ai-video/
├── roblox-story/     # Demo 1: 3D Story สไตล์ Roblox (Python + edge-tts + Blender bpy + CoreText + FFmpeg)
└── motion-2d/        # Demo 2: 2D Vector Motion Graphics (HyperFrames + GSAP + edge-tts + FFmpeg)
```

---

# Demo 1: 3D Roblox Story (`roblox-story/`)

### โครงสร้างโฟลเดอร์
```text
roblox-story/
├── requirements.txt            # edge-tts, pillow
├── .venv/                      # Python venv เฉพาะ roblox-story
├── shot_list.json              # [Per-Video] บทพูด, เสียง, ฉาก, ตัวละคร, กล้อง, FX
├── roblox_scene.blend          # [Per-Video] ไฟล์ฉาก Blender ที่ประกอบเสร็จ
├── assets/                     # [Reusable] โมเดล .glb และรูปหน้า Face Decal (.png)
├── audio/                      # [Per-Video] voice.mp3, word_timings.json, subs.ass
├── scripts/                    # [Reusable]
│   ├── generate_audio.py
│   ├── build_assets.py
│   ├── build_scene.py
│   └── compose_video.py
├── frames/                     # [Per-Video] เฟรม PNG จาก Blender
└── output/
    └── final_roblox.mp4        # [Per-Video] วิดีโอสุดท้าย (540×960 @ 30fps)
```

### ลงครั้งเดียว (`[One-Time]`)
```bash
brew install ffmpeg
brew install --cask blender
python3 -m venv roblox-story/.venv
./roblox-story/.venv/bin/pip install -r roblox-story/requirements.txt
blender -b --python roblox-story/scripts/build_assets.py
```

### รันเมื่อทำคลิปใหม่ (`[Per-Video]`)
1. แก้ `roblox-story/shot_list.json` *(วางรูปหน้า `*_face.png` หรือ `.glb` ใน `roblox-story/assets/` ถ้ามี)*
2. รันตามลำดับ:
```bash
./roblox-story/.venv/bin/python roblox-story/scripts/generate_audio.py
blender -b --python roblox-story/scripts/build_scene.py -- --preview
blender -b roblox-story/roblox_scene.blend -o //frames/test_#### -F PNG -f 1,170,800
blender -b roblox-story/roblox_scene.blend -o //frames/frame_#### -F PNG -a
./roblox-story/.venv/bin/python roblox-story/scripts/compose_video.py
```
> ได้ไฟล์ที่ `roblox-story/output/final_roblox.mp4` (`34.90s`, `7.88 MB`)

### Dev Notes
- **`blender -b`**: รัน Blender แบบ Headless (ไม่มีหน้าต่าง) ให้ Python `bpy` จัดฉาก/กล้อง/เรนเดอร์แทนการกดเมาส์
- **`.blend1`**: backup อัตโนมัติตอน Blender เซฟทับ ลบได้ ไม่ต้องลบก่อนรัน
- **ซับไทย CoreText**: Pillow บน macOS ไม่มี `libraqm` ทำให้สระ/วรรณยุกต์ไทยขึ้น `◌` → `compose_video.py` จึงใช้ macOS CoreText (`osascript -l JavaScript`) วาด PNG พื้นใสแล้วแคชซ้อนเฟรมส่งเข้า FFmpeg

---

# Demo 2: 2D Vector Motion Graphics (`motion-2d/`)

### โครงสร้างโฟลเดอร์
```text
motion-2d/
├── requirements.txt            # edge-tts
├── .venv/                      # Python venv เฉพาะ motion-2d
├── script.json                 # [Per-Video] บทพูด 4 ฉาก + config เสียง
├── index.html                  # Root composition (1080×1920, ผูกฉาก/ซับ/เสียง)
├── hyperframes.json            # HyperFrames config
├── scripts/
│   └── generate_voice.py       # [Reusable] สร้างเสียง + timings.json
├── compositions/               # [Per-Video] scene1..scene4.html + captions.html
├── assets/
│   ├── audio/                  # voice.mp3, timings.json
│   └── fonts/                  # Sathu.ttf, Krungthep.ttf
└── output/
    └── final_2d.mp4            # [Per-Video] วิดีโอสุดท้าย (1080×1920 @ 30fps)
```

### ลงครั้งเดียว (`[One-Time]`)
```bash
brew install ffmpeg
npx --yes hyperframes init motion-2d
npx --yes hyperframes doctor
python3 -m venv motion-2d/.venv
./motion-2d/.venv/bin/pip install -r motion-2d/requirements.txt
# วางฟอนต์ไทย .ttf ไว้ใน motion-2d/assets/fonts/ (เช่น Sathu.ttf)
```

### รันเมื่อทำคลิปใหม่ (`[Per-Video]`)
1. แก้บทใน `motion-2d/script.json`
2. สร้างเสียง + ตารางเวลา:
```bash
./motion-2d/.venv/bin/python motion-2d/scripts/generate_voice.py
```
3. อัปเดตฉาก SVG, ข้อความ และเวลาใน `motion-2d/index.html` และ `motion-2d/compositions/*.html` ตาม `timings.json`
4. ตรวจเช็กภาพแล้วเรนเดอร์:
```bash
cd motion-2d && npx --yes hyperframes@0.9.107 check --json
cd motion-2d && npx --yes hyperframes@0.9.107 snapshot --at 2,7,12,18
cd motion-2d && npx --yes hyperframes@0.9.107 render --output output/final_2d.mp4
```
> ได้ไฟล์ที่ `motion-2d/output/final_2d.mp4` (`20.00s`, `3.74 MB`)
