"""Content library — loads jokes, fun facts, and affirmations from content.json."""
import json
import os
import random


class ContentLibrary:
    """Loads content.json once at startup. Zero network calls."""

    def __init__(self, path):
        if not os.path.exists(path):
            raise FileNotFoundError(f"content.json not found at {path}")
        with open(path) as f:
            self._data = json.load(f)
        print(f"[Content] Loaded: {len(self._data['math_jokes'])} jokes, "
              f"{len(self._data['fun_facts'])} facts, "
              f"{len(self._data['affirmations'])} affirmations")

    def random_joke(self):
        return random.choice(self._data["math_jokes"])

    def random_fun_fact(self):
        return random.choice(self._data["fun_facts"])

    def random_affirmation(self):
        return random.choice(self._data["affirmations"])
