# -*- coding: utf-8 -*-
"""馬町珈琲 Instagram の数値（フォロワー数・投稿ごとの反応）を読み取るだけのスクリプト。

- 投稿・いいね・フォローなどの操作は一切しません（GET のみ）。
- IG_ACCESS_TOKEN / IG_USER_ID は環境変数からだけ読み、表示・保存する内容からは伏せ字にします。
- 取れなかった数値は「取得できず（理由）」として残し、推測で埋めません。
  python instagram/autopost/insights.py --out insights.json --summary summary.md
- GitHub の「Instagram auto post」を「確認だけ（投稿しない）」で手動実行すると、最後にこの数値も表示されます。
"""
import argparse
import datetime as dt
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402

JST = dt.timezone(dt.timedelta(hours=9), "JST")
TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
USER_ID = os.environ.get("IG_USER_ID", "").strip()
# graph.facebook.com の /me はシステムユーザーなので、IGユーザーIDを使う
HOST = config.graph_host(TOKEN)
BASE = f"{HOST}/{config.API_VERSION}"


def redact(text):
    text = str(text)
    for s in (TOKEN, USER_ID):
        if s:
            text = text.replace(s, "***")
    return text


def get(path, params):
    q = dict(params)
    q["access_token"] = TOKEN
    try:
        r = requests.get(f"{BASE}/{path}", params=q, timeout=30)
    except requests.RequestException as e:
        return None, f"通信エラー ({type(e).__name__})"
    if r.status_code != 200:
        try:
            err = r.json().get("error", {})
            msg = f"HTTP {r.status_code}: {err.get('message', '')} (code {err.get('code')})"
        except ValueError:
            msg = f"HTTP {r.status_code}"
        return None, redact(msg)[:300]
    return r.json(), None


def media_insight(mid, metric):
    j, err = get(f"{mid}/insights", {"metric": metric})
    if err:
        return None, err
    for d in j.get("data", []):
        vals = d.get("values") or []
        if vals:
            return vals[0].get("value"), None
        if "total_value" in d:
            return d["total_value"].get("value"), None
    return None, "値なし"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None, help="JSON の保存先（省略時は保存しない）")
    ap.add_argument("--summary", default=None, help="Markdown の保存先（省略時は保存しない）")
    ap.add_argument("--limit", type=int, default=40)
    a = ap.parse_args(argv)
    if not TOKEN or not USER_ID:
        print("IG_ACCESS_TOKEN / IG_USER_ID がありません")
        return 1
    res = {"fetched_at": dt.datetime.now(JST).isoformat(timespec="minutes"), "errors": {}}

    acct_path = USER_ID or "me"
    acct, err = get(acct_path, {"fields": "username,followers_count,follows_count,media_count,account_type"})
    res["account"] = acct
    if err:
        res["errors"]["account"] = err

    now = int(time.time())
    acct_ins = {}
    # 日別（直近28日）
    for metric in ("reach", "follower_count"):
        j, err = get(f"{acct_path}/insights", {"metric": metric, "period": "day",
                                     "since": now - 28 * 86400, "until": now})
        if err:
            res["errors"][f"account_{metric}_daily"] = err
        else:
            acct_ins[f"{metric}_daily"] = [
                {"date": v.get("end_time", "")[:10], "value": v.get("value")}
                for d in j.get("data", []) for v in d.get("values", [])]
    # 合計値（直近28日を最大30日の窓で）
    for metric in ("reach", "views", "profile_views", "website_clicks", "accounts_engaged",
                   "total_interactions", "likes", "saves", "shares", "follows_and_unfollows"):
        j, err = get(f"{acct_path}/insights", {"metric": metric, "period": "day", "metric_type": "total_value",
                                     "since": now - 28 * 86400, "until": now})
        if err:
            res["errors"][f"account_{metric}_28d"] = err
        else:
            d = (j.get("data") or [{}])[0]
            tv = d.get("total_value", {})
            acct_ins[f"{metric}_28d"] = tv.get("value") if not tv.get("breakdowns") else tv
    res["account_insights"] = acct_ins

    j, err = get(f"{acct_path}/media", {"fields": "id,caption,media_type,media_product_type,timestamp,like_count,"
                                        "comments_count,permalink", "limit": a.limit})
    media = []
    if err:
        res["errors"]["media_list"] = err
    else:
        for m in j.get("data", []):
            row = {k: m.get(k) for k in ("id", "media_type", "media_product_type", "timestamp",
                                         "like_count", "comments_count", "permalink")}
            row["caption_head"] = (m.get("caption") or "").split("\n")[0][:60]
            metrics = ["reach", "saved", "shares", "total_interactions", "views"]
            if m.get("media_product_type") == "REELS":
                metrics += ["ig_reels_avg_watch_time"]
            for met in metrics:
                v, e = media_insight(m["id"], met)
                row[met] = v
                if e:
                    row.setdefault("errors", {})[met] = e
            media.append(row)
    res["media"] = media

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(redact(json.dumps(res, ensure_ascii=False, indent=2)))

    L = [f"# Instagram 数値（{res['fetched_at']}）", ""]
    if acct:
        L.append(f"- アカウント: @{acct.get('username')} / {acct.get('account_type')} / フォロワー {acct.get('followers_count')}"
                 f" / フォロー中 {acct.get('follows_count')} / 投稿数 {acct.get('media_count')}")
    for k, v in acct_ins.items():
        if not k.endswith("_daily"):
            L.append(f"- 直近28日 {k}: {v}")
    if media:
        L += ["", "| 日時(UTC) | 種類 | いいね | コメント | リーチ | 保存 | シェア | 再生/表示 | 書き出し |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in media:
            L.append(f"| {r['timestamp'][:16]} | {r['media_product_type']} | {r['like_count']} | {r['comments_count']} | "
                     f"{r.get('reach')} | {r.get('saved')} | {r.get('shares')} | {r.get('views')} | {r['caption_head']} |")
    if res["errors"]:
        L += ["", "## 取得できなかった項目"] + [f"- {k}: {v}" for k, v in res["errors"].items()]
    if a.summary:
        with open(a.summary, "w", encoding="utf-8") as f:
            f.write(redact("\n".join(L)) + "\n")
    print(redact("\n".join(L)))
    print("INSIGHTS_JSON " + redact(json.dumps(res, ensure_ascii=False)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
