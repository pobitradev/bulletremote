"""Screenshot capture + compression (Pillow ImageGrab, Windows).

capture_frame() also returns a hash of a tiny grayscale thumbnail, so
the live card can skip editing the Telegram message when the screen
has not visibly changed (saves rate-limit budget).
"""
import hashlib
import io

from PIL import Image, ImageDraw, ImageGrab


def _grab_rgb():
    img = ImageGrab.grab(all_screens=False)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


def frame_hash(img):
    """Hash of a 64x36 grayscale thumbnail - stable for a static screen."""
    thumb = img.resize((64, 36), Image.LANCZOS).convert("L")
    return hashlib.md5(thumb.tobytes()).hexdigest()


def _cursor_pos():
    try:
        import ctypes
        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt = POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y
    except Exception:
        return None


def _draw_cursor(img, scale):
    """Draw a visible red cursor marker (screenshots hide the real cursor)."""
    pos = _cursor_pos()
    if not pos:
        return None
    x, y = int(pos[0] * scale), int(pos[1] * scale)
    d = ImageDraw.Draw(img)
    r = 16
    d.ellipse([x-r, y-r, x+r, y+r], outline=(255, 30, 30), width=4)
    d.polygon([(x, y), (x+22, y+8), (x+9, y+11), (x+13, y+24)],
              fill=(255, 30, 30), outline=(255, 255, 255))
    return pos


def capture_frame(max_width=1280, quality=70):
    """Return (jpeg_bytes, hash) of the current screen, cursor marked."""
    img = _grab_rgb()
    digest = frame_hash(img)
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)), Image.LANCZOS)
    pos = _draw_cursor(img, scale)
    if pos:  # cursor move alone must refresh the live card
        digest = hashlib.md5(f"{digest}:{pos[0]//8}:{pos[1]//8}".encode()).hexdigest()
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
