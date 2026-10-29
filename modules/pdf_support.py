"""Bounded PDFium helpers, without benchmark or model dependencies."""
import ctypes

class Rejected(Exception):
    pass


def validate_file(path, limits):
    if path.stat().st_size > limits["max_file_bytes"]:
        raise Rejected("file_size_limit")
    with path.open("rb") as stream:
        if not stream.read(5).startswith(b"%PDF"):
            raise Rejected("invalid_magic_bytes")


def validate_pages(count, limits):
    if count > limits["max_pages"]:
        raise Rejected("page_limit")
    if count <= 0:
        raise Rejected("no_pages")


def pdfium_links(document, page, textpage):
    import pypdfium2.raw as raw
    found = set()
    position = ctypes.c_int(0)
    link = raw.FPDF_LINK()
    enumerated=0
    while raw.FPDFLink_Enumerate(page.raw, ctypes.byref(position), ctypes.byref(link)):
        enumerated+=1
        if enumerated>1000:raise Rejected("link_count_limit")
        action = raw.FPDFLink_GetAction(link)
        if action and raw.FPDFAction_GetType(action) == raw.PDFACTION_URI:
            length = raw.FPDFAction_GetURIPath(document.raw, action, None, 0)
            if 0 < length <= 8192:
                buffer = ctypes.create_string_buffer(length)
                raw.FPDFAction_GetURIPath(document.raw, action, buffer, length)
                found.add(buffer.value.decode("utf-8", errors="replace"))
    # Include URL-looking text as well as explicit URI hyperlink annotations.
    links = raw.FPDFLink_LoadWebLinks(textpage.raw)
    try:
        count=raw.FPDFLink_CountWebLinks(links)
        if count>1000:raise Rejected("link_count_limit")
        for index in range(count):
            length = raw.FPDFLink_GetURL(links, index, None, 0)
            if 0 < length <= 8192:
                buffer = (ctypes.c_ushort * length)()
                raw.FPDFLink_GetURL(links, index, buffer, length)
                found.add(bytes(buffer).decode("utf-16-le", errors="replace").rstrip("\x00"))
    finally:
        if links:
            raw.FPDFLink_CloseWebLinks(links)
    return sorted(found)

def render_page(document, number, dpi, limits):
    page = document[number - 1]
    bitmap = None
    try:
        width, height = page.get_size()
        if width * height * (dpi / 72) ** 2 > limits["max_render_pixels"]:
            raise Rejected("render_pixel_limit")
        bitmap = page.render(scale=dpi / 72)
        image = bitmap.to_pil().convert("RGB")
        return image
    finally:
        if bitmap is not None:
            bitmap.close()
        page.close()
