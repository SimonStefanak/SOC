"""Profile pictures: turning an uploaded file into the small square image we keep.

The uploaded file is never stored or served as it is. Pillow opens it, and we
draw a brand-new 256x256 WebP image from its pixels. That one step:

- proves the file really is a picture (anything else fails to open);
- throws away everything that isn't pixels: EXIF data such as GPS location
  and camera details, hidden extra data, scripts tucked into the file;
- makes every picture the same small size and format, whatever was uploaded
  (a 12-megapixel phone photo becomes ~10 KB).
"""

from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

AVATAR_SIZE = 256                     # pixels, width and height
MAX_UPLOAD_BYTES = 5 * 1024 * 1024    # 5 MB
MAX_PIXELS = 40_000_000               # e.g. 8000 x 5000; stops "decompression bombs"
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}


def make_avatar(upload):
    """Check an uploaded file and return a ContentFile holding the finished
    256x256 WebP. Raises ValidationError with a friendly message if the file
    can't be used."""
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError("That picture is too big. Please pick one under 5 MB.")

    try:
        image = Image.open(upload)    # reads only the header, not the pixels yet
        if image.format not in ALLOWED_FORMATS:
            raise ValidationError("Please pick a JPG, PNG, WebP or GIF picture.")
        # A tiny file can claim to be enormous (a "decompression bomb") and use up
        # all the memory when its pixels are unpacked. Check before unpacking.
        width, height = image.size
        if width * height > MAX_PIXELS:
            raise ValidationError("That picture has too many pixels. Please pick a smaller one.")
        image.load()                  # now actually decode the pixels
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise ValidationError("That file isn't a picture we can read. Please pick a JPG, PNG, WebP or GIF.")

    # Phones often save photos sideways plus a note saying "rotate me"; apply the note.
    image = ImageOps.exif_transpose(image)
    # Keep transparency if the picture has any; everything else becomes plain RGB.
    # (An animated GIF simply keeps its first frame.)
    has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
    image = image.convert("RGBA" if has_alpha else "RGB")
    # Cut the biggest centred square out of it and shrink that to 256x256.
    image = ImageOps.fit(image, (AVATAR_SIZE, AVATAR_SIZE), method=Image.Resampling.LANCZOS)

    out = BytesIO()
    image.save(out, format="WEBP", quality=85, method=6)   # a brand-new file: no metadata
    return ContentFile(out.getvalue())


# ---- Covers sent with "Add a missing book" (BookRequest.cover) ----
# The same idea as the avatar: never keep the uploaded file, draw a new one from its pixels.
# A cover keeps its shape (no square crop), it is only shrunk to fit COVER_BOX.
COVER_BOX = (600, 900)                # pixels, at most this wide and this tall
COVER_MAX_BYTES = 2 * 1024 * 1024     # 2 MB, as the form says
COVER_FORMATS = {"JPEG", "PNG"}


def make_cover(upload):
    """Check an uploaded cover and return a ContentFile with a clean WebP, at most
    600 x 900 and without any metadata. Raises ValidationError if it can't be used."""
    if upload.size > COVER_MAX_BYTES:
        raise ValidationError("That image is over 2 MB.")
    try:
        upload.seek(0)
        image = Image.open(upload)
        if image.format not in COVER_FORMATS:
            raise ValidationError("Please choose a JPG or PNG.")
        width, height = image.size
        if width * height > MAX_PIXELS:
            raise ValidationError("That image has too many pixels. Please pick a smaller one.")
        image.load()
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise ValidationError("That file isn't an image we can read.")

    image = ImageOps.exif_transpose(image).convert("RGB")     # covers don't need transparency
    image.thumbnail(COVER_BOX, Image.Resampling.LANCZOS)      # only ever shrinks, keeps the shape
    out = BytesIO()
    image.save(out, format="WEBP", quality=85, method=6)
    return ContentFile(out.getvalue())
