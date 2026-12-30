"""Reads the words on a scan, a fax or a photo, with RapidOCR and the model files it ships with."""

import os
from functools import cache
from statistics import median
from typing import Any

from PIL import Image

from prior_auth.documents.pages import THREADS

LONGEST_SIDE = 2000
MOST_ENLARGED = 3


@cache
def _engine() -> Any:
    # ONNX Runtime reports usage to Microsoft unless this is set before it loads.
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    from rapidocr import RapidOCR

    return RapidOCR(
        params={
            # The step that guesses upside-down text flips short numbers: 91 became 16.
            "Global.use_cls": False,
            "Global.log_level": "error",
            "Global.max_side_len": LONGEST_SIDE,
            "EngineConfig.onnxruntime.intra_op_num_threads": THREADS,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )


def read_picture(image: Image.Image) -> str:
    import numpy

    scale = min(LONGEST_SIDE / max(image.size), MOST_ENLARGED)
    size = (max(round(image.width * scale), 1), max(round(image.height * scale), 1))
    pixels = numpy.array(image.convert("RGB").resize(size, Image.Resampling.LANCZOS))
    found = _engine()(pixels[:, :, ::-1])
    if found.boxes is None:
        return ""
    return in_reading_order(found.boxes.tolist(), found.txts)


def in_reading_order(boxes: list[list[list[float]]], texts: list[str]) -> str:
    """Puts pieces on the same line back together, also on a page that was scanned at an angle.
    Each box has four corners, clockwise from the top left."""
    slopes = [(b[1][1] - b[0][1]) / (b[1][0] - b[0][0]) for b in boxes if b[1][0] - b[0][0] > 100]
    slope = median(slopes) if slopes else 0
    pieces = []
    for box, text in zip(boxes, texts, strict=True):
        middle_x, middle_y = sum(c[0] for c in box) / 4, sum(c[1] for c in box) / 4
        pieces.append((middle_y - slope * middle_x, abs(box[3][1] - box[0][1]), box[0][0], text))
    lines: list[tuple[float, float, list[tuple[float, str]]]] = []
    for y, height, x, text in sorted(pieces):
        if lines and y - lines[-1][0] < lines[-1][1] / 2:
            lines[-1][2].append((x, text))
        else:
            lines.append((y, height, [(x, text)]))
    return "\n".join("   ".join(text for _, text in sorted(line[2])) for line in lines)
