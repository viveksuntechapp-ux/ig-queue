"""ig-queue publisher: runs on GitHub Actions every 10 minutes.

Posts due reels in queue.json to Instagram through the Content Publishing API.
The token lives only in the repo's Actions secrets (IG_TOKEN, IG_USER_ID).
"""
from __future__ import annotations

import copy
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

GIVE_UP_AFTER = timedelta(hours=2)
GRAPH = "https://graph.facebook.com/v24.0"
QUEUE = Path(__file__).with_name("queue.json")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path: Path, queue: list[dict]) -> None:
    Path(path).write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _fail_or_retry(e: dict, now: datetime, err: str) -> None:
    e["error"] = err[:300]
    if not e.get("first_try_utc"):
        e["first_try_utc"] = _fmt(now)
    if now - _parse(e["first_try_utc"]) > GIVE_UP_AFTER:
        e["status"] = "failed"


def _posted(e: dict, permalink: str | None) -> None:
    e["status"] = "posted"
    e["permalink"] = permalink
    e["error"] = None


def run(queue: list[dict], now_utc: datetime, api) -> list[dict]:
    """Pure step: returns the updated queue. Never touches posted/cancelled/failed entries."""
    queue = copy.deepcopy(queue)
    for e in queue:
        if e.get("status") not in ("queued", "container"):
            continue
        if _parse(e["post_at_utc"]) > now_utc:
            continue
        try:
            if e["status"] == "queued":
                if not e.get("first_try_utc"):
                    e["first_try_utc"] = _fmt(now_utc)
                e["container_id"] = api.create_container(e["video_url"], e["cover_url"], e["caption"])
                e["status"] = "container"
                e["error"] = None
                continue
            status = api.container_status(e["container_id"])
            if status == "PUBLISHED":  # published by a run whose commit was lost: never publish twice
                _posted(e, e.get("permalink"))
            elif status == "FINISHED":
                media_id = api.publish(e["container_id"])
                link = None
                try:
                    link = api.permalink(media_id)
                except Exception:
                    pass
                _posted(e, link)
            elif status in ("ERROR", "EXPIRED"):
                e["status"] = "queued"  # make a fresh container next run
                e["container_id"] = None
                _fail_or_retry(e, now_utc, f"container {status}")
            else:  # IN_PROGRESS
                if now_utc - _parse(e["first_try_utc"]) > GIVE_UP_AFTER:
                    _fail_or_retry(e, now_utc, "container still processing after 2 hours")
        except Exception as ex:  # noqa: BLE001 - any API error is retried, then failed
            _fail_or_retry(e, now_utc, f"{type(ex).__name__}: {ex}")
    return queue


class GraphApi:
    def __init__(self, token: str, ig_user_id: str):
        import requests
        self._r = requests
        self.token = token
        self.ig = ig_user_id

    def _do(self, method, url, **kw):
        kw.setdefault("timeout", 60)
        params = kw.pop("params", {})
        params["access_token"] = self.token
        resp = self._r.request(method, url, params=params, **kw)
        data = resp.json()
        if "error" in data:
            err = data["error"]
            raise RuntimeError(f"graph {err.get('code')}: {err.get('message', '')}".replace(self.token, "***"))
        return data

    def create_container(self, video_url, cover_url, caption):
        params = {"media_type": "REELS", "video_url": video_url, "cover_url": cover_url,
                  "caption": caption, "share_to_feed": "true", "is_ai_generated": "true"}
        try:
            return self._do("POST", f"{GRAPH}/{self.ig}/media", data=params)["id"]
        except RuntimeError as ex:
            if "is_ai_generated" not in str(ex):
                raise
            params.pop("is_ai_generated")  # API version without the flag: caption still discloses AI
            return self._do("POST", f"{GRAPH}/{self.ig}/media", data=params)["id"]

    def container_status(self, cid):
        return self._do("GET", f"{GRAPH}/{cid}", params={"fields": "status_code"})["status_code"]

    def publish(self, cid):
        return self._do("POST", f"{GRAPH}/{self.ig}/media_publish", data={"creation_id": cid})["id"]

    def permalink(self, media_id):
        return self._do("GET", f"{GRAPH}/{media_id}", params={"fields": "permalink"})["permalink"]


def main() -> int:
    token, ig = os.environ.get("IG_TOKEN"), os.environ.get("IG_USER_ID")
    if not token or not ig:
        print("IG_TOKEN / IG_USER_ID secrets are missing", file=sys.stderr)
        return 1
    before = load(QUEUE)
    after = run(before, datetime.now(timezone.utc), GraphApi(token, ig))
    changed = [a["id"] for a, b in zip(after, before) if a != b]
    if changed:
        save(QUEUE, after)
    for a in after:
        print(f"{a['id']}: {a['status']}" + (f" ({a['error']})" if a.get("error") else ""))
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"changed={'true' if changed else 'false'}\nids={' '.join(changed)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
