# -*- coding: utf-8 -*-
"""馬町珈琲 Instagram 自動投稿 ― 設定はこのファイル1か所だけ。

いじってよいのは主に CADENCE（どの種類を、何曜日に投稿するか）です。
キャプションや画像の中身は content.py を編集します。
"""

# ── 投稿の頻度（ここだけで管理） ─────────────────────────────
# days: "daily"（毎日） または 曜日のリスト ["mon","tue","wed","thu","fri","sat","sun"]
# enabled: False にするとその種類は投稿しません（止めたいときに使う）
# 曜日・日付はすべて日本時間（JST）で判定します。
CADENCE = {
    "feed":  {"enabled": True, "days": "daily"},     # フィード投稿（1080x1350の画像）
    "story": {"enabled": True, "days": "daily"},     # ストーリーズ（1080x1920の画像）
    # リールは content.py の REELS に動画(video)が1本も登録されていなければ自動的にスキップ。
    "reel":  {"enabled": True, "days": ["fri"]},
}

# ── 同じ投稿の繰り返しを減らす（2026-12-02 追加、リールは 2026-12-05）──
# 同じ項目を、前回の投稿からこの日数がたつまでは再投稿しません（state.json の history で判定）。
# フィードとリールが対象。リールで出せる項目が無い日は、リールは休み（再掲で埋めない）。
# フィード・ストーリーは通常どおり。0 にすると以前と同じ（日数を気にせず順番に投稿）。
REPEAT_MIN_DAYS = {"feed": 21, "reel": 21}

# ── 定時実行で投稿してよい時間帯（日本時間, 開始時, 終了時）────────────
# GitHub の定時実行は数時間遅れることがあるため、この時間帯の外に始まった定時実行は投稿しません
# （例：11/24 は 18:14 の営業時間外に投稿された）。手動実行には効きません。
SCHEDULE_WINDOW_JST = (8, 17)

# 一度の実行で繰り越せる「未投稿の投稿日」の上限（種類ごと）。古い日付から埋める。
# 長期間止まったあとに一度に大量投稿しないための安全弁。
CATCH_UP_MAX_PER_TYPE = 7

# ── 特定日の自動投稿を休む（日本時間の日付）──────────────────
# その日・その種類だけ投稿しない。last_index は進めない（次の投稿日に回る）。
# 繰り越し（catch_up）でも、ここに書いた日はその種類の枠にしない。
# 2026-12-19 は、f22/s12 を Meta Business Suite で手動予約する日（オーナー承認済み）。
# フィードとストーリーだけ休む。リールの CADENCE はそのまま。
# 2026-12-10〜12 は、定時実行の遅れで 12/10〜12 の3日分がまとめて繰り越されるのを止める（オーナー承認済み・案A）。
# 12/12 はリース写真を Meta Business Suite で手動投稿するため、この日の自動フィード・ストーリーも休む。
# 2026-12-31 は休業日。「定休日なし」のストーリーが出ないよう全種類休む（オーナー承認済み 12/30）。
# 12/13 からは通常の順番（雪だるま f16 / s11 から）に戻る。
SKIP_DATES = {
    "2026-12-10": ["feed", "story"],
    "2026-12-11": ["feed", "story"],
    "2026-12-12": ["feed", "story"],
    "2026-12-19": ["feed", "story"],
    "2026-12-31": ["feed", "story", "reel"],
}

# ── 位置情報 ──────────────────────────────────────────────
# Instagram API の location_id（店舗の Facebook ページの場所ID）。分かったら数字を入れると、
# フィードとリールに位置情報が付きます。None のあいだは付けません。
LOCATION_ID = None

# ── 公開URL ───────────────────────────────────────────────
# Instagram はこのURLから画像・動画を取りに来ます（GitHub Pages で公開済みであること）。
SITE_BASE_URL = "https://umamachicoffee.jp/instagram/"
GENERATED_BASE_URL = SITE_BASE_URL + "generated/"   # 文字入れ済み画像（feed/ と story/）
VIDEO_BASE_URL = SITE_BASE_URL + "videos/"          # リール用動画（MP4）

# ── Instagram API ────────────────────────────────────────
# Instagram ログイン方式（IGAA… トークン）は graph.instagram.com。
# Facebook のシステムユーザートークン（EAA…）は graph.facebook.com に送る（IGユーザーID経由）。
# バージョンは仕様書どおり v21.0。v21.0 は 2027年1月21日に提供終了予定。それまでに更新してください。
GRAPH_HOST = "https://graph.instagram.com"
GRAPH_HOST_FACEBOOK = "https://graph.facebook.com"
API_VERSION = "v21.0"


def graph_host(token=""):
    """トークンの種類に合わせて Graph のホストを返す。値はログに出さない。"""
    if (token or "").startswith("EAA"):
        return GRAPH_HOST_FACEBOOK
    return GRAPH_HOST

# 処理完了（status_code=FINISHED）を待つ時間
IMAGE_POLL_INTERVAL_SEC = 3
IMAGE_POLL_TIMEOUT_SEC = 60
VIDEO_POLL_INTERVAL_SEC = 10
VIDEO_POLL_TIMEOUT_SEC = 300      # リールは最大約5分待つ

HTTP_TIMEOUT_SEC = 30
