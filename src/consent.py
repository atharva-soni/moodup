"""
Consent tracking — remembers if consent was given so screen isn't shown again.
Uses a simple flag file in the data directory.
"""
import os


class ConsentManager:
    def __init__(self, data_dir):
        self._flag_path = os.path.join(data_dir, ".consent_given")

    def is_given(self):
        return os.path.exists(self._flag_path)

    def give(self):
        os.makedirs(os.path.dirname(self._flag_path), exist_ok=True)
        with open(self._flag_path, "w") as f:
            f.write("1")

    def revoke(self):
        if os.path.exists(self._flag_path):
            os.remove(self._flag_path)
