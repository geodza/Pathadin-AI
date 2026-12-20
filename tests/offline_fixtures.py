"""Generated test images and offline provider responses. No patient data or API calls."""
import asyncio
from functools import lru_cache
import io
import json
from pathlib import Path
import random
import tempfile
import uuid

from PIL import Image, ImageDraw

from pathadinai.protocol import canonical
from pathadinai.slide import Slide


_files = tempfile.TemporaryDirectory()


@lru_cache(maxsize=1)
def _image_bytes():
    image = Image.new("RGB", (4096, 3072), "#fffdfa")
    draw = ImageDraw.Draw(image)
    rng = random.Random(19)
    for cx, cy, rx, ry in [(1150, 1350, 820, 1050), (2900, 1550, 720, 900)]:
        draw.ellipse((cx-rx, cy-ry, cx+rx, cy+ry), fill="#e8adc4")
        for _ in range(1600):
            x = rng.randrange(cx-rx, cx+rx)
            y = rng.randrange(cy-ry, cy+ry)
            if ((x-cx)/rx)**2 + ((y-cy)/ry)**2 < .96:
                r = rng.randrange(3, 12)
                draw.ellipse((x-r, y-r, x+r, y+r), fill=rng.choice(["#ab729e", "#c081a6", "#945b93"]))
        for _ in range(35):
            x = rng.randrange(cx-rx//2, cx+rx//2)
            y = rng.randrange(cy-ry//2, cy+ry//2)
            draw.ellipse((x-55, y-85, x+55, y+85), fill="#fff3e9", outline="#ad689d", width=12)
    draw.text((90, 70), "TEST FIXTURE - GENERATED SHAPES", fill="#785778", font_size=42)
    output = io.BytesIO()
    image.save(output, format="PNG", compress_level=1)
    return output.getvalue()


def fixture_request():
    """Provide an independent file for each API test and use the normal image loader."""
    path = Path(_files.name) / f"{uuid.uuid4().hex}.png"
    path.write_bytes(_image_bytes())
    return {"path": str(path), "manual_mpp": [.5, .5]}


def fixture_slide():
    return Slide(**fixture_request())


def fixture_read(user):
    task = json.loads(user)
    ids = task.get("tile_ids", [])
    if not ids:
        ids = list(dict.fromkeys(t for report in task.get("reports", [])
                                  for region in report["regions"] for t in region["tile_ids"]))
    return canonical({
        "assessed_tile_ids": task.get("tile_ids", []),
        "regions": [{"tile_ids": ids[:1], "role": "uncertain",
                     "morphology": "Generated shapes for testing coordinate links."}] if ids else [],
        "primary_dx": "insufficient_evidence", "grade": None, "differential": [],
        "explanation": "Offline unit test. No model was called.",
        "requested_followups": [], "count_based_estimates": [], "confidence": 0.0,
        "limitations": ["Fixture output for software tests only."],
    })


async def mock_call(provider, model, system, user, images, max_tokens, cancelled,
                    transport=None, on_attempt=None):
    if on_attempt:
        on_attempt()
    await asyncio.sleep(.01)
    return {"raw": fixture_read(user), "usage": {}, "resolved_model": "offline-test",
            "request_id": None, "finish": "fixture", "latency_s": .01, "attempts": 1}
