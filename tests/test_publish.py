import publish
from conftest import entry, utc


def test_due_entry_goes_to_container_then_posted(fake_api):
    q = [entry("KD10", post_at="2026-12-13T14:00:00Z")]
    q = publish.run(q, utc(2026, 12, 13, 14, 5), fake_api)
    assert q[0]["status"] == "container"
    fake_api.status = "FINISHED"
    q = publish.run(q, utc(2026, 12, 13, 14, 15), fake_api)
    assert q[0]["status"] == "posted" and q[0]["permalink"].startswith("https://www.instagram.com/")


def test_not_due_is_untouched(fake_api):
    q = [entry("KD10", post_at="2026-12-13T14:00:00Z")]
    assert publish.run(q, utc(2026, 12, 13, 13, 50), fake_api)[0]["status"] == "queued"


def test_publisher_skips_already_posted(fake_api):
    q = [entry("KD10", status="posted"), entry("PK22", status="cancelled")]
    publish.run(q, utc(2026, 12, 14, 0, 0), fake_api)
    assert fake_api.calls == []


def test_publisher_gives_up_after_two_hours(fake_api_erroring):
    q = [entry("KD10", status="container", first_try="2026-12-13T14:00:00Z")]
    assert publish.run(q, utc(2026, 12, 13, 16, 1), fake_api_erroring)[0]["status"] == "failed"


def test_error_within_two_hours_retries(fake_api_erroring):
    q = [entry("KD10")]
    out = publish.run(q, utc(2026, 12, 13, 14, 5), fake_api_erroring)[0]
    assert out["status"] == "queued" and out["error"] and out["first_try_utc"] == "2026-12-13T14:05:00Z"


def test_already_published_container_is_not_published_again(fake_api):
    # a run that published but whose queue.json commit was lost must not post twice
    fake_api.status = "PUBLISHED"
    q = [entry("KD10", status="container", first_try="2026-12-13T14:00:00Z")]
    out = publish.run(q, utc(2026, 12, 13, 14, 20), fake_api)[0]
    assert out["status"] == "posted" and ("publish", "C1") not in fake_api.calls


def test_queue_roundtrip_keeps_hindi(tmp_path):
    q = [entry("KD10", caption="कर्ण का सच 🪔 कमेंट में लिखिए")]
    publish.save(tmp_path / "queue.json", q)
    assert "कर्ण" in (tmp_path / "queue.json").read_text(encoding="utf-8")
    assert publish.load(tmp_path / "queue.json")[0]["caption"] == "कर्ण का सच 🪔 कमेंट में लिखिए"
