"""Response library — loads pre-generated responses.json at startup."""
import json
import os
import random

class ResponseLibrary:
    """Loads responses.json once. Zero network calls. Purely local."""

    def __init__(self, path):
        if not os.path.exists(path):
            raise FileNotFoundError(f"responses.json not found at {path}")
        with open(path) as f:
            self._data = json.load(f)
        self._index = {}
        self._zone_map = {}
        self._zone_colors = {}
        self._zone_labels = {}
        for zone_key, zone_data in self._data["zones"].items():
            self._zone_colors[zone_key] = tuple(zone_data["color"])
            self._zone_labels[zone_key] = zone_data["label"]
            for emotion, texts in zone_data["emotions"].items():
                self._index[emotion] = texts
                self._zone_map[emotion] = zone_key

    def get(self, emotion):
        """Return a random approved response for the given emotion."""
        key = emotion.lower().replace(" ", "_")
        responses = self._index.get(key, [])
        if not responses:
            return "It's okay to feel this way. Take a slow breath."
        return random.choice(responses)

    def all_emotions(self):
        return list(self._index.keys())

    def emotions_for_zone(self, zone_key):
        """Return list of emotion keys for a given zone."""
        return [e for e, z in self._zone_map.items() if z == zone_key]

    def zone_for(self, emotion):
        key = emotion.lower().replace(" ", "_") if emotion else ""
        return self._zone_map.get(key, "unknown")

    def zone_color(self, zone_key):
        return self._zone_colors.get(zone_key, (128, 128, 128))

    def zone_label(self, zone_key):
        return self._zone_labels.get(zone_key, "UNKNOWN")
