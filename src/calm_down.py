"""
Calm Down Mode trigger logic.
Monitors vision zone for sustained red-zone without touch.
Triggers UI calm_down state after configurable threshold (default 90s).
Auto-exits if zone shifts away from red for auto_exit_seconds (default 30s).
"""
import time


class CalmDownMonitor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.enabled = cfg["calm_down"]["enabled"]
        trigger = cfg["calm_down"]["red_zone_trigger_seconds"]
        trigger_min = cfg["calm_down"].get("red_zone_trigger_min", 30)
        trigger_max = cfg["calm_down"].get("red_zone_trigger_max", 180)
        self.trigger_seconds = max(trigger_min, min(trigger_max, trigger))
        if trigger != self.trigger_seconds:
            print(f"[CalmDown] Trigger clamped: {trigger}s -> {self.trigger_seconds}s (range {trigger_min}-{trigger_max}s)")
        self.auto_exit_seconds = cfg["calm_down"]["auto_exit_seconds"]

        self._red_start = None      # When sustained red zone began
        self._last_touch_time = time.time()
        self._non_red_start = None  # When zone shifted away from red (for auto-exit)
        self._triggered = False

    def on_touch(self):
        """Reset touch timer on any user interaction."""
        self._last_touch_time = time.time()
        self._red_start = None
        self._triggered = False

    def update(self, vision_zone, is_calm_active):
        """
        Called every frame with the current vision zone.
        Returns True if calm down should be triggered.
        """
        if not self.enabled:
            return False

        now = time.time()

        # Don't re-trigger while calm down is active
        if is_calm_active:
            return False

        # Track sustained red zone with no touch
        if vision_zone == "red":
            if self._red_start is None:
                self._red_start = now

            no_touch_duration = now - self._last_touch_time
            red_duration = now - self._red_start

            if red_duration >= self.trigger_seconds and no_touch_duration >= self.trigger_seconds:
                if not self._triggered:
                    self._triggered = True
                    return True
        else:
            self._red_start = None

        return False

    def should_auto_exit(self, vision_zone):
        """Check if calm down should auto-exit because zone shifted."""
        if vision_zone != "red":
            if self._non_red_start is None:
                self._non_red_start = time.time()
            elif time.time() - self._non_red_start >= self.auto_exit_seconds:
                self._non_red_start = None
                self._triggered = False
                return True
        else:
            self._non_red_start = None
        return False
