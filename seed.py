"""Only import expected JSON members with known file hashes."""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

url = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
target = Path("data/twiggy_genie_v1")
hashes = {
    "dishes.json": "c83e1dea36bc499cc46e5b01205694a7c3315d16720ab6caea08b3ed15b15c23",
    "intents.json": "9135aee90a94cc974c912253203610d96d07e3c94f9afa4b1b42bd012df0a2bc",
    "restaurants.json": "4b5456c2fc5d90e8f641a93bf0ed376503597e3eab25f3b7b5b1142235eaed08",
}
target.mkdir(exist_ok=True, parents=True)
archive = None
for name, expected in hashes.items():
    path = target / name
    if not path.exists():
        if archive is None:
            with urllib.request.urlopen(url, timeout=30) as response:
                archive = zipfile.ZipFile(io.BytesIO(response.read(5000000)))
        member = next(
            m
            for m in archive.infolist()
            if Path(m.filename).name == name and m.file_size < 2000000
        )
        data = archive.read(member)
    else:
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(name + " differs from official v1")
    if not path.exists():
        path.write_bytes(data)
    print("Verified", path)
