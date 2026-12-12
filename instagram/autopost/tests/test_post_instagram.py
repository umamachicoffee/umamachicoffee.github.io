# -*- coding: utf-8 -*-
"""post_instagram.py のテスト。Instagram の本物のAPIには一切アクセスしません（すべて偽物の応答）。"""
import datetime as dt
import json

import pytest
import requests

import config
import content
import post_instagram as pi

TOKEN = "TEST_TOKEN_abc123_SECRET"
USER = "17841400000000000"
ENV_OK = {"IG_ACCESS_TOKEN": TOKEN, "IG_USER_ID": USER, "GITHUB_EVENT_NAME": "workflow_dispatch"}
BASE = f"https://graph.instagram.com/{config.API_VERSION}"


class Resp:
    def __init__(self, status=200, payload=None, text=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload or {})
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """requests.Session の代わり。呼ばれた内容を記録し、決められた応答を返す。"""

    def __init__(self, head_status=200, fail_create_for=(), status_seq=None, publish_fail=False,
                 echo_token_in_error=False):
        self.calls = []
        self.head_status = head_status
        self.fail_create_for = set(fail_create_for)   # "image" / "STORIES" / "REELS"
        self.status_seq = list(status_seq or [])
        self.publish_fail = publish_fail
        self.echo = echo_token_in_error
        self.n = 0

    def head(self, url, **kw):
        self.calls.append(("HEAD", url, None))
        ctype = "image/jpeg" if url.endswith(".jpg") else "video/mp4"
        return Resp(self.head_status, {}, headers={"Content-Type": ctype})

    def post(self, url, data=None, **kw):
        self.calls.append(("POST", url, dict(data or {})))
        if url.endswith("/media"):
            mtype = data.get("media_type", "image")
            if mtype in self.fail_create_for:
                body = '{"error":{"message":"Invalid parameter","code":100}}'
                if self.echo:
                    body = body[:-1] + f',"access_token":"{data["access_token"]}"}}'
                return Resp(400, None, text=body)
            self.n += 1
            return Resp(200, {"id": f"C{self.n}"})
        if url.endswith("/media_publish"):
            if self.publish_fail:
                return Resp(500, None, text='{"error":{"message":"oops"}}')
            return Resp(200, {"id": "M_" + data["creation_id"]})
        raise AssertionError(url)

    def get(self, url, params=None, **kw):
        self.calls.append(("GET", url, dict(params or {})))
        code = self.status_seq.pop(0) if self.status_seq else "FINISHED"
        return Resp(200, {"status_code": code, "id": url.rsplit("/", 1)[-1]})

    def graph_calls(self):
        return [c for c in self.calls if c[1].startswith("https://graph.instagram.com")]


def clock_at(y, m, d, hh=9, mm=5):
    return lambda: dt.datetime(y, m, d, hh, mm, tzinfo=pi.JST)


@pytest.fixture
def paths(tmp_path):
    sp = tmp_path / "state.json"
    lp = tmp_path / "post_log.txt"
    pi.save_state(pi.default_state(), str(sp))
    lp.write_text("# log\n", encoding="utf-8")
    return str(sp), str(lp)


def run(paths, argv=None, env=None, session=None, clock=None, sleeps=None):
    sp, lp = paths
    sl = sleeps if sleeps is not None else []
    return pi.run(argv or [], env=env if env is not None else dict(ENV_OK), session=session or FakeSession(),
                  sleep=sl.append, clock=clock or clock_at(2026, 10, 13), state_path=sp, log_path=lp)


@pytest.fixture
def no_reels(monkeypatch):
    monkeypatch.setattr(content, "REELS", [dict(id="r", video=None, caption="x")])


# ───────── スイッチ（定時実行のゲート） ─────────
def test_schedule_does_nothing_when_variable_not_true(paths, capsys):
    s = FakeSession()
    env = dict(ENV_OK, GITHUB_EVENT_NAME="schedule")       # IG_AUTOPOST_ENABLED なし
    assert run(paths, env=env, session=s) == 0
    assert s.calls == []
    assert json.load(open(paths[0])) == pi.default_state()
    for v in ("false", "TRUE ", "1", ""):
        env["IG_AUTOPOST_ENABLED"] = v
        if v.strip().lower() == "true":
            continue
        assert run(paths, env=env, session=s) == 0
    assert s.calls == []


def test_schedule_runs_when_enabled(paths, no_reels):
    s = FakeSession()
    env = dict(ENV_OK, GITHUB_EVENT_NAME="schedule", IG_AUTOPOST_ENABLED="true")
    assert run(paths, env=env, session=s) == 0
    assert len([c for c in s.calls if c[1].endswith("/media_publish")]) == 2


def test_missing_secrets_fails_clearly(paths, capsys):
    s = FakeSession()
    assert run(paths, env={"GITHUB_EVENT_NAME": "workflow_dispatch"}, session=s) == 1
    assert "IG_ACCESS_TOKEN" in capsys.readouterr().out
    assert s.graph_calls() == []


# ───────── ドライラン ─────────
def test_dry_run_makes_no_api_calls_and_changes_nothing(paths, capsys, no_reels):
    s = FakeSession()
    before_log = open(paths[1], encoding="utf-8").read()
    assert run(paths, argv=["--dry-run"], env={"GITHUB_EVENT_NAME": "workflow_dispatch"}, session=s) == 0
    out = capsys.readouterr().out
    assert s.graph_calls() == []
    assert "f01-blend" in out and "s01-hours" in out
    assert "https://umamachicoffee.jp/instagram/generated/feed/f01-blend.jpg" in out
    assert json.load(open(paths[0])) == pi.default_state()
    assert open(paths[1], encoding="utf-8").read() == before_log


def test_dry_run_via_env_and_reports_missing_public_image(paths, capsys, no_reels):
    s = FakeSession(head_status=404)
    rc = run(paths, env={"DRY_RUN": "true", "GITHUB_EVENT_NAME": "workflow_dispatch"}, session=s)
    assert rc == 1
    assert "NG" in capsys.readouterr().out
    assert s.graph_calls() == []


# ───────── 通常の投稿 ─────────
def test_feed_and_story_success(paths, capsys, no_reels):
    s = FakeSession()
    assert run(paths, session=s) == 0
    g = s.graph_calls()
    creates = [c for c in g if c[1].endswith("/media")]
    assert [c[1] for c in creates] == [f"{BASE}/{USER}/media"] * 2
    feed, story = creates[0][2], creates[1][2]
    assert feed["image_url"] == config.GENERATED_BASE_URL + "feed/f01-blend.jpg"
    assert feed["caption"] == content.FEED[0]["caption"]
    assert "media_type" not in feed
    assert story["media_type"] == "STORIES" and "caption" not in story
    assert story["image_url"].endswith("/story/s01-hours.jpg")
    # トークンはURLに入れない
    assert all(TOKEN not in c[1] for c in s.calls)
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == 0 and st["feed"]["last_posted_date"] == "2026-10-13"
    assert st["story"]["last_index"] == 0 and st["story"]["last_media_id"] == "M_C2"
    assert st["reel"]["last_index"] == -1
    log = open(paths[1], encoding="utf-8").read()
    assert log.count("[OK]") == 2
    out = capsys.readouterr().out
    assert TOKEN not in log and TOKEN not in out and USER not in log


def test_rotation_continues_next_day_and_wraps(paths, no_reels):
    s = FakeSession()
    st = pi.default_state()
    st["feed"]["last_index"] = len(content.FEED) - 1        # 最後まで来た → 先頭へ
    st["story"]["last_index"] = 2
    expected_story = pi.pick_next("story", st, dt.date(2026, 10, 14))
    pi.save_state(st, paths[0])
    assert run(paths, session=s, clock=clock_at(2026, 10, 14)) == 0
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == 0
    assert st["feed"]["last_id"] == content.FEED[0]["id"]
    assert st["story"]["last_index"] == expected_story
    assert expected_story != 2


def test_skip_if_already_posted_today_unless_force(paths, capsys, no_reels):
    st = pi.default_state()
    for t in ("feed", "story"):
        st[t]["last_posted_date"] = "2026-10-13"
        st[t]["last_index"] = 0
    pi.save_state(st, paths[0])
    s = FakeSession()
    assert run(paths, session=s) == 0
    assert s.graph_calls() == []
    assert "すでに投稿済み" in capsys.readouterr().out
    assert run(paths, argv=["--force"], session=s) == 0
    assert len([c for c in s.calls if c[1].endswith("/media_publish")]) == 2
    assert json.load(open(paths[0]))["feed"]["last_index"] == 1


def test_only_option_posts_single_type(paths, no_reels):
    s = FakeSession()
    assert run(paths, argv=["--only", "feed"], session=s) == 0
    creates = [c for c in s.calls if c[1].endswith("/media")]
    assert len(creates) == 1 and "image_url" in creates[0][2] and "media_type" not in creates[0][2]
    st = json.load(open(paths[0]))
    assert st["story"]["last_posted_date"] is None
    env = dict(ENV_OK, ONLY="story")
    s2 = FakeSession()
    assert run(paths, env=env, session=s2) == 0
    assert [c[2]["media_type"] for c in s2.calls if c[1].endswith("/media")] == ["STORIES"]


# ───────── 失敗時 ─────────
def test_one_type_failing_does_not_block_others(paths, no_reels):
    s = FakeSession(fail_create_for={"image"}, echo_token_in_error=True)
    assert run(paths, session=s) == 1
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == -1 and st["feed"]["last_posted_date"] is None   # 失敗 → 更新しない
    assert st["story"]["last_index"] == 0                                            # 成功 → 更新
    log = open(paths[1], encoding="utf-8").read()
    assert "[FAIL] feed" in log and "HTTP 400" in log and "Invalid parameter" in log
    assert TOKEN not in log and "***" in log


def test_status_error_and_timeout(paths, no_reels):
    s = FakeSession(status_seq=["ERROR"])
    assert run(paths, argv=["--only", "feed"], session=s) == 1
    assert "ERROR" in open(paths[1], encoding="utf-8").read()
    sleeps = []
    s = FakeSession(status_seq=["IN_PROGRESS"] * 100)
    assert run(paths, argv=["--only", "feed"], session=s, sleeps=sleeps) == 1
    assert sum(sleeps) == config.IMAGE_POLL_TIMEOUT_SEC
    assert json.load(open(paths[0]))["feed"]["last_index"] == -1


def test_publish_failure_does_not_update_state(paths, no_reels):
    s = FakeSession(publish_fail=True)
    assert run(paths, argv=["--only", "feed"], session=s) == 1
    assert json.load(open(paths[0]))["feed"]["last_posted_date"] is None


def test_unreachable_public_url_skips_api(paths, no_reels):
    s = FakeSession(head_status=404)
    assert run(paths, argv=["--only", "feed"], session=s) == 1
    assert s.graph_calls() == []
    assert "HTTP 404" in open(paths[1], encoding="utf-8").read()


def test_network_exception_message_does_not_leak_token(paths, no_reels):
    class Boom(FakeSession):
        def get(self, url, params=None, **kw):
            raise requests.ConnectionError(f"failed {url}?access_token={params['access_token']}")
    s = Boom()
    assert run(paths, argv=["--only", "feed"], session=s) == 1
    log = open(paths[1], encoding="utf-8").read()
    assert "ConnectionError" in log and TOKEN not in log


# ───────── リール ─────────
def test_reel_skipped_cleanly_when_no_videos(paths, capsys, monkeypatch):
    monkeypatch.setattr(content, "REELS", [
        dict(id="r01", video=None, caption="c"),
        dict(id="r02", video="", caption="c"),
    ])
    s = FakeSession()
    # 2026-10-16 は金曜日（CADENCE の reel 曜日）
    assert run(paths, argv=["--only", "reel"], session=s, clock=clock_at(2026, 10, 16)) == 0
    assert s.calls == []
    assert "投稿できる項目がありません" in capsys.readouterr().out


def test_reel_posts_on_listed_weekday_with_polling(paths, monkeypatch):
    monkeypatch.setattr(content, "REELS", [dict(id="r01", video="r01.mp4", caption="キャプション\n\nCaption\n\n#a")])
    sleeps = []
    s = FakeSession(status_seq=["IN_PROGRESS", "IN_PROGRESS", "FINISHED"])
    assert run(paths, argv=["--only", "reel"], session=s, clock=clock_at(2026, 10, 16), sleeps=sleeps) == 0
    create = [c for c in s.calls if c[1].endswith("/media")][0][2]
    assert create["media_type"] == "REELS"
    assert create["video_url"] == "https://umamachicoffee.jp/instagram/videos/r01.mp4"
    assert sleeps == [config.VIDEO_POLL_INTERVAL_SEC] * 2
    assert json.load(open(paths[0]))["reel"]["last_index"] == 0
    # 金曜以外は投稿しない
    s2 = FakeSession()
    assert run(paths, argv=["--only", "reel"], session=s2, clock=clock_at(2026, 10, 17)) == 0
    assert s2.calls == []


def test_reel_timeout_after_about_five_minutes(paths, monkeypatch):
    monkeypatch.setattr(content, "REELS", [dict(id="r01", video="https://example.com/v.mp4", caption="c")])
    sleeps = []
    s = FakeSession(status_seq=["IN_PROGRESS"] * 1000)
    assert run(paths, argv=["--only", "reel"], session=s, clock=clock_at(2026, 10, 16), sleeps=sleeps) == 1
    assert sum(sleeps) == config.VIDEO_POLL_TIMEOUT_SEC == 300


# ───────── 選び方・頻度 ─────────
def test_seasonal_entries_only_in_their_months():
    st = pi.default_state()
    seasonal = [i for i, e in enumerate(content.FEED) if e.get("months")]
    assert seasonal, "季節ものの項目がある前提"
    for i in seasonal:
        months = content.FEED[i]["months"]
        in_month = dt.date(2026, months[0], 15)
        other = next(m for m in range(1, 13) if m not in months)
        out_month = dt.date(2027, other, 15)
        st["feed"]["last_index"] = i - 1
        assert pi.pick_next("feed", st, in_month) == i, content.FEED[i]["id"]
        assert pi.pick_next("feed", st, out_month) != i, content.FEED[i]["id"]


def test_until_is_inclusive_then_skips():
    st = pi.default_state()
    found = False
    for kind, entries in (("feed", content.FEED), ("story", content.STORIES)):
        dated = [(i, e) for i, e in enumerate(entries) if e.get("until")]
        for i, e in dated:
            found = True
            month, day = pi.parse_month_day(e["until"])
            st[kind]["last_index"] = i - 1
            on = dt.date(2026, month, day)
            if e.get("months"):
                assert on.month in e["months"], e["id"]
            assert pi.is_eligible(kind, e, on) is True, e["id"]
            assert pi.pick_next(kind, st, on) == i, e["id"]
            after = on + dt.timedelta(days=1)
            assert pi.is_eligible(kind, e, after) is False, e["id"]
            assert pi.pick_next(kind, st, after) != i, e["id"]
    assert found, "until 付きの項目がある前提"


def test_parse_month_day():
    assert pi.parse_month_day("12-25") == (12, 25)
    assert pi.parse_month_day("1-5") == (1, 5)
    with pytest.raises(ValueError):
        pi.parse_month_day("2026-12-25")
    with pytest.raises(ValueError):
        pi.parse_month_day("13-01")


def test_disabled_entries_are_skipped_in_rotation(monkeypatch):
    feed = [dict(e) for e in content.FEED if e.get("enabled", True) is not False]   # もともと止めている項目は除いて試す
    feed[1]["enabled"] = False
    feed[4]["enabled"] = False
    monkeypatch.setattr(content, "FEED", feed)
    st = pi.default_state()
    disabled = [i for i, e in enumerate(content.FEED) if e.get("enabled", True) is False]
    assert disabled == [1, 4]
    for i in disabled:
        st["feed"]["last_index"] = i - 1
        assert pi.pick_next("feed", st, dt.date(2026, 10, 20)) != i
    # 一巡しても無効な項目は一度も選ばれない
    st = pi.default_state()
    seen = set()
    for _ in range(len(content.FEED) * 2):
        i = pi.pick_next("feed", st, dt.date(2026, 10, 20))
        seen.add(i)
        st["feed"]["last_index"] = i
    assert not (seen & set(disabled))


def test_all_disabled_means_skip(paths, monkeypatch):
    monkeypatch.setattr(content, "FEED", [dict(content.FEED[0], enabled=False)])
    monkeypatch.setattr(content, "STORIES", [])
    s = FakeSession()
    assert run(paths, session=s) == 0
    assert s.calls == []


def test_empty_lists_skip(paths, monkeypatch, capsys):
    monkeypatch.setattr(content, "FEED", [])
    monkeypatch.setattr(content, "STORIES", [])
    s = FakeSession()
    assert run(paths, session=s) == 0
    assert s.calls == []


def test_cadence_weekdays():
    c = {"feed": {"enabled": True, "days": ["mon", "thu"]}, "story": {"enabled": False, "days": "daily"}}
    assert pi.is_due("feed", dt.date(2026, 10, 12), c)[0]        # 月
    assert not pi.is_due("feed", dt.date(2026, 10, 13), c)[0]    # 火
    assert not pi.is_due("story", dt.date(2026, 10, 13), c)[0]
    assert not pi.is_due("reel", dt.date(2026, 10, 13), c)[0]    # 設定なし → 投稿しない


def test_default_cadence_matches_decision():
    assert config.CADENCE["feed"] == {"enabled": True, "days": "daily"}
    assert config.CADENCE["story"] == {"enabled": True, "days": "daily"}
    assert config.GRAPH_HOST == "https://graph.instagram.com"
    assert config.API_VERSION == "v21.0"


def test_jst_date_used_not_utc(paths, no_reels):
    # UTC 2026-10-12 23:30 = JST 2026-10-13 08:30 → 日付は 10-13 として扱う
    utc = dt.datetime(2026, 10, 12, 23, 30, tzinfo=dt.timezone.utc)
    s = FakeSession()
    assert run(paths, session=s, clock=lambda: utc.astimezone(pi.JST)) == 0
    assert json.load(open(paths[0]))["feed"]["last_posted_date"] == "2026-10-13"

# ───────── 営業時間外の先送りと繰り越し ─────────
def test_schedule_outside_window_does_not_post_or_change_state(paths, no_reels, capsys):
    s = FakeSession()
    env = dict(ENV_OK, GITHUB_EVENT_NAME="schedule", IG_AUTOPOST_ENABLED="true")
    before = json.load(open(paths[0]))
    # 2026-12-03 5:56 JST は 8〜17 時の外（実際に遅れた定時実行）
    assert run(paths, env=env, session=s, clock=clock_at(2026, 12, 3, 5, 56)) == 0
    assert s.graph_calls() == []
    assert json.load(open(paths[0])) == before
    assert "先送り" in capsys.readouterr().out


def test_manual_run_outside_window_still_posts(paths, no_reels):
    s = FakeSession()
    assert run(paths, session=s, clock=clock_at(2026, 12, 3, 5, 56)) == 0
    assert len([c for c in s.calls if c[1].endswith("/media_publish")]) == 2


def test_catch_up_dates_skips_non_due_days():
    st = pi.default_state()
    st["reel"]["last_posted_date"] = "2026-11-27"   # 金曜
    # 2026-12-04 も金曜。間の土〜木は CADENCE 外なので含まれない
    days = pi.catch_up_dates("reel", st, dt.date(2026, 12, 4))
    assert days == [dt.date(2026, 12, 4)]
    st["feed"]["last_posted_date"] = "2026-12-01"
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 4)) == [
        dt.date(2026, 12, 2), dt.date(2026, 12, 3), dt.date(2026, 12, 4)
    ]
    st["feed"]["last_posted_date"] = "2026-12-04"
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 4)) == []
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 4), force=True) == [dt.date(2026, 12, 4)]
    st["feed"]["last_posted_date"] = None
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 4)) == [dt.date(2026, 12, 4)]


def test_catch_up_limits_due_days_not_calendar_days():
    """リールを休んだあとでも、暦日7日で次の金曜が消えない（上限は投稿日7件）。"""
    st = pi.default_state()
    st["reel"]["last_posted_date"] = "2026-12-04"
    assert pi.catch_up_dates("reel", st, dt.date(2026, 12, 25)) == [
        dt.date(2026, 12, 11), dt.date(2026, 12, 18), dt.date(2026, 12, 25)
    ]
    # フィードは毎日なので、従来どおり最大7日分
    st["feed"]["last_posted_date"] = "2026-12-01"
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 20)) == [
        dt.date(2026, 12, 2), dt.date(2026, 12, 3), dt.date(2026, 12, 4),
        dt.date(2026, 12, 5), dt.date(2026, 12, 6), dt.date(2026, 12, 7),
        dt.date(2026, 12, 8),
    ]


def test_catch_up_posts_one_item_per_missed_due_day(paths, monkeypatch):
    feed = [
        dict(id="fa", photo="a.jpg", caption="a", enabled=True),
        dict(id="fb", photo="b.jpg", caption="b", enabled=True),
        dict(id="fc", photo="c.jpg", caption="c", enabled=True),
        dict(id="fd", photo="d.jpg", caption="d", enabled=True),
    ]
    stories = [
        dict(id="sa", photo="a.jpg", enabled=True),
        dict(id="sb", photo="b.jpg", enabled=True),
        dict(id="sc", photo="c.jpg", enabled=True),
        dict(id="sd", photo="d.jpg", enabled=True),
    ]
    monkeypatch.setattr(content, "FEED", feed)
    monkeypatch.setattr(content, "STORIES", stories)
    monkeypatch.setattr(content, "REELS", [dict(id="r1", video="r.mp4", caption="c")])
    st = pi.default_state()
    st["feed"].update({"last_index": 0, "last_posted_date": "2026-12-01", "last_id": "fa",
                       "history": {"fa": "2026-12-01"}})
    st["story"].update({"last_index": 0, "last_posted_date": "2026-12-01", "last_id": "sa"})
    st["reel"].update({"last_index": -1, "last_posted_date": "2026-11-27"})
    pi.save_state(st, paths[0])
    s = FakeSession()
    assert run(paths, session=s, clock=clock_at(2026, 12, 4, 9, 0)) == 0
    media = [c for c in s.calls if c[1].endswith("/media")]
    feed_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media if "image_url" in c[2] and "/feed/" in c[2]["image_url"]]
    story_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media if c[2].get("media_type") == "STORIES"]
    reel_ids = [c[2]["video_url"].rsplit("/", 1)[-1] for c in media if c[2].get("media_type") == "REELS"]
    assert feed_ids == ["fb.jpg", "fc.jpg", "fd.jpg"]
    assert story_ids == ["sb.jpg", "sc.jpg", "sd.jpg"]
    assert reel_ids == ["r.mp4"]
    st = json.load(open(paths[0]))
    assert st["feed"]["last_id"] == "fd" and st["feed"]["last_posted_date"] == "2026-12-04"
    assert st["story"]["last_id"] == "sd" and st["story"]["last_posted_date"] == "2026-12-04"
    assert st["reel"]["last_id"] == "r1" and st["reel"]["last_posted_date"] == "2026-12-04"


def test_catch_up_respects_start_date_and_history(paths, monkeypatch, capsys):
    feed = [
        dict(id="old", photo="a.jpg", caption="old", enabled=True),
        dict(id="f17-ham-egg-sandwich", photo="b.jpg", caption="new", enabled=True, start_date="2026-12-03"),
        dict(id="f18", photo="c.jpg", caption="later", enabled=True, start_date="2026-12-05"),
    ]
    monkeypatch.setattr(content, "FEED", feed)
    monkeypatch.setattr(content, "STORIES", [])
    monkeypatch.setattr(content, "REELS", [dict(id="r", video=None, caption="x")])
    st = pi.default_state()
    st["feed"].update({"last_index": 0, "last_posted_date": "2026-11-30", "last_id": "old",
                       "history": {"old": "2026-11-30"}})
    pi.save_state(st, paths[0])
    s = FakeSession()
    assert run(paths, argv=["--only", "feed"], session=s, clock=clock_at(2026, 12, 4, 9, 0)) == 0
    media = [c for c in s.calls if c[1].endswith("/media")]
    assert len(media) == 1
    assert media[0][2]["image_url"].endswith("/f17-ham-egg-sandwich.jpg")
    st = json.load(open(paths[0]))
    assert st["feed"]["last_id"] == "f17-ham-egg-sandwich"
    assert st["feed"]["last_posted_date"] == "2026-12-03"  # 枠の日付。12/4 は項目なし
    out = capsys.readouterr().out
    assert "2026-12-01 は投稿できる項目がありません" in out
    assert "2026-12-02 は投稿できる項目がありません" in out
    assert "2026-12-04 は投稿できる項目がありません" in out


def test_catch_up_dry_run_advances_selection_without_writing_state(paths, monkeypatch, capsys):
    stories = [
        dict(id="sa", photo="a.jpg", enabled=True),
        dict(id="sb", photo="b.jpg", enabled=True),
        dict(id="sc", photo="c.jpg", enabled=True),
    ]
    monkeypatch.setattr(content, "FEED", [])
    monkeypatch.setattr(content, "STORIES", stories)
    monkeypatch.setattr(content, "REELS", [dict(id="r", video=None, caption="x")])
    st = pi.default_state()
    st["story"].update({"last_index": 0, "last_posted_date": "2026-12-01", "last_id": "sa"})
    pi.save_state(st, paths[0])
    before = json.load(open(paths[0]))
    s = FakeSession()
    assert run(paths, argv=["--dry-run", "--only", "story"], session=s, clock=clock_at(2026, 12, 3, 9, 0)) == 0
    out = capsys.readouterr().out
    assert "sb" in out and "sc" in out
    assert "（2026-12-02 分）" in out and "sc" in out
    assert s.graph_calls() == []
    assert json.load(open(paths[0])) == before


def test_outside_window_then_in_window_catches_up(paths, no_reels):
    s = FakeSession()
    env = dict(ENV_OK, GITHUB_EVENT_NAME="schedule", IG_AUTOPOST_ENABLED="true")
    st = pi.default_state()
    st["feed"].update({"last_index": 0, "last_posted_date": "2026-12-01", "last_id": content.FEED[0]["id"]})
    st["story"].update({"last_index": 0, "last_posted_date": "2026-12-01", "last_id": content.STORIES[0]["id"]})
    pi.save_state(st, paths[0])
    assert run(paths, env=env, session=s, clock=clock_at(2026, 12, 2, 0, 15)) == 0
    assert s.graph_calls() == []
    assert json.load(open(paths[0]))["feed"]["last_posted_date"] == "2026-12-01"
    s2 = FakeSession()
    assert run(paths, env=env, session=s2, clock=clock_at(2026, 12, 2, 9, 0)) == 0
    published = [c for c in s2.calls if c[1].endswith("/media_publish")]
    assert len(published) == 2
    st = json.load(open(paths[0]))
    assert st["feed"]["last_posted_date"] == "2026-12-02"
    assert st["story"]["last_posted_date"] == "2026-12-02"


# ───────── 特定日の自動投稿スキップ（SKIP_DATES） ─────────
def test_skip_dates_config_and_is_due():
    """12/19 はフィードとストーリーだけ休み。前後の日とリールは通常どおり。"""
    assert config.SKIP_DATES == {
        "2026-12-10": ["feed", "story"],
        "2026-12-11": ["feed", "story"],
        "2026-12-12": ["feed", "story"],
        "2026-12-19": ["feed", "story"],
    }
    d19 = dt.date(2026, 12, 19)
    ok18, _ = pi.is_due("feed", dt.date(2026, 12, 18))
    ok19f, why19f = pi.is_due("feed", d19)
    ok19s, why19s = pi.is_due("story", d19)
    ok19r, why19r = pi.is_due("reel", d19)
    ok20, _ = pi.is_due("feed", dt.date(2026, 12, 20))
    assert ok18 and ok20
    assert not ok19f and "SKIP_DATES" in why19f and "2026-12-19" in why19f
    assert not ok19s and "SKIP_DATES" in why19s
    # 12/19 は土曜で、リールは金曜のみ。休み理由は CADENCE であり、SKIP_DATES ではない
    assert not ok19r
    assert "SKIP_DATES" not in why19r
    assert pi.is_due("reel", dt.date(2026, 12, 18))[0]   # 金曜はこれまでどおり対象


def test_catch_up_does_not_fill_skipped_dec19():
    """12/19 を飛ばしたあと 12/20 に走っても、12/19 分のフィード・ストーリーは繰り越さない。"""
    st = pi.default_state()
    st["feed"]["last_posted_date"] = "2026-12-17"
    st["story"]["last_posted_date"] = "2026-12-17"
    st["reel"]["last_posted_date"] = "2026-12-11"  # 前の金曜
    assert pi.catch_up_dates("feed", st, dt.date(2026, 12, 20)) == [
        dt.date(2026, 12, 18), dt.date(2026, 12, 20)
    ]
    assert pi.catch_up_dates("story", st, dt.date(2026, 12, 20)) == [
        dt.date(2026, 12, 18), dt.date(2026, 12, 20)
    ]
    # リールは SKIP_DATES の対象外。金曜だけ入る（12/18）
    assert pi.catch_up_dates("reel", st, dt.date(2026, 12, 20)) == [dt.date(2026, 12, 18)]


def test_skip_dates_dec19_does_not_post_or_advance_index(paths, monkeypatch, capsys):
    """12/18 と 12/20 は投稿し、12/19 は出さない。スキップ時は last_index を進めない。"""
    feed = [
        dict(id="fa", photo="a.jpg", caption="a", enabled=True),
        dict(id="fb", photo="b.jpg", caption="b", enabled=True),
        dict(id="fc", photo="c.jpg", caption="c", enabled=True),
    ]
    stories = [
        dict(id="sa", photo="a.jpg", enabled=True),
        dict(id="sb", photo="b.jpg", enabled=True),
        dict(id="sc", photo="c.jpg", enabled=True),
    ]
    monkeypatch.setattr(content, "FEED", feed)
    monkeypatch.setattr(content, "STORIES", stories)
    monkeypatch.setattr(content, "REELS", [dict(id="r1", video="r.mp4", caption="c")])
    st = pi.default_state()
    st["feed"].update({"last_index": 0, "last_posted_date": "2026-12-17", "last_id": "fa",
                       "history": {"fa": "2026-12-17"}})
    st["story"].update({"last_index": 0, "last_posted_date": "2026-12-17", "last_id": "sa"})
    st["reel"].update({"last_index": -1, "last_posted_date": "2026-12-11"})
    pi.save_state(st, paths[0])

    def posted_ids(session):
        media = [c for c in session.calls if c[1].endswith("/media")]
        feed_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media
                    if "image_url" in c[2] and "/feed/" in c[2]["image_url"]]
        story_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media
                     if c[2].get("media_type") == "STORIES"]
        reel_ids = [c[2]["video_url"].rsplit("/", 1)[-1] for c in media
                    if c[2].get("media_type") == "REELS"]
        return feed_ids, story_ids, reel_ids

    # 12/18（金）: フィード・ストーリー・リールが出る
    s18 = FakeSession()
    assert run(paths, session=s18, clock=clock_at(2026, 12, 18, 9, 0)) == 0
    assert posted_ids(s18) == (["fb.jpg"], ["sb.jpg"], ["r.mp4"])
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == 1 and st["feed"]["last_id"] == "fb"
    assert st["feed"]["last_posted_date"] == "2026-12-18"
    assert st["story"]["last_index"] == 1 and st["story"]["last_posted_date"] == "2026-12-18"
    assert st["reel"]["last_id"] == "r1" and st["reel"]["last_posted_date"] == "2026-12-18"
    before_19 = st

    # 12/19（土）: フィードとストーリーは出さない。last_index / last_posted_date は据え置き。リールは金曜のみなので元々出ない。
    s19 = FakeSession()
    assert run(paths, session=s19, clock=clock_at(2026, 12, 19, 9, 0)) == 0
    assert posted_ids(s19) == ([], [], [])
    assert s19.graph_calls() == []
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == 1 and st["feed"]["last_posted_date"] == "2026-12-18"
    assert st["story"]["last_index"] == 1 and st["story"]["last_posted_date"] == "2026-12-18"
    assert st["reel"] == before_19["reel"]
    out = capsys.readouterr().out
    assert "SKIP_DATES" in out
    assert "2026-12-19" in out

    # 12/20（日）: 12/19 分は繰り越さず、次の1件だけ（fb の次の fc / sc）
    s20 = FakeSession()
    assert run(paths, session=s20, clock=clock_at(2026, 12, 20, 9, 0)) == 0
    assert posted_ids(s20) == (["fc.jpg"], ["sc.jpg"], [])
    st = json.load(open(paths[0]))
    assert st["feed"]["last_index"] == 2 and st["feed"]["last_id"] == "fc"
    assert st["feed"]["last_posted_date"] == "2026-12-20"
    assert st["story"]["last_index"] == 2 and st["story"]["last_id"] == "sc"
    assert st["story"]["last_posted_date"] == "2026-12-20"
    assert st["reel"]["last_posted_date"] == "2026-12-18"


# ───────── リールの21日再掲禁止 ─────────
def _posted_ids(session):
    media = [c for c in session.calls if c[1].endswith("/media")]
    feed_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media
                if "image_url" in c[2] and "/feed/" in c[2]["image_url"]]
    story_ids = [c[2]["image_url"].rsplit("/", 1)[-1] for c in media
                 if c[2].get("media_type") == "STORIES"]
    reel_ids = [c[2]["video_url"].rsplit("/", 1)[-1] for c in media
                if c[2].get("media_type") == "REELS"]
    return feed_ids, story_ids, reel_ids


def test_repeat_min_days_includes_reel_and_leaves_other_settings():
    """リールにも21日ルールを入れる。CADENCE・SKIP_DATES・投稿窓は変えない。"""
    assert config.REPEAT_MIN_DAYS["feed"] == 21
    assert config.REPEAT_MIN_DAYS["reel"] == 21
    assert "story" not in config.REPEAT_MIN_DAYS
    assert config.CADENCE["reel"] == {"enabled": True, "days": ["fri"]}
    assert config.SKIP_DATES == {
        "2026-12-10": ["feed", "story"],
        "2026-12-11": ["feed", "story"],
        "2026-12-12": ["feed", "story"],
        "2026-12-19": ["feed", "story"],
    }
    assert config.SCHEDULE_WINDOW_JST == (8, 17)


def test_r04_cinematic_stays_disabled():
    r04 = next(e for e in content.REELS if e["id"] == "r04-cinematic")
    assert r04.get("enabled") is False
    assert r04.get("video")


def test_parse_log_history_keeps_latest_ok_reel():
    import tempfile
    text = (
        "# header\n"
        "2026-12-01 15:01:30 JST [OK] reel #3 r04-cinematic media_id=18501280027105198\n"
        "2026-12-01 15:02:00 JST [FAIL] reel #4 r05-cappuccino-shot https://example -- timeout\n"
        "2026-12-04 09:03:05 JST [OK] reel #4 r05-cappuccino-shot media_id=18119421761602833 slot=2026-12-04\n"
        "2026-11-20 10:00:00 JST [OK] reel #4 r05-cappuccino-shot media_id=old\n"
    )
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as f:
        f.write(text)
        path = f.name
    hist = pi.parse_log_history(path)
    assert hist["reel"]["r04-cinematic"] == "2026-12-01"
    assert hist["reel"]["r05-cappuccino-shot"] == "2026-12-04"  # 新しい日付を採用。FAILは無視
    assert hist["feed"] == {}


def test_seed_history_fills_from_log_and_last_id_without_overwrite(tmp_path):
    log = tmp_path / "post_log.txt"
    log.write_text(
        "2026-12-01 15:01:30 JST [OK] reel #3 r04-cinematic media_id=1\n"
        "2026-12-04 09:03:05 JST [OK] reel #4 r05-cappuccino-shot media_id=2 slot=2026-12-04\n",
        encoding="utf-8",
    )
    st = pi.default_state()
    st["reel"].update({"last_index": 4, "last_posted_date": "2026-12-04", "last_id": "r05-cappuccino-shot",
                       "history": {"r05-cappuccino-shot": "2026-11-01"}})
    pi.seed_history(st, str(log))
    assert st["reel"]["history"]["r05-cappuccino-shot"] == "2026-11-01"  # 既存は上書きしない
    assert st["reel"]["history"]["r04-cinematic"] == "2026-12-01"

    st2 = pi.default_state()
    st2["reel"].update({"last_index": 4, "last_posted_date": "2026-12-04", "last_id": "r05-cappuccino-shot"})
    empty = tmp_path / "empty.txt"
    empty.write_text("# log\n", encoding="utf-8")
    pi.seed_history(st2, str(empty))
    assert st2["reel"]["history"] == {"r05-cappuccino-shot": "2026-12-04"}

    st3 = pi.default_state()
    pi.seed_history(st3, str(empty))
    assert "history" not in st3["reel"]


def test_reel_history_is_recorded_on_success(paths, monkeypatch):
    monkeypatch.setattr(content, "REELS", [dict(id="r01", video="r01.mp4", caption="c")])
    s = FakeSession()
    assert run(paths, argv=["--only", "reel"], session=s, clock=clock_at(2026, 10, 16)) == 0
    st = json.load(open(paths[0]))
    assert st["reel"]["last_id"] == "r01"
    assert st["reel"]["history"]["r01"] == "2026-10-16"


def test_reel_not_reposted_within_21_days_feed_story_continue(paths, monkeypatch, capsys):
    """history が無い本番相当の state でも、log / last_id から補完して21日以内の再掲を止める。
    出せるリールが無ければその日はリールなし。フィード・ストーリーは通常どおり。
    12/11 は SKIP_DATES でフィード・ストーリーを休む日になったので、ここでは SKIP_DATES を外して
    リールの21日ルールだけを確かめる（12/11 の休み自体は SKIP_DATES のテストで確認）。"""
    monkeypatch.setattr(config, "SKIP_DATES", {})
    monkeypatch.setattr(content, "REELS", [
        dict(id="r04-cinematic", video="c.mp4", caption="c", enabled=False),
        dict(id="r05-cappuccino-shot", video="cappuccino-shot.mp4", caption="c"),
    ])
    monkeypatch.setattr(content, "FEED", [
        dict(id="fa", photo="a.jpg", caption="a"),
        dict(id="fb", photo="b.jpg", caption="b"),
    ])
    monkeypatch.setattr(content, "STORIES", [
        dict(id="sa", photo="a.jpg"),
        dict(id="sb", photo="b.jpg"),
    ])
    st = pi.default_state()
    st["reel"].update({"last_index": 1, "last_posted_date": "2026-12-04",
                       "last_id": "r05-cappuccino-shot"})  # history なし（本番と同様）
    st["feed"].update({"last_index": 0, "last_posted_date": "2026-12-10", "last_id": "fa"})
    st["story"].update({"last_index": 0, "last_posted_date": "2026-12-10", "last_id": "sa"})
    pi.save_state(st, paths[0])
    with open(paths[1], "w", encoding="utf-8") as f:
        f.write(
            "2026-12-01 15:01:30 JST [OK] reel #0 r04-cinematic media_id=1\n"
            "2026-12-04 09:03:05 JST [OK] reel #1 r05-cappuccino-shot media_id=2 slot=2026-12-04\n"
        )

    s11 = FakeSession()
    assert run(paths, session=s11, clock=clock_at(2026, 12, 11, 9, 0)) == 0
    assert _posted_ids(s11) == (["fb.jpg"], ["sb.jpg"], [])
    st = json.load(open(paths[0]))
    assert st["reel"]["last_posted_date"] == "2026-12-04"
    assert st["reel"]["last_id"] == "r05-cappuccino-shot"
    assert st["reel"]["last_index"] == 1
    assert st["reel"]["history"]["r05-cappuccino-shot"] == "2026-12-04"
    assert st["reel"]["history"]["r04-cinematic"] == "2026-12-01"
    assert st["feed"]["last_id"] == "fb"
    assert "投稿できる項目がありません" in capsys.readouterr().out

    s18 = FakeSession()
    assert run(paths, session=s18, clock=clock_at(2026, 12, 18, 9, 0)) == 0
    feed_ids, story_ids, reel_ids = _posted_ids(s18)
    assert reel_ids == []
    assert feed_ids and story_ids
    st = json.load(open(paths[0]))
    assert st["reel"]["last_posted_date"] == "2026-12-04"

    # 12/25 は 12/4 の21日後。(today-last).days < 21 が False なので再掲可
    s25 = FakeSession()
    assert run(paths, session=s25, clock=clock_at(2026, 12, 25, 9, 0)) == 0
    assert _posted_ids(s25)[2] == ["cappuccino-shot.mp4"]
    st = json.load(open(paths[0]))
    assert st["reel"]["last_posted_date"] == "2026-12-25"
    assert st["reel"]["last_id"] == "r05-cappuccino-shot"
    assert st["reel"]["history"]["r05-cappuccino-shot"] == "2026-12-25"


def test_load_state_without_reel_history_is_backward_compatible(tmp_path):
    """history キーが無い古い state.json でも読み込める。"""
    path = tmp_path / "state.json"
    path.write_text(json.dumps({
        "feed": {"last_index": 0, "last_posted_date": "2026-12-05", "last_id": "f18"},
        "story": {"last_index": 0, "last_posted_date": "2026-12-05", "last_id": "s08"},
        "reel": {"last_index": 4, "last_posted_date": "2026-12-04",
                 "last_media_id": "18119421761602833", "last_id": "r05-cappuccino-shot"},
    }), encoding="utf-8")
    st = pi.load_state(str(path))
    assert st["reel"]["last_id"] == "r05-cappuccino-shot"
    assert "history" not in st["reel"]
    assert pi.posted_recently("reel", st, {"id": "r05-cappuccino-shot"}, dt.date(2026, 12, 18)) is False
    pi.seed_history(st, log_path=str(tmp_path / "missing.txt"))
    assert st["reel"]["history"]["r05-cappuccino-shot"] == "2026-12-04"
    assert pi.posted_recently("reel", st, {"id": "r05-cappuccino-shot"}, dt.date(2026, 12, 18)) is True


def test_skip_dates_dec10_12_stop_catch_up(paths, monkeypatch):
    """12/10〜12 はフィード・ストーリーを休み、12/13 は繰り越さず次の1件だけ。リールは対象外。"""
    for d in (10, 11, 12):
        day = dt.date(2026, 12, d)
        assert not pi.is_due("feed", day)[0]
        assert not pi.is_due("story", day)[0]
    assert "SKIP_DATES" not in pi.is_due("reel", dt.date(2026, 12, 11))[1]
    st = pi.default_state()
    st["feed"]["last_posted_date"] = "2026-12-09"
    st["story"]["last_posted_date"] = "2026-12-09"
    for kind in ("feed", "story"):
        assert pi.catch_up_dates(kind, st, dt.date(2026, 12, 12)) == []
        assert pi.catch_up_dates(kind, st, dt.date(2026, 12, 13)) == [dt.date(2026, 12, 13)]
