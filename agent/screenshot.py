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
    return (int(full_w * 0.52), max(0, full_h - 76), full_w, full_h)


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


def capture_scan_frame(markers, max_width=1600, quality=88):
    """Full-screen JPEG with numbered Smart Scan markers (v3.4).

    markers: [(number, rect, is_field), ...] in real screen
    coordinates, rect = (left, top, right, bottom). Legacy
    (number, center_x, center_y, is_field) is also accepted.

    Pobitra's design (v3.4): YELLOW badge with BLACK bold number
    (he preferred yellow), thick black outline + white outer ring
    for contrast on any background. The badge is SMALL and sits
    BESIDE the element - left side first, then right / above /
    below - never on top of it, with a thin arrow line pointing
    to the element. Icon and name stay fully visible. Text fields
    use a blue badge with white number so they stand apart.
    """
    img = _grab_rgb().convert("RGBA")
    scale = 1.0
    if img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, int(img.height * scale)),
                         Image.LANCZOS)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Compact badge: ~34px tall on the sent image.
    r = max(15, int(17 * scale) + 3)
    font = _badge_font(int(r * 1.3))
    placed = []  # (x, y, hw) badge centres already drawn
    for marker in markers:
        if len(marker) == 3:
            number, rect, is_field = marker
            left, top, right, bottom = rect
        else:
            number, cx, cy, is_field = marker
            left, right = cx - 18, cx + 18
            top, bottom = cy - 18, cy + 18
        # Element rect in image coordinates.
        el = (left * scale, top * scale, right * scale, bottom * scale)
        ecx, ecy = (el[0] + el[2]) / 2, (el[1] + el[3]) / 2
        text = str(number)
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        hw = max(r, int(tw / 2) + 7)
        gap = 7
        # Candidate badge centres: beside the element, never on it.
        # Left first (Pobitra), then right, above, below; the
        # vertical anchor is the element's upper part (the icon),
        # so the name label below is not covered either.
        anchor_y = el[1] + min((el[3] - el[1]) / 2, 26 * scale + 8)
        candidates = [
            (el[0] - hw - gap, anchor_y),          # left
            (el[2] + hw + gap, anchor_y),          # right
            (ecx, el[1] - r - gap),                # above
            (ecx, el[3] + r + gap),                # below
            (el[0] - hw - gap, ecy),
            (el[2] + hw + gap, ecy),
        ]
        x = y = None
        for cx0, cy0 in candidates:
            nx = max(hw + 3, min(img.width - hw - 3, cx0))
            ny = max(r + 3, min(img.height - r - 3, cy0))
            # Must not cover the element itself...
            if (nx + hw > el[0] - 1 and nx - hw < el[2] + 1
                    and ny + r > el[1] - 1 and ny - r < el[3] + 1):
                continue
            # ...nor another badge.
            if any(abs(nx - px) < hw + pw + 3
                   and abs(ny - py) < 2 * r + 3
                   for px, py, pw in placed):
                continue
            x, y = nx, ny
            break
        if x is None:
            # Dense area: staircase left from the left candidate,
            # still beside the element if at all possible.
            base_x, base_y = candidates[0]
            for step in range(1, 7):
                nx = max(hw + 3, min(img.width - hw - 3,
                                      base_x - step * (2 * hw + 4)))
                ny = max(r + 3, min(img.height - r - 3, base_y))
                if not any(abs(nx - px) < hw + pw + 3
                           and abs(ny - py) < 2 * r + 3
                           for px, py, pw in placed):
                    x, y = nx, ny
                    break
            if x is None:
                x = max(hw + 3, min(img.width - hw - 3, base_x))
                y = max(r + 3, min(img.height - r - 3, base_y))
        placed.append((x, y, hw))
        # Thin arrow from badge edge to the element's near edge.
        tx = max(el[0], min(el[2], x))
        ty = max(el[1], min(el[3], y))
        if abs(tx - x) + abs(ty - y) > 4:
            d.line([x, y, tx, ty], fill=(255, 255, 255, 255), width=5)
            d.line([x, y, tx, ty], fill=(200, 0, 0, 255), width=3)
            # Small arrow head pointing into the element.
            import math
            ang = math.atan2(ty - y, tx - x)
            for da in (2.65, -2.65):
                hx = tx + 11 * math.cos(ang + da)
                hy = ty + 11 * math.sin(ang + da)
                d.line([tx, ty, hx, hy], fill=(255, 255, 255, 255),
                       width=5)
                d.line([tx, ty, hx, hy], fill=(200, 0, 0, 255),
                       width=3)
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
