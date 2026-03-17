# M∞d Up

A classroom-stationed device that helps students with Autism or Down Syndrome identify, express, and self-regulate their emotions. Built on a Raspberry Pi 4 with a touchscreen and camera, running fully offline with zero cloud dependencies.

## Team

**Grade 10 Project** — Atharva Soni, Olivia Roopnarine, Agam Borad, Arnav Chavan, Kriti Iyer, Sarakshi Vhotkar

**Faculty Advisor** — Ms. Uyen Malley

## How It Works

1. Student approaches the device
2. Taps one of 4 mood zones (Upset / Happy / Sad / Calm)
3. Taps a specific emotion within that zone (e.g., "Worried" under Upset)
4. Receives a calm, pre-approved supportive message
5. Device logs the mood zone anonymously (timestamp + zone only)

A camera passively suggests a zone based on facial expression, but touch input is always primary. If sustained distress is detected for 90 seconds with no interaction, the screen automatically enters Calm Down Mode with a guided breathing animation.

## Hardware

| Component | Model | Details |
|-----------|-------|---------|
| Computer | Raspberry Pi 4 Model B Rev 1.5 | 4 GB RAM, 32-bit armhf userspace |
| Display | 10.1" ILITEK Touchscreen | 1024x600 @ 59.55 Hz, capacitive touch |
| Camera | Logitech HD Webcam C615 | 640x480 YUYV @ 30fps, USB |
| Enclosure | ~5" robot housing | Stationary, mounted to screen base |
| Power | USB-C PD 27W | Single supply for Pi + screen |

## Tech Stack

| Layer | Package | Version | Performance |
|-------|---------|---------|-------------|
| OS | Raspbian Bookworm 12 | armhf 32-bit | — |
| Runtime | Python | 3.11.2 | 32-bit ELF |
| UI | Pygame (SDL2) | 2.1.2 | 57.9 fps, native touch events |
| Camera | python3-opencv | 4.6.0 | 56.6 ms/frame |
| Face Detection | tflite-runtime + BlazeFace | 2.14.0 | 24.7 ms/frame |
| Face Landmarks | tflite-runtime + Face Mesh | 2.14.0 | 35.3 ms/frame, 468 points |
| Emotion Scoring | NumPy (pure geometry) | 1.24.2 | < 1 ms |
| Responses | responses.json | — | < 1 ms lookup |
| Mood Log | SQLite3 | stdlib | 12.7 ms/100 rows |
| Dashboard | Flask | 2.2.2 | localhost:8080 |

**LLM**: Zero LLM at runtime. The Pi's 32-bit armhf userspace cannot run any LLM runtime (Ollama, llama-cpp-python, PyTorch — all require 64-bit). Responses are pre-generated on a separate laptop using Ollama, reviewed by a teacher, then copied to the Pi as a JSON file.

## Project Structure

```
/opt/moodup/
├── src/
│   ├── main.py           # Entry point, Pygame event loop
│   ├── ui.py             # Zone grid, emotion picker, response display, Calm Down
│   ├── vision.py         # Camera capture, BlazeFace, Face Mesh (background thread)
│   ├── scoring.py        # Landmark geometry → energy × comfort → zone (in vision.py)
│   ├── responses.py      # ResponseLibrary — loads responses.json
│   ├── logger.py         # SQLite mood log (anonymous)
│   ├── config.py         # Reads config.json at startup
│   ├── calm_down.py      # 90s red-zone trigger + auto-exit logic
│   ├── consent.py        # First-use consent screen persistence
│   └── dashboard.py      # Flask teacher dashboard (localhost:8080)
├── models/
│   ├── face_detect.tflite    # BlazeFace short-range (225 KB)
│   └── face_mesh.tflite      # Face Mesh 468-point (1.2 MB)
├── data/
│   ├── responses.json        # Pre-generated, teacher-reviewed responses
│   └── mood_log.db           # SQLite database (auto-created)
├── templates/
│   └── dashboard.html        # Teacher dashboard template
├── config.json               # Admin-editable settings
├── requirements.txt          # pip dependencies
├── moodup.service            # systemd unit file
└── README.md
```

## Setup

### Prerequisites

Raspberry Pi 4 running Raspbian Bookworm 12 (32-bit armhf) with a connected touchscreen and USB camera.

### Install

```bash
# Install system dependencies (most are pre-installed)
sudo apt update
sudo apt install -y python3-pygame python3-opencv python3-numpy python3-flask fonts-noto-color-emoji

# Install tflite-runtime (armv7l wheel)
pip3 install tflite-runtime --break-system-packages

# Verify
python3 -c "import pygame, cv2, tflite_runtime, flask; print('All dependencies OK')"
```

### Run

```bash
cd /opt/moodup
python3 src/main.py
```

Press **Escape** or **Q** to exit.

### Run as a Service (auto-start on boot)

```bash
sudo cp /opt/moodup/moodup.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable moodup
sudo systemctl start moodup
```

Check status:

```bash
sudo systemctl status moodup
sudo journalctl -u moodup -f
```

### Windowed Mode (for development)

Edit `config.json` and set:

```json
"display": {
    "fullscreen": false
}
```

## Configuration

All settings are in `config.json`. The app reads it once at startup.

| Section | Key Settings |
|---------|-------------|
| `display` | `width`, `height`, `fullscreen`, `fps_cap` |
| `camera` | `device_index`, `capture_width/height`, `detection_fps`, `enabled` |
| `calm_down` | `red_zone_trigger_seconds` (default 90), `breathing_cycle_seconds` (default 4), `enabled` |
| `ui` | `header_text`, `zone_labels`, `zone_descriptions`, `response_display_seconds` |
| `privacy` | `store_images` (always false), `consent_required`, `consent_text` |
| `dashboard` | `enabled`, `port` (default 8080), `host` (default 127.0.0.1) |
| `audio` | `enabled` (default false), `volume` |

### Disabling the Camera

Set `camera.enabled` to `false` in `config.json`. The touch UI works fully without a camera — facial detection and Calm Down auto-trigger are simply disabled.

## UI States

```
CONSENT ──tap OK──→ HOME ──tap zone──→ EMOTIONS ──tap emotion──→ RESPONSE ──8s/tap──→ HOME
                      │                    │
                      │                    └──< Back──→ HOME
                      │
                      └──90s red zone + no touch──→ CALM_DOWN ──tap/zone shift──→ HOME
```

## Emotion Framework

Based on the Yale Mood Meter (Energy × Comfort axes), with an intentional Blue/Yellow swap approved by the teacher:

| Zone | Label | Energy | Comfort | Emotions |
|------|-------|--------|---------|----------|
| Red | UPSET | High | Uncomfortable | Furious, Nervous, Worried, Angry |
| Blue | HAPPY | High | Comfortable | Cheerful, Ecstatic, Happy, Excited |
| Yellow | SAD | Low | Uncomfortable | Lonely, Sad, Hopeless, Disappointed |
| Green | CALM | Low | Comfortable | At Ease, Content, Calm, Serene |

## Generating Responses

Responses are pre-generated on a separate machine (any laptop/PC with Ollama), not on the Pi.

```bash
# On a laptop with Ollama installed:
ollama pull phi3:mini

# Run the response generator script (creates responses.json)
python3 generate_responses.py

# Review all responses manually, then copy to Pi:
scp responses.json pi@<pi-ip>:/opt/moodup/data/responses.json
```

Response quality rules:
- Maximum 30 words, maximum 2 sentences
- No causal assumptions ("because", "probably", "you must")
- Calm, warm, child-safe language
- One concrete coping action per response
- Teacher must review and approve every response before deployment

## Teacher Dashboard

When the app is running, open a browser **on the Pi** and navigate to:

```
http://127.0.0.1:8080
```

The dashboard shows:
- Total check-in count
- Zone distribution for the last 24 hours (Red / Blue / Yellow / Green)
- Recent check-in log with timestamps

The dashboard is bound to `127.0.0.1` only and is not accessible from other devices on the network.

## Privacy

Privacy is enforced by architecture, not just policy:

- **No images stored** — camera frames exist in RAM for < 70ms during inference, then discarded
- **No network calls** — zero imports of `urllib`, `requests`, or `http.client`
- **No LLM at runtime** — no API keys, no tokens, no model binaries on the Pi
- **Anonymous logging** — SQLite stores `(timestamp, zone)` only. No student ID, name, or biometric data
- **Camera indicator** — green dot on screen whenever the camera is active (cannot be disabled)
- **Consent screen** — first-use notice must be acknowledged before the app proceeds
- **Local dashboard** — Flask bound to `127.0.0.1`, not accessible from the network
- **`store_images: false`** — hardcoded enforcement in `config.py`, cannot be overridden by config file

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Black screen on launch | Check `DISPLAY=:0` is set. Run `echo $DISPLAY`. |
| Camera not detected | Run `ls /dev/video*`. Check USB connection. Set `camera.enabled: false` to run without camera. |
| Emoji rendering as boxes | Install emoji font: `sudo apt install fonts-noto-color-emoji` |
| Dashboard not loading | Check port 8080 is free: `ss -tlnp \| grep 8080`. Restart the app. |
| Touch not responding | Check touchscreen input: `evtest /dev/input/by-id/usb-ILITEK*`. Ensure SDL2 is picking up events. |
| tflite-runtime import error | Reinstall: `pip3 install tflite-runtime --break-system-packages` |
| App crashes on startup | Run manually: `python3 /opt/moodup/src/main.py` and check the error output. |
| Calm Down never triggers | Requires camera enabled AND 90s sustained red-zone with no touch. Check `calm_down.enabled` in config. |

## Design Documents

- **Proposal**: `~/Documents/visual-mood-meter-proposal.md` (also `.html`)
- **Presentation**: `~/Documents/visual-mood-meter-presentation_v3.html`
- **Architecture**: `~/Documents/architecture-design.html`

## License

This is an experimental school project. Not for production use until proven helpful.
