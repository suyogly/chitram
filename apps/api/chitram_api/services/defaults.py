"""Approved editor defaults and locked caption constants."""
import threading

from chitram import pipeline

VERSIONS = pipeline.VERSIONS
HISTORY_LIMIT = 80
PROCESS_LOCKS = {}
PROCESS_LOCK = threading.Lock()

DEFAULT_STYLE = {
    "preset": "karaoke",
    "scope": "all",
    "supporting_font": "Inter",
    "supporting_color": "#A6A6A6",
    "spoken_font": "Cormorant Garamond Italic",
    "spoken_color": "#FCBE11",
    "size_px": 25,
    "spacing_em": -0.03,
    "transition_phase": "in",
    "transition_unit": "word",
    "words_per_caption": "3-4",
    "position": "bottom-center",
    "caption_x": 0.5,
    "caption_y": 0.62,
}

DEFAULT_FORMAT = {
    "aspect": "9:16",
    "keep_face_centered": True,
    "pan_x": 0,
    "zoom": 100,
}

DEFAULT_PACING = {
    "max_pause": 0.5,
    "remove_retakes": True,
    "pause_threshold": 1.5,
}

ASPECT_SIZE = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "16:9": (1920, 1080),
}

SPELLING_LATIN = {
    "kinki": "kinaki",
    "gardeichu": "gardaichhu",
}

EMPH = {
    "want", "chiya", "desk", "grok", "video", "bot", "potential", "fantastically",
}

