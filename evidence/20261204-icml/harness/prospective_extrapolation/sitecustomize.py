"""Benchmark-only JPEG byte audit; enabled only by EPD_IMAGE_HASH_LOG."""

import hashlib
import json
import os
import threading

if os.environ.get("EPD_IMAGE_HASH_LOG"):
    from PIL import Image

    _original_save = Image.Image.save
    _lock = threading.Lock()

    def _audited_save(self, fp, format=None, **params):
        result = _original_save(self, fp, format=format, **params)
        if str(format).upper() in {"JPEG", "JPG"} and hasattr(fp, "getvalue"):
            payload = fp.getvalue()
            record = {"sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
                      "width": self.width, "height": self.height, "mode": self.mode, "format": "JPEG"}
            with _lock, open(os.environ["EPD_IMAGE_HASH_LOG"], "a", encoding="utf-8") as stream:
                stream.write(json.dumps(record) + "\n")
        return result

    Image.Image.save = _audited_save
