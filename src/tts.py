"""Text-to-Speech engine — pyttsx3 with espeak backend, runs in a dedicated thread."""
import threading
import queue

try:
    import pyttsx3
    HAS_PYTTSX3 = True
except ImportError:
    HAS_PYTTSX3 = False


class TTSEngine:
    """Offline TTS using pyttsx3/espeak. Speaks text in a background thread."""

    def __init__(self, cfg):
        self._enabled = cfg["audio"].get("enabled", True) and HAS_PYTTSX3
        self._rate = cfg["audio"].get("tts_rate", 140)
        self._volume = cfg["audio"].get("volume", 0.7)
        self._queue = queue.Queue()
        self._thread = None

        if not HAS_PYTTSX3:
            print("[TTS] pyttsx3 not installed — TTS disabled")
            return

        if not self._enabled:
            print("[TTS] Disabled in config")
            return

        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        print(f"[TTS] Started (rate={self._rate}, volume={self._volume})")

    @property
    def enabled(self):
        return self._enabled

    def speak(self, text):
        """Queue text to be spoken. Clears any pending speech first."""
        if not self._enabled:
            return
        # Clear pending items so we only speak the latest
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._queue.put(text)

    def stop(self):
        """Signal the TTS thread to exit."""
        if self._enabled and self._thread:
            self._queue.put(None)

    def _run(self):
        """Dedicated thread: create engine here (pyttsx3 requires same-thread usage)."""
        try:
            engine = pyttsx3.init("espeak")
            engine.setProperty("rate", self._rate)
            engine.setProperty("volume", self._volume)
        except Exception as e:
            print(f"[TTS] Engine init failed: {e}")
            self._enabled = False
            return

        while True:
            text = self._queue.get()
            if text is None:
                break
            try:
                engine.say(text)
                engine.runAndWait()
            except Exception as e:
                print(f"[TTS] Speak error: {e}")
