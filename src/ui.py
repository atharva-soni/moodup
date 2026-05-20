"""
Pygame Touch UI — zone grid, emotion picker, response display, admin, state machine.
States: CONSENT → HOME → EMOTIONS → RESPONSE → (HOME)
        HOME → CALM_DOWN → HOME (auto-triggered or manual)
        HOME → ADMIN_PIN → ADMIN_DASHBOARD → HOME
"""
import pygame
import math
import time
import numpy as np
import cv2
from datetime import datetime, timedelta

# UI States
STATE_CONSENT  = "consent"
STATE_HOME     = "home"
STATE_EMOTIONS = "emotions"
STATE_RESPONSE = "response"
STATE_CALM     = "calm_down"
STATE_ADMIN_PIN = "admin_pin"
STATE_ADMIN_DASH = "admin_dashboard"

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

def _lighten(color, amount=50):
    return tuple(max(0, min(255, c + amount)) for c in color)

BG_DARK = (26, 26, 46)
BG_SCREEN = (15, 15, 30)


class MoodUI:
    def __init__(self, cfg, response_lib, content_lib=None):
        self.cfg = cfg
        self.lib = response_lib
        self.content_lib = content_lib
        self.W = cfg["display"]["width"]
        self.H = cfg["display"]["height"]
        self.HEADER_H = 80

        # State
        self.state = STATE_CONSENT if cfg["privacy"]["consent_required"] else STATE_HOME
        self.selected_zone = None
        self.selected_emotion = None
        self.response_text = ""
        self.response_time = 0
        self.suggested_zone = None
        self.face_detected = False
        self._vision_ref = None
        self._calm_start = 0
        self._anim_t = 0.0

        # Response mode: "upset" (red/yellow) or "positive" (blue/green)
        self._response_mode = None
        self._bonus_text = None      # joke, fun fact, or affirmation
        self._bonus_type = None      # "joke", "fun_fact", "affirmation", or None
        self._fun_fact_rect = None
        self._affirm_rect = None

        # Zone count overlay (updated by main.py)
        self.zone_today_counts = {"red": 0, "blue": 0, "yellow": 0, "green": 0}

        # Admin PIN entry
        self._pin_entry = ""
        self._pin_error = False
        self._pin_error_time = 0
        self._numpad_rects = []  # built in _draw_admin_pin

        # Admin dashboard
        self._admin_date = datetime.now().strftime("%Y-%m-%d")
        self._admin_counts = {}
        self._admin_prev_rect = None
        self._admin_next_rect = None
        self._admin_back_rect = None

        # Mood logger ref (set by main.py)
        self._mood_logger = None

        # Gear icon rect — positioned left of FACE/CAM indicators to avoid overlap
        self._gear_rect = pygame.Rect(self.W - 160, 4, 36, 36)

        # Fonts
        self._init_fonts()
        self._build_tile_rects()

    def _init_fonts(self):
        pygame.font.init()
        self.font_header = pygame.font.SysFont("DejaVu Sans", self.cfg["ui"]["font_size_header"], bold=True)
        self.font_tile = pygame.font.SysFont("DejaVu Sans", self.cfg["ui"]["font_size_tile"], bold=True)
        self.font_tile_desc = pygame.font.SysFont("DejaVu Sans", 16)
        self.font_response = pygame.font.SysFont("DejaVu Sans", 20)
        self.font_small = pygame.font.SysFont("DejaVu Sans", 14)
        self.font_breathe = pygame.font.SysFont("DejaVu Sans", 24, bold=True)
        self.font_consent = pygame.font.SysFont("DejaVu Sans", 18)
        self.font_consent_title = pygame.font.SysFont("DejaVu Sans", 26, bold=True)
        self.font_pin = pygame.font.SysFont("DejaVu Sans", 36, bold=True)
        self.font_pin_btn = pygame.font.SysFont("DejaVu Sans", 28, bold=True)
        self.font_bonus = pygame.font.SysFont("DejaVu Sans", 17)
        self.font_bonus_label = pygame.font.SysFont("DejaVu Sans", 15, bold=True)
        self.font_bar_label = pygame.font.SysFont("DejaVu Sans", 16, bold=True)
        self.font_bar_count = pygame.font.SysFont("DejaVu Sans", 20, bold=True)
        self.font_admin_title = pygame.font.SysFont("DejaVu Sans", 24, bold=True)
        self.font_admin_date = pygame.font.SysFont("DejaVu Sans", 20)

    def _build_tile_rects(self):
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

    # ── Touch handling ─────────────────────────────────────────

    def handle_touch(self, pos):
        x, y = pos

        if self.state == STATE_CONSENT:
            ok_rect = pygame.Rect(self.W // 2 - 100, self.H - 100, 200, 60)
            if ok_rect.collidepoint(x, y):
                self.state = STATE_HOME
                return "consent_accepted"

        elif self.state == STATE_HOME:
            # Gear icon → admin
            if self._gear_rect.collidepoint(x, y):
                if self.cfg.get("admin", {}).get("pin_enabled", True):
                    self._pin_entry = ""
                    self._pin_error = False
                    self.state = STATE_ADMIN_PIN
                else:
                    self._enter_admin_dashboard()
                return "admin_request"
            # Zone tiles
            for i, rect in enumerate(self.tile_rects):
                if rect.collidepoint(x, y):
                    self.selected_zone = ZONE_ORDER[i]
                    self.state = STATE_EMOTIONS
                    return f"zone_selected:{self.selected_zone}"

        elif self.state == STATE_EMOTIONS:
            back_rect = pygame.Rect(0, 0, 80, self.HEADER_H)
            if back_rect.collidepoint(x, y):
                self.state = STATE_HOME
                self.selected_zone = None
                return "back_to_home"
            emotions = self.lib.emotions_for_zone(self.selected_zone)
            for i, rect in enumerate(self.tile_rects):
                if i < len(emotions) and rect.collidepoint(x, y):
                    self.selected_emotion = emotions[i]
                    self.response_text = self.lib.get(self.selected_emotion)
                    self.response_time = time.time()
                    self.state = STATE_RESPONSE
                    # Set response mode based on zone
                    zone = self.lib.zone_for(self.selected_emotion)
                    if zone in ("red", "yellow"):
                        self._response_mode = "upset"
                        self._bonus_text = self.content_lib.random_joke() if self.content_lib else None
                        self._bonus_type = "joke"
                    else:
                        self._response_mode = "positive"
                        self._bonus_text = None
                        self._bonus_type = None
                    return f"emotion_selected:{self.selected_emotion}"

        elif self.state == STATE_RESPONSE:
            # For positive zones: check fun fact / affirmation buttons before dismissing
            if self._response_mode == "positive" and self._bonus_type is None:
                if self._fun_fact_rect and self._fun_fact_rect.collidepoint(x, y):
                    self._bonus_text = self.content_lib.random_fun_fact() if self.content_lib else "No content available."
                    self._bonus_type = "fun_fact"
                    self.response_time = time.time()  # reset timer
                    return "fun_fact_selected"
                if self._affirm_rect and self._affirm_rect.collidepoint(x, y):
                    self._bonus_text = self.content_lib.random_affirmation() if self.content_lib else "You are amazing."
                    self._bonus_type = "affirmation"
                    self.response_time = time.time()  # reset timer
                    return "affirmation_selected"
            # Any other tap → home
            self.state = STATE_HOME
            self.selected_zone = None
            self.selected_emotion = None
            self._response_mode = None
            self._bonus_text = None
            self._bonus_type = None
            return "response_dismissed"

        elif self.state == STATE_CALM:
            self.state = STATE_HOME
            self._calm_start = 0
            return "calm_down_exit"

        elif self.state == STATE_ADMIN_PIN:
            return self._handle_pin_touch(x, y)

        elif self.state == STATE_ADMIN_DASH:
            return self._handle_admin_dash_touch(x, y)

        return None

    def _handle_pin_touch(self, x, y):
        for digit, rect in self._numpad_rects:
            if rect.collidepoint(x, y):
                if digit == "C":  # cancel
                    self.state = STATE_HOME
                    self._pin_entry = ""
                    return "admin_cancelled"
                elif digit == "⌫":  # backspace
                    self._pin_entry = self._pin_entry[:-1]
                    self._pin_error = False
                else:
                    self._pin_entry += digit
                    self._pin_error = False
                    if len(self._pin_entry) == 4:
                        expected = self.cfg.get("admin", {}).get("pin", "1234")
                        if self._pin_entry == expected:
                            self._enter_admin_dashboard()
                            return "admin_authenticated"
                        else:
                            self._pin_error = True
                            self._pin_error_time = time.time()
                            self._pin_entry = ""
                return None
        return None

    def _enter_admin_dashboard(self):
        self._admin_date = datetime.now().strftime("%Y-%m-%d")
        if self._mood_logger:
            self._admin_counts = self._mood_logger.zone_counts_for_date(self._admin_date)
        self.state = STATE_ADMIN_DASH

    def _handle_admin_dash_touch(self, x, y):
        if self._admin_back_rect and self._admin_back_rect.collidepoint(x, y):
            self.state = STATE_HOME
            return "admin_closed"
        if self._admin_prev_rect and self._admin_prev_rect.collidepoint(x, y):
            dt = datetime.strptime(self._admin_date, "%Y-%m-%d") - timedelta(days=1)
            self._admin_date = dt.strftime("%Y-%m-%d")
            if self._mood_logger:
                self._admin_counts = self._mood_logger.zone_counts_for_date(self._admin_date)
            return None
        if self._admin_next_rect and self._admin_next_rect.collidepoint(x, y):
            dt = datetime.strptime(self._admin_date, "%Y-%m-%d") + timedelta(days=1)
            today = datetime.now().strftime("%Y-%m-%d")
            if dt.strftime("%Y-%m-%d") <= today:
                self._admin_date = dt.strftime("%Y-%m-%d")
                if self._mood_logger:
                    self._admin_counts = self._mood_logger.zone_counts_for_date(self._admin_date)
            return None
        return None

    def trigger_calm_down(self):
        if self.state == STATE_HOME:
            self.state = STATE_CALM
            self._calm_start = time.time()

    def update(self, dt):
        self._anim_t = (self._anim_t + dt) % 1000.0

        if self.state == STATE_RESPONSE:
            elapsed = time.time() - self.response_time
            timeout = self.cfg["ui"]["response_display_seconds"]
            if elapsed >= timeout:
                self.state = STATE_HOME
                self.selected_zone = None
                self.selected_emotion = None
                self._response_mode = None
                self._bonus_text = None
                self._bonus_type = None
                self._fun_fact_rect = None
                self._affirm_rect = None
                if self._vision_ref is not None:
                    self._vision_ref.reset_mood()

    # ── Drawing ────────────────────────────────────────────────

    def draw(self, screen):
        screen.fill(BG_SCREEN)

        if self.state == STATE_CONSENT:
            self._draw_consent(screen)
        elif self.state == STATE_HOME:
            self._draw_header(screen, self.cfg["ui"]["header_text"])
            self._draw_zone_grid(screen)
            self._draw_suggestion_banner(screen)
            self._draw_gear_icon(screen)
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
        elif self.state == STATE_ADMIN_PIN:
            self._draw_admin_pin(screen)
        elif self.state == STATE_ADMIN_DASH:
            self._draw_admin_dashboard(screen)

    def _draw_header(self, screen, text):
        pygame.draw.rect(screen, BG_DARK, (0, 0, self.W, self.HEADER_H))
        surf = self.font_header.render(text, True, (255, 255, 255))
        screen.blit(surf, (self.W // 2 - surf.get_width() // 2,
                           self.HEADER_H // 2 - surf.get_height() // 2))

    def _draw_gear_icon(self, screen):
        # Small gear symbol in header, to the left of camera indicator
        gear_surf = self.font_small.render("\u2699", True, (180, 180, 200))
        screen.blit(gear_surf, (self._gear_rect.x + 8,
                                self._gear_rect.y + 8))

    def _draw_zone_grid(self, screen):
        show_counts = self.cfg["ui"].get("show_zone_counts", True)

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

            pygame.draw.rect(screen, (0, 0, 0), rect, 2)

            # Zone label
            label = self.cfg["ui"]["zone_labels"].get(zone_key, zone_key.upper())
            label_surf = self.font_tile.render(label, True, (255, 255, 255))
            lx = rect.centerx - label_surf.get_width() // 2
            ly = rect.centery - 5
            screen.blit(label_surf, (lx, ly))

            # Description
            desc = self.cfg["ui"]["zone_descriptions"].get(zone_key, "")
            if desc:
                desc_surf = self.font_tile_desc.render(desc, True, (220, 220, 220))
                dx = rect.centerx - desc_surf.get_width() // 2
                screen.blit(desc_surf, (dx, ly + label_surf.get_height() + 6))

            # Zone count overlay (top-left badge)
            if show_counts:
                count = self.zone_today_counts.get(zone_key, 0)
                if count > 0:
                    count_str = str(count)
                    count_surf = self.font_small.render(count_str, True, (255, 255, 255))
                    cw, ch = count_surf.get_size()
                    badge_r = max(cw, ch) // 2 + 6
                    badge_cx = rect.x + 20
                    badge_cy = rect.y + 20
                    # Semi-transparent circle
                    badge_surf = pygame.Surface((badge_r * 2, badge_r * 2), pygame.SRCALPHA)
                    pygame.draw.circle(badge_surf, (0, 0, 0, 140), (badge_r, badge_r), badge_r)
                    screen.blit(badge_surf, (badge_cx - badge_r, badge_cy - badge_r))
                    screen.blit(count_surf, (badge_cx - cw // 2, badge_cy - ch // 2))

    def _draw_emotion_grid(self, screen):
        emotions = self.lib.emotions_for_zone(self.selected_zone)
        color = ZONE_COLORS.get(self.selected_zone, (100, 100, 100))

        for i, rect in enumerate(self.tile_rects):
            if i >= len(emotions):
                break
            emo = emotions[i]
            shade = _lighten(color, (i % 2) * 20 - 10)
            pygame.draw.rect(screen, shade, rect)
            pygame.draw.rect(screen, (0, 0, 0), rect, 2)

            label = EMOTION_LABELS.get(emo, emo.replace("_", " ").title())
            label_surf = self.font_tile.render(label, True, (255, 255, 255))
            lx = rect.centerx - label_surf.get_width() // 2
            ly = rect.centery - label_surf.get_height() // 2
            screen.blit(label_surf, (lx, ly))

    def _draw_back_button(self, screen):
        back_surf = self.font_small.render("< Back", True, (200, 200, 200))
        screen.blit(back_surf, (12, self.HEADER_H // 2 - back_surf.get_height() // 2))

    def _draw_response(self, screen):
        zone = self.lib.zone_for(self.selected_emotion)
        color = ZONE_COLORS.get(zone, (100, 100, 100))
        subdued = tuple(c // 2 for c in color)
        screen.fill(subdued)

        # Emotion label at top
        label = EMOTION_LABELS.get(self.selected_emotion, self.selected_emotion)
        header_text = f"You feel: {label}"
        header_surf = self.font_header.render(header_text, True, (255, 255, 255))
        screen.blit(header_surf, (self.W // 2 - header_surf.get_width() // 2, 30))

        # Main response text — shifted up to make room for bonus content
        response_cy = self.H // 2 - 80 if self._response_mode else self.H // 2 - 30
        self._draw_wrapped_text(screen, self.response_text, self.font_response,
                                (255, 255, 255), self.W // 2, response_cy,
                                max_width=self.W - 80)

        # Bonus content area
        bonus_y = self.H // 2 + 20

        if self._response_mode == "upset" and self._bonus_text:
            # Draw divider line (semi-transparent via surface blit)
            div_surf = pygame.Surface((self.W // 2, 1), pygame.SRCALPHA)
            div_surf.fill((255, 255, 255, 80))
            screen.blit(div_surf, (self.W // 4, bonus_y - 10))
            # Label
            lbl_surf = self.font_bonus_label.render("Here's something to make you smile:", True, (255, 220, 100))
            screen.blit(lbl_surf, (self.W // 2 - lbl_surf.get_width() // 2, bonus_y))
            # Joke text
            self._draw_wrapped_text(screen, self._bonus_text, self.font_bonus,
                                    (255, 255, 220), self.W // 2, bonus_y + 50,
                                    max_width=self.W - 100)

        elif self._response_mode == "positive":
            if self._bonus_type is None:
                # Show two choice buttons
                btn_w, btn_h = 180, 50
                gap = 40
                total_w = btn_w * 2 + gap
                bx1 = self.W // 2 - total_w // 2
                bx2 = bx1 + btn_w + gap
                by = bonus_y + 10

                self._fun_fact_rect = pygame.Rect(bx1, by, btn_w, btn_h)
                self._affirm_rect = pygame.Rect(bx2, by, btn_w, btn_h)

                # Fun Fact button (blue tint)
                pygame.draw.rect(screen, (36, 113, 163), self._fun_fact_rect, border_radius=10)
                ff_surf = self.font_bonus_label.render("Fun Fact", True, (255, 255, 255))
                screen.blit(ff_surf, (self._fun_fact_rect.centerx - ff_surf.get_width() // 2,
                                      self._fun_fact_rect.centery - ff_surf.get_height() // 2))

                # Affirmation button (green tint)
                pygame.draw.rect(screen, (30, 132, 73), self._affirm_rect, border_radius=10)
                af_surf = self.font_bonus_label.render("Affirmation", True, (255, 255, 255))
                screen.blit(af_surf, (self._affirm_rect.centerx - af_surf.get_width() // 2,
                                      self._affirm_rect.centery - af_surf.get_height() // 2))
            else:
                # Show chosen bonus content
                type_label = "Fun Fact:" if self._bonus_type == "fun_fact" else "Affirmation:"
                lbl_surf = self.font_bonus_label.render(type_label, True, (200, 255, 200))
                screen.blit(lbl_surf, (self.W // 2 - lbl_surf.get_width() // 2, bonus_y))
                self._draw_wrapped_text(screen, self._bonus_text, self.font_bonus,
                                        (220, 255, 220), self.W // 2, bonus_y + 45,
                                        max_width=self.W - 100)

        # Tap to continue hint
        elapsed = time.time() - self.response_time
        timeout = self.cfg["ui"]["response_display_seconds"]
        remaining = max(0, int(timeout - elapsed))
        hint = f"Tap anywhere to go back ({remaining}s)"
        hint_surf = self.font_small.render(hint, True, (200, 200, 200))
        screen.blit(hint_surf, (self.W // 2 - hint_surf.get_width() // 2, self.H - 40))

    def _draw_wrapped_text(self, screen, text, font, color, cx, cy, max_width):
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
        screen.fill((10, 25, 40))
        cycle = self.cfg["calm_down"]["breathing_cycle_seconds"]
        t = self._anim_t
        phase = (t % (cycle * 2)) / (cycle * 2)

        if phase < 0.5:
            progress = phase * 2
            label = "Breathe in..."
        else:
            progress = 1.0 - (phase - 0.5) * 2
            label = "Breathe out..."

        eased = 0.5 - 0.5 * math.cos(progress * math.pi)
        radius = int(60 + 100 * eased)
        alpha = int(80 + 120 * eased)
        cx, cy = self.W // 2, self.H // 2 - 30

        circle_surf = pygame.Surface((radius * 2 + 20, radius * 2 + 20), pygame.SRCALPHA)
        pygame.draw.circle(circle_surf, (125, 211, 252, alpha),
                           (radius + 10, radius + 10), radius)
        screen.blit(circle_surf, (cx - radius - 10, cy - radius - 10))

        label_surf = self.font_breathe.render(label, True, (125, 211, 252))
        screen.blit(label_surf, (cx - label_surf.get_width() // 2, cy + radius + 40))

        hint_surf = self.font_small.render("Tap anywhere when you feel ready", True, (80, 80, 100))
        screen.blit(hint_surf, (cx - hint_surf.get_width() // 2, self.H - 40))

    def _draw_consent(self, screen):
        screen.fill(BG_DARK)
        title_surf = self.font_consent_title.render("Welcome to M\u221ed Up", True, (125, 211, 252))
        screen.blit(title_surf, (self.W // 2 - title_surf.get_width() // 2, 60))

        text = self.cfg["privacy"]["consent_text"]
        lines = text.split("\n")
        y = 140
        for line in lines:
            if line.strip():
                surf = self.font_consent.render(line.strip(), True, (200, 200, 210))
                screen.blit(surf, (self.W // 2 - surf.get_width() // 2, y))
            y += 36

        ok_rect = pygame.Rect(self.W // 2 - 100, self.H - 100, 200, 60)
        pygame.draw.rect(screen, (30, 132, 73), ok_rect, border_radius=12)
        ok_surf = self.font_tile.render("OK", True, (255, 255, 255))
        screen.blit(ok_surf, (ok_rect.centerx - ok_surf.get_width() // 2,
                               ok_rect.centery - ok_surf.get_height() // 2))

    # ── Admin PIN ──────────────────────────────────────────────

    def _draw_admin_pin(self, screen):
        screen.fill(BG_DARK)

        # Title
        title_surf = self.font_admin_title.render("Enter Admin PIN", True, (200, 200, 220))
        screen.blit(title_surf, (self.W // 2 - title_surf.get_width() // 2, 40))

        # PIN dots
        dot_y = 100
        dot_spacing = 40
        total_dots_w = 4 * dot_spacing
        dot_start_x = self.W // 2 - total_dots_w // 2 + dot_spacing // 2
        for i in range(4):
            cx = dot_start_x + i * dot_spacing
            if i < len(self._pin_entry):
                pygame.draw.circle(screen, (125, 211, 252), (cx, dot_y), 14)
            else:
                pygame.draw.circle(screen, (80, 80, 100), (cx, dot_y), 14, 2)

        # Error message
        if self._pin_error and (time.time() - self._pin_error_time) < 2.0:
            err_surf = self.font_small.render("Incorrect PIN — try again", True, (255, 80, 80))
            screen.blit(err_surf, (self.W // 2 - err_surf.get_width() // 2, 135))

        # Number pad: 3x4 grid
        btn_size = 70
        gap = 12
        grid_w = 3 * btn_size + 2 * gap
        grid_start_x = self.W // 2 - grid_w // 2
        grid_start_y = 170

        pad_layout = [
            ["1", "2", "3"],
            ["4", "5", "6"],
            ["7", "8", "9"],
            ["C", "0", "\u232b"],  # Cancel, 0, Backspace
        ]

        self._numpad_rects = []
        for row_idx, row in enumerate(pad_layout):
            for col_idx, digit in enumerate(row):
                rx = grid_start_x + col_idx * (btn_size + gap)
                ry = grid_start_y + row_idx * (btn_size + gap)
                rect = pygame.Rect(rx, ry, btn_size, btn_size)
                self._numpad_rects.append((digit, rect))

                # Button color
                if digit == "C":
                    btn_color = (140, 50, 50)
                elif digit == "\u232b":
                    btn_color = (80, 80, 100)
                else:
                    btn_color = (50, 55, 75)

                pygame.draw.rect(screen, btn_color, rect, border_radius=8)
                digit_surf = self.font_pin_btn.render(digit, True, (255, 255, 255))
                screen.blit(digit_surf, (rect.centerx - digit_surf.get_width() // 2,
                                         rect.centery - digit_surf.get_height() // 2))

    # ── Admin Dashboard ────────────────────────────────────────

    def _draw_admin_dashboard(self, screen):
        screen.fill(BG_DARK)

        # Title
        title_surf = self.font_admin_title.render("Admin Dashboard", True, (200, 200, 220))
        screen.blit(title_surf, (self.W // 2 - title_surf.get_width() // 2, 20))

        # Back button
        self._admin_back_rect = pygame.Rect(10, 10, 80, 40)
        pygame.draw.rect(screen, (80, 80, 100), self._admin_back_rect, border_radius=6)
        back_surf = self.font_small.render("< Back", True, (200, 200, 200))
        screen.blit(back_surf, (self._admin_back_rect.centerx - back_surf.get_width() // 2,
                                self._admin_back_rect.centery - back_surf.get_height() // 2))

        # Date navigation
        date_y = 70
        self._admin_prev_rect = pygame.Rect(self.W // 2 - 180, date_y, 50, 36)
        self._admin_next_rect = pygame.Rect(self.W // 2 + 130, date_y, 50, 36)

        pygame.draw.rect(screen, (60, 65, 85), self._admin_prev_rect, border_radius=6)
        prev_surf = self.font_admin_date.render("<", True, (200, 200, 200))
        screen.blit(prev_surf, (self._admin_prev_rect.centerx - prev_surf.get_width() // 2,
                                self._admin_prev_rect.centery - prev_surf.get_height() // 2))

        today = datetime.now().strftime("%Y-%m-%d")
        if self._admin_date < today:
            pygame.draw.rect(screen, (60, 65, 85), self._admin_next_rect, border_radius=6)
        else:
            pygame.draw.rect(screen, (40, 42, 55), self._admin_next_rect, border_radius=6)
        next_surf = self.font_admin_date.render(">", True, (200, 200, 200))
        screen.blit(next_surf, (self._admin_next_rect.centerx - next_surf.get_width() // 2,
                                self._admin_next_rect.centery - next_surf.get_height() // 2))

        # Date label
        date_label = self._admin_date
        if self._admin_date == today:
            date_label += "  (today)"
        date_surf = self.font_admin_date.render(date_label, True, (255, 255, 255))
        screen.blit(date_surf, (self.W // 2 - date_surf.get_width() // 2, date_y + 4))

        # Bar chart
        counts = self._admin_counts
        total = sum(counts.get(z, 0) for z in ZONE_ORDER)
        max_count = max((counts.get(z, 0) for z in ZONE_ORDER), default=1) or 1

        bar_area_top = 130
        bar_area_bottom = self.H - 80
        bar_area_height = bar_area_bottom - bar_area_top
        bar_width = 120
        bar_gap = 60
        total_bars_w = len(ZONE_ORDER) * bar_width + (len(ZONE_ORDER) - 1) * bar_gap
        bar_start_x = self.W // 2 - total_bars_w // 2

        for i, zone_key in enumerate(ZONE_ORDER):
            count = counts.get(zone_key, 0)
            bar_h = int((count / max_count) * (bar_area_height - 40)) if max_count > 0 else 0
            bar_h = max(bar_h, 4)  # minimum visible bar
            bx = bar_start_x + i * (bar_width + bar_gap)
            by = bar_area_bottom - bar_h

            color = ZONE_COLORS[zone_key]
            pygame.draw.rect(screen, color, (bx, by, bar_width, bar_h), border_radius=4)

            # Count label above bar
            count_surf = self.font_bar_count.render(str(count), True, (255, 255, 255))
            screen.blit(count_surf, (bx + bar_width // 2 - count_surf.get_width() // 2, by - 28))

            # Zone label below bar
            zone_label = self.cfg["ui"]["zone_labels"].get(zone_key, zone_key.upper())
            label_surf = self.font_bar_label.render(zone_label, True, (180, 180, 200))
            screen.blit(label_surf, (bx + bar_width // 2 - label_surf.get_width() // 2, bar_area_bottom + 8))

        # Total
        total_surf = self.font_small.render(f"Total check-ins: {total}", True, (150, 150, 170))
        screen.blit(total_surf, (self.W // 2 - total_surf.get_width() // 2, self.H - 50))

    # ── Camera & debug overlays ────────────────────────────────

    def _draw_camera_indicator(self, screen):
        if not (self.cfg["camera"]["show_indicator"] and self.cfg["camera"]["enabled"]):
            return
        x_right = self.W - 20
        pygame.draw.circle(screen, (30, 200, 30), (x_right, 15), 6)
        ind_surf = self.font_small.render("CAM", True, (30, 200, 30))
        screen.blit(ind_surf, (x_right - 35, 6))

        if self.face_detected:
            face_color = (30, 200, 30)
            face_label = "FACE"
        else:
            face_color = (120, 120, 120)
            face_label = "NO FACE"
        face_surf = self.font_small.render(face_label, True, face_color)
        screen.blit(face_surf, (x_right - 35 - face_surf.get_width() - 12, 6))

    def _draw_suggestion_banner(self, screen):
        if not self.cfg["camera"].get("show_suggestion_banner", True):
            return
        if not self.suggested_zone or not self.face_detected:
            return

        zone_label = self.cfg["ui"]["zone_labels"].get(self.suggested_zone, "")
        zone_color = ZONE_COLORS.get(self.suggested_zone, (100, 100, 100))
        text = f"You might be feeling {zone_label}"

        banner_h = 32
        banner_y = self.HEADER_H - banner_h
        banner_surf = pygame.Surface((self.W, banner_h), pygame.SRCALPHA)
        pulse = 0.5 + 0.5 * math.sin(self._anim_t * 2.5)
        alpha = int(160 + 60 * pulse)
        banner_surf.fill((*zone_color, alpha))
        screen.blit(banner_surf, (0, banner_y))

        text_surf = self.font_small.render(text, True, (255, 255, 255))
        screen.blit(text_surf, (self.W // 2 - text_surf.get_width() // 2,
                                banner_y + banner_h // 2 - text_surf.get_height() // 2))

    def _draw_debug_overlay(self, screen):
        if not self.cfg["camera"].get("debug_overlay", False):
            return
        if self._vision_ref is None:
            return

        frame_bgr = self._vision_ref.get_debug_frame()
        if frame_bgr is None:
            return

        ow = self.cfg["camera"].get("debug_overlay_width", 160)
        oh = self.cfg["camera"].get("debug_overlay_height", 120)

        small = cv2.resize(frame_bgr, (ow, oh))
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        surf = pygame.surfarray.make_surface(np.transpose(rgb, (1, 0, 2)))

        border = 2
        bx = self.W - ow - 10
        by = 28
        pygame.draw.rect(screen, (255, 255, 255), (bx - border, by - border,
                                                     ow + border * 2, oh + border * 2), border)
        screen.blit(surf, (bx, by))

        state = self._vision_ref.get_state()
        fps_txt = f"{state['fps']:.1f}fps"
        lbl_surf = self.font_small.render(fps_txt, True, (255, 255, 0))
        screen.blit(lbl_surf, (bx, by + oh + 4))
