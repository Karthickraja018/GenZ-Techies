"""Screenshots are made smaller before they are sent: an image costs far more tokens than its description."""
import io
import logging

log = logging.getLogger("llm")
DECIDE_SIDE = 768    # decisions: enough to read the layout
ANALYSE_SIDE = 1024  # findings and checks: small text must stay readable
QUALITY = 55


def shrink(data: bytes, max_side: int = DECIDE_SIDE, quality: int = QUALITY) -> bytes:
    """A JPEG no larger than `max_side` on its longest side. The original when it cannot be made smaller."""
    try:
        from PIL import Image
    except ImportError:  # Pillow missing: send as is
        return data
    try:
        with Image.open(io.BytesIO(data)) as image:
            image = image.convert("RGB")
            image.thumbnail((max_side, max_side))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=quality, optimize=True)
    except Exception as e:  # not an image we can read: let the provider decide
        log.debug("screenshot not resized: %s", e)
        return data
    small = out.getvalue()
    return small if len(small) < len(data) else data
