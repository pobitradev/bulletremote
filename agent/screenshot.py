"""Screenshot capture + compression (Pillow ImageGrab, Windows).

v3.5 VARIABLE REFRESH: capture_frame() returns a masked signature of
a tiny grayscale thumbnail. The bottom-right taskbar area (tray,
clock seconds, network speed meter) is IGNORED - those change every
second but Pobitra does not need them live. Tiny changes (blinking
text cursor, anti-aliasing noise) are ignored too. Real movement -
cursor, window, main screen area - counts as changed, so the live
loop can check locally ~1x/sec and only spend a Telegram edit when
something real happened (still screen = heartbeat only).
"""
import io

from PIL import Image, ImageDraw, ImageFont, ImageGrab


def _grab_rgb():
    img = ImageGrab.grab(all_screens=False)
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img


SIG_W, SIG_H = 128, 72


def _ignore_rect(full_w, full_h):
    """Screen area that never triggers a refresh (full-screen coords):
    the right half of the taskbar strip - tray icons, clock with
    seconds, network speed meter. Left taskbar icons still count."""
    return (0, max(0, full_h - 84), full_w, full_h)  # whole taskbar: clock/speed/tray never trigger (cursor still does)


def frame_signature(img, full_size, box):
    """Masked, quantized thumbnail signature (bytes) of a crop.

    img is the cropped frame, box its rect in full-screen coords.
    Cells whose centre falls in the ignore rect are zeroed, values
    are quantized (>>2) so sub-visible noise cannot trigger edits.
    """
    thumb = img.resize((SIG_W, SIG_H), Image.BILINEAR).convert("L")
    data = bytearray(v >> 2 for v in thumb.tobytes())
    ix0, iy0, ix1, iy1 = _ignore_rect(*full_size)
    bw, bh = box[2] - box[0], box[3] - box[1]
    for cy in range(SIG_H):
        fy = box[1] + (cy + 0.5) * bh / SIG_H
        if not (iy0 <= fy < iy1):
            continue
        for cx in range(SIG_W):
            fx = box[0] + (cx + 0.5) * bw / SIG_W
            if ix0 <= fx < ix1:
                data[cy * SIG_W + cx] = 0
    return bytes(data)


def _cursor_bucket(pos):
    return (pos[0] // 12, pos[1] // 12) if pos else None


def signatures_changed(old, new):
    """True only for REAL change. old/new = (signature, cursor_bucket).

    A cell counts when its quantized brightness moved >=4 (~16 gray
    levels); the frame counts when >0.12% of cells moved (a window,
    menu, page - not a blinking caret). Cursor moving ~12px+ counts
    on its own: Pobitra navigates by watching the cursor.
    """
    if old is None or new is None:
        return True
    old_sig, old_cur = old
    new_sig, new_cur = new
    if old_cur != new_cur:
        return True
    if old_sig is None or new_sig is None or len(old_sig) != len(new_sig):
        return True
    moved = sum(1 for a, b in zip(old_sig, new_sig) if abs(a - b) >= 4)
    return moved > max(8, len(new_sig) * 12 // 10000)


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


def probe_signature(view="full", window_rect=None):
    """Cheap local change check for the live loop: grab + signature
    only, no JPEG encode, nothing sent to Telegram."""
    full = _grab_rgb()
    box = _crop_box(full, view, window_rect)
    img = full.crop(box) if box != (0, 0, full.width, full.height) else full
    sig = frame_signature(img, (full.width, full.height), box)
    return sig, _cursor_bucket(_cursor_pos())


def capture_frame(max_width=1280, quality=70, view="full", window_rect=None):
    """Return (jpeg_bytes, signature); view crops a zoom region, cursor
    marked in cropped coordinates. Signature is taken BEFORE the
    cursor marker is drawn, so it matches probe_signature()."""
    full = _grab_rgb()
    box = _crop_box(full, view, window_rect)
    img = full.crop(box) if box != (0, 0, full.width, full.height) else full
    sig = (frame_signature(img, (full.width, full.height), box),
           _cursor_bucket(_cursor_pos()))
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)), Image.LANCZOS)
    _draw_cursor(img, scale, offset=(box[0], box[1]))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(quality), optimize=True)
    return buf.getvalue(), sig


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


def badge_position(el, hw, r, img_w, img_h, is_desktop=False):
    """Badge centre (v4.4): ON the element's top corner, no arrow.

    Desktop: top-left corner of the icon graphic (centred in the
    cell, label below stays visible). Other elements: top-left
    corner of the element rect itself, nudged slightly inward, so
    the number is unmistakably tied to that element. Clamped to
    stay fully on the image.
    """
    ecx = (el[0] + el[2]) / 2
    if is_desktop:
        gw = (el[2] - el[0]) * 0.44
        x = (ecx - gw / 2) + hw * 0.35
        y = el[1] + r * 0.55
    else:
        x = el[0] + hw * 0.35
        y = el[1] + r * 0.55
    x = max(hw + 3, min(img_w - hw - 3, x))
    y = max(r + 3, min(img_h - r - 3, y))
    return x, y


REGION_VIEWS = ("tl", "tr", "bl", "br", "top", "bottom", "center")
REGION_LABELS = {"tl": "↖️ Top-Left", "tr": "↗️ Top-Right",
                 "bl": "↙️ Bottom-Left", "br": "↘️ Bottom-Right",
                 "top": "⬆️ Top Half", "bottom": "⬇️ Bottom Half",
                 "center": "🎯 Center"}


def region_rect(name, width, height):
    """Screen rect for a Region Scan choice (pure, unit-tested)."""
    w, h = int(width), int(height)
    boxes = {
        "tl": (0, 0, w // 2, h // 2), "tr": (w // 2, 0, w, h // 2),
        "bl": (0, h // 2, w // 2, h), "br": (w // 2, h // 2, w, h),
        "top": (0, 0, w, h // 2), "bottom": (0, h // 2, w, h),
        "center": (w // 4, h // 4, 3 * w // 4, 3 * h // 4),
    }
    return boxes.get(name, (0, 0, w, h))


def region_to_screen(point, rect):
    """Map a point in region-crop coords back to real screen coords."""
    return (int(point[0] + rect[0]), int(point[1] + rect[1]))


def screen_to_region(point, rect):
    """Map a real screen point into region-crop coords."""
    return (int(point[0] - rect[0]), int(point[1] - rect[1]))


def capture_region_scan_frame(markers, rect, max_width=1600, quality=88):
    """Zoomed crop of one screen region with numbered markers.

    markers use REAL screen coordinates; they are shifted into crop
    coordinates here, so a tap on marker N still clicks the real
    element centre (handlers keep the global scan index).
    """
    shifted = []
    for number, mrect, is_field, *rest in markers:
        shifted.append((number,
                        (mrect[0] - rect[0], mrect[1] - rect[1],
                         mrect[2] - rect[0], mrect[3] - rect[1]),
                        is_field, bool(rest[0]) if rest else False))
    full = _grab_rgb()
    crop = full.crop(tuple(int(v) for v in rect))
    # Reuse badge drawing on the crop by temporarily swapping grab.
    global _grab_rgb_orig
    orig = _grab_rgb
    try:
        globals()["_grab_rgb"] = lambda: crop.copy()
        return capture_scan_frame(shifted, max_width, quality)
    finally:
        globals()["_grab_rgb"] = orig


def capture_scan_frame(markers, max_width=1600, quality=88):
    """Full-screen JPEG with numbered Smart Scan markers (v4.4).

    markers: [(number, rect, is_field, is_desktop), ...] in real
    screen coordinates, rect = (left, top, right, bottom).
    YELLOW badge, BLACK bold number, directly ON the element's
    top corner (v4.4: arrow markers removed - they read poorly
    on the phone). Desktop name labels stay visible. Text fields
    use a blue badge with white number.
    """
    img = _grab_rgb().convert("RGBA")
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)),
                         Image.LANCZOS)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Balanced badge: ~30px tall on the sent image - clearly
    # readable on phone, small enough to sit beside an icon.
    r = max(16, int(17 * scale) + 2)
    font = _badge_font(int(r * 1.35))
    for marker in markers:
        is_desktop = False
        if len(marker) >= 3 and isinstance(marker[1], (tuple, list)):
            number, rect, is_field = marker[0], marker[1], marker[2]
            is_desktop = bool(marker[3]) if len(marker) > 3 else False
            left, top, right, bottom = rect
        else:
            number, cx, cy, is_field = marker
            left, right = cx - 18, cx + 18
            top, bottom = cy - 18, cy + 18
        # Element rect in image coordinates.
        el = (left * scale, top * scale, right * scale, bottom * scale)
        text = str(number)
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        hw = max(r, int(tw / 2) + 5)
        x, y = badge_position(el, hw, r, img.width, img.height,
                              is_desktop)
        # Yellow badge / black number; fields blue / white.
        fill = (0, 90, 255, 255) if is_field else (255, 214, 0, 255)
        num_fill = (255, 255, 255, 255) if is_field else (0, 0, 0, 255)
        # White outer ring, then badge with thick black outline:
        # readable on light, dark and colourful backgrounds.
        d.rounded_rectangle([x - hw - 3, y - r - 3, x + hw + 3, y + r + 3],
                            radius=r + 3, fill=(255, 255, 255, 255))
        d.rounded_rectangle([x - hw, y - r, x + hw, y + r],
                            radius=r, fill=fill,
                            outline=(0, 0, 0, 255), width=3)
        d.text((x - tw / 2 - bbox[0], y - th / 2 - bbox[1]), text,
               fill=num_fill, font=font)
    img = Image.alpha_composite(img, overlay).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(quality), optimize=True)
    return buf.getvalue()
