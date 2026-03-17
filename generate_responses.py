#!/usr/bin/env python3
"""
Response Generator for M∞d Up
Run this on a LAPTOP (not the Pi) with Ollama installed.

Usage:
    ollama pull phi3:mini
    python3 generate_responses.py
    # Review responses.json, then copy to Pi:
    scp responses.json pi@<pi-ip>:/opt/moodup/data/responses.json
"""
import json
import subprocess
import sys
import time

# --- Configuration ---
MODEL = "phi3:mini"
RESPONSES_PER_EMOTION = 3
OUTPUT_FILE = "responses.json"

# Yale Mood Meter zones with emotions
ZONES = {
    "red": {
        "label": "UPSET",
        "color": [192, 57, 43],
        "emotions": ["furious", "nervous", "worried", "angry"],
    },
    "blue": {
        "label": "HAPPY",
        "color": [36, 113, 163],
        "emotions": ["cheerful", "ecstatic", "happy", "excited"],
    },
    "yellow": {
        "label": "SAD",
        "color": [201, 168, 13],
        "emotions": ["lonely", "sad", "hopeless", "disappointed"],
    },
    "green": {
        "label": "CALM",
        "color": [30, 132, 73],
        "emotions": ["at_ease", "content", "calm", "serene"],
    },
}

SYSTEM_PROMPT = """You are writing supportive responses for a classroom mood check-in device
used by students with Autism or Down Syndrome (ages 8-16).

RULES — follow ALL of these strictly:
- Maximum 30 words, maximum 2 sentences
- Calm, warm, child-safe language
- No causal assumptions ("because", "probably", "you must", "I think you")
- Include one concrete coping action (breathing, squeezing hands, sitting quietly, etc.)
- Do NOT ask questions
- Do NOT use the word "I"
- Start with an acknowledgment of the feeling
- Be gentle and affirming — never dismissive"""


def ollama_generate(emotion, zone_label):
    """Call ollama CLI and return the response text."""
    prompt = (
        f"The student tapped '{emotion.replace('_', ' ')}' under the {zone_label} zone. "
        f"Write ONE supportive response following the rules above. "
        f"Output ONLY the response text, nothing else."
    )
    try:
        result = subprocess.run(
            ["ollama", "run", MODEL, "--nowordwrap"],
            input=f"{SYSTEM_PROMPT}\n\n{prompt}",
            capture_output=True, text=True, timeout=60,
        )
        text = result.stdout.strip()
        # Remove any quotes the model might wrap around the response
        if text.startswith('"') and text.endswith('"'):
            text = text[1:-1]
        return text
    except FileNotFoundError:
        print("ERROR: 'ollama' command not found. Install Ollama first: https://ollama.com")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print(f"  TIMEOUT for {emotion}, retrying...")
        return None


def validate_response(text):
    """Basic quality checks. Returns (ok, reason)."""
    if not text:
        return False, "empty"
    words = text.split()
    if len(words) > 35:
        return False, f"too long ({len(words)} words)"
    sentences = [s.strip() for s in text.replace("!", ".").replace("?", ".").split(".") if s.strip()]
    if len(sentences) > 3:
        return False, f"too many sentences ({len(sentences)})"
    for banned in ["because", "probably", "you must", "I think"]:
        if banned.lower() in text.lower():
            return False, f"contains '{banned}'"
    return True, "ok"


def generate_all():
    """Generate responses for all emotions."""
    output = {
        "version": "1.0",
        "privacy_note": "No personal data is stored or transmitted. Responses are pre-approved by school staff.",
        "zones": {},
    }

    total = sum(len(z["emotions"]) for z in ZONES.values()) * RESPONSES_PER_EMOTION
    done = 0

    for zone_key, zone_data in ZONES.items():
        zone_out = {
            "label": zone_data["label"],
            "color": zone_data["color"],
            "emotions": {},
        }

        for emotion in zone_data["emotions"]:
            display = emotion.replace("_", " ").title()
            responses = []
            attempts = 0
            max_attempts = RESPONSES_PER_EMOTION * 3  # allow retries for bad responses

            while len(responses) < RESPONSES_PER_EMOTION and attempts < max_attempts:
                attempts += 1
                text = ollama_generate(emotion, zone_data["label"])
                if text is None:
                    continue

                ok, reason = validate_response(text)
                if ok:
                    # Avoid near-duplicates
                    if not any(existing[:30] == text[:30] for existing in responses):
                        responses.append(text)
                        done += 1
                        print(f"  [{done}/{total}] {display}: {text[:60]}...")
                    else:
                        print(f"  [skip] {display}: duplicate start")
                else:
                    print(f"  [reject] {display}: {reason} — {text[:50]}...")

                time.sleep(0.3)  # small delay between requests

            if len(responses) < RESPONSES_PER_EMOTION:
                print(f"  WARNING: Only got {len(responses)}/{RESPONSES_PER_EMOTION} for {display}")

            zone_out["emotions"][emotion] = responses

        output["zones"][zone_key] = zone_out
        print(f"\nCompleted zone: {zone_data['label']} ({zone_key})\n")

    return output


def main():
    print(f"M∞d Up Response Generator")
    print(f"Model: {MODEL}")
    print(f"Generating {RESPONSES_PER_EMOTION} responses for each of 16 emotions (48 total)\n")

    # Check ollama is available
    try:
        subprocess.run(["ollama", "list"], capture_output=True, timeout=10, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError) as e:
        print("ERROR: Ollama not available. Install it from https://ollama.com")
        print(f"Detail: {e}")
        sys.exit(1)

    data = generate_all()

    with open(OUTPUT_FILE, "w") as f:
        json.dump(data, f, indent=2)

    print(f"\nDone! Written to {OUTPUT_FILE}")
    print(f"\nNEXT STEPS:")
    print(f"  1. Open {OUTPUT_FILE} and review EVERY response")
    print(f"  2. Edit or replace any responses that don't feel right")
    print(f"  3. Copy to Pi: scp {OUTPUT_FILE} pi@<pi-ip>:/opt/moodup/data/responses.json")
    print(f"  4. Restart the app on the Pi")


if __name__ == "__main__":
    main()
