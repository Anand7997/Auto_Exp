"""
Optional screenshot analysis helpers for AI-assisted test authoring.
"""

from __future__ import annotations

import base64
import binascii
from typing import Any


class VisionServiceError(Exception):
    """Raised when screenshot analysis cannot be completed."""


class VisionService:
    def __init__(self):
        try:
            from google.cloud import vision
        except Exception as exc:
            raise VisionServiceError(
                "google-cloud-vision is not installed. Install backend requirements to use screenshot analysis."
            ) from exc

        try:
            self._vision = vision
            self.client = vision.ImageAnnotatorClient()
        except Exception as exc:
            raise VisionServiceError(
                "Google Vision client could not start. Check GOOGLE_APPLICATION_CREDENTIALS or ADC setup."
            ) from exc

    def analyze_screenshot_base64(self, screenshot: str) -> dict[str, Any]:
        return self.analyze_screenshot(_decode_base64_image(screenshot))

    def analyze_screenshot(self, image_data: bytes) -> dict[str, Any]:
        if not image_data:
            raise VisionServiceError("Screenshot image data is empty")

        image = self._vision.Image(content=image_data)
        text_response = self.client.text_detection(image=image)
        object_response = self.client.object_localization(image=image)

        if getattr(text_response, "error", None) and text_response.error.message:
            raise VisionServiceError(text_response.error.message)
        if getattr(object_response, "error", None) and object_response.error.message:
            raise VisionServiceError(object_response.error.message)

        ui_text = (
            text_response.text_annotations[0].description
            if text_response.text_annotations
            else ""
        )
        ui_objects = [
            {
                "name": obj.name,
                "confidence": round(float(obj.score or 0), 3),
                "bounding_box": [
                    {"x": vertex.x, "y": vertex.y}
                    for vertex in obj.bounding_poly.normalized_vertices
                ],
            }
            for obj in object_response.localized_object_annotations
        ]

        return {
            "text": ui_text[:4000],
            "objects": ui_objects[:30],
        }

    def compare_ui_states(self, baseline: bytes, current: bytes) -> dict[str, Any]:
        try:
            import cv2
            import numpy as np
        except Exception as exc:
            raise VisionServiceError("opencv-python and numpy are required for visual diffing") from exc

        img1 = cv2.imdecode(np.frombuffer(baseline, np.uint8), cv2.IMREAD_COLOR)
        img2 = cv2.imdecode(np.frombuffer(current, np.uint8), cv2.IMREAD_COLOR)
        if img1 is None or img2 is None:
            raise VisionServiceError("Could not decode one of the screenshots")

        if img1.shape[:2] != img2.shape[:2]:
            img2 = cv2.resize(img2, (img1.shape[1], img1.shape[0]))

        diff = cv2.absdiff(img1, img2)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, threshold = cv2.threshold(gray, 30, 255, cv2.THRESH_BINARY)

        diff_pixels = int(np.count_nonzero(threshold))
        total_pixels = int(gray.size)
        encoded_ok, encoded = cv2.imencode(".png", threshold)
        if not encoded_ok:
            raise VisionServiceError("Could not encode visual diff image")

        return {
            "difference_percent": round((diff_pixels / max(total_pixels, 1)) * 100, 3),
            "diff_image_base64": base64.b64encode(encoded.tobytes()).decode("ascii"),
        }


def _decode_base64_image(value: str) -> bytes:
    text = str(value or "").strip()
    if not text:
        raise VisionServiceError("Screenshot is empty")
    if "," in text and text.lower().startswith("data:"):
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VisionServiceError("Screenshot must be a valid base64 image") from exc
