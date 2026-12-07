
import os
import json
import base64
import urllib.request
import subprocess
from pathlib import Path

ROOT = Path(__file__).parent
INPUT = ROOT / "input"
INPUT.mkdir(exist_ok=True)

API_KEY = os.environ.get("SARVAM_API_KEY")

if not API_KEY:
    raise RuntimeError("SARVAM_API_KEY is missing")

with open(ROOT / "scenes.json", encoding="utf-8") as f:
    story = json.load(f)

audio_files = []

for index, scene in enumerate(story["scenes"], start=1):
    text = scene.get("text", "").strip()

    if not text:
        continue

    language = {
        "hi": "hi-IN",
        "or": "od-IN"
    }.get(scene.get("lang"))

    if not language:
        raise ValueError(f"Unsupported language in scene {index}")

    if len(text) > 2500:
        raise ValueError(f"Scene {index} is longer than 2500 characters")

    payload = {
        "text": text,
        "model": "bulbul:v3",
        "language_code": language,
        "output_audio_codec": "wav"
    }

    request = urllib.request.Request(
        "https://api.sarvam.ai/text-to-speech",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-subscription-key": API_KEY,
            "Content-Type": "application/json"
        },
        method="POST"
    )

    print(f"Generating voice for scene {index}...")

    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.loads(response.read().decode("utf-8"))

    audio_data = base64.b64decode(result["audios"][0])

    audio_path = INPUT / f"scene_{index:03d}.wav"
    audio_path.write_bytes(audio_data)
    audio_files.append(audio_path)

if not audio_files:
    raise RuntimeError("No scene text found")

concat_file = INPUT / "audio_list.txt"

with open(concat_file, "w", encoding="utf-8") as f:
    for audio in audio_files:
        f.write(f"file '{audio.name}'\n")

output = INPUT / "voiceover.mp3"

subprocess.run(
    [
        "ffmpeg", "-y",
        "-f", "concat",
        "-safe", "0",
        "-i", str(concat_file),
        "-c:a", "libmp3lame",
        "-q:a", "2",
        str(output)
    ],
    cwd=INPUT,
    check=True
)

print("SUCCESS: input/voiceover.mp3 created!")
