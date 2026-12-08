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
