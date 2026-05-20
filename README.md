# M∞d Up

A classroom-stationed device that helps students with Autism or Down Syndrome identify, express, and self-regulate their emotions. Built on a Raspberry Pi 4 with a touchscreen and camera, running fully offline with zero cloud dependencies.

## Team

**Grade 10 Project** — Atharva Soni, Olivia Roopnarine, Agam Borad, Arnav Chavan, Kriti Iyer, Sarakshi Vhotkar

**Faculty Advisor** — Ms. Uyen Malley

## How It Works

1. Student approaches the device
2. Camera passively detects their face and suggests a mood zone (pulsing glow + banner)
3. Student taps one of 4 mood zones (Upset / Happy / Sad / Calm)
4. Taps a specific emotion within that zone (e.g., "Worried" under Upset)
5. Receives a calm, pre-approved supportive message read aloud via TTS
6. **Upset/Sad zones:** A funny math joke is appended to the response
7. **Happy/Calm zones:** Student chooses between a "Fun Fact" or "Affirmation"
8. Device logs the mood zone anonymously (timestamp + zone only when `log_zone_only: true`)

The camera suggestion is passive — touch input is always primary. If sustained distress is detected for 90 seconds with no interaction, the screen automatically enters Calm Down Mode with a guided breathing animation.

### Multi-Face Detection

When multiple faces are in view, the device prioritizes the **largest, most centered face** as the primary user. The selection algorithm weighs:
- 40% face area (larger = closer = primary user)
- 30% center proximity (centered in frame = directly facing the device)
- 30% detection confidence

### Mood Reset

The camera's mood suggestion automatically expires after a configurable interval (default 5 seconds), requiring fresh detection to reappear. The suggestion also resets when the user:
- Selects an emotion
- Dismisses a response (tap or auto-timeout)
- Navigates back to the home screen
- Exits Calm Down mode

### Text-to-Speech (TTS)

Offline TTS powered by pyttsx3 with the espeak backend:
- Reads the supportive response aloud when an emotion is selected
- For upset/sad zones: reads both the response and the joke
- For happy/calm zones: reads the fun fact or affirmation when selected
- Runs in a dedicated background thread — never blocks the UI
- Configurable rate (default 140 wpm) and volume in config.json

### Emotion-Based Content

| Zone | Extra Content | Behavior |
|------|--------------|----------|
| Red (Upset) | Funny math joke | Auto-appended below the response |
| Yellow (Sad) | Funny math joke | Auto-appended below the response |
| Blue (Happy) | Fun Fact / Affirmation buttons | Student chooses, timer resets |
| Green (Calm) | Fun Fact / Affirmation buttons | Student chooses, timer resets |

Content is loaded from `data/content.json` (12 jokes, 12 fun facts, 12 affirmations — all teacher-reviewed and age-appropriate).

### Anonymous Interaction Analytics

Zone click counts are tracked per day for research purposes:
- **On-device:** Small count badge on each zone tile (top-left corner)
- **Admin dashboard:** Bar chart with date navigation, accessed via gear icon + 4-digit PIN
- **Web dashboard:** Flask dashboard at localhost:8080 with date picker and bar chart
- No personal data collected — only anonymous zone + timestamp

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
| Camera | python3-opencv | 4.6.0 | 37.9 ms/frame |
| Face Detection | tflite-runtime + BlazeFace | 2.14.0 | 24.1 ms/frame, multi-face with best-face selection |
| Face Landmarks | tflite-runtime + Face Mesh | 2.14.0 | 50.2 ms/frame, 468 points |
| Emotion Scoring | NumPy (pure geometry) | 1.24.2 | < 1 ms, EMA smoothing |
| Full Pipeline | Capture + Detect + Mesh + Score | — | ~74.4 ms (~13 fps) |
| Responses | responses.json | — | < 1 ms lookup |
| Content | content.json | — | Jokes, facts, affirmations |
| TTS | pyttsx3 (espeak) | 2.99 | Offline, background thread |
| Mood Log | SQLite3 | stdlib | 12.7 ms/100 rows, date-scoped queries |
| Dashboard | Flask | 2.2.2 | localhost:8080, date picker + bar chart |

**LLM**: Zero LLM at runtime. The Pi's 32-bit armhf userspace cannot run any LLM runtime (Ollama, llama-cpp-python, PyTorch — all require 64-bit). Responses are pre-generated on a separate laptop using Ollama, reviewed by a teacher, then copied to the Pi as a JSON file.

## Project Structure

```
/opt/moodup/
├── src/
│   ├── main.py           # Entry point, Pygame event loop, TTS + analytics wiring
│   ├── ui.py             # Zone grid, emotion picker, response display, Calm Down
│   │                     #   Suggestion banner, pulsing glow, debug overlay
│   │                     #   Admin PIN screen, admin dashboard, zone count overlay
│   ├── vision.py         # Camera capture, BlazeFace, Face Mesh (background thread)
│   │                     #   Multi-face selection, mood expiry, EMA smoothing
│   ├── responses.py      # ResponseLibrary — loads responses.json
│   ├── content.py        # ContentLibrary — loads content.json (jokes, facts, affirmations)
│   ├── tts.py            # TTSEngine — pyttsx3/espeak in background thread
│   ├── logger.py         # SQLite mood log (anonymous, date-scoped queries)
│   ├── config.py         # Reads config.json at startup
│   ├── calm_down.py      # Configurable red-zone trigger + auto-exit logic
│   ├── consent.py        # First-use consent screen persistence
│   └── dashboard.py      # Flask teacher dashboard (localhost:8080)
├── models/
│   ├── face_detect.tflite    # BlazeFace short-range (225 KB)
│   └── face_mesh.tflite      # Face Mesh 468-point (1.2 MB)
├── data/
│   ├── responses.json        # Pre-generated, teacher-reviewed responses
│   ├── content.json          # Jokes, fun facts, affirmations
│   └── mood_log.db           # SQLite database (auto-created)
├── templates/
│   └── dashboard.html        # Teacher dashboard template (date picker + bar chart)
├── config.json               # Admin-editable settings
├── generate_responses.py     # Laptop-side Ollama response generator
├── requirements.txt          # pip dependencies
├── moodup.service            # systemd unit file
├── FEATURES.md               # BDD specification (Gherkin format)
└── README.md
```

## Setup

### Prerequisites

Raspberry Pi 4 running Raspbian Bookworm 12 (32-bit armhf) with a connected touchscreen and USB camera.

### Install

```bash
# Install system dependencies (most are pre-installed)
sudo apt update
sudo apt install -y python3-pygame python3-opencv python3-numpy python3-flask espeak fonts-noto-color-emoji

# Install pip dependencies (armv7l wheels)
pip3 install tflite-runtime pyttsx3 --break-system-packages

# Verify
python3 -c "import pygame, cv2, tflite_runtime, flask, pyttsx3; print('All dependencies OK')"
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
| `camera` | `show_suggestion_banner`, `debug_overlay`, `mood_reset_seconds` (default 5), `smoothing_alpha` (default 0.3) |
| `calm_down` | `red_zone_trigger_seconds` (default 90, range 30-180), `breathing_cycle_seconds`, `enabled` |
| `ui` | `header_text`, `zone_labels`, `zone_descriptions`, `response_display_seconds` (default 15), `show_zone_counts` |
| `privacy` | `store_images` (always false), `log_zone_only` (default true), `consent_required` |
| `admin` | `pin` (default "1234"), `pin_enabled` (default true) |
| `audio` | `enabled`, `volume` (0.0-1.0), `tts_rate` (words per minute), `tts_engine` ("espeak") |
| `dashboard` | `enabled`, `port` (default 8080), `host` (default 127.0.0.1) |

### Admin Dashboard

Tap the gear icon (top-right of home screen) to access the on-device admin dashboard:
1. Enter the 4-digit PIN (default: `1234`, configurable in `config.json`)
2. View zone click counts as a bar chart
3. Use `<` / `>` arrows to navigate between dates
4. Tap "Back" to return to the home screen

The Flask web dashboard at `http://127.0.0.1:8080` provides the same analytics with a date picker in the browser.

### Disabling the Camera

Set `camera.enabled` to `false` in `config.json`. The touch UI works fully without a camera — facial detection and Calm Down auto-trigger are simply disabled.

### Debug Overlay (Testing Mode)

Set `camera.debug_overlay` to `true` in `config.json` to show a picture-in-picture camera feed with:
- Face bounding box (green = scored, orange = detected but scoring failed)
- Zone label, energy, and comfort values (EMA-smoothed)
- Real-time FPS counter

### Calm Down Timing

| Setting | Seconds | Use case |
|---------|---------|----------|
| `red_zone_trigger_min` | 30 | Quick testing |
| `red_zone_trigger_seconds` | 90 (default) | Production use |
| `red_zone_trigger_max` | 180 | Fewer triggers |

Values outside the min/max range are automatically clamped with a console warning.

## UI States

```
CONSENT ──tap OK──→ HOME ──tap zone──→ EMOTIONS ──tap emotion──→ RESPONSE ──15s/tap──→ HOME
                      │                    │                         │
                      │                    └──< Back──→ HOME         ├──Fun Fact btn──→ RESPONSE (bonus)
                      │                                              └──Affirmation btn──→ RESPONSE (bonus)
                      │
                      ├──gear icon──→ ADMIN_PIN ──correct──→ ADMIN_DASHBOARD ──back──→ HOME
                      │                  └──cancel──→ HOME
                      │
                      └──90s red zone + no touch──→ CALM_DOWN ──tap/zone shift──→ HOME
```

### Camera Integration on HOME Screen

- **Pulsing glow**: The zone tile matching the camera's detected mood pulses with an animated border
- **Suggestion banner**: Semi-transparent bar showing "You might be feeling UPSET" (configurable via `show_suggestion_banner`)
- **Face indicator**: Top-right shows green "FACE" when detected, grey "NO FACE" when not
- **Camera dot**: Green dot with "CAM" label when camera is active
- **Zone count badges**: Small count number in top-left of each zone tile (today's click count)

## Emotion Framework

Based on the Yale Mood Meter (Energy x Comfort axes), with an intentional Blue/Yellow swap approved by the teacher:

| Zone | Label | Energy | Comfort | Emotions |
|------|-------|--------|---------|----------|
| Red | UPSET | High | Uncomfortable | Furious, Nervous, Worried, Angry |
| Blue | HAPPY | High | Comfortable | Cheerful, Ecstatic, Happy, Excited |
| Yellow | SAD | Low | Uncomfortable | Lonely, Sad, Hopeless, Disappointed |
| Green | CALM | Low | Comfortable | At Ease, Content, Calm, Serene |

### Facial Scoring Model

Five geometric features extracted from 468 Face Mesh landmarks, with EMA smoothing (alpha=0.3) to prevent frame-to-frame jitter:

| Feature | Landmarks | Measures |
|---------|-----------|----------|
| Smile index | 61, 291, 13, 14 | Mouth openness relative to width (positive valence) |
| Mouth corner droop | 61, 291, 13, 14 | Corners below mouth center (negative valence / sadness) |
| Brow raise | 70, 159, 145 | Brow height above eye center (surprise / alertness) |
| Brow furrow | 107, 336 | Inner brows pulled together (tension / discomfort) |
| Eye openness | 159, 145, 386, 374 | Average eye aperture across both eyes (arousal) |

Axis computation:

| Axis | Formula |
|------|---------|
| **Energy** | eye_open * 0.35 + brow_raise * 0.25 + smile * 0.20 + brow_furrow * 0.20 |
| **Comfort** | smile * 0.30 + (1 - droop) * 0.30 + (1 - brow_furrow) * 0.25 + eye_open * 0.15 |

Zone mapping: `energy >= 0.5 && comfort < 0.5 → Red`, `energy >= 0.5 && comfort >= 0.5 → Blue`, `energy < 0.5 && comfort < 0.5 → Yellow`, `else → Green`.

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
- Zone distribution cards (Red / Blue / Yellow / Green)
- **Daily analytics**: Date picker with bar chart of zone counts per day
- Recent check-in log with timestamps
- API endpoints: `/api/counts/<YYYY-MM-DD>`, `/api/dates`, `/api/recent`

The dashboard is bound to `127.0.0.1` only and is not accessible from other devices on the network.

## Privacy

Privacy is enforced by architecture, not just policy:

- **No images stored** — camera frames exist in RAM for < 75ms during inference, then discarded
- **No network calls** — zero imports of `urllib`, `requests`, or `http.client`
- **No LLM at runtime** — no API keys, no tokens, no model binaries on the Pi
- **Anonymous logging** — SQLite stores `(timestamp, zone)` when `log_zone_only: true`. No student ID, name, or biometric data
- **Camera indicator** — green dot on screen whenever the camera is active (cannot be disabled while camera is enabled)
- **Face indicator** — shows "FACE" / "NO FACE" so students know when they are being observed
- **Consent screen** — first-use notice must be acknowledged before the app proceeds
- **Local dashboard** — Flask bound to `127.0.0.1`, not accessible from the network
- **`store_images: false`** — hardcoded enforcement in `config.py`, cannot be overridden by config file
- **Mood expiry** — facial mood suggestions expire after `mood_reset_seconds`, no persistent facial data
- **Admin PIN** — settings dashboard protected by 4-digit PIN to prevent unauthorized access

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Black screen on launch | Check `DISPLAY=:0` is set. Run `echo $DISPLAY`. |
| Camera not detected | Run `ls /dev/video*`. Check USB connection. Set `camera.enabled: false` to run without camera. |
| Camera busy | Another process is using `/dev/video0`. Stop other camera apps or the running M∞d Up instance. |
| Emoji rendering as boxes | Install emoji font: `sudo apt install fonts-noto-color-emoji` |
| Dashboard not loading | Check port 8080 is free: `ss -tlnp \| grep 8080`. Restart the app. |
| Touch not responding | Check touchscreen input: `evtest /dev/input/by-id/usb-ILITEK*`. Ensure SDL2 is picking up events. |
| tflite-runtime import error | Reinstall: `pip3 install tflite-runtime --break-system-packages` |
| App crashes on startup | Run manually: `python3 /opt/moodup/src/main.py` and check the error output. |
| Calm Down never triggers | Requires camera enabled AND 90s sustained red-zone with no touch. Check `calm_down.enabled` in config. |
| Debug overlay not showing | Set `camera.debug_overlay: true` in `config.json` and restart the app. |
| Stale "FACE" indicator | Should auto-clear after `mood_reset_seconds`. If stuck, check vision thread in logs. |
| TTS not speaking | Check `audio.enabled: true` in config.json. Verify espeak: `espeak "test"`. Check pyttsx3: `python3 -c "import pyttsx3"`. |
| No sound from speaker | Check Pi audio output: `aplay -l`. Ensure volume is up: `amixer sset Master 80%`. |
| Admin PIN forgotten | Default PIN is `1234`. Edit `admin.pin` in `config.json` to reset. |

## Design Documents

- **Proposal**: `~/Documents/visual-mood-meter-proposal.md` (also `.html`)
- **Presentation**: `~/Documents/visual-mood-meter-presentation_v4.html`
- **Architecture**: `~/Documents/architecture-design.html`
- **BDD Specification**: `FEATURES.md` (Gherkin format)

## License

This is an experimental school project. Not for production use until proven helpful.
