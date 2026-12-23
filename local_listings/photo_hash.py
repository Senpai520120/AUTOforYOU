"""9.3: perceptual hash of a listing photo (dHash, 64 bits), to spot the same picture in another user's ad.

It survives re-encoding and resizing, unlike a hash of the file bytes. No dependency besides Pillow.
"""
import struct
import warnings

from PIL import Image, ImageOps

_WIDTH, _HEIGHT = 9, 8  # one column more than the 8 compared pairs per row


def photo_hash(file) -> str:
    """16 hex characters, or '' when there is nothing to compare by (unreadable or featureless picture)."""
    try:
        file.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(file) as img:
                img.draft('L', (_WIDTH * 8, _HEIGHT * 8))  # JPEG: decode at a reduced size
                small = ImageOps.exif_transpose(img).convert('L').resize((_WIDTH, _HEIGHT), Image.Resampling.LANCZOS)
        pixels = small.tobytes()
    except (OSError, EOFError, TypeError, ValueError, SyntaxError, struct.error,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        return ''  # the upload validation reports a bad file, a hint must not break saving
    finally:
        file.seek(0)
    bits = 0
    for row in range(_HEIGHT):
        for col in range(_WIDTH - 1):
            i = row * _WIDTH + col
            bits = bits << 1 | (pixels[i] > pixels[i + 1])
    # A flat picture or a plain gradient gives all zeros or all ones: such hashes would match each other.
    return f'{bits:016x}' if 0 < bits < 2 ** 64 - 1 else ''
