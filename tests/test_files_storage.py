import hashlib
import io
import zipfile

from demo_agent import make_demo_png, make_demo_zip


def test_upload_and_download_png_and_zip(client):
    png_data = make_demo_png(64, 64)
    png_sha = hashlib.sha256(png_data).hexdigest()

    r_png = client.post(
        "/api/v1/files/upload",
        files={"file": ("../../evil/chart.png", png_data, "image/png")},
    )
    assert r_png.status_code == 201
    meta = r_png.json()
    assert meta["is_image"] is True
    assert meta["sha256"] == png_sha
    assert ".." not in meta["original_name"]
    assert "/" not in meta["original_name"]

    dl_png = client.get(meta["download_url"])
    assert dl_png.status_code == 200
    assert dl_png.content == png_data
    assert dl_png.headers["X-File-SHA256"] == png_sha

    # Upload ZIP archive
    zip_data = make_demo_zip("test archive", {"mcp": []})
    zip_sha = hashlib.sha256(zip_data).hexdigest()
    r_zip = client.post(
        "/api/v1/files/upload",
        files={"file": ("bundle.zip", zip_data, "application/zip")},
    )
    assert r_zip.status_code == 201
    zmeta = r_zip.json()
    assert zmeta["is_image"] is False
    assert zmeta["sha256"] == zip_sha

    dl_zip = client.get(zmeta["download_url"])
    assert dl_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl_zip.content), "r") as zf:
        assert "report.md" in zf.namelist()
        assert "extensions_context.json" in zf.namelist()


def test_upload_size_limit_enforced(client):
    # Set limit to 1 MB and upload 1.2 MB
    client.put("/api/v1/config", json={"max_upload_mb": 1})
    big_blob = b"x" * (1200 * 1024)
    r = client.post(
        "/api/v1/files/upload",
        files={"file": ("too_big.bin", big_blob, "application/octet-stream")},
    )
    assert r.status_code == 413
