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


def _draw_cursor(img, scale, offset=(0, 0)):
    """Draw a visible red cursor marker (screenshots hide the real cursor)."""
    pos = _cursor_pos()
    if not pos:
        return None
    x = int((pos[0] - offset[0]) * scale)
    y = int((pos[1] - offset[1]) * scale)
    if not (-30 <= x <= img.width + 30 and -30 <= y <= img.height + 30):
        return pos  # cursor outside this zoom crop
    d = ImageDraw.Draw(img)
    r = 16
    d.ellipse([x-r, y-r, x+r, y+r], outline=(255, 30, 30), width=4)
    d.polygon([(x, y), (x+22, y+8), (x+9, y+11), (x+13, y+24)],
              fill=(255, 30, 30), outline=(255, 255, 255))
    return pos


ZOOM_VIEWS = ("full", "top", "bottom", "left", "right", "center", "window")


def _crop_box(img, view, window_rect=None):
    w, h = img.width, img.height
    boxes = {
        "top": (0, 0, w, h // 2), "bottom": (0, h // 2, w, h),
        "left": (0, 0, w // 2, h), "right": (w // 2, 0, w, h),
        "center": (w // 4, h // 4, 3 * w // 4, 3 * h // 4),
    }
    if view == "window" and window_rect:
        l, t, r, b = [int(v) for v in window_rect]
        box = (max(0, l), max(0, t), min(w, r), min(h, b))
        if box[2] - box[0] >= 80 and box[3] - box[1] >= 80:
            return box
    return boxes.get(view, (0, 0, w, h))


def capture_frame(max_width=1280, quality=70, view="full", window_rect=None):
    """Return (jpeg_bytes, hash); view crops a zoom region, cursor marked
    in cropped coordinates. Zoom crops keep higher quality (caller)."""
    full = _grab_rgb()
    box = _crop_box(full, view, window_rect)
    img = full.crop(box) if box != (0, 0, full.width, full.height) else full
    digest = hashlib.md5(
        f"{frame_hash(img)}:{view}:{box}".encode()).hexdigest()
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)), Image.LANCZOS)
    pos = _draw_cursor(img, scale, offset=(box[0], box[1]))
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
