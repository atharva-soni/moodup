"""
M∞d Up — Main entry point.
Orchestrates Pygame event loop, vision thread, mood logger, dashboard.
Fully offline. Zero LLM. Privacy-first.
"""
import sys
import os
import time
import pygame

# Ensure src/ is importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config
from responses import ResponseLibrary
from logger import MoodLogger
from ui import MoodUI, STATE_HOME, STATE_CALM, STATE_CONSENT
from vision import VisionPipeline
from calm_down import CalmDownMonitor
from consent import ConsentManager
from dashboard import start_dashboard


def main():
    cfg = config.get()
    print("=" * 50)
    print("  M∞d Up — Starting")
    print("=" * 50)

    # ── Init components ───────────────────────────────────────
    response_lib = ResponseLibrary(cfg["paths"]["responses_file"])
    print(f"[Responses] Loaded {len(response_lib.all_emotions())} emotions")

    mood_logger = MoodLogger(cfg["paths"]["mood_db"])
    print(f"[Logger] DB at {cfg['paths']['mood_db']} ({mood_logger.total_count()} existing entries)")

    consent_mgr = ConsentManager(cfg["paths"]["data_dir"])

    # ── Pygame init ───────────────────────────────────────────
    pygame.init()
    W = cfg["display"]["width"]
    H = cfg["display"]["height"]

    flags = pygame.NOFRAME if cfg["display"]["fullscreen"] else 0
    screen = pygame.display.set_mode((W, H), flags)
    pygame.display.set_caption("M∞d Up")
    clock = pygame.time.Clock()
    fps_cap = cfg["display"]["fps_cap"]

    # ── UI ────────────────────────────────────────────────────
    # Skip consent screen if already given
    if consent_mgr.is_given():
        cfg["privacy"]["consent_required"] = False

    ui = MoodUI(cfg, response_lib)
    print(f"[UI] Pygame {pygame.ver} — {W}x{H} {'fullscreen' if cfg['display']['fullscreen'] else 'windowed'}")

    # ── Vision ────────────────────────────────────────────────
    vision = VisionPipeline(cfg)
    if vision.enabled:
        vision.start()
        ui._vision_ref = vision  # for debug overlay

    # ── Calm Down Monitor ─────────────────────────────────────
    calm_monitor = CalmDownMonitor(cfg)

    # ── Dashboard ─────────────────────────────────────────────
    start_dashboard(cfg, mood_logger)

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
                    # Log mood selection
                    if action.startswith("emotion_selected:"):
                        emotion = action.split(":")[1]
                        zone = response_lib.zone_for(emotion)
                        log_emotion = None if cfg["privacy"].get("log_zone_only", True) else emotion
                        mood_logger.log(zone, log_emotion)
                        # Reset vision mood after user makes a choice
                        if vision.enabled:
                            vision.reset_mood()
                        print(f"[Mood] Logged: {zone}/{emotion}")

                    elif action == "consent_accepted":
                        consent_mgr.give()
                        print("[Consent] Accepted and saved")

                    elif action == "calm_down_exit":
                        if vision.enabled:
                            vision.reset_mood()
                        print("[CalmDown] Exited by touch")

                    elif action == "response_dismissed":
                        # Reset mood when returning to home screen
                        if vision.enabled:
                            vision.reset_mood()

                    elif action == "back_to_home":
                        # Reset mood when going back to home
                        if vision.enabled:
                            vision.reset_mood()

        # ── Vision state ──────────────────────────────────────
        if vision.enabled:
            vs = vision.get_state()
            ui.face_detected = vs["face_detected"]
            ui.suggested_zone = vs["zone"] if vs["face_detected"] else None

            # Calm down trigger
            should_trigger = calm_monitor.update(vs["zone"], ui.state == STATE_CALM)
            if should_trigger and ui.state == STATE_HOME:
                ui.trigger_calm_down()
                print("[CalmDown] Auto-triggered (90s red zone)")

            # Auto-exit calm down
            if ui.state == STATE_CALM and calm_monitor.should_auto_exit(vs["zone"]):
                ui.state = STATE_HOME
                print("[CalmDown] Auto-exited (zone shifted)")

        # ── Update & Draw ─────────────────────────────────────
        ui.update(dt)
        ui.draw(screen)
        pygame.display.flip()

    # ── Cleanup ───────────────────────────────────────────────
    print("[Main] Shutting down...")
    if vision.enabled:
        vision.stop()
    mood_logger.close()
    pygame.quit()
    print("[Main] Done")
    sys.exit(0)


if __name__ == "__main__":
    main()
