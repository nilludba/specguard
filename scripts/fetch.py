"""Download the benchmark datasheets listed in data/datasheets.txt into data/pdfs/."""
import pathlib
import urllib.request

root = pathlib.Path(__file__).resolve().parent.parent
out = root / "data" / "pdfs"
out.mkdir(parents=True, exist_ok=True)
for line in (root / "data" / "datasheets.txt").read_text(encoding="utf-8").splitlines():
    if not line.strip() or line.startswith("#"):
        continue
    part, url = line.split()
    target = out / f"{part}.pdf"
    if target.exists():
        continue
    print("downloading", part)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    target.write_bytes(urllib.request.urlopen(req, timeout=60).read())
