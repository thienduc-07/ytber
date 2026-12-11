"""Unit & integration tests for Creator Hub Dashboard router (/api/v1/dashboard/*)."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from backend.routers.dashboard import STORY25D_OUTPUT_DIR
from backend.threads_studio.paths import STATIC_DIR

client = TestClient(app)


def test_dashboard_summary_lists_both_sources_and_blocks_path_traversal():
    STORY25D_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)

    f_25d = STORY25D_OUTPUT_DIR / "pytest_demo_25d_v2.mp4"
    f_thr = STATIC_DIR / "threads_pytest_demo.mp4"
    f_25d.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048)
    f_thr.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048)

    try:
        r_sum = client.get("/api/v1/dashboard/summary")
        assert r_sum.status_code == 200
        data = r_sum.json()

        stats = data["stats"]
        assert stats["backendStatus"] == "online"
        assert stats["stickerCount"] >= 16
        assert stats["bgmCount"] >= 3
        assert stats["story25dCount"] >= 1
        assert stats["threadsCount"] >= 1
        assert stats["totalVideos"] == stats["story25dCount"] + stats["threadsCount"]

        names = {v["filename"]: v for v in data["videos"]}
        assert "pytest_demo_25d_v2.mp4" in names
        assert names["pytest_demo_25d_v2.mp4"]["source"] == "story_25d"
        assert "threads_pytest_demo.mp4" in names
        assert names["threads_pytest_demo.mp4"]["source"] == "threads"

        # Stream check
        r_get = client.get(names["pytest_demo_25d_v2.mp4"]["videoUrl"])
        assert r_get.status_code == 200

        # Path traversal security check (blocked cleanly)
        r_trav1 = client.delete("/api/v1/dashboard/videos/..%2Fbackend%2Fmain.py")
        assert r_trav1.status_code in (400, 404)
        r_trav_bs = client.delete("/api/v1/dashboard/videos/..%5Cmain.mp4")
        assert r_trav_bs.status_code == 400
        r_trav2 = client.delete("/api/v1/dashboard/videos/not_an_mp4.txt")
        assert r_trav2.status_code == 400

        # Valid safe delete check
        r_del1 = client.delete("/api/v1/dashboard/videos/pytest_demo_25d_v2.mp4")
        assert r_del1.status_code == 200
        assert not f_25d.exists()

        r_del2 = client.delete("/api/v1/dashboard/videos/threads_pytest_demo.mp4")
        assert r_del2.status_code == 200
        assert not f_thr.exists()
    finally:
        for p in (f_25d, f_thr):
            if p.exists():
                p.unlink()


def test_dashboard_save_25d_endpoint():
    r = client.post(
        "/api/v1/dashboard/videos/save-25d",
        data={"storyId": "pytest_saved_story"},
        files={"file": ("out.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x11" * 2048, "video/mp4")},
    )
    assert r.status_code == 200
    item = r.json()
    assert item["source"] == "story_25d"
    assert item["filename"] == "pytest_saved_story_v2.mp4"
    target = STORY25D_OUTPUT_DIR / "pytest_saved_story_v2.mp4"
    assert target.is_file()
    target.unlink()
