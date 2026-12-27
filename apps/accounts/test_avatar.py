import base64
from io import BytesIO

from django.test import SimpleTestCase
from PIL import Image

from .serializers import UserSerializer


class AvatarTests(SimpleTestCase):
    def thumbnail(self, width):
        buffer = BytesIO()
        Image.new("RGB", (width, 64)).save(buffer, "JPEG", comment=b"private")
        return base64.b64encode(buffer.getvalue()).decode()

    def test_thumbnail_and_removal(self):
        form = UserSerializer(data={"avatar": self.thumbnail(64)}, partial=True)
        self.assertTrue(form.is_valid())
        data = base64.b64decode(form.validated_data["avatar"])
        self.assertNotIn(b"private", data)
        self.assertEqual(Image.open(BytesIO(data)).size, (384, 384))
        self.assertTrue(UserSerializer(data={"avatar": ""}, partial=True).is_valid())

    def test_invalid_photo(self):
        for value in ("invalid!", "YWJj", self.thumbnail(513), "x" * 400001):
            form = UserSerializer(data={"avatar": value}, partial=True)
            self.assertFalse(form.is_valid())
