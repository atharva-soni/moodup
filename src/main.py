"""
M∞d Up — Main entry point.
Orchestrates Pygame event loop, vision thread, mood logger, dashboard, TTS.
Fully offline. Zero LLM. Privacy-first.
"""
import sys
import os
import time
from datetime import datetime
import pygame

# Ensure src/ is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from responses import ResponseLibrary
from content import ContentLibrary
from logger import MoodLogger
from ui import (MoodUI, STATE_HOME, STATE_CALM, STATE_CONSENT,
                STATE_ADMIN_PIN, STATE_ADMIN_DASH)
from vision import VisionPipeline
from calm_down import CalmDownMonitor
from consent import ConsentManager
from dashboard import start_dashboard
from tts import TTSEngine


def main():
    cfg = config.get()
    print("=" * 50)
    print("  M\u221ed Up — Starting")
    print("=" * 50)

    # ── Init components ───────────────────────────────────────
    response_lib = ResponseLibrary(cfg["paths"]["responses_file"])
    print(f"[Responses] Loaded {len(response_lib.all_emotions())} emotions")

    content_lib = ContentLibrary(cfg["paths"]["content_file"])

    mood_logger = MoodLogger(cfg["paths"]["mood_db"])
    print(f"[Logger] DB at {cfg['paths']['mood_db']} ({mood_logger.total_count()} existing entries)")

    consent_mgr = ConsentManager(cfg["paths"]["data_dir"])

    tts = TTSEngine(cfg)

    # ── Pygame init ───────────────────────────────────────────
    pygame.init()
    W = cfg["display"]["width"]
    H = cfg["display"]["height"]

    flags = pygame.NOFRAME if cfg["display"]["fullscreen"] else 0
    screen = pygame.display.set_mode((W, H), flags)
    pygame.display.set_caption("M\u221ed Up")
    clock = pygame.time.Clock()
    fps_cap = cfg["display"]["fps_cap"]

    # ── UI ────────────────────────────────────────────────────
    if consent_mgr.is_given():
        cfg["privacy"]["consent_required"] = False

    ui = MoodUI(cfg, response_lib, content_lib)
    ui._mood_logger = mood_logger
    print(f"[UI] Pygame {pygame.ver} — {W}x{H} {'fullscreen' if cfg['display']['fullscreen'] else 'windowed'}")

    # ── Vision ────────────────────────────────────────────────
    vision = VisionPipeline(cfg)
    if vision.enabled:
        vision.start()
        ui._vision_ref = vision

    # ── Calm Down Monitor ─────────────────────────────────────
    calm_monitor = CalmDownMonitor(cfg)

    # ── Dashboard ─────────────────────────────────────────────
    start_dashboard(cfg, mood_logger)

    # ── Zone count tracking ───────────────────────────────────
    last_count_update = 0
    COUNT_UPDATE_INTERVAL = 5.0  # seconds

    def _update_zone_counts():
        today_str = datetime.now().strftime("%Y-%m-%d")
        counts = mood_logger.zone_counts_for_date(today_str)
        ui.zone_today_counts = {z: counts.get(z, 0) for z in ("red", "blue", "yellow", "green")}

    _update_zone_counts()

    # ── Main loop ─────────────────────────────────────────────
    print("[Main] Entering event loop")
    running = True

    while running:
        dt = clock.tick(fps_cap) / 1000.0

        # ── Events ────────────────────────────────────────────
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_q:
                    running = False

            elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.FINGERDOWN):
                if event.type == pygame.FINGERDOWN:
                    pos = (int(event.x * W), int(event.y * H))
                else:
                    pos = event.pos

                calm_monitor.on_touch()
                action = ui.handle_touch(pos)

                if action:
                    if action.startswith("emotion_selected:"):
                        emotion = action.split(":")[1]
                        zone = response_lib.zone_for(emotion)
                        log_emotion = None if cfg["privacy"].get("log_zone_only", True) else emotion
                        mood_logger.log(zone, log_emotion)
                        # Update zone counts immediately after logging
                        _update_zone_counts()
                        # Reset vision mood
                        if vision.enabled:
                            vision.reset_mood()
                        # TTS: read the response (+ joke for upset zones)
                        if tts.enabled:
                            speak_text = ui.response_text
                            if ui._response_mode == "upset" and ui._bonus_text:
                                speak_text += ". " + ui._bonus_text
                            tts.speak(speak_text)
                        print(f"[Mood] Logged: {zone}/{emotion}")

                    elif action == "consent_accepted":
                        consent_mgr.give()
                        print("[Consent] Accepted and saved")

                    elif action == "calm_down_exit":
                        if vision.enabled:
                            vision.reset_mood()
                        print("[CalmDown] Exited by touch")

                    elif action == "response_dismissed":
                        if vision.enabled:
                            vision.reset_mood()

                    elif action == "back_to_home":
                        if vision.enabled:
                            vision.reset_mood()

                    elif action in ("fun_fact_selected", "affirmation_selected"):
                        if tts.enabled and ui._bonus_text:
                            tts.speak(ui._bonus_text)

        # ── Vision state ──────────────────────────────────────
        if vision.enabled:
            vs = vision.get_state()
            ui.face_detected = vs["face_detected"]
            ui.suggested_zone = vs["zone"] if vs["face_detected"] else None

            should_trigger = calm_monitor.update(vs["zone"], ui.state == STATE_CALM)
            if should_trigger and ui.state == STATE_HOME:
                ui.trigger_calm_down()
                print("[CalmDown] Auto-triggered (90s red zone)")

            if ui.state == STATE_CALM and calm_monitor.should_auto_exit(vs["zone"]):
                ui.state = STATE_HOME
                print("[CalmDown] Auto-exited (zone shifted)")

        # ── Periodic zone count update ────────────────────────
        now = time.time()
        if now - last_count_update >= COUNT_UPDATE_INTERVAL:
            _update_zone_counts()
            last_count_update = now

        # ── Update & Draw ─────────────────────────────────────
        ui.update(dt)
        ui.draw(screen)
        pygame.display.flip()

    # ── Cleanup ───────────────────────────────────────────────
    print("[Main] Shutting down...")
    if tts.enabled:
        tts.stop()
    if vision.enabled:
        vision.stop()
    mood_logger.close()
    pygame.quit()
    print("[Main] Done")
    sys.exit(0)


if __name__ == "__main__":
    main()
