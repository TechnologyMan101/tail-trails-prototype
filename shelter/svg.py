"""Rasterize self-contained static SVG logos; never serve active SVG markup."""

import math
import re
from xml.etree.ElementTree import tostring
from defusedxml.ElementTree import fromstring
from django.core.exceptions import ValidationError
from cairosvg.surface import PNGSurface

SVG_LABEL = "Use a self-contained static SVG logo without scripts, animation, or external resources."


def rasterize_svg(raw):
    def reject_fetch(*args):
        raise ValueError("External resources are not allowed.")

    try:
        if len(raw) > 512 * 1024:
            raise ValueError("SVG logos must be 512 KiB or smaller.")
        root = fromstring(
            raw, forbid_dtd=True, forbid_entities=True, forbid_external=True
        )
        if root.tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError(SVG_LABEL)
        allowed = {
            "svg",
            "g",
            "path",
            "rect",
            "circle",
            "ellipse",
            "line",
            "polyline",
            "polygon",
            "defs",
            "linearGradient",
            "radialGradient",
            "stop",
            "clipPath",
            "mask",
            "pattern",
            "text",
            "tspan",
            "title",
            "desc",
            "style",
        }
        nodes = list(root.iter())
        if len(nodes) > 2000:
            raise ValueError("SVG logo is too complex.")
        for node in nodes:
            if node.tag.rsplit("}", 1)[-1] not in allowed:
                raise ValueError(SVG_LABEL)
            for key, value in node.attrib.items():
                key = key.rsplit("}", 1)[-1].lower()
                if (
                    key.startswith("on")
                    or key in {"href", "base"}
                    or len(value) > 20000
                ):
                    raise ValueError(SVG_LABEL)
            for value in [*node.attrib.values(), node.text or ""]:
                value = re.sub(r"/\*.*?\*/", "", value, flags=re.S)
                if "\\" in value or "@" in value:
                    raise ValueError(SVG_LABEL)
                for link in re.findall(r"url\s*\((.*?)\)", value, re.I):
                    if not re.fullmatch(r"[\"']?#[a-zA-Z_][\w.-]*[\"']?", link.strip()):
                        raise ValueError(SVG_LABEL)
        viewbox = root.get("viewBox", "").replace(",", " ").split()
        if len(viewbox) == 4:
            width, height = float(viewbox[2]), float(viewbox[3])
        else:
            width = float(root.get("width", "").removesuffix("px"))
            height = float(root.get("height", "").removesuffix("px"))
        if not all(math.isfinite(v) and v > 0 for v in (width, height)):
            raise ValueError(SVG_LABEL)
        scale = 1600 / max(width, height)
        return PNGSurface.convert(
            bytestring=tostring(root),
            output_width=max(1, round(width * scale)),
            output_height=max(1, round(height * scale)),
            url_fetcher=reject_fetch,
            unsafe=False,
        )
    except Exception as exc:
        raise ValidationError(
            f"The SVG logo could not be processed. {SVG_LABEL}"
        ) from exc


def branding_raster_bytes(raw):
    return rasterize_svg(raw) if raw.lstrip().startswith(b"<") else raw
