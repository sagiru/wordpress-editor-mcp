"""Only explicitly staged raster images. No URLs or arbitrary local paths."""
import hashlib
import io
import os
from pathlib import Path
import re
import stat

if __package__:
    from .wp_client import WPError
else:
    from wp_client import WPError

from PIL import Image, ImageOps

UPLOADS = Path.home() / '.wordpress-editor-mcp' / 'uploads'
LIMIT = 8 * 1024 * 1024
FORMATS = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}


def prepare_image(filename, directory=UPLOADS):
    if not isinstance(filename, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}\.(?:jpe?g|png|webp)', filename):
        raise WPError('Einfachen Dateinamen mit Endung .jpg, .jpeg, .png oder .webp angeben.')
    path = directory / filename
    fmt = FORMATS[filename.rsplit('.', 1)[1]]
    try:
        if directory.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
            raise WPError('Nur reguläre Dateien im Upload-Ordner erlaubt.')
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0)
        with os.fdopen(os.open(path, flags), 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > LIMIT:
                raise WPError('Nur einzelne Bilddateien bis 8 MiB erlaubt.')
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise WPError('Datei zu groß.')
        with Image.open(io.BytesIO(raw), formats=[fmt]) as im:
            if im.width * im.height > 24000000 or getattr(im, 'is_animated', False):
                raise WPError('Nur Einzelbilder bis 24 Megapixel erlaubt.')
            image = ImageOps.exif_transpose(im)
            image = image.convert('RGBA' if fmt != 'JPEG' else 'RGB')
            image.info.clear()
            out = io.BytesIO()
            image.save(out, format=fmt, quality=94)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise WPError('Bild im lokalen Upload-Ordner fehlt, ist beschädigt oder passt nicht zur Endung.') from None
    data = out.getvalue()
    if len(data) > LIMIT:
        raise WPError('Aufbereitetes Bild größer als 8 MiB.')
    mime = 'image/' + fmt.lower()
    return (data, filename, mime), dict(filename=filename, mime=mime, width=image.width, height=image.height,
                                        size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                                        source_sha256=hashlib.sha256(raw).hexdigest())
