import base64
from io import BytesIO

from PIL import Image, ImageOps
from rest_framework import serializers


def clean_avatar(value):
    """Accept only small JPEG thumbnails and discard metadata."""
    if not value:
        return ""
    try:
        raw = base64.b64decode(value, validate=True)
        with Image.open(BytesIO(raw), formats=["JPEG"]) as photo:
            if max(photo.size) > 512:
                raise ValueError
            output = BytesIO()
            thumbnail = ImageOps.fit(photo.convert("RGB"), (384, 384))
            thumbnail.info.clear()
            thumbnail.save(
                output, format="JPEG", quality=88
            )
            return base64.b64encode(output.getvalue()).decode("ascii")
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise serializers.ValidationError("Invalid profile photo.") from exc
