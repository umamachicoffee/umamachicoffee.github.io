# -*- coding: utf-8 -*-
"""馬町珈琲 Instagram 自動投稿 ― 投稿内容（画像・文字入れ・キャプション）の一覧。

■ 1件 = 1回の投稿。上から順番に投稿し、最後まで行ったら先頭に戻ります。
■ 画像の文字入れ（headline / info / subline）と、キャプション（caption）は1件の中でセットです。
■ 写真を追加したら instagram/photos/ に JPEG を入れ、ここに1件追加 →
   GitHub の Actions「Instagram generate overlays」を実行すると、文字入れ画像が作られます。

各項目の意味：
  id        : 半角英数字とハイフン。生成される画像のファイル名になります（例 f01-blend → generated/feed/f01-blend.jpg）
  photo     : instagram/photos/ の中の元写真のファイル名
  crop      : 元写真のどの範囲を使うか（左, 上, 右, 下 を 0〜1 の割合で）。None なら全体
  focus     : 縦横比を合わせて切り抜くときの中心（横, 縦 を 0〜1 で。0.5,0.5 が真ん中）
  layout    : "photo"（写真に文字）または "card"（ロゴを無地の背景に置く）
  position  : 文字の位置 "bottom"（下）または "top"（上）
  headline  : 画像に入れる日本語の見出し（短く。改行は \n）
  info      : 見出しの下の小さめの日本語（価格など。無ければ ""）
  subline   : 小さな英語の1行
  caption   : 投稿文（フィードとリールのみ。ストーリーズはAPIの仕様で文章を付けられません）
  months    : その月だけ投稿する（季節もの）。例 [9, 10, 11]。None なら通年
  until     : この月日まで投稿する（その日を含む）。例 "12-25"。年をまたがない。省略または None なら期限なし
  repeat_min_days: 同じ項目を再投稿するまでの日数（省略時は config.REPEAT_MIN_DAYS）
  start_date: この日（YYYY-MM-DD）から投稿する。省略なら制限なし
  enabled   : False にすると投稿しない（画像も作らない）。書かなければ True（投稿する）
"""
import textwrap


def cap(ja, en, tags, cta=None, lead="ja"):
    """キャプションを組み立てる。既定は「日本語 → 空行 → 英語 → 空行 → ハッシュタグ」。
    lead="en" なら英語を先にする（リールの英語メイン方針）。
    cta=(日本語, 英語) を渡すと、それぞれの本文の最後に「次の行動」を1行だけ添える。"""
    ja = textwrap.dedent(ja).strip()
    en = textwrap.dedent(en).strip()
    if cta:
        ja = f"{ja}\n\n{cta[0]}"
        en = f"{en}\n\n{cta[1]}"
    tags = " ".join(textwrap.dedent(tags).split())
    if lead == "en":
        return f"{en}\n\n{ja}\n\n{tags}"
    return f"{ja}\n\n{en}\n\n{tags}"


# 投稿の最後に添える「次の行動」（1投稿に1つだけ。2026-12-02 追加）
CTA_VISIT = ("東山にお越しの際は、ぜひお立ち寄りください。", "Drop by when you're in Higashiyama.")
CTA_SAVE = ("京都さんぽの予定に、保存しておいてください。", "Save this for your Kyoto trip.")
CTA_FOLLOW = ("季節のお知らせは、フォローしてご覧ください。", "Follow us for seasonal news from the shop.")

# よく使う基本のハッシュタグ（英語のみ。#specialtycoffee / #singleorigin は使わない）
BASE_TAGS = "#umamachicoffee #kyotocafe #kyotocoffee #higashiyama #kyoto"

# =====================================================================
# フィード投稿（1080x1350）
# =====================================================================
FEED = [
    dict(
        id="f01-blend",
        # 一杯の写真（豆の写真に ¥580 を載せると、豆の価格 100g ¥880 と混同されるため）
        photo="cup-blend.jpg", crop=(0.0, 0.12, 1.0, 0.95), focus=(0.5, 0.5),
        layout="photo", position="bottom",
        headline="馬町ブレンド", info="一杯 ¥580（税込）", subline="Umamachi Blend — ¥580 per cup",
        caption=cap(
            """
            自家焙煎のハウスブレンド「馬町ブレンド」。
            一杯ずつ、ゆっくりどうぞ。

            馬町ブレンド 一杯 ¥580（税込）
            """,
            """
            Our house-roasted Umamachi Blend, ¥580 a cup.
            This is our original hand-drip blend. Take your time with it.

            Umamachi Blend ¥580 per cup (tax included)
            """,
            BASE_TAGS + " #houseblend #houseroasted #coffeeroaster #coffeetime #kyototrip #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f02-kyoto-moon-burger",
        # 京都ムーンバーガー＝目玉焼きのせ（オーナー確認済み）。写真は目玉焼きが写っている IMG_4147
        photo="burger-kyoto-moon.jpg", crop=None, focus=(0.5, 0.5),
        layout="photo", position="bottom",
        headline="京都ムーンバーガー", info="¥1,000（税込）", subline="Kyoto Moon Burger",
        caption=cap(
            """
            目玉焼きをのせた「京都ムーンバーガー」。
            珈琲と一緒にどうぞ。

            京都ムーンバーガー ¥1,000（税込）
            """,
            """
            Kyoto Moon Burger, topped with a fried egg.
            A proper meal with your coffee, here in Higashiyama.

            Kyoto Moon Burger ¥1,000 (tax included)
            """,
            BASE_TAGS + " #burger #kyotofood #cafefood #coffeeandburger #kyotoeats #kyototrip",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f03-interior",
        photo="interior-deep.jpg", crop=(0.0, 0.08, 1.0, 1.0), focus=(0.5, 0.5),
        layout="photo", position="bottom",
        headline="奥まで、ゆっくり。", info="", subline="Take your time inside",
        caption=cap(
            """
            木の柱とコンクリートの床の店内です。
            おひとりでも、ご一緒でも、ゆっくりどうぞ。
            """,
            """
            Wooden pillars, a concrete floor, and time for coffee.
            Come in from a Higashiyama walk, alone or with someone, and take your time.
            """,
            BASE_TAGS + " #cafeinterior #coffeeshop #kyotocafes #cafetime #japancafe #kyototrip",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f04-roasting",
        photo="roaster-poster.jpg", crop=(0.03, 0.05, 1.0, 0.62), focus=(0.22, 0.5),
        layout="photo", position="bottom",
        headline="自家焙煎の珈琲", info="焙煎機はオランダ製 GIESEN", subline="House-roasted on a Dutch GIESEN roaster",
        caption=cap(
            """
            豆は、オランダ製の焙煎機「GIESEN（ギーセン）」で自家焙煎しています。
            """,
            """
            We roast our beans here in Kyoto, on a GIESEN roaster from the Netherlands.
            """,
            BASE_TAGS + " #houseroasted #coffeeroasting #giesen #coffeeroaster #visitkyoto #coffeebeans",
            cta=CTA_SAVE,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f05-visit",
        photo="exterior.jpg", crop=(0.0, 0.0, 1.0, 0.92), focus=(0.5, 0.5),
        layout="photo", position="top",
        headline="東山・馬町の珈琲店", info="10:00〜17:00 ／ 定休日なし", subline="Open 10:00–17:00, no regular closing day",
        caption=cap(
            """
            京都・東山の自家焙煎珈琲店、馬町珈琲です。

            京都市東山区常盤町459-13
            営業時間 10:00〜17:00
            定休日なし
            TEL 075-741-8779
            """,
            """
            A house-roasting coffee shop in Higashiyama, Kyoto.
            Look for UMAMACHI COFFEE when you're nearby.

            459-13 Tokiwacho, Higashiyama-ku, Kyoto
            Open 10:00–17:00, no regular closing day
            TEL 075-741-8779
            """,
            BASE_TAGS + " #kyototrip #visitkyoto #kyotojapan #coffeeshop #houseroasted #japancafe",
            cta=CTA_SAVE,
            lead="en",
        ),
        months=None,
    ),

    # クリスマス飾り付け。2026-11-28時点の続き（f05の次）に置き、飾りを出した直後の数日で出るようにする。
    dict(
        id="f17-ham-egg-sandwich",
        # Ham & Egg Sandwich ¥780（税込）（2026-12-01 オーナー確認。商品名は英語で）
        photo="sandwich-ham-egg.jpg", crop=None, focus=(0.5, 0.55),
        layout="photo", position="top",
        headline="Ham & Egg Sandwich", info="¥780（税込）", subline="Thick-cut bread with egg, ham & lettuce",
        caption=cap(
            """
            Ham & Egg Sandwich です。
            厚切りパンに、たまご、ハム、レタス。
            自社焙煎の「馬町ブレンド」（一杯 ¥580・税込）と一緒にどうぞ。

            Ham & Egg Sandwich ¥780（税込）
            """,
            """
            Looking for a midday bite in Higashiyama?
            Our Ham & Egg Sandwich: thick-cut bread with egg, ham and lettuce.
            Have it with an Umamachi Blend (¥580 per cup, tax included).

            Ham & Egg Sandwich ¥780 (tax included)
            """,
            "#umamachicoffee #umamachiblend #kyotocafe #kyotocoffee #sandwich #eggsandwich #kyoto"
            " #higashiyama #hameggsandwich #kyotofood #cafefood #kyototrip",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
        start_date="2026-12-03",   # 12/3（木）に初投稿（オーナー指定）
    ),
    dict(
        id="f18-xmas-tree-window",
        # 2026-12-02 オーナー撮影。既存 xmas-tree.jpg とは別カット（窓の光）
        photo="xmas-tree-window.jpg", crop=(0.0, 0.0, 0.78, 0.98), focus=(0.38, 0.45),
        layout="photo", position="top",
        headline="窓の光と、クリスマスツリー", info="", subline="Window light, and the Christmas tree",
        caption=cap(
            """
            窓の光と、クリスマスツリー。
            店内の窓際に飾りました。
            """,
            """
            Window light, and a Christmas tree in Higashiyama.
            You'll find it by the window, with sparkly tinsel and ornaments.
            """,
            BASE_TAGS + " #christmastree #christmasdecor #kyototrip #cafeinterior #wintercafe #coffeetime #japancafe",
            cta=CTA_FOLLOW,
            lead="en",
        ),
        months=[12],
        until="12-25",
        start_date="2026-12-05",   # 12/5（土）
    ),
    dict(
        id="f06-takeout",
        enabled=False,   # 2026-12-02 停止（冬にアイスコーヒーの写真が出るため）
        photo="iced-coffee.jpg", crop=None, focus=(0.5, 0.55),
        layout="photo", position="top",
        headline="テイクアウトもできます", info="", subline="Takeout available",
        caption=cap(
            """
            店内でも、お持ち帰りでも。
            お散歩のおともに、珈琲をテイクアウトでどうぞ。
            """,
            """
            Enjoy it here, or take it with you.
            Our coffee is also available for takeout.
            """,
            BASE_TAGS + " #takeoutcoffee #coffeetogo #kyototrip #coffeetime #kyotowalk #japancafe",
            cta=CTA_VISIT,
        ),
        months=None,
    ),
    dict(
        id="f07-omelette-sandwich",
        # オムレツサンドイッチ ¥880（税込）（Airレジの販売実績で確認済み）
        photo="sandwich-omelette.jpg", crop=None, focus=(0.5, 0.5),
        layout="photo", position="bottom",
        headline="オムレツサンドイッチ", info="¥880（税込）", subline="Omelette Sandwich",
        caption=cap(
            """
            馬町珈琲の「オムレツサンドイッチ」です。

            オムレツサンドイッチ ¥880（税込）
            """,
            """
            An omelette sandwich, here in Higashiyama.
            Ours, at Umamachi Coffee, with a cup of coffee on the side.

            Omelette Sandwich ¥880 (tax included)
            """,
            BASE_TAGS + " #sandwich #eggsandwich #cafefood #kyototrip #kyotofood #kyotoeats",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f20-cappuccino-muffin",
        # 2026-12-02 オーナー撮影。カプチーノとブルーベリーマフィン（ラテではない。価格は Airレジ確認）
        photo="cappuccino-muffin.jpg", crop=None, focus=(0.45, 0.62),
        layout="photo", position="top",
        headline="カプチーノと\nブルーベリーマフィン", info="カプチーノ ¥630（税込）  マフィン ¥350（税込）", subline="Cappuccino and a blueberry muffin",
        caption=cap(
            """
            カプチーノとブルーベリーマフィンです。

            カプチーノ ¥630（税込）、ブルーベリーマフィン ¥350（税込）
            """,
            """
            Sunday in Kyoto: cappuccino and a blueberry muffin.
            A quiet break at Umamachi Coffee, in Higashiyama.

            Cappuccino ¥630 (tax included), blueberry muffin ¥350 (tax included)
            """,
            BASE_TAGS + " #cappuccino #blueberrymuffin #cafefood #kyototrip #coffeetime #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
        start_date="2026-12-06",   # 12/6（日）
    ),
    dict(
        id="f19-exterior-sign",
        # 2026-12-02 オーナー撮影。看板とA型看板、UMAMACHI COFFEE
        photo="exterior-sign.jpg", crop=None, focus=(0.45, 0.42),
        layout="photo", position="top",
        headline="東山・馬町です", info="看板が目印", subline="Look for the sign",
        caption=cap(
            """
            東山・馬町です。看板が目印。
            自家焙煎の珈琲店です。
            """,
            """
            Higashiyama, Umamachi. Look for the sign.
            A house-roasting coffee shop. Come in when you see UMAMACHI COFFEE.
            """,
            BASE_TAGS + " #kyototrip #visitkyoto #kyotojapan #coffeeshop #houseroasted #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
        start_date="2026-12-08",   # 12/8（火）
    ),
    dict(
        id="f15-xmas-tree",
        repeat_min_days=10,   # クリスマス前に2周目を出す（通常は config.REPEAT_MIN_DAYS）
        photo="xmas-tree.jpg", crop=None, focus=(0.45, 0.55),
        layout="photo", position="top",
        headline="店内に、ツリーを飾りました", info="", subline="Our Christmas tree is up in the shop",
        caption=cap(
            """
            店内はクリスマスです。
            きらきらのモールと、赤・緑・金のオーナメントが目印です。
            """,
            """
            Christmas is here, inside our Kyoto shop.
            Look for the sparkly tinsel and the red, green and gold ornaments — then warm up with coffee.
            """,
            BASE_TAGS + " #christmastree #christmasdecor #kyototrip #cafeinterior #wintercafe #coffeetime #japancafe",
            cta=CTA_FOLLOW,
            lead="en",
        ),
        months=[11, 12],
    ),
    dict(
        id="f16-xmas-snowman",
        repeat_min_days=10,   # クリスマス前に2周目を出す（通常は config.REPEAT_MIN_DAYS）
        photo="xmas-snowman.jpg", crop=None, focus=(0.50, 0.45),
        layout="photo", position="top",
        headline="小さな雪だるまも、お出迎え", info="", subline="A little snowman is here to welcome you",
        caption=cap(
            """
            小さな雪だるまが、フェルトのツリーとお出迎えしています。
            """,
            """
            There's a little snowman waiting in the shop.
            He's here with a felt tree, through the days leading up to Christmas.
            """,
            BASE_TAGS + " #snowman #christmasdecor #christmasseason #kyototrip #wintercafe #coffeebreak #japancafe",
            cta=CTA_FOLLOW,
            lead="en",
        ),
        months=[11, 12],
        until="12-25",
    ),
    dict(
        id="f08-autumn-afternoon",
        photo="interior-wide.jpg", crop=None, focus=(0.45, 0.5),
        layout="photo", position="bottom",
        headline="秋の午後に、一杯を", info="", subline="An autumn afternoon with coffee",
        caption=cap(
            """
            散策のひと休みに、あたたかい珈琲はいかがですか。
            """,
            """
            A warm cup for a Kyoto autumn walk.
            Step in from Higashiyama and take a short break.
            """,
            BASE_TAGS + " #autumninkyoto #kyotoautumn #cafetime #coffeebreak #kyototrip #japancafe",
            cta=CTA_FOLLOW,
            lead="en",
        ),
        months=[9, 10, 11],
    ),
    dict(
        id="f09-beans",
        # TODO: オーナーから珈琲豆の袋の写真が届いたら、その写真に差し替える（今は焙煎機ポスターの豆部分）
        photo="roaster-poster.jpg", crop=(0.0, 0.62, 1.0, 1.0), focus=(0.15, 0.5),
        layout="photo", position="top",
        headline="珈琲豆、100gから", info="100g ¥880 ／ 200g ¥1,560（税込）", subline="Coffee beans from 100 g",
        caption=cap(
            """
            馬町ブレンドの豆を、100gから100g単位で販売しています。

            100g ¥880 ／ 200g ¥1,560（税込）
            """,
            """
            Take our house-roasted beans home from Kyoto.
            Umamachi Blend beans, sold from 100 g, in 100 g steps.

            100 g ¥880 / 200 g ¥1,560 (tax included)
            """,
            BASE_TAGS + " #coffeebeans #houseroasted #homecoffee #kyotosouvenir #kyototrip #visitkyoto",
            cta=CTA_SAVE,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f10-espresso",
        photo="espresso.jpg", crop=(0.0, 0.05, 1.0, 0.95), focus=(0.5, 0.5),
        layout="photo", position="bottom",
        headline="エスプレッソ", info="¥400（税込）", subline="Espresso",
        caption=cap(
            """
            エスプレッソです。
            小さな一杯で、ひと息どうぞ。

            エスプレッソ ¥400（税込）
            """,
            """
            A short pause: espresso in Higashiyama.
            A small cup, when you want a break from walking.

            Espresso ¥400 (tax included)
            """,
            BASE_TAGS + " #espresso #espressoshot #coffeeshop #coffeetime #kyototrip #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f11-umamachi-burger",
        # 馬町バーガー ¥1,300（税込）。写真は IMG_4146（オーナー確認済み）
        photo="burger-umamachi.jpg", crop=None, focus=(0.4, 0.5),
        layout="photo", position="bottom",
        headline="馬町バーガー", info="¥1,300（税込）", subline="Umamachi Burger",
        caption=cap(
            """
            馬町珈琲の「馬町バーガー」です。
            珈琲と一緒に、ゆっくりどうぞ。

            馬町バーガー ¥1,300（税込）
            """,
            """
            Our Umamachi Burger, with coffee on the side.
            Take your time with it, here in Higashiyama.

            Umamachi Burger ¥1,300 (tax included)
            """,
            BASE_TAGS + " #burger #hamburger #cafefood #kyotofood #kyotoeats #kyototrip",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f12-hours",
        enabled=False,   # 2026-12-02 停止（ロゴカードで反応が弱いため）
        photo="logo-horse.jpg", crop=None, focus=(0.5, 0.5),
        layout="card", position="bottom",
        headline="10:00〜17:00", info="定休日なし", subline="Open 10:00–17:00 · No regular closing day",
        caption=cap(
            """
            営業時間のご案内です。

            営業時間 10:00〜17:00
            定休日なし
            京都市東山区常盤町459-13
            TEL 075-741-8779

            店内のほか、テイクアウトと珈琲豆の販売もしています。
            """,
            """
            Our opening hours.

            Open 10:00–17:00
            No regular closing day
            459-13 Tokiwacho, Higashiyama-ku, Kyoto
            TEL 075-741-8779

            Eat in, takeout, and coffee beans to take home.
            """,
            BASE_TAGS + " #coffeeshop #kyototrip #visitkyoto #kyotojapan #houseroasted #japancafe",
            cta=CTA_SAVE,
        ),
        months=None,
    ),
    dict(
        id="f13-autumn-walk",
        photo="exterior-wide.jpg", crop=None, focus=(0.45, 0.5),
        layout="photo", position="bottom",
        headline="秋の東山さんぽに", info="", subline="A coffee stop on your autumn walk",
        caption=cap(
            """
            東山の散策の途中に、珈琲でひと休みを。
            テイクアウトもできます。
            """,
            """
            A good season for walking in Higashiyama.
            Stop for a coffee along the way — takeout is available too.
            """,
            BASE_TAGS + " #kyotoautumn #autumninkyoto #kyotowalk #visitkyoto #coffeebreak #takeoutcoffee",
            cta=CTA_SAVE,
            lead="en",
        ),
        months=[9, 10, 11],
    ),
    dict(
        id="f14-cafe-latte",
        # 元写真が小さい（480x640）ため、ローテーションの最後に置いています。
        photo="latte.jpg", crop=None, focus=(0.4, 0.6),
        layout="photo", position="top",
        headline="カフェラテ", info="¥630（税込）", subline="Caffè latte",
        caption=cap(
            """
            カフェラテです。エスプレッソにミルクを合わせています。

            カフェラテ ¥630（税込）
            """,
            """
            A caffè latte in Higashiyama, ¥630.
            Espresso with milk — a quiet cup after a walk.

            Caffè latte ¥630 (tax included)
            """,
            BASE_TAGS + " #cafelatte #latte #kyototrip #coffeetime #coffeeshop #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
    ),
    dict(
        id="f21-caramel-macchiato-african-nectar",
        # 2026-12-02 オーナー撮影。右=キャラメルマキアート HOT、左=オーガニックアフリカンネクターラテ ICE
        # 価格は Airレジ売上（内税）の単価で確認: マキアート HOT ¥650、ネクターラテ ICE ¥700
        photo="caramel-macchiato-african-nectar.jpg", crop=None, focus=(0.45, 0.55),
        layout="photo", position="top",
        headline="キャラメルマキアートと\nアフリカンネクターラテ", info="マキアート ¥650（税込）  ネクターラテ ¥700（税込）", subline="A hot caramel macchiato and an iced tea latte",
        caption=cap(
            """
            キャラメルマキアート（HOT）と、オーガニックアフリカンネクターラテ（ICE）です。

            キャラメルマキアート ¥650（税込）、オーガニックアフリカンネクターラテ ¥700（税込）
            """,
            """
            A caramel macchiato and an iced Organic African Nectar latte, in Higashiyama.
            Hot caramel on the right, a cold tea latte on the left.

            Caramel Macchiato (hot) ¥650 (tax included), Organic African Nectar Latte (iced) ¥700 (tax included)
            """,
            BASE_TAGS + " #caramelmacchiato #tealatte #kyototrip #visitkyoto #coffeetime #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
        months=None,
        start_date="2026-12-20",   # 既存の12/3〜12/19の順のあと
    ),
]

# =====================================================================
# ストーリーズ（1080x1920）。Instagram API ではストーリーズに文章・スタンプ・音楽は付けられません。
# 文字は画像の中に入れています。
# =====================================================================
STORIES = [
    dict(id="s01-hours", photo="logo-horse.jpg", crop=None, focus=(0.5, 0.5), layout="card", position="bottom",
         headline="営業時間 10:00〜17:00", info="定休日なし", subline="Open 10:00–17:00 · No regular closing day"),
    # TODO: 珈琲豆の袋の写真が届いたら差し替える
    dict(id="s02-beans", photo="roaster-poster.jpg", crop=(0.0, 0.55, 1.0, 1.0), focus=(0.25, 0.5), layout="photo", position="top",
         headline="珈琲豆、100gから", info="100g ¥880 ／ 200g ¥1,560（税込）", subline="House-roasted coffee beans"),

    # クリスマス飾り付け。2026-11-28時点の続き（s02の次）に置き、飾りを出した直後の数日で出るようにする。
    dict(
        id="s10-xmas-tree",
        photo="xmas-tree.jpg", crop=None, focus=(0.50, 0.50),
        layout="photo", position="top",
        headline="店内がクリスマス仕様に", info="温かい珈琲でひと休みを",
        subline="Christmas has arrived at Umamachi Coffee",
        months=[11, 12],
    ),
    dict(
        id="s11-xmas-snowman",
        photo="xmas-snowman.jpg", crop=None, focus=(0.50, 0.50),
        layout="photo", position="top",
        headline="冬の一杯を、ゆっくり", info="クリスマスまでの毎日に",
        subline="A warm cup for the holiday season",
        months=[11, 12],
        until="12-25",
    ),
    # 京都ムーンバーガー＝目玉焼きのせ。写真は IMG_4147（目玉焼きあり）
    dict(id="s03-kyoto-moon-burger", photo="burger-kyoto-moon.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="bottom",
         headline="京都ムーンバーガー", info="¥1,000（税込）", subline="Kyoto Moon Burger"),
    dict(id="s04-interior", photo="interior-deep.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="bottom",
         headline="ゆっくり、どうぞ", info="", subline="Take your time"),
    dict(id="s05-espresso", photo="espresso.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="bottom",
         headline="エスプレッソ", info="¥400（税込）", subline="Espresso"),
    dict(id="s06-takeout", enabled=False,  # 2026-12-02 停止（冬にアイスコーヒーの写真が出るため）
         photo="iced-coffee.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="top",
         headline="テイクアウトもできます", info="", subline="Takeout available"),
    dict(id="s07-roasting", photo="roaster-poster.jpg", crop=(0.0, 0.04, 1.0, 0.66), focus=(0.85, 0.5), layout="photo", position="bottom",
         headline="自家焙煎の珈琲", info="焙煎機はオランダ製 GIESEN", subline="House-roasted on a Dutch GIESEN roaster"),
    dict(id="s08-access", photo="exterior.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="bottom",
         headline="京都市東山区常盤町459-13", info="TEL 075-741-8779", subline="459-13 Tokiwacho, Higashiyama-ku, Kyoto"),
    # 一杯の写真＋「一杯 ¥580」（豆の価格と混同しないように）
    dict(id="s09-blend", photo="cup-blend.jpg", crop=None, focus=(0.5, 0.5), layout="photo", position="bottom",
         headline="馬町ブレンド", info="一杯 ¥580（税込）", subline="Umamachi Blend — ¥580 per cup"),
]

# =====================================================================
# リール。video に instagram/videos/ の MP4 ファイル名（または https:// から始まる公開URL）を入れると投稿対象になります。
# video が空（None）の項目は投稿しません。いまは動画が無いので、リールは自動的にスキップされます。
# 音楽・スタンプはAPIでは付けられません（必要ならアプリから手動で投稿してください）。
# =====================================================================
REELS = [
    dict(
        id="r01-espresso",
        video=None,
        caption=cap(
            """
            エスプレッソを抽出しているところです。

            エスプレッソ ¥400（税込）
            """,
            """
            Pulling a shot of espresso.

            Espresso ¥400 (tax included)
            """,
            BASE_TAGS + " #espresso #espressoshot #coffeereels #baristalife #coffeeshop #japancafe",
            lead="en",
        ),
    ),
    dict(
        id="r02-roasting",
        video=None,
        caption=cap(
            """
            オランダ製の焙煎機「GIESEN」で、豆を自家焙煎しています。
            珈琲豆は100gから販売しています（100g ¥880 ／ 200g ¥1,560・税込）。
            """,
            """
            We roast our own beans on a GIESEN roaster, made in the Netherlands.
            Beans are sold from 100 g (100 g ¥880 / 200 g ¥1,560, tax included).
            """,
            BASE_TAGS + " #coffeeroasting #giesen #houseroasted #roastery #coffeebeans #coffeereels",
            lead="en",
        ),
    ),
    dict(
        id="r03-shop",
        video=None,
        caption=cap(
            """
            京都・東山の馬町珈琲です。
            営業時間 10:00〜17:00、定休日なし。
            京都市東山区常盤町459-13
            """,
            """
            UMAMACHI COFFEE in Higashiyama, Kyoto.
            Open 10:00–17:00, no regular closing day.
            459-13 Tokiwacho, Higashiyama-ku, Kyoto
            """,
            BASE_TAGS + " #coffeeshop #kyototrip #visitkyoto #cafereels #houseroasted #japancafe",
            lead="en",
        ),
    ),
    dict(
        id="r04-cinematic",
        video="umamachi_cinematic.mp4",
        enabled=False,   # 2026-12-01 投稿済み。再投稿しない（オーナー指示）
        caption=cap(
            """
            馬町珈琲の一日を、映画のワンシーンのように。
            自社焙煎のオリジナル「馬町ブレンド」で、ゆっくりとした時間をお過ごしください。
            """,
            """
            A day at Umamachi Coffee, like a scene from a film.
            Take your time with our house-roasted original, Umamachi Blend.
            """,
            "#umamachicoffee #umamachiblend #kyotocoffee #kyotocafe #coffeeroaster #kyoto #reels #higashiyama #kyototrip #visitkyoto #japancafe",
        ),
    ),
    dict(
        id="r05-cappuccino-shot",
        # 2026-12-02 オーナー撮影。カプチーノ用カップへのエスプレッソ抽出（このあとスチームミルク）。12/4（金）
        video="cappuccino-shot.mp4",
        repeat_min_days=21,
        caption=cap(
            """
            カプチーノは、この一杯のエスプレッソから。
            カップに抽出したあと、スチームミルクを入れます。

            カプチーノ ¥630（税込）
            """,
            """
            Every cappuccino starts here: a fresh espresso shot, straight into the cup.
            Steamed milk comes next.

            Cappuccino ¥630 (tax included)
            """,
            BASE_TAGS + " #kyototrip #visitkyoto #cappuccino #coffeereels #houseroasted #japancafe",
            cta=CTA_VISIT,
            lead="en",
        ),
    ),

]
