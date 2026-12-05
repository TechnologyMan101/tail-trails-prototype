import hashlib
import io

from cairosvg import svg2png
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.template.loader import render_to_string
from PIL import Image, ImageOps


FAVICON_SIZES = (32, 180)


def _brand_rgb(value):
    value = (value or "#245C4A").lstrip("#")
    try:
        return tuple(int(value[index : index + 2], 16) for index in (0, 2, 4))
    except (TypeError, ValueError):
        return (36, 92, 74)


def _source_field(organization):
    return organization.favicon or organization.logo or None


def _cache_key(organization, source_identity):
    identity = "|".join(
        [
            str(organization.pk or 0),
            source_identity,
            organization.primary_color or "",
        ]
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]


def _source_icon(source, size, background):
    source.open("rb")
    try:
        with Image.open(source) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGBA")
            maximum = max(1, round(size * 0.84))
            image.thumbnail((maximum, maximum), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (size, size), (*background, 255))
            position = ((size - image.width) // 2, (size - image.height) // 2)
            canvas.alpha_composite(image, position)
            return canvas.convert("RGB")
    finally:
        source.close()


def _generated_path(organization, size, key):
    return f"branding/generated/org-{organization.pk}-{key}-{size}.png"


def _cleanup_old_variants(organization, retained_paths):
    directory = "branding/generated"
    try:
        _, files = default_storage.listdir(directory)
    except (FileNotFoundError, NotImplementedError, OSError):
        return
    prefix = f"org-{organization.pk}-"
    for filename in files:
        path = f"{directory}/{filename}"
        if filename.startswith(prefix) and path not in retained_paths:
            default_storage.delete(path)


def favicon_urls(organization, force=False):
    try:
        return _favicon_urls(organization, force)
    except OSError:
        # The base template can use the bundled icon if a stored image or
        # generated variant is unavailable, without discarding the site theme.
        return {"favicon_32_url": "", "favicon_180_url": ""}


def _favicon_urls(organization, force):
    if not organization or not organization.pk:
        return {"favicon_32_url": "", "favicon_180_url": ""}
    source = _source_field(organization)
    background = _brand_rgb(organization.primary_color)
    default_svg = None if source else render_to_string(
        "default_favicon.svg", {"background": "#%02x%02x%02x" % background}
    )
    key = _cache_key(organization, source.name if source else default_svg)
    paths = {_generated_path(organization, size, key) for size in FAVICON_SIZES}
    for size in FAVICON_SIZES:
        path = _generated_path(organization, size, key)
        if force and default_storage.exists(path):
            default_storage.delete(path)
        if not default_storage.exists(path):
            if source:
                output = io.BytesIO()
                _source_icon(source, size, background).save(output, format="PNG", optimize=True)
                png = output.getvalue()
            else:
                png = svg2png(bytestring=default_svg.encode(), output_width=size, output_height=size)
            default_storage.save(path, ContentFile(png))
    _cleanup_old_variants(organization, paths)
    return {
        "favicon_32_url": default_storage.url(_generated_path(organization, 32, key)),
        "favicon_180_url": default_storage.url(_generated_path(organization, 180, key)),
    }
