import base64
import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from main import app
from work_mcp import MAX_DIRECT_UPLOAD, WORK_IMAGE_FORMATS, as_jpeg


def encoded_image(image, image_format, **options):
    with io.BytesIO() as content:
        image.save(content, format=image_format, **options)
        return content.getvalue()


class WorkImageTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        worker_key = patch.dict("os.environ", {"STUDIO_WORKER_KEY": "test-worker"})
        worker_key.start()
        self.addCleanup(worker_key.stop)
        self.image = Image.new("RGB", (640, 800), "yellow")
        self.addCleanup(self.image.close)

    def normalize(self, raw):
        return self.client.post("/normalize-work-image",
                                headers={"X-Studio-Worker": "test-worker"},
                                json={"image": base64.b64encode(raw).decode("ascii")})

    def test_each_supported_format_is_normalized_to_jpeg(self):
        for image_format in WORK_IMAGE_FORMATS:
            with self.subTest(image_format=image_format):
                raw = encoded_image(self.image, image_format)
                response = self.normalize(raw)
                self.assertEqual(response.status_code, 200, response.text)
                jpeg = base64.b64decode(response.json()["jpeg"], validate=True)
                self.assertEqual(jpeg, as_jpeg(raw))
                with Image.open(io.BytesIO(jpeg)) as image:
                    image.load()
                    self.assertEqual(image.format, "JPEG")
                    self.assertEqual(image.size, (640, 800))

    def test_normalizes_direct_upload_at_new_size_limit(self):
        with Image.new("RGB", (2600, 2600), "blue") as image:
            raw = encoded_image(image, "BMP")
        self.assertGreater(len(raw), 4 * 1024 * 1024)
        self.assertLessEqual(len(raw), MAX_DIRECT_UPLOAD)
        # BMP readers ignore trailing bytes, allowing a test of the exact byte limit.
        response = self.normalize(raw.ljust(MAX_DIRECT_UPLOAD, b"\0"))
        self.assertEqual(response.status_code, 200, response.text[:500])
        jpeg = base64.b64decode(response.json()["jpeg"], validate=True)
        self.assertLessEqual(len(jpeg), 4 * 1024 * 1024)
        with Image.open(io.BytesIO(jpeg)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.size, (1440, 1440))

    def test_reports_invalid_content_dimensions_size_and_multiple_frames(self):
        with Image.new("RGB", (640, 800), "blue") as second, Image.new("RGB", (96, 96)) as tiny:
            defects = [
                (b"<svg></svg>", "invalid_work_image"),
                (encoded_image(tiny, "JPEG"), "work_image_too_small"),
                (b"\0" * (MAX_DIRECT_UPLOAD + 1), "work_image_too_large"),
                (encoded_image(self.image, "GIF", save_all=True, append_images=[second]), "work_image_multiple_frames"),
                (encoded_image(self.image, "TIFF", save_all=True, append_images=[second]), "work_image_multiple_frames"),
            ]
        for raw, reason in defects:
            with self.subTest(reason=reason):
                response = self.normalize(raw)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"detail": reason})
