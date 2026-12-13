"""Ledger of copied posts: JSON in a Cloud Storage object, or a local file for tests.

Every save carries the generation that was read, so two overlapping runs cannot both
write: the second gets LedgerConflict.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.parse

from .errors import CrosspostError, LedgerConflict

_METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
_GCS = "https://storage.googleapis.com"


def empty_ledger() -> dict:
    return {"entries": []}


class FileLedger:
    """Local-file backend (`file:<path>`). Generation = hash of the content ("0" if absent)."""

    def __init__(self, path: str):
        self.path = path

    def load(self) -> tuple[dict, str]:
        if not os.path.exists(self.path):
            return empty_ledger(), "0"
        with open(self.path, "rb") as fh:
            raw = fh.read()
        return json.loads(raw), hashlib.sha256(raw).hexdigest()

    def save(self, data: dict, generation: str) -> str:
        current = self.load()[1]
        if current != generation:
            raise LedgerConflict("ledger changed since it was read")
        raw = json.dumps(data, indent=2, sort_keys=True).encode()
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(raw)
        os.replace(tmp, self.path)
        return hashlib.sha256(raw).hexdigest()


class GcsLedger:
    """Cloud Storage JSON API over the HTTP client, using the metadata-server token."""

    def __init__(self, bucket: str, name: str, http):
        self.bucket = bucket
        self.name = name
        self.http = http

    def _headers(self) -> dict:
        r = self.http.request(
            "GET", _METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"}
        )
        if r.status_code != 200:
            raise CrosspostError(f"could not get a Google access token (HTTP {r.status_code})")
        return {"Authorization": "Bearer " + r.json()["access_token"]}

    def _obj(self) -> str:
        return f"{_GCS}/storage/v1/b/{self.bucket}/o/{urllib.parse.quote(self.name, safe='')}"

    def load(self) -> tuple[dict, str]:
        headers = self._headers()
        meta = self.http.request("GET", self._obj(), headers=headers)
        if meta.status_code == 404:
            return empty_ledger(), "0"
        if meta.status_code != 200:
            raise CrosspostError(f"ledger read failed (HTTP {meta.status_code})")
        generation = str(meta.json()["generation"])
        body = self.http.request(
            "GET", self._obj(), headers=headers, params={"alt": "media", "generation": generation}
        )
        if body.status_code != 200:
            raise CrosspostError(f"ledger read failed (HTTP {body.status_code})")
        return json.loads(body.content), generation

    def save(self, data: dict, generation: str) -> str:
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        r = self.http.request(
            "POST",
            f"{_GCS}/upload/storage/v1/b/{self.bucket}/o",
            headers=headers,
            params={"uploadType": "media", "name": self.name, "ifGenerationMatch": generation},
            content=json.dumps(data, indent=2, sort_keys=True).encode(),
        )
        if r.status_code == 412:
            raise LedgerConflict("ledger changed since it was read")
        if r.status_code != 200:
            raise CrosspostError(f"ledger write failed (HTTP {r.status_code})")
        return str(r.json()["generation"])


def open_ledger(uri: str, http):
    if uri.startswith("file:"):
        return FileLedger(uri[len("file:"):])
    if uri.startswith("gs://"):
        bucket, _, name = uri[5:].partition("/")
        if not bucket or not name:
            raise CrosspostError("LEDGER_URI must look like gs://bucket/object.json")
        return GcsLedger(bucket, name, http)
    raise CrosspostError("LEDGER_URI must start with gs:// or file:")
