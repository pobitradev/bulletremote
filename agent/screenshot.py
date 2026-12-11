"""Screenshot capture + compression (Pillow ImageGrab, Windows).

capture_frame() also returns a hash of a tiny grayscale thumbnail, so
the live card can skip editing the Telegram message when the screen
has not visibly changed (saves rate-limit budget).
"""
import hashlib
import io

from PIL import Image, ImageDraw, ImageFont, ImageGrab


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


def _badge_font(size):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def capture_scan_frame(markers, max_width=1600, quality=88):
    """Full-screen JPEG with numbered Smart Scan markers (v3.3).

    markers: [(number, rect, is_field), ...] in real screen
    coordinates, rect = (left, top, right, bottom). Legacy
    (number, center_x, center_y, is_field) is also accepted.

    Markers are HIGH-CONTRAST (v3.3, Pobitra: yellow badges blended
    into icon colours and were hard to read): opaque BLACK badge,
    WHITE bold number, thick WHITE outline - readable on light,
    dark and colourful backgrounds alike. Text fields invert to a
    white badge with black number + thick blue outline. Badges are
    larger (~50px tall on the sent image), offset to the element's
    top-left corner with a red arrow pointing at it, so the icon
    and its name stay visible.
    """
    img = _grab_rgb().convert("RGBA")
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)),
                         Image.LANCZOS)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Big badge: ~50px tall on the sent image (v3.3 visibility).
    r = max(22, int(24 * scale) + 6)
    font = _badge_font(int(r * 1.35))
    placed = []  # badge rects already drawn (v3.2 collision avoidance)
    for marker in markers:
        if len(marker) == 3:
            number, rect, is_field = marker
            left, top, right, bottom = rect
        else:
            number, cx, cy, is_field = marker
            left = right = cx
            top = bottom = cy
        # Anchor: element's top-left corner; badge sits up-left of
        # it, mostly OUTSIDE the element, arrow points back in.
        ax, ay = int(left * scale), int(top * scale)
        x = max(r + 1, min(img.width - r - 1, ax - r // 2))
        y = max(r + 1, min(img.height - r - 1, ay - r // 2))
        # Black badge / white number; fields invert (white/black).
        fill = (255, 255, 255, 255) if is_field else (0, 0, 0, 255)
        outline = (0, 90, 255, 255) if is_field else (255, 255, 255, 255)
        # Arrow from badge edge toward the element corner/centre,
        # white halo under red so it shows on any background.
        tx = max(0, min(img.width - 1,
                        int((left + min(right - left, 36)) * scale)))
        ty = max(0, min(img.height - 1,
                        int((top + min(bottom - top, 28)) * scale)))
        if abs(tx - x) + abs(ty - y) > r:
            d.line([x, y, tx, ty], fill=(255, 255, 255, 255), width=7)
            d.line([x, y, tx, ty], fill=(220, 0, 0, 255), width=4)
            d.polygon([(tx, ty), (tx - 10, ty - 3), (tx - 3, ty - 10)],
                      fill=(220, 0, 0, 255),
                      outline=(255, 255, 255, 255))
        text = str(number)
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        # Pill badge: widens for 2-3 digit numbers, height stays small.
        hw = max(r, int(tw / 2) + 9)
        x = max(hw + 1, min(img.width - hw - 1, x))
        # Dense rows (Explorer list): badges must not cover each
        # other. Staircase left, then right/down, until free.
        for dx, dy in ((0, 0), (-2 * hw - 6, 0), (-4 * hw - 12, 0),
                       (2 * hw + 6, 0), (0, 2 * r + 4),
                       (-2 * hw - 6, 2 * r + 4), (0, -2 * r - 4)):
            nx = max(hw + 1, min(img.width - hw - 1, x + dx))
            ny = max(r + 1, min(img.height - r - 1, y + dy))
            if not any(abs(nx - px) < hw + pw + 2 and
                       abs(ny - py) < 2 * r + 2
                       for px, py, pw in placed):
                x, y = nx, ny
                break
        placed.append((x, y, hw))
        # Outer contrasting ring, then badge with thick outline:
        # black-on-white-on-anything / white-on-blue for fields.
        ring = (0, 0, 0, 255) if is_field else (255, 255, 255, 255)
        d.rounded_rectangle([x - hw - 4, y - r - 4, x + hw + 4, y + r + 4],
                            radius=r + 4, fill=ring)
        d.rounded_rectangle([x - hw, y - r, x + hw, y + r],
                            radius=r, fill=fill,
                            outline=outline, width=4)
        d.text((x - tw / 2 - bbox[0], y - th / 2 - bbox[1]), text,
               fill=(0, 0, 0, 255) if is_field
               else (255, 255, 255, 255), font=font)
    img = Image.alpha_composite(img, overlay).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(quality), optimize=True)
    return buf.getvalue()
