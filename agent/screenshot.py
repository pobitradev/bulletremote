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


def capture_scan_frame(markers, max_width=1600, quality=88):
    """Full-screen JPEG with numbered Smart Scan markers (v3.4).

    markers: [(number, rect, is_field, is_desktop), ...] in real
    screen coordinates, rect = (left, top, right, bottom).
    (number, rect, is_field) and legacy centre tuples also work.

    v3.9: YELLOW badge with BLACK bold number. For DESKTOP icons
    the badge sits ON the icon graphic itself, at its top corner,
    so it is obvious which number belongs to which icon; the name
    label below the graphic stays fully visible. Other elements
    keep the beside-with-arrow placement. Text fields use a blue
    badge with white number so they stand apart.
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
    # Every element rect (image coords): a badge must never cover
    # ANY icon/element, not just its own (v3.7).
    all_rects = []
    for m in markers:
        if len(m) >= 3 and isinstance(m[1], (tuple, list)):
            l0, t0, r0, b0 = m[1]
        else:
            l0, r0 = m[1] - 18, m[1] + 18
            t0, b0 = m[2] - 18, m[2] + 18
        # Inset to the icon graphic itself (cell rects include
        # label padding; badges may sit in that padding/gap).
        # Icon GRAPHIC area only: centred horizontally, top ~55%
        # of the cell (label sits below). Badges may use the
        # corner padding/gaps, never the graphic or the name.
        ix = (r0 - l0) * 0.28
        gy1 = t0 + (b0 - t0) * 0.55
        all_rects.append(((l0 + ix) * scale, t0 * scale,
                          (r0 - ix) * scale, gy1 * scale))
    placed = []  # (x, y, hw) badge centres already drawn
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
        ecx, ecy = (el[0] + el[2]) / 2, (el[1] + el[3]) / 2
        text = str(number)
        bbox = d.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        hw = max(r, int(tw / 2) + 5)
        gap = 5
        anchor_y = el[1] + min((el[3] - el[1]) / 2, 24 * scale + 6)
        # Candidates beside the element (left preferred), incl.
        # diagonals; scored by overlap so the badge NEVER covers
        # an icon when any clear spot exists (v3.7).
        candidates = [
            (el[0] - hw + 8, el[1] - r + 8),   # top-left corner gap
            (el[2] + hw - 8, el[1] - r + 8),   # top-right corner gap
            (el[0] - hw - gap, anchor_y),
            (el[2] + hw + gap, anchor_y),
            (el[0] - hw - gap, el[1] - r - gap),
            (el[2] + hw + gap, el[1] - r - gap),
            (ecx, el[1] - r - gap),
            (el[0] - hw - gap, ecy),
            (el[2] + hw + gap, ecy),
            (ecx, el[3] + r + gap),
            (el[0] - hw - gap, el[3] + r + gap),
            (el[2] + hw + gap, el[3] + r + gap),
        ]
        def _score(nx, ny):
            score = 0.0
            for a0, a1, a2, a3 in all_rects:
                ox = min(nx + hw, a2) - max(nx - hw, a0)
                oy = min(ny + r, a3) - max(ny - r, a1)
                if ox > 0 and oy > 0:
                    score += ox * oy * 10
            for px, py, pw in placed:
                ox = min(nx + hw, px + pw) - max(nx - hw, px - pw)
                oy = min(ny + r, py + r) - max(ny - r, py - r)
                if ox > 0 and oy > 0:
                    score += ox * oy * 10
            return score
        x = y = None
        if is_desktop:
            # ON the icon graphic, top corner (v3.9): graphic is
            # centred horizontally in the cell, label below it.
            # Badge centre on the graphic's top-left corner, nudged
            # slightly inward - association is unmistakable and the
            # name label underneath is never covered.
            gw = (el[2] - el[0]) * 0.44
            gx0 = ecx - gw / 2
            x = max(hw + 3, min(img.width - hw - 3, gx0 + hw * 0.35))
            y = max(r + 3, min(img.height - r - 3,
                               el[1] + r * 0.55))
            placed.append((x, y, hw))
        best = None
        for pref, (cx0, cy0) in enumerate(
                [] if is_desktop else candidates):
            nx = max(hw + 3, min(img.width - hw - 3, cx0))
            ny = max(r + 3, min(img.height - r - 3, cy0))
            score = _score(nx, ny) + pref  # tiny left preference
            if best is None or score < best[0]:
                best = (score, nx, ny)
            if score <= pref:  # zero overlap: take it
                break
        if not is_desktop:
            _s, x, y = best
            placed.append((x, y, hw))
        # Thin arrow from badge edge to the element's near edge.
        tx = max(el[0], min(el[2], x))
        ty = max(el[1], min(el[3], y))
        if not is_desktop and abs(tx - x) + abs(ty - y) > 4:
            d.line([x, y, tx, ty], fill=(255, 255, 255, 255), width=4)
            d.line([x, y, tx, ty], fill=(200, 0, 0, 255), width=2)
            # Small arrow head pointing into the element.
            import math
            ang = math.atan2(ty - y, tx - x)
            for da in (2.65, -2.65):
                hx = tx + 11 * math.cos(ang + da)
                hy = ty + 11 * math.sin(ang + da)
                d.line([tx, ty, hx, hy], fill=(255, 255, 255, 255),
                       width=4)
                d.line([tx, ty, hx, hy], fill=(200, 0, 0, 255),
                       width=2)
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
