"""Resolve the pinned source files, downloading only missing originals."""

import hashlib
import io
import json
from importlib.resources import files
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ARCHIVE_URL = "https://data.mendeley.com/public-api/zip/5cxyb5fp4f/download/2"


def source_hashes() -> dict[str, str]:
    manifest = files("insurance_ltv").joinpath("resources", "sources.json")
    return {
        entry["filename"]: entry["sha256_hash"]
        for entry in json.loads(manifest.read_text(encoding="utf-8"))
    }


def _check_digest(filename: str, digest: str, expected: str) -> None:
    if digest != expected:
        raise ValueError(f"Unexpected checksum for {filename}")


def verify(data_dir: Path = Path("data")) -> None:
    """Check SHA-256 before parsing or saving anything. Never overwrite a mismatch."""
    data_dir = Path(data_dir)
    missing = {}
    for filename, expected in source_hashes().items():
        path = data_dir / filename
        if not path.exists():
            missing[filename] = expected
            continue
        with path.open("rb") as source:
            _check_digest(
                filename, hashlib.file_digest(source, "sha256").hexdigest(), expected
            )

    if not missing:
        return

    # This pinned extract is small enough to verify in memory before writing.
    with urlopen(ARCHIVE_URL, timeout=120) as response:
        archive_bytes = io.BytesIO(response.read())
    with ZipFile(archive_bytes) as archive:
        data_dir.mkdir(parents=True, exist_ok=True)
        for filename, expected in missing.items():
            matches = [
                name for name in archive.namelist() if Path(name).name == filename
            ]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly one archive member for {filename}")
            content = archive.read(matches[0])
            _check_digest(filename, hashlib.sha256(content).hexdigest(), expected)
            with (data_dir / filename).open("xb") as destination:
                destination.write(content)
