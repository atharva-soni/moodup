"""
Vision module — camera capture, BlazeFace detection, Face Mesh landmarks.
Runs in a background thread at configurable FPS (default 10).
Frames are NEVER stored — processed in RAM and discarded.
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
            self._det_out_scores = self._det.get_output_details()[1]

            self._mesh = tflite.Interpreter(model_path=mesh_path)
            self._mesh.allocate_tensors()
            self._mesh_inp = self._mesh.get_input_details()[0]
            self._mesh_out = self._mesh.get_output_details()[0]

            self._enabled = True
            print("[Vision] Models loaded: BlazeFace + Face Mesh")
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
        """Thread-safe read of current detection state."""
        with self._lock:
            return {
                "face_detected": self._face_detected,
                "zone": self._zone,
                "energy": self._energy,
                "comfort": self._comfort,
                "fps": self._fps_actual,
            }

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
                time.sleep(0.1)
                continue

            face_found = self._detect_face(frame)
            zone = None
            energy = 0.0
            comfort = 0.0

            if face_found:
                # Use center crop as face region (simplified — production would use bbox)
                h, w = frame.shape[:2]
                margin = min(h, w) // 4
                crop = frame[margin:h-margin, margin:w-margin]
                landmarks = self._extract_landmarks(crop)
                if landmarks is not None:
                    energy, comfort, zone = self._score_zone(landmarks)

            with self._lock:
                self._face_detected = face_found
                self._zone = zone
                self._energy = energy
                self._comfort = comfort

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

    def _detect_face(self, frame_bgr):
        """Run BlazeFace on a BGR frame. Returns True if face detected."""
        resized = cv2.resize(frame_bgr, (128, 128))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        inp = (rgb.astype(np.float32) / 127.5) - 1.0
        inp = np.expand_dims(inp, 0)

        self._det.set_tensor(self._det_inp['index'], inp)
        self._det.invoke()
        scores = self._det.get_tensor(self._det_out_scores['index'])[0, :, 0]
        return float(scores.max()) > -2.0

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
        Returns (energy, comfort, zone_key).
        """
        try:
            # Key landmark indices (MediaPipe Face Mesh)
            mouth_left  = landmarks[61]
            mouth_right = landmarks[291]
            mouth_top   = landmarks[0]
            mouth_bot   = landmarks[17]
            brow_left   = landmarks[70]
            eye_top_l   = landmarks[159]
            eye_bot_l   = landmarks[145]

            # Smile index
            mouth_w = abs(mouth_right[0] - mouth_left[0]) + 1e-6
            mouth_h = abs(mouth_bot[1] - mouth_top[1])
            smile = min(1.0, mouth_h / (mouth_w * 0.3))

            # Brow raise
            eye_y = (eye_top_l[1] + eye_bot_l[1]) / 2
            brow_raise = max(0.0, min(1.0, (eye_y - brow_left[1]) / 20.0))

            # Eye openness
            eye_open = min(1.0, abs(eye_top_l[1] - eye_bot_l[1]) / 10.0)

            # Energy and comfort
            energy = min(1.0, smile * 0.5 + brow_raise * 0.3 + eye_open * 0.2)
            comfort = min(1.0, smile * 0.6 + eye_open * 0.4)

        except (IndexError, Exception):
            energy, comfort = 0.5, 0.5

        # Map to zone
        if energy >= 0.5 and comfort < 0.5:
            zone = "red"
        elif energy >= 0.5 and comfort >= 0.5:
            zone = "blue"
        elif energy < 0.5 and comfort < 0.5:
            zone = "yellow"
        else:
            zone = "green"

        return energy, comfort, zone
