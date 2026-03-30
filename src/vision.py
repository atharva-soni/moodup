"""
Vision module — camera capture, BlazeFace detection, Face Mesh landmarks.
Runs in a background thread at configurable FPS (default 10).
Frames are NEVER stored — processed in RAM and discarded.

Multi-face: selects the largest, most centered face as the primary user.
Periodic reset: zone suggestion expires after mood_reset_seconds (default 5s).
"""
import threading
import time
import os
import cv2
import numpy as np

try:
    import tflite_runtime.interpreter as tflite
    HAS_TFLITE = True
except ImportError:
    HAS_TFLITE = False

# BlazeFace anchors — pre-generated for 128x128 input
# Layers: 16x16 (2 anchors each) + 8x8 (6 anchors each) = 896 total
_ANCHORS = None

def _generate_anchors():
    """Generate SSD anchor boxes for BlazeFace short-range 128x128.
    Two feature maps: 16x16 (2 anchors each) + 8x8 (6 anchors each) = 896."""
    global _ANCHORS
    if _ANCHORS is not None:
        return _ANCHORS
    anchors = []
    # Layer 0: 16x16 grid, 2 anchors per cell = 512
    for y in range(16):
        for x in range(16):
            cx = (x + 0.5) / 16.0
            cy = (y + 0.5) / 16.0
            anchors.append([cx, cy])
            anchors.append([cx, cy])
    # Layer 1: 8x8 grid, 6 anchors per cell = 384
    for y in range(8):
        for x in range(8):
            cx = (x + 0.5) / 8.0
            cy = (y + 0.5) / 8.0
            for _ in range(6):
                anchors.append([cx, cy])
    _ANCHORS = np.array(anchors, dtype=np.float32)
    return _ANCHORS


class VisionPipeline:
    def __init__(self, cfg):
        self.cfg = cfg
        self._running = False
        self._thread = None
        self._lock = threading.Lock()

        # Results (thread-safe via lock)
        self._face_detected = False
        self._zone = None
        self._energy = 0.0
        self._comfort = 0.0
        self._fps_actual = 0.0
        self._last_detection_time = 0.0  # timestamp of last successful face detection
        self._debug_frame = None  # BGR numpy array for debug overlay
        self._face_bbox = None   # (x1, y1, x2, y2) in frame coords

        # EMA smoothing for energy/comfort (prevents frame-to-frame jitter)
        self._smooth_energy = 0.0
        self._smooth_comfort = 0.0
        self._ema_alpha = cfg["camera"].get("smoothing_alpha", 0.3)  # 0..1, lower = smoother

        # Mood reset interval
        self._mood_reset_seconds = cfg["camera"].get("mood_reset_seconds", 5.0)

        # Load models
        models_dir = cfg["paths"]["models_dir"]
        detect_path = os.path.join(models_dir, "face_detect.tflite")
        mesh_path = os.path.join(models_dir, "face_mesh.tflite")

        if not HAS_TFLITE:
            print("[Vision] tflite-runtime not available — vision disabled")
            self._enabled = False
            return

        if not os.path.exists(detect_path) or not os.path.exists(mesh_path):
            print(f"[Vision] Model files not found in {models_dir} — vision disabled")
            self._enabled = False
            return

        try:
            self._det = tflite.Interpreter(model_path=detect_path)
            self._det.allocate_tensors()
            self._det_inp = self._det.get_input_details()[0]
            self._det_out_regs = self._det.get_output_details()[0]   # regressors [1,896,16]
            self._det_out_scores = self._det.get_output_details()[1] # scores [1,896,1]

            self._mesh = tflite.Interpreter(model_path=mesh_path)
            self._mesh.allocate_tensors()
            self._mesh_inp = self._mesh.get_input_details()[0]
            self._mesh_out = self._mesh.get_output_details()[0]

            self._enabled = True
            print("[Vision] Models loaded: BlazeFace + Face Mesh")
            print(f"[Vision] Mood reset interval: {self._mood_reset_seconds}s")
        except Exception as e:
            print(f"[Vision] Model load error: {e}")
            self._enabled = False

    @property
    def enabled(self):
        return self._enabled and self.cfg["camera"]["enabled"]

    def start(self):
        if not self.enabled:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        print("[Vision] Background thread started")

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        print("[Vision] Stopped")

    def get_state(self):
        """Thread-safe read of current detection state. Expires stale detections."""
        with self._lock:
            now = time.time()
            age = now - self._last_detection_time
            # Expire stale detection after mood_reset_seconds
            if age > self._mood_reset_seconds:
                return {
                    "face_detected": False,
                    "zone": None,
                    "energy": 0.0,
                    "comfort": 0.0,
                    "fps": self._fps_actual,
                }
            return {
                "face_detected": self._face_detected,
                "zone": self._zone,
                "energy": self._energy,
                "comfort": self._comfort,
                "fps": self._fps_actual,
            }

    def get_debug_frame(self):
        """Thread-safe read of latest camera frame (BGR). Returns None if unavailable."""
        with self._lock:
            if self._debug_frame is not None:
                return self._debug_frame.copy()
            return None

    def reset_mood(self):
        """Reset the current mood suggestion (called on user interaction)."""
        with self._lock:
            self._zone = None
            self._energy = 0.0
            self._comfort = 0.0
            self._smooth_energy = 0.0
            self._smooth_comfort = 0.0
            self._face_detected = False
            self._last_detection_time = 0.0

    def _loop(self):
        cam_idx = self.cfg["camera"]["device_index"]
        cap_w = self.cfg["camera"]["capture_width"]
        cap_h = self.cfg["camera"]["capture_height"]
        target_fps = self.cfg["camera"]["detection_fps"]
        interval = 1.0 / max(1, target_fps)

        cap = cv2.VideoCapture(cam_idx)
        if not cap.isOpened():
            print(f"[Vision] Cannot open camera {cam_idx}")
            self._enabled = False
            return

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cap_w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cap_h)
        cap.set(cv2.CAP_PROP_FPS, target_fps)

        frame_count = 0
        fps_timer = time.time()

        while self._running:
            t0 = time.time()

            ret, frame = cap.read()
            if not ret:
                # Clear state immediately when camera fails
                with self._lock:
                    self._face_detected = False
                time.sleep(0.1)
                continue

            h, w = frame.shape[:2]
            bbox = self._detect_best_face(frame, w, h)
            face_found = bbox is not None
            zone = None
            energy = 0.0
            comfort = 0.0

            if face_found:
                x1, y1, x2, y2 = bbox
                # Clamp to frame bounds
                x1 = max(0, x1)
                y1 = max(0, y1)
                x2 = min(w, x2)
                y2 = min(h, y2)
                crop = frame[y1:y2, x1:x2]
                if crop.size > 0:
                    landmarks = self._extract_landmarks(crop)
                    if landmarks is not None:
                        energy, comfort, zone = self._score_zone(landmarks)
                    else:
                        face_found = False  # landmarks failed — not a usable detection
                else:
                    face_found = False  # empty crop

            # EMA smoothing + zone decision
            smoothed_zone = zone
            if face_found:
                a = self._ema_alpha
                self._smooth_energy = a * energy + (1 - a) * self._smooth_energy
                self._smooth_comfort = a * comfort + (1 - a) * self._smooth_comfort
                se, sc = self._smooth_energy, self._smooth_comfort
                if se >= 0.5 and sc < 0.5:
                    smoothed_zone = "red"
                elif se >= 0.5 and sc >= 0.5:
                    smoothed_zone = "blue"
                elif se < 0.5 and sc < 0.5:
                    smoothed_zone = "yellow"
                else:
                    smoothed_zone = "green"

            # Build debug frame if enabled (uses smoothed values)
            if self.cfg["camera"].get("debug_overlay", False):
                debug = frame.copy()
                if bbox is not None:
                    bx1 = max(0, bbox[0])
                    by1 = max(0, bbox[1])
                    bx2 = min(debug.shape[1], bbox[2])
                    by2 = min(debug.shape[0], bbox[3])
                    box_color = (0, 255, 0) if face_found else (0, 165, 255)
                    cv2.rectangle(debug, (bx1, by1), (bx2, by2), box_color, 2)
                    se = self._smooth_energy if face_found else energy
                    sc = self._smooth_comfort if face_found else comfort
                    lbl = f"{smoothed_zone or '?'} E:{se:.2f} C:{sc:.2f}"
                    cv2.putText(debug, lbl, (bx1, max(by1 - 8, 12)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, box_color, 1)
                else:
                    cv2.putText(debug, "No face", (10, 20),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
                with self._lock:
                    self._debug_frame = debug
            else:
                with self._lock:
                    self._debug_frame = None

            with self._lock:
                self._face_detected = face_found
                self._face_bbox = bbox
                if face_found:
                    self._zone = smoothed_zone
                    self._energy = self._smooth_energy
                    self._comfort = self._smooth_comfort
                    self._last_detection_time = time.time()
                # When no face: don't update zone/energy/comfort — let them expire via get_state()

            # FPS counter
            frame_count += 1
            elapsed_fps = time.time() - fps_timer
            if elapsed_fps >= 1.0:
                with self._lock:
                    self._fps_actual = frame_count / elapsed_fps
                frame_count = 0
                fps_timer = time.time()

            # Frame is now discarded — never stored
            del frame

            # Rate limit
            elapsed = time.time() - t0
            sleep_time = interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

        cap.release()

    def _detect_best_face(self, frame_bgr, frame_w, frame_h):
        """
        Run BlazeFace and return the best face bbox (x1,y1,x2,y2) in frame coords.
        Best = largest area among faces close to center. Returns None if no face.
        """
        resized = cv2.resize(frame_bgr, (128, 128))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        inp = (rgb.astype(np.float32) / 127.5) - 1.0
        inp = np.expand_dims(inp, 0)

        self._det.set_tensor(self._det_inp['index'], inp)
        self._det.invoke()
        scores = self._det.get_tensor(self._det_out_scores['index'])[0, :, 0]
        regressors = self._det.get_tensor(self._det_out_regs['index'])[0]
        anchors = _generate_anchors()

        # Filter detections above threshold (sigmoid > 0.5 → raw score > 0)
        score_threshold = 0.0
        mask = scores > score_threshold
        if not mask.any():
            return None

        det_scores = scores[mask]
        det_regs = regressors[mask]
        det_anchors = anchors[mask]

        # Decode bounding boxes (normalized 0..1)
        # Regressors: [cx_offset, cy_offset, w, h, ...keypoints...]
        # Offsets are relative to anchor, scaled by 128 (input size)
        cx = det_anchors[:, 0] + det_regs[:, 0] / 128.0
        cy = det_anchors[:, 1] + det_regs[:, 1] / 128.0
        bw = det_regs[:, 2] / 128.0
        bh = det_regs[:, 3] / 128.0

        # Convert to (x1, y1, x2, y2) in frame coordinates
        x1 = ((cx - bw / 2) * frame_w).astype(int)
        y1 = ((cy - bh / 2) * frame_h).astype(int)
        x2 = ((cx + bw / 2) * frame_w).astype(int)
        y2 = ((cy + bh / 2) * frame_h).astype(int)

        # Score each detection: prefer large + centered faces
        # Center of frame
        fcx, fcy = frame_w / 2.0, frame_h / 2.0
        areas = (x2 - x1) * (y2 - y1)
        centers_x = (x1 + x2) / 2.0
        centers_y = (y1 + y2) / 2.0
        # Distance from center, normalized to frame diagonal
        diag = np.sqrt(frame_w**2 + frame_h**2)
        dist = np.sqrt((centers_x - fcx)**2 + (centers_y - fcy)**2) / diag

        # Combined score: area (larger=better) - distance penalty + detection confidence
        # Normalize area to 0..1 range
        max_area = frame_w * frame_h
        area_score = areas.astype(float) / max_area
        priority = area_score * 0.4 + (1.0 - dist) * 0.3 + (det_scores / 10.0) * 0.3

        best_idx = int(np.argmax(priority))

        # Minimum face size filter (at least 2% of frame area)
        if areas[best_idx] < max_area * 0.02:
            return None

        return (int(x1[best_idx]), int(y1[best_idx]),
                int(x2[best_idx]), int(y2[best_idx]))

    def _extract_landmarks(self, face_crop_bgr):
        """Run Face Mesh on a face crop. Returns 468x3 array or None."""
        try:
            resized = cv2.resize(face_crop_bgr, (192, 192))
            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            inp = (rgb.astype(np.float32) / 127.5) - 1.0
            inp = np.expand_dims(inp, 0)

            self._mesh.set_tensor(self._mesh_inp['index'], inp)
            self._mesh.invoke()
            raw = self._mesh.get_tensor(self._mesh_out['index'])[0, 0, 0]
            return raw.reshape(468, 3)
        except Exception:
            return None

    def _score_zone(self, landmarks):
        """
        Compute energy and comfort from 468 Face Mesh landmarks.
        Uses 5 geometric features to map onto the Yale Mood Meter quadrant.
        Returns (energy, comfort, zone_key).

        Features:
          1. Smile index — mouth height / width ratio (positive valence)
          2. Mouth corner droop — corners below mouth center (negative valence)
          3. Brow raise — brows above eye center (surprise/alertness)
          4. Brow furrow — inner brows pulled together (tension/discomfort)
          5. Eye openness — eye aperture height (arousal/energy)
        """
        try:
            # Key landmark indices (MediaPipe Face Mesh)
            mouth_left   = landmarks[61]    # left corner of mouth
            mouth_right  = landmarks[291]   # right corner of mouth
            mouth_top    = landmarks[13]    # upper lip center
            mouth_bot    = landmarks[14]    # lower lip center
            brow_left_o  = landmarks[70]    # left brow outer
            brow_left_i  = landmarks[107]   # left brow inner
            brow_right_i = landmarks[336]   # right brow inner
            eye_top_l    = landmarks[159]   # left eye top
            eye_bot_l    = landmarks[145]   # left eye bottom
            eye_top_r    = landmarks[386]   # right eye top
            eye_bot_r    = landmarks[374]   # right eye bottom
            nose_tip     = landmarks[1]     # nose tip (reference point)

            # -- Feature 1: Smile index --
            # How open is the mouth vertically vs horizontally?
            mouth_w = abs(mouth_right[0] - mouth_left[0]) + 1e-6
            mouth_h = abs(mouth_bot[1] - mouth_top[1])
            smile_raw = mouth_h / (mouth_w * 0.5)
            smile = max(0.0, min(1.0, smile_raw))

            # -- Feature 2: Mouth corner droop --
            # Are mouth corners below the mouth center? (frown / sadness)
            mouth_center_y = (mouth_top[1] + mouth_bot[1]) / 2.0
            left_droop = mouth_left[1] - mouth_center_y
            right_droop = mouth_right[1] - mouth_center_y
            avg_droop = (left_droop + right_droop) / 2.0
            # Normalize: positive = drooping (sad), negative = upturned (happy)
            droop = max(0.0, min(1.0, avg_droop / 8.0))

            # -- Feature 3: Brow raise --
            # Distance between brow and eye center (higher = more raised)
            eye_center_l_y = (eye_top_l[1] + eye_bot_l[1]) / 2.0
            brow_eye_dist = eye_center_l_y - brow_left_o[1]
            brow_raise = max(0.0, min(1.0, brow_eye_dist / 22.0))

            # -- Feature 4: Brow furrow --
            # Inner brows pulled together (smaller distance = more furrowed)
            brow_inner_dist = abs(brow_right_i[0] - brow_left_i[0])
            # Normalize relative to mouth width (face-size invariant)
            furrow_ratio = brow_inner_dist / (mouth_w + 1e-6)
            # Lower ratio = more furrowed. Invert so higher = more tense
            brow_furrow = max(0.0, min(1.0, 1.0 - (furrow_ratio / 0.95)))

            # -- Feature 5: Eye openness --
            # Average aperture of both eyes
            eye_h_l = abs(eye_top_l[1] - eye_bot_l[1])
            eye_h_r = abs(eye_top_r[1] - eye_bot_r[1])
            avg_eye_h = (eye_h_l + eye_h_r) / 2.0
            eye_open = max(0.0, min(1.0, avg_eye_h / 12.0))

            # -- Compute Energy (arousal axis) --
            # High: wide eyes, raised brows, open mouth (surprise, anger, excitement)
            # Low: squinted eyes, relaxed brows, closed mouth (calm, sad)
            energy = max(0.0, min(1.0,
                eye_open * 0.35 +
                brow_raise * 0.25 +
                smile * 0.20 +
                brow_furrow * 0.20
            ))

            # -- Compute Comfort (valence axis) --
            # High: smile, relaxed brows (happy, calm)
            # Low: frown/droop, furrowed brows (angry, sad)
            comfort = max(0.0, min(1.0,
                smile * 0.30 +
                (1.0 - droop) * 0.30 +
                (1.0 - brow_furrow) * 0.25 +
                eye_open * 0.15
            ))

        except (IndexError, Exception):
            energy, comfort = 0.5, 0.5

        # Map to zone (Yale Mood Meter quadrant)
        if energy >= 0.5 and comfort < 0.5:
            zone = "red"       # High energy + uncomfortable
        elif energy >= 0.5 and comfort >= 0.5:
            zone = "blue"      # High energy + comfortable
        elif energy < 0.5 and comfort < 0.5:
            zone = "yellow"    # Low energy + uncomfortable
        else:
            zone = "green"     # Low energy + comfortable

        return energy, comfort, zone
