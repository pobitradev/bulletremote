"""Screenshot capture + compression (Pillow ImageGrab, Windows).

capture_frame() also returns a hash of a tiny grayscale thumbnail, so
the live card can skip editing the Telegram message when the screen
has not visibly changed (saves rate-limit budget).
"""
import hashlib
import io

from PIL import Image, ImageGrab


def _grab_rgb():
    img = ImageGrab.grab(all_screens=False)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


def frame_hash(img):
    """Hash of a 64x36 grayscale thumbnail - stable for a static screen."""
    thumb = img.resize((64, 36), Image.LANCZOS).convert("L")
    return hashlib.md5(thumb.tobytes()).hexdigest()


def capture_frame(max_width=1280, quality=70):
    """Return (jpeg_bytes, hash) of the current screen."""
    img = _grab_rgb()
    digest = frame_hash(img)
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(quality), optimize=True)
    return buf.getvalue(), digest


def capture_jpeg(max_width=1280, quality=70):
    """Return JPEG as BytesIO (legacy helper)."""
    data, _ = capture_frame(max_width, quality)
    return io.BytesIO(data)


def capture_jpeg_bytes(max_width=1280, quality=70):
    """Return raw JPEG bytes of the current screen."""
    data, _ = capture_frame(max_width, quality)
    return data
