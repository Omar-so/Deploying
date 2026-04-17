import cv2
import numpy as np
import cairo
import gi
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo

def find_best_font(text: str, w: int, h: int, base_font: str = "Sans Bold") -> int:
    """
    Binary search to find the largest font size (in points) that makes the text
    fit within the given width `w` and height `h` using Pango word wrapping.
    """
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(surface)
    layout = PangoCairo.create_layout(ctx)
    layout.set_text(text, -1)

    lo, hi = 6, 80
    best_size = lo

    while lo <= hi:
        mid = (lo + hi) // 2
        font_desc = Pango.FontDescription(f"{base_font} {mid}")
        layout.set_font_description(font_desc)
        layout.set_width(w * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD)

        _, text_h = layout.get_pixel_size()
        if text_h <= h:
            best_size = mid
            lo = mid + 1
        else:
            hi = mid - 1

    return best_size


def get_pango_text_image(text: str, w: int, h: int) -> np.ndarray:
    """
    Render `text` onto a transparent RGBA image of size (h, w) using Pango/Cairo.
    Text is centered horizontally and vertically, word-wrapped, with automatic
    font sizing to fill the available space.
    Returns an RGBA numpy array (height, width, 4).
    """
    font_family = "Sans Bold"
    best_size = find_best_font(text, w, h, base_font=font_family)

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(surface)

    # Clear with transparent background
    ctx.set_source_rgba(0, 0, 0, 0)
    ctx.paint()

    layout = PangoCairo.create_layout(ctx)
    font_desc = Pango.FontDescription(f"{font_family} {best_size}")
    layout.set_font_description(font_desc)
    layout.set_text(text, -1)
    layout.set_width(w * Pango.SCALE)
    layout.set_wrap(Pango.WrapMode.WORD)
    layout.set_alignment(Pango.Alignment.CENTER)

    _, text_h = layout.get_pixel_size()
    start_y = max(0, (h - text_h) // 2)

    ctx.move_to(0, start_y)
    ctx.set_source_rgb(0, 0, 0)  # Black text
    PangoCairo.show_layout(ctx, layout)

    # Convert Cairo surface to numpy array (RGBA)
    buf = surface.get_data()
    render = np.ndarray(shape=(h, w, 4), dtype=np.uint8, buffer=buf)
    return render.copy()


def overlay_arabic_text(img: np.ndarray, polygon: list, text: str) -> np.ndarray:
    """
    Overlay `text` onto `img` (BGR numpy array) inside the bounding box of `polygon`.
    The original area is replaced (via alpha blending) with the rendered text.
    Returns the modified image (in‑place but also returned for chaining).
    """
    # Convert polygon to bounding rectangle
    poly = np.array(polygon, dtype=np.int32)
    x1, y1, w, h = cv2.boundingRect(poly)
    x2, y2 = x1 + w, y1 + h

    if w <= 0 or h <= 0:
        return img

    # Render text on transparent RGBA image
    text_overlay = get_pango_text_image(text, w, h)

    # Split into BGR channels and alpha mask
    text_bgr = text_overlay[:, :, :3]
    alpha_mask = text_overlay[:, :, 3] / 255.0

    # Blend onto the ROI of the original image
    roi = img[y1:y2, x1:x2]
    for c in range(3):
        roi[:, :, c] = roi[:, :, c] * (1 - alpha_mask) + text_bgr[:, :, c] * alpha_mask
    img[y1:y2, x1:x2] = roi

    return img


def inpaint_polygon_bbox(img: np.ndarray, polygon: list) -> np.ndarray:
    """
    Inpaint the bounding rectangle of `polygon` using OpenCV's Telea algorithm.
    Returns the inpainted image.
    """
    poly = np.array(polygon, dtype=np.int32)
    x, y, w, h = cv2.boundingRect(poly)
    mask = np.zeros(img.shape[:2], dtype=np.uint8)
    cv2.rectangle(mask, (x, y), (x + w, y + h), 255, -1)
    return cv2.inpaint(img, mask, 3, cv2.INPAINT_TELEA)


def render_translated_image(original_img: np.ndarray, text_blocks: list) -> np.ndarray:
    """
    Full pipeline: for each text block, inpaint its bounding box then overlay
    the translated text. Returns the final image.
    """
    img = original_img.copy()
    for block in text_blocks:
        print (f"[INFO] Rendering text block with polygon {block['polygon']} and text '{block['text']}'")
        polygon = block["polygon"]
        text = block["text"]
        img = inpaint_polygon_bbox(img, polygon)
        img = overlay_arabic_text(img, polygon, text)
    return img