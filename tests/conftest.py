import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def entry(rid, post_at="2026-12-13T14:00:00Z", status="queued", caption="कर्ण 🪔", first_try=None, cid=None):
    return {"id": rid, "post_at_utc": post_at, "video_url": f"https://x/{rid}.mp4",
            "cover_url": f"https://x/cover-{rid}.png", "caption": caption, "status": status,
            "container_id": cid or ("C1" if status == "container" else None), "permalink": None,
            "first_try_utc": first_try, "error": None}


class FakeApi:
    def __init__(self):
        self.calls = []
        self.status = "IN_PROGRESS"

    def create_container(self, video_url, cover_url, caption):
        self.calls.append(("create", caption))
        return "C1"

    def container_status(self, cid):
        self.calls.append(("status", cid))
        return self.status

    def publish(self, cid):
        self.calls.append(("publish", cid))
        return "M1"

    def permalink(self, media_id):
        self.calls.append(("permalink", media_id))
        return "https://www.instagram.com/reel/abc/"


class ErroringApi(FakeApi):
    def create_container(self, *a):
        raise RuntimeError("boom")

    def container_status(self, cid):
        raise RuntimeError("boom")


@pytest.fixture
def fake_api():
    return FakeApi()


@pytest.fixture
def fake_api_erroring():
    return ErroringApi()
