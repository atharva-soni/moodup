"""
Pygame Touch UI — zone grid, emotion picker, response display, state machine.
States: CONSENT → HOME → EMOTIONS → RESPONSE → (HOME)
        HOME → CALM_DOWN → HOME (auto-triggered or manual)
"""
import pygame
import math
import time
import numpy as np
import cv2

# UI States
STATE_CONSENT  = "consent"
STATE_HOME     = "home"
STATE_EMOTIONS = "emotions"
STATE_RESPONSE = "response"
STATE_CALM     = "calm_down"

# Zone display order (2x2 grid: top-left, top-right, bottom-left, bottom-right)
ZONE_ORDER = ["red", "blue", "yellow", "green"]

# Emotion display labels (human-readable)
EMOTION_LABELS = {
    "furious": "Furious", "nervous": "Nervous", "worried": "Worried", "angry": "Angry",
    "cheerful": "Cheerful", "ecstatic": "Ecstatic", "happy": "Happy", "excited": "Excited",
    "lonely": "Lonely", "sad": "Sad", "hopeless": "Hopeless", "disappointed": "Disappointed",
    "at_ease": "At Ease", "content": "Content", "calm": "Calm", "serene": "Serene",
}

# Zone colors (RGB)
ZONE_COLORS = {
    "red":    (192,  57,  43),
    "blue":   ( 36, 113, 163),
    "yellow": (201, 168,  13),
    "green":  ( 30, 132,  73),
}

# Lighter versions for highlights
def _lighten(color, amount=50):
    return tuple(max(0, min(255, c + amount)) for c in color)

# Darker for text backgrounds
BG_DARK = (26, 26, 46)
BG_SCREEN = (15, 15, 30)


class MoodUI:
    def __init__(self, cfg, response_lib):
        self.cfg = cfg
        self.lib = response_lib
        self.W = cfg["display"]["width"]
        self.H = cfg["display"]["height"]
        self.HEADER_H = 80

        # State
        self.state = STATE_CONSENT if cfg["privacy"]["consent_required"] else STATE_HOME
        self.selected_zone = None
        self.selected_emotion = None
        self.response_text = ""
        self.response_time = 0
        self.suggested_zone = None  # from vision (passive)
        self.face_detected = False  # from vision
        self._vision_ref = None  # set by main.py for debug overlay
        self._calm_start = 0
        self._anim_t = 0.0

        # Fonts
        self._init_fonts()

        # Precompute tile rects
        self._build_tile_rects()

    def _init_fonts(self):
        pygame.font.init()
        # Try to load Noto for emoji, fallback to DejaVu
        self.font_header = pygame.font.SysFont("DejaVu Sans", self.cfg["ui"]["font_size_header"], bold=True)
        self.font_tile = pygame.font.SysFont("DejaVu Sans", self.cfg["ui"]["font_size_tile"], bold=True)
        self.font_tile_desc = pygame.font.SysFont("DejaVu Sans", 16)
        self.font_response = pygame.font.SysFont("DejaVu Sans", 20)
        self.font_small = pygame.font.SysFont("DejaVu Sans", 14)
        self.font_breathe = pygame.font.SysFont("DejaVu Sans", 24, bold=True)
        self.font_consent = pygame.font.SysFont("DejaVu Sans", 18)
        self.font_consent_title = pygame.font.SysFont("DejaVu Sans", 26, bold=True)

    def _build_tile_rects(self):
        """Precompute 2x2 tile rects for zone and emotion grids."""
        tile_w = self.W // 2
        tile_h = (self.H - self.HEADER_H) // 2
        self.tile_rects = []
        for i in range(4):
            col = i % 2
            row = i // 2
            x = col * tile_w
            y = self.HEADER_H + row * tile_h
            self.tile_rects.append(pygame.Rect(x, y, tile_w, tile_h))
        self.tile_w = tile_w
        self.tile_h = tile_h

    def handle_touch(self, pos):
        """Process a touch event at (x, y). Returns action string or None."""
        x, y = pos

        if self.state == STATE_CONSENT:
            # Tap anywhere on the OK button area (bottom center)
            ok_rect = pygame.Rect(self.W // 2 - 100, self.H - 100, 200, 60)
            if ok_rect.collidepoint(x, y):
                self.state = STATE_HOME
                return "consent_accepted"

        elif self.state == STATE_HOME:
            for i, rect in enumerate(self.tile_rects):
                if rect.collidepoint(x, y):
                    self.selected_zone = ZONE_ORDER[i]
                    self.state = STATE_EMOTIONS
                    return f"zone_selected:{self.selected_zone}"

        elif self.state == STATE_EMOTIONS:
            # Back button (top-left corner)
            back_rect = pygame.Rect(0, 0, 80, self.HEADER_H)
            if back_rect.collidepoint(x, y):
                self.state = STATE_HOME
                self.selected_zone = None
                return "back_to_home"
            # Emotion tiles
            emotions = self.lib.emotions_for_zone(self.selected_zone)
            for i, rect in enumerate(self.tile_rects):
                if i < len(emotions) and rect.collidepoint(x, y):
                    self.selected_emotion = emotions[i]
                    self.response_text = self.lib.get(self.selected_emotion)
                    self.response_time = time.time()
                    self.state = STATE_RESPONSE
                    return f"emotion_selected:{self.selected_emotion}"

        elif self.state == STATE_RESPONSE:
            # Any touch returns home
            self.state = STATE_HOME
            self.selected_zone = None
            self.selected_emotion = None
            return "response_dismissed"

        elif self.state == STATE_CALM:
            # Any touch exits calm down
            self.state = STATE_HOME
            self._calm_start = 0
            return "calm_down_exit"

        return None

    def trigger_calm_down(self):
        """Called by vision module when 90s red-zone sustained."""
        if self.state == STATE_HOME:
            self.state = STATE_CALM
            self._calm_start = time.time()

    def update(self, dt):
        """Called every frame. Handle timeouts and animations."""
        self._anim_t = (self._anim_t + dt) % 1000.0  # wrap to avoid float precision loss

        # Auto-return from response screen
        if self.state == STATE_RESPONSE:
            elapsed = time.time() - self.response_time
            timeout = self.cfg["ui"]["response_display_seconds"]
            if elapsed >= timeout:
                self.state = STATE_HOME
                self.selected_zone = None
                self.selected_emotion = None
                # Reset vision mood so stale suggestion doesn't reappear
                if self._vision_ref is not None:
                    self._vision_ref.reset_mood()

    def draw(self, screen):
        """Render the current state to the pygame screen."""
        screen.fill(BG_SCREEN)

        if self.state == STATE_CONSENT:
            self._draw_consent(screen)
        elif self.state == STATE_HOME:
            self._draw_header(screen, self.cfg["ui"]["header_text"])
            self._draw_zone_grid(screen)
            self._draw_suggestion_banner(screen)
            self._draw_camera_indicator(screen)
            self._draw_debug_overlay(screen)
        elif self.state == STATE_EMOTIONS:
            zone_label = self.cfg["ui"]["zone_labels"].get(self.selected_zone, "")
            self._draw_header(screen, f"I feel {zone_label}...")
            self._draw_emotion_grid(screen)
            self._draw_back_button(screen)
            self._draw_camera_indicator(screen)
            self._draw_debug_overlay(screen)
        elif self.state == STATE_RESPONSE:
            self._draw_response(screen)
            self._draw_camera_indicator(screen)
        elif self.state == STATE_CALM:
            self._draw_calm_down(screen)

    def _draw_header(self, screen, text):
        pygame.draw.rect(screen, BG_DARK, (0, 0, self.W, self.HEADER_H))
        surf = self.font_header.render(text, True, (255, 255, 255))
        screen.blit(surf, (self.W // 2 - surf.get_width() // 2,
                           self.HEADER_H // 2 - surf.get_height() // 2))

    def _draw_zone_grid(self, screen):
        for i, zone_key in enumerate(ZONE_ORDER):
            rect = self.tile_rects[i]
            color = ZONE_COLORS[zone_key]

            # Pulsing glow if vision suggests this zone
            if self.suggested_zone == zone_key:
                pulse = 0.5 + 0.5 * math.sin(self._anim_t * 3.0)
                glow_amount = int(25 + 35 * pulse)
                glow_color = _lighten(color, glow_amount)
                pygame.draw.rect(screen, glow_color, rect)
                border_w = 3 + int(2 * pulse)
                pygame.draw.rect(screen, (255, 255, 255), rect, border_w)
            else:
                pygame.draw.rect(screen, color, rect)

            # Grid lines
            pygame.draw.rect(screen, (0, 0, 0), rect, 2)

            # Zone label
            label = self.cfg["ui"]["zone_labels"].get(zone_key, zone_key.upper())
            label_surf = self.font_tile.render(label, True, (255, 255, 255))
            lx = rect.centerx - label_surf.get_width() // 2
            ly = rect.centery - 5
            screen.blit(label_surf, (lx, ly))

            # Description below label
            desc = self.cfg["ui"]["zone_descriptions"].get(zone_key, "")
            if desc:
                desc_surf = self.font_tile_desc.render(desc, True, (220, 220, 220))
                dx = rect.centerx - desc_surf.get_width() // 2
                screen.blit(desc_surf, (dx, ly + label_surf.get_height() + 6))

    def _draw_emotion_grid(self, screen):
        emotions = self.lib.emotions_for_zone(self.selected_zone)
        color = ZONE_COLORS.get(self.selected_zone, (100, 100, 100))

        for i, rect in enumerate(self.tile_rects):
            if i >= len(emotions):
                break
            emo = emotions[i]

            # Slightly varied shade per tile
            shade = _lighten(color, (i % 2) * 20 - 10)
            pygame.draw.rect(screen, shade, rect)
            pygame.draw.rect(screen, (0, 0, 0), rect, 2)

            # Emotion label
            label = EMOTION_LABELS.get(emo, emo.replace("_", " ").title())
            label_surf = self.font_tile.render(label, True, (255, 255, 255))
            lx = rect.centerx - label_surf.get_width() // 2
            ly = rect.centery - label_surf.get_height() // 2
            screen.blit(label_surf, (lx, ly))

    def _draw_back_button(self, screen):
        # Small back arrow in header area
        back_surf = self.font_small.render("< Back", True, (200, 200, 200))
        screen.blit(back_surf, (12, self.HEADER_H // 2 - back_surf.get_height() // 2))

    def _draw_response(self, screen):
        zone = self.lib.zone_for(self.selected_emotion)
        color = ZONE_COLORS.get(zone, (100, 100, 100))

        # Full screen zone color (subdued)
        subdued = tuple(c // 2 for c in color)
        screen.fill(subdued)

        # Emotion label at top
        label = EMOTION_LABELS.get(self.selected_emotion, self.selected_emotion)
        zone_label = self.cfg["ui"]["zone_labels"].get(zone, "")
        header_text = f"You feel: {label}"
        header_surf = self.font_header.render(header_text, True, (255, 255, 255))
        screen.blit(header_surf, (self.W // 2 - header_surf.get_width() // 2, 40))

        # Response text (word-wrap)
        self._draw_wrapped_text(screen, self.response_text, self.font_response,
                                (255, 255, 255), self.W // 2, self.H // 2 - 30,
                                max_width=self.W - 80)

        # Tap to continue hint
        elapsed = time.time() - self.response_time
        timeout = self.cfg["ui"]["response_display_seconds"]
        remaining = max(0, int(timeout - elapsed))
        hint = f"Tap anywhere to go back ({remaining}s)"
        hint_surf = self.font_small.render(hint, True, (200, 200, 200))
        screen.blit(hint_surf, (self.W // 2 - hint_surf.get_width() // 2, self.H - 50))

    def _draw_wrapped_text(self, screen, text, font, color, cx, cy, max_width):
        """Render text with word-wrapping, centered at (cx, cy)."""
        words = text.split()
        lines = []
        current = ""
        for word in words:
            test = f"{current} {word}".strip()
            if font.size(test)[0] <= max_width:
                current = test
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)

        line_height = font.get_linesize()
        total_height = len(lines) * line_height
        start_y = cy - total_height // 2

        for i, line in enumerate(lines):
            surf = font.render(line, True, color)
            screen.blit(surf, (cx - surf.get_width() // 2, start_y + i * line_height))

    def _draw_calm_down(self, screen):
        """Full-screen calming display with breathing circle."""
        # Soft dark blue-green background
        screen.fill((10, 25, 40))

        # Breathing circle
        cycle = self.cfg["calm_down"]["breathing_cycle_seconds"]
        t = self._anim_t
        phase = (t % (cycle * 2)) / (cycle * 2)  # 0..1 full cycle

        if phase < 0.5:
            # Inhale: expanding
            progress = phase * 2  # 0..1
            label = "Breathe in..."
        else:
            # Exhale: contracting
            progress = 1.0 - (phase - 0.5) * 2  # 1..0
            label = "Breathe out..."

        # Smooth easing
        eased = 0.5 - 0.5 * math.cos(progress * math.pi)

        radius = int(60 + 100 * eased)
        alpha = int(80 + 120 * eased)

        cx, cy = self.W // 2, self.H // 2 - 30

        # Draw circle with alpha
        circle_surf = pygame.Surface((radius * 2 + 20, radius * 2 + 20), pygame.SRCALPHA)
        pygame.draw.circle(circle_surf, (125, 211, 252, alpha),
                           (radius + 10, radius + 10), radius)
        screen.blit(circle_surf, (cx - radius - 10, cy - radius - 10))

        # Breathing label
        label_surf = self.font_breathe.render(label, True, (125, 211, 252))
        screen.blit(label_surf, (cx - label_surf.get_width() // 2, cy + radius + 40))

        # "Tap to exit" hint
        hint_surf = self.font_small.render("Tap anywhere when you feel ready", True, (80, 80, 100))
        screen.blit(hint_surf, (cx - hint_surf.get_width() // 2, self.H - 40))

    def _draw_consent(self, screen):
        """First-use consent screen."""
        screen.fill(BG_DARK)

        # Title
        title_surf = self.font_consent_title.render("Welcome to M∞d Up", True, (125, 211, 252))
        screen.blit(title_surf, (self.W // 2 - title_surf.get_width() // 2, 60))

        # Consent text (multi-line)
        text = self.cfg["privacy"]["consent_text"]
        lines = text.split("\n")
        y = 140
        for line in lines:
            if line.strip():
                surf = self.font_consent.render(line.strip(), True, (200, 200, 210))
                screen.blit(surf, (self.W // 2 - surf.get_width() // 2, y))
            y += 36

        # OK button
        ok_rect = pygame.Rect(self.W // 2 - 100, self.H - 100, 200, 60)
        pygame.draw.rect(screen, (30, 132, 73), ok_rect, border_radius=12)
        ok_surf = self.font_tile.render("OK", True, (255, 255, 255))
        screen.blit(ok_surf, (ok_rect.centerx - ok_surf.get_width() // 2,
                               ok_rect.centery - ok_surf.get_height() // 2))

    def _draw_camera_indicator(self, screen):
        """Green dot + text when camera is active. Face icon when face detected."""
        if not (self.cfg["camera"]["show_indicator"] and self.cfg["camera"]["enabled"]):
            return

        x_right = self.W - 20

        # Camera active dot
        pygame.draw.circle(screen, (30, 200, 30), (x_right, 15), 6)
        ind_surf = self.font_small.render("CAM", True, (30, 200, 30))
        screen.blit(ind_surf, (x_right - 35, 6))

        # Face detected indicator
        if self.face_detected:
            face_color = (30, 200, 30)
            face_label = "FACE"
        else:
            face_color = (120, 120, 120)
            face_label = "NO FACE"
        face_surf = self.font_small.render(face_label, True, face_color)
        screen.blit(face_surf, (x_right - 35 - face_surf.get_width() - 12, 6))

    def _draw_suggestion_banner(self, screen):
        """Show 'You might be feeling...' banner when vision detects a zone."""
        if not self.cfg["camera"].get("show_suggestion_banner", True):
            return
        if not self.suggested_zone or not self.face_detected:
            return

        zone_label = self.cfg["ui"]["zone_labels"].get(self.suggested_zone, "")
        zone_color = ZONE_COLORS.get(self.suggested_zone, (100, 100, 100))
        text = f"You might be feeling {zone_label}"

        # Banner background — semi-transparent bar at bottom of header
        banner_h = 32
        banner_y = self.HEADER_H - banner_h
        banner_surf = pygame.Surface((self.W, banner_h), pygame.SRCALPHA)
        pulse = 0.5 + 0.5 * math.sin(self._anim_t * 2.5)
        alpha = int(160 + 60 * pulse)
        banner_surf.fill((*zone_color, alpha))
        screen.blit(banner_surf, (0, banner_y))

        # Text
        text_surf = self.font_small.render(text, True, (255, 255, 255))
        screen.blit(text_surf, (self.W // 2 - text_surf.get_width() // 2,
                                banner_y + banner_h // 2 - text_surf.get_height() // 2))

    def _draw_debug_overlay(self, screen):
        """PiP camera feed with face box and zone label (test mode only)."""
        if not self.cfg["camera"].get("debug_overlay", False):
            return
        if self._vision_ref is None:
            return

        frame_bgr = self._vision_ref.get_debug_frame()
        if frame_bgr is None:
            return

        ow = self.cfg["camera"].get("debug_overlay_width", 160)
        oh = self.cfg["camera"].get("debug_overlay_height", 120)

        # Resize and convert BGR → RGB for Pygame
        small = cv2.resize(frame_bgr, (ow, oh))
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

        # numpy (H, W, 3) → pygame surface
        surf = pygame.surfarray.make_surface(np.transpose(rgb, (1, 0, 2)))

        # Draw border
        border = 2
        bx = self.W - ow - 10
        by = 28
        pygame.draw.rect(screen, (255, 255, 255), (bx - border, by - border,
                                                     ow + border * 2, oh + border * 2), border)
        screen.blit(surf, (bx, by))

        # Label
        state = self._vision_ref.get_state()
        fps_txt = f"{state['fps']:.1f}fps"
        lbl_surf = self.font_small.render(fps_txt, True, (255, 255, 0))
        screen.blit(lbl_surf, (bx, by + oh + 4))
