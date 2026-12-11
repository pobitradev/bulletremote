"""Screenshot capture + compression (Pillow ImageGrab, Windows)."""
import io
from PIL import Image, ImageGrab


def capture_jpeg(max_width=1280, quality=70):
    """Return JPEG bytes of the current screen, resized + compressed."""
    img = ImageGrab.grab(all_screens=False)
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(quality), optimize=True)
    buf.seek(0)
    return buf
