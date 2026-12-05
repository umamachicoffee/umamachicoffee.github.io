# -*- coding: utf-8 -*-
"""馬町珈琲 Instagram 自動投稿 ― 投稿本体。

GitHub Actions から1日1回（日本時間9:00ごろ）実行されます。
  python instagram/autopost/post_instagram.py --dry-run     # 投稿せず「何を投稿するか」だけ表示
  python instagram/autopost/post_instagram.py --only feed   # フィードだけ

ルール
- アクセストークン(IG_ACCESS_TOKEN)とユーザーID(IG_USER_ID)は環境変数からだけ読みます。ファイルやログには書きません。
- 種類（feed / story / reel）ごとに「次に投稿する番号」と「最後に投稿した日（日本時間）」と、項目ごとの投稿履歴（history）を state.json に記録します。
- 記録を更新するのは、その種類の投稿が成功したときだけ。失敗したら次回、同じものから再挑戦します。
- リールは history（無ければ post_log と last_id から補完）を見て、21日以内に出した項目は選びません。出せるリールが無ければその日はリールなし（再掲で埋めない）。フィード・ストーリーは通常どおり出します。
- 同じ日に同じ種類を2回投稿しません（--force を付けたときだけ例外）。ただし繰り越し分は、未投稿の投稿日ごとに1件ずつ、同じ実行で出します。
- config.SKIP_DATES に入っている日付・種類は投稿しない。last_index も last_posted_date も進めない（次の投稿日に回す。繰り越しでもその日は枠にしない）。
- 定時実行が営業時間外（config.SCHEDULE_WINDOW_JST の外）になったときは投稿せず、state.json は変えません。次の営業時間内の実行で、last_posted_date の翌日から繰り越します。同じ項目の二重投稿は history と last_index で防ぎます。
- 1つの種類が失敗しても、ほかの種類は続けます。1つでも失敗したら終了コード1（Actions が赤くなります）。
- 定時実行（schedule）は、リポジトリ変数 IG_AUTOPOST_ENABLED が "true" のときだけ動きます。
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import content  # noqa: E402

STATE_PATH = os.path.join(HERE, "state.json")
LOG_PATH = os.path.join(HERE, "post_log.txt")
JST = dt.timezone(dt.timedelta(hours=9), "JST")
TYPES = ("feed", "story", "reel")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
TYPE_LABEL = {"feed": "フィード", "story": "ストーリーズ", "reel": "リール"}


class PostError(Exception):
    """投稿の失敗（HTTPエラー、処理エラー、時間切れなど）。"""


# ───────────────────────── 小さな道具 ─────────────────────────
def now_jst():
    return dt.datetime.now(JST)


def redact(text, secrets):
    """ログに秘密の値が混ざらないよう伏せ字にする。"""
    text = str(text)
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


class Logger:
    def __init__(self, path, secrets=(), write_file=True, clock=now_jst):
        self.path = path
        self.secrets = [s for s in secrets if s]
        self.write_file = write_file
        self.clock = clock

    def __call__(self, level, message):
        line = f"{self.clock().strftime('%Y-%m-%d %H:%M:%S')} JST [{level}] {redact(message, self.secrets)}"
        print(line, flush=True)
        if self.write_file:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")


def default_state():
    return {t: {"last_index": -1, "last_posted_date": None, "last_media_id": None, "last_id": None} for t in TYPES}


def load_state(path=STATE_PATH):
    state = default_state()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        for t in TYPES:
            if isinstance(raw.get(t), dict):
                state[t].update(raw[t])
    return state


def save_state(state, path=STATE_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def entries_for(kind):
    return {"feed": content.FEED, "story": content.STORIES, "reel": content.REELS}[kind]


def parse_month_day(value):
    """until の 'MM-DD'（または 'M-D'）を (month, day) にする。"""
    parts = value.split("-")
    if len(parts) != 2:
        raise ValueError(f"until は MM-DD で指定してください: {value!r}")
    month, day = int(parts[0]), int(parts[1])
    if not (1 <= month <= 12 and 1 <= day <= 31):
        raise ValueError(f"until の日付が不正です: {value!r}")
    return month, day


def is_eligible(kind, entry, today):
    if entry.get("enabled", True) is False:
        return False                     # enabled=False の項目は投稿しない
    if kind == "reel" and not entry.get("video"):
        return False                     # 動画が未登録のリールは投稿しない
    start_date = entry.get("start_date")
    if start_date and today < dt.date.fromisoformat(start_date):
        return False                     # start_date（YYYY-MM-DD）より前は出さない
    months = entry.get("months")
    if months and today.month not in months:
        return False                     # 季節ものは対象の月だけ
    until = entry.get("until")
    if until and (today.month, today.day) > parse_month_day(until):
        return False                     # until（その日を含む）を過ぎたら出さない
    return True


def posted_recently(kind, state, entry, today):
    """config.REPEAT_MIN_DAYS 日以内に同じ項目を投稿していれば True（繰り返しを減らす）。"""
    days = entry.get("repeat_min_days", getattr(config, "REPEAT_MIN_DAYS", {}).get(kind, 0))
    last = (state[kind].get("history") or {}).get(entry["id"])
    if not days or not last:
        return False
    try:
        return (today - dt.date.fromisoformat(last)).days < days
    except ValueError:
        return False


_LOG_OK = re.compile(
    r"^(\d{4}-\d{2}-\d{2}) \d{2}:\d{2}:\d{2} JST \[OK\] (feed|story|reel) #\d+ (\S+)"
)


def parse_log_history(log_path):
    """post_log.txt の成功行から、種類ごと・項目ごとの最終投稿日を集める。"""
    out = {t: {} for t in TYPES}
    if not log_path or not os.path.exists(log_path):
        return out
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            m = _LOG_OK.match(line.strip())
            if not m:
                continue
            date_s, kind, entry_id = m.group(1), m.group(2), m.group(3)
            prev = out[kind].get(entry_id)
            if not prev or date_s > prev:
                out[kind][entry_id] = date_s
    return out


def seed_history(state, log_path=LOG_PATH, kinds=("reel",)):
    """history が無い項目だけ、post_log と last_id から埋める（既存の history は上書きしない）。

    本番の state.json を手で書き換えず、読み込み時にメモリ上で補完する。
    次にいずれかの投稿が成功して save_state されたとき、補完分もファイルに残る。
    """
    from_log = parse_log_history(log_path)
    for t in kinds:
        rec = state[t]
        hist = dict(rec.get("history") or {})
        changed = False
        for eid, date_s in from_log.get(t, {}).items():
            if eid not in hist:
                hist[eid] = date_s
                changed = True
        last_id, last_date = rec.get("last_id"), rec.get("last_posted_date")
        if last_id and last_date and last_id not in hist:
            hist[last_id] = last_date
            changed = True
        if changed:
            rec["history"] = hist
    return state


def record_history(state, kind, entry_id, date_s):
    """投稿が成功した項目の日付を history に残す（種類を問わず）。"""
    state[kind].setdefault("history", {})[entry_id] = date_s


def pick_next(kind, state, today):
    """前回の続きから、今日投稿できる最初の項目を選ぶ。無ければ None。"""
    entries = entries_for(kind)
    n = len(entries)
    if n == 0:
        return None
    start = (state[kind].get("last_index", -1) + 1) % n
    for k in range(n):
        i = (start + k) % n
        if is_eligible(kind, entries[i], today) and not posted_recently(kind, state, entries[i], today):
            return i
    return None


def is_due(kind, today, cadence=None):
    skipped = (getattr(config, "SKIP_DATES", None) or {}).get(today.isoformat(), ())
    if kind in skipped:
        return False, f"{today.isoformat()} は手動投稿のため自動投稿を休む（config.py の SKIP_DATES）"
    c = (cadence or config.CADENCE).get(kind, {})
    if not c.get("enabled", False):
        return False, "設定で無効（config.py の CADENCE）"
    days = c.get("days", "daily")
    if days == "daily":
        return True, ""
    wd = WEEKDAYS[today.weekday()]
    if wd in [d.lower()[:3] for d in days]:
        return True, ""
    return False, f"今日（{wd}）は投稿日ではありません（config.py の CADENCE）"


def media_url(kind, entry):
    if kind == "feed":
        return config.GENERATED_BASE_URL + "feed/" + entry["id"] + ".jpg"
    if kind == "story":
        return config.GENERATED_BASE_URL + "story/" + entry["id"] + ".jpg"
    v = entry["video"]
    return v if v.startswith("https://") else config.VIDEO_BASE_URL + v


def build_params(kind, entry, url):
    if kind == "feed":
        p = {"image_url": url, "caption": entry["caption"]}
    elif kind == "story":
        return {"media_type": "STORIES", "image_url": url}   # ストーリーズにキャプションは付けられない
    else:
        p = {"media_type": "REELS", "video_url": url, "caption": entry["caption"], "share_to_feed": "true"}
    loc = getattr(config, "LOCATION_ID", None)
    if loc:
        p["location_id"] = str(loc)          # 位置情報（Facebook ページの場所ID）。未設定なら付けない
    return p


def check_public_url(url, session, timeout=config.HTTP_TIMEOUT_SEC):
    """Instagram が取りに来る前に、画像・動画が公開URLで見られるか確かめる。"""
    try:
        r = session.head(url, timeout=timeout, allow_redirects=True)
    except requests.RequestException as e:
        raise PostError(f"公開URLに接続できません: {url} ({type(e).__name__})")
    if r.status_code != 200:
        raise PostError(f"公開URLが見つかりません (HTTP {r.status_code}): {url} "
                        "― アップロード直後なら GitHub Pages の反映を数分待ってください")
    ctype = r.headers.get("Content-Type", "")
    if url.endswith(".jpg") and "jpeg" not in ctype:
        raise PostError(f"JPEGではありません (Content-Type: {ctype}): {url}")


# ───────────────────────── Instagram API ─────────────────────────
class InstagramClient:
    def __init__(self, token, user_id, session=None, sleep=time.sleep,
                 host=None, version=config.API_VERSION):
        self.token = token
        self.user_id = user_id
        self.s = session or requests.Session()
        self.sleep = sleep
        self.base = f"{(host or config.graph_host(token))}/{version}"

    def _check(self, r, what):
        if r.status_code != 200:
            body = redact(r.text[:1500], [self.token])
            raise PostError(f"{what} が失敗 (HTTP {r.status_code}) 応答: {body}")
        try:
            return r.json()
        except ValueError:
            raise PostError(f"{what} の応答がJSONではありません: {redact(r.text[:300], [self.token])}")

    def _post(self, path, data, what):
        payload = dict(data)
        payload["access_token"] = self.token        # トークンはURLではなく本文で送る
        try:
            r = self.s.post(f"{self.base}/{path}", data=payload, timeout=config.HTTP_TIMEOUT_SEC)
        except requests.RequestException as e:
            raise PostError(f"{what} で通信エラー ({type(e).__name__})")
        return self._check(r, what)

    def _get(self, path, params, what):
        q = dict(params)
        q["access_token"] = self.token
        try:
            r = self.s.get(f"{self.base}/{path}", params=q, timeout=config.HTTP_TIMEOUT_SEC)
        except requests.RequestException as e:
            # 例外メッセージにはURL（トークン入り）が含まれることがあるので、種類名だけ出す
            raise PostError(f"{what} で通信エラー ({type(e).__name__})")
        return self._check(r, what)

    def create_container(self, params):
        j = self._post(f"{self.user_id}/media", params, "コンテナ作成(/media)")
        if "id" not in j:
            raise PostError(f"コンテナIDが返りませんでした: {j}")
        return j["id"]

    def wait_finished(self, creation_id, interval, timeout):
        waited = 0
        while True:
            j = self._get(creation_id, {"fields": "status_code,status"}, "処理状況の確認")
            code = j.get("status_code")
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise PostError(f"Instagram側の処理が {code} になりました: {j.get('status', '')}")
            if waited >= timeout:
                raise PostError(f"{timeout}秒待っても処理が終わりませんでした (status_code={code})")
            self.sleep(interval)
            waited += interval

    def publish(self, creation_id):
        j = self._post(f"{self.user_id}/media_publish", {"creation_id": creation_id}, "公開(/media_publish)")
        if "id" not in j:
            raise PostError(f"投稿IDが返りませんでした: {j}")
        return j["id"]

    def post(self, kind, params):
        cid = self.create_container(params)
        if kind == "reel":
            self.wait_finished(cid, config.VIDEO_POLL_INTERVAL_SEC, config.VIDEO_POLL_TIMEOUT_SEC)
        else:
            self.wait_finished(cid, config.IMAGE_POLL_INTERVAL_SEC, config.IMAGE_POLL_TIMEOUT_SEC)
        return self.publish(cid)


# ───────────────────────── 本体 ─────────────────────────
def truthy(v):
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def parse_args(argv, env):
    ap = argparse.ArgumentParser(description="馬町珈琲 Instagram 自動投稿")
    ap.add_argument("--dry-run", action="store_true", help="投稿しないで内容だけ表示")
    ap.add_argument("--force", action="store_true", help="今日すでに投稿済みでも投稿する")
    ap.add_argument("--only", default=None, help="feed / story / reel / all")
    a = ap.parse_args(argv)
    a.dry_run = a.dry_run or truthy(env.get("DRY_RUN", ""))
    a.force = a.force or truthy(env.get("FORCE", ""))
    only = (a.only or env.get("ONLY") or "all").strip().lower()
    a.types = list(TYPES) if only in ("", "all") else [t.strip() for t in only.split(",") if t.strip()]
    bad = [t for t in a.types if t not in TYPES]
    if bad:
        ap.error(f"--only の値が不正です: {bad}")
    return a


def show_insights(env, token, user_id, session_given):
    """確認だけ（dry run）の手動実行のときに、アカウントの数値を読み取って表示する（GETのみ・投稿しない）。
    GitHub Actions 上でトークンがあるときだけ。失敗しても投稿処理には影響させない。"""
    if session_given or env.get("GITHUB_ACTIONS") != "true" or not token or not user_id:
        return
    try:
        import insights
        print("")
        print("===== Instagram 数値（読み取りのみ） =====")
        insights.main([])
    except Exception as e:  # noqa: BLE001
        print(f"数値の取得に失敗しました（{type(e).__name__}）。投稿には影響しません。")


def merge_remote_state(state, env, state_path):
    """GitHub Actions 上では、投稿の直前に main の最新 state.json を取り込む（二重投稿防止）。
    実行が混雑で待たされて古いコミットのまま動いた場合でも、ほかの実行が今日すでに投稿していれば気づける。
    取得に失敗したら手元の state のまま続ける（投稿は止めない）。"""
    if env.get("GITHUB_ACTIONS") != "true" or state_path != STATE_PATH:
        return state
    import subprocess
    ref = env.get("GITHUB_REF_NAME") or "main"
    rel = os.path.relpath(state_path, os.path.dirname(os.path.dirname(HERE))).replace(os.sep, "/")
    try:
        subprocess.run(["git", "fetch", "--quiet", "origin", ref], check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out = subprocess.run(["git", "show", f"FETCH_HEAD:{rel}"], check=True, timeout=30,
                             capture_output=True, text=True).stdout
        remote = json.loads(out)
    except Exception as e:  # noqa: BLE001
        print(f"最新の state.json を取得できませんでした（{type(e).__name__}）。手元の記録で続けます。")
        return state
    for t in TYPES:
        r = remote.get(t)
        if isinstance(r, dict) and (r.get("last_posted_date") or "") > (state[t].get("last_posted_date") or ""):
            state[t].update(r)
    return state


def catch_up_dates(kind, state, today, force=False):
    """last_posted_date の翌日から今日まで、投稿日（CADENCE）に当たる日を古い順に返す。

    定時実行が営業時間外で投稿できなかった分を、次の営業時間内で繰り越すため。
    初回（last_posted_date なし）は今日だけ。今日すでに投稿済みなら空（--force のときだけ今日を含める）。
    """
    max_n = int(getattr(config, "CATCH_UP_MAX_PER_TYPE", 7) or 7)
    last_s = state[kind].get("last_posted_date")
    last = None
    if last_s:
        try:
            last = dt.date.fromisoformat(last_s)
        except ValueError:
            last = None
    if last is None or last > today:
        candidates = [today]
    elif last == today:
        candidates = [today] if force else []
    else:
        candidates = []
        d = last + dt.timedelta(days=1)
        while d <= today:
            candidates.append(d)
            d += dt.timedelta(days=1)
    # 上限は暦日ではなく「投稿日」（CADENCE に当たる日）。週1のリールを
    # 21日ルールで休んだあとでも、次の金曜を繰り越し対象に残すため。
    due = [d for d in candidates if is_due(kind, d)[0]]
    if last is not None and last < today and len(due) > max_n:
        due = due[:max_n]
    return due


def outside_window(env, now):
    """定時実行が混雑で遅れたとき、営業時間外（config.SCHEDULE_WINDOW_JST の外）には投稿しない。手動実行は対象外。"""
    if env.get("GITHUB_EVENT_NAME") != "schedule":
        return False
    start, end = getattr(config, "SCHEDULE_WINDOW_JST", (0, 24))
    return not (start <= now.hour < end)


def run(argv=None, env=None, session=None, sleep=time.sleep, clock=now_jst,
        state_path=STATE_PATH, log_path=LOG_PATH):
    env = os.environ if env is None else env
    args = parse_args(argv or [], env)

    # 定時実行のスイッチ（リポジトリ変数 IG_AUTOPOST_ENABLED）
    if env.get("GITHUB_EVENT_NAME") == "schedule" and env.get("IG_AUTOPOST_ENABLED", "").strip().lower() != "true":
        print("定時実行は停止中です（リポジトリ変数 IG_AUTOPOST_ENABLED が 'true' ではありません）。何もしません。")
        return 0

    token = env.get("IG_ACCESS_TOKEN", "").strip()
    user_id = env.get("IG_USER_ID", "").strip()
    log = Logger(log_path, secrets=[token, user_id], write_file=not args.dry_run, clock=clock)
    session_given = session is not None
    session = session or requests.Session()

    if not args.dry_run and (not token or not user_id):
        log("ERROR", "IG_ACCESS_TOKEN または IG_USER_ID が設定されていません（GitHub の Settings → Secrets を確認）")
        return 1

    now = clock()
    today = now.date()
    today_s = today.isoformat()
    if outside_window(env, now):
        start, end = config.SCHEDULE_WINDOW_JST
        print(f"定時実行が遅れて {now.strftime('%H:%M')} JST になったため、投稿を先送りします"
              f"（投稿は {start}:00〜{end}:00 JST）。次の営業時間内の実行で繰り越します。")
        return 0
    state = load_state(state_path)
    if not args.dry_run:
        state = merge_remote_state(state, env, state_path)
    seed_history(state, log_path)
    client = None if args.dry_run else InstagramClient(token, user_id, session=session, sleep=sleep)
    failures = 0
    prefix = "[DRY RUN] " if args.dry_run else ""
    print(f"{prefix}実行日時: {now.strftime('%Y-%m-%d %H:%M')} JST / 対象: {', '.join(args.types)}"
          f"{' / force' if args.force else ''}")

    for kind in TYPES:
        label = TYPE_LABEL[kind]
        if kind not in args.types:
            continue
        due_today, why = is_due(kind, today)
        slots = catch_up_dates(kind, state, today, force=args.force)
        if not slots:
            if not due_today:
                print(f"{prefix}{label}: スキップ ― {why}")
            elif state[kind].get("last_posted_date") == today_s and not args.force:
                print(f"{prefix}{label}: スキップ ― 今日（{today_s}）はすでに投稿済み（二重投稿防止）")
            else:
                print(f"{prefix}{label}: スキップ ― 投稿できる項目がありません（content.py が空、動画未登録、または最近投稿したものだけ）")
            continue

        posted_ids = set()
        for slot in slots:
            idx = pick_next(kind, state, slot)
            if idx is None:
                print(f"{prefix}{label}: {slot.isoformat()} は投稿できる項目がありません"
                      "（content.py が空、動画未登録、または最近投稿したものだけ）")
                continue
            entry = entries_for(kind)[idx]
            if entry["id"] in posted_ids:
                print(f"{prefix}{label}: {slot.isoformat()} はすでにこの実行で選んだ項目のためスキップ（二重投稿防止）")
                continue
            url = media_url(kind, entry)
            params = build_params(kind, entry, url)
            slot_note = f"（{slot.isoformat()} 分）" if slot != today else ""

            if args.dry_run:
                print(f"{prefix}{label}: 投稿予定 #{idx} {entry['id']}{slot_note}")
                print(f"    URL: {url}")
                try:
                    check_public_url(url, session)
                    print("    公開URLの確認: OK")
                except PostError as e:
                    print(f"    公開URLの確認: NG ― {e}")
                    failures += 1
                if params.get("caption"):
                    print("    キャプション:\n" + "\n".join("      " + line for line in params["caption"].splitlines()))
                # 次の繰り越し日の選択のためメモリ上だけ進める（ファイルには書かない）
                state[kind]["last_index"] = idx
                record_history(state, kind, entry["id"], today_s)
                posted_ids.add(entry["id"])
                continue

            try:
                check_public_url(url, session)
                media_id = client.post(kind, params)
            except Exception as e:  # noqa: BLE001  1種類の失敗で他を止めない
                failures += 1
                log("FAIL", f"{kind} #{idx} {entry['id']} {url} ― {e}")
                continue
            state[kind].update({"last_index": idx, "last_posted_date": slot.isoformat(),
                                "last_media_id": media_id, "last_id": entry["id"]})
            record_history(state, kind, entry["id"], today_s)
            save_state(state, state_path)        # 成功した種類だけ、すぐ記録
            posted_ids.add(entry["id"])
            log("OK", f"{kind} #{idx} {entry['id']} media_id={media_id} slot={slot.isoformat()}")

    if args.dry_run:
        show_insights(env, token, user_id, session_given)

    if failures:
        print(f"{prefix}失敗: {failures} 件。" + ("上の表示を確認してください。" if args.dry_run else "post_log.txt / Actions のログを確認してください。"))
        return 1
    print(f"{prefix}完了")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
