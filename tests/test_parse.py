"""Parsing tests against real t.me/s/<channel> pages saved on 2026-12-05 (see fixtures/README.md)."""

from fetch import MASK_VERSION, parse_channel_page, sha256_text


def by_id(messages):
    return {m["message_id"]: m for m in messages}


def test_content_hash_is_of_the_masked_text_and_carries_mask_version(load_fixture):
    for name, channel in [("lydollar.html", "lydollar"), ("suqalmushir.html", "suqalmushir")]:
        for m in parse_channel_page(load_fixture(name), channel):
            assert m["content_hash"] == sha256_text(m["text_raw"])
            assert m["mask_version"] == MASK_VERSION == 3


def test_hash_does_not_reveal_the_masked_number(load_fixture):
    # Same real post, two different phone numbers: identical stored text and identical hash,
    # so nothing in the record can be brute-forced back to the number.
    html = load_fixture("suqalmushir_with_photo.html")
    other = html.replace("091-0000000", "092-7654321")
    assert other != html
    a = by_id(parse_channel_page(html, "suqalmushir"))[1471]
    b = by_id(parse_channel_page(other, "suqalmushir"))[1471]
    assert a["text_raw"] == b["text_raw"]
    assert a["content_hash"] == b["content_hash"]


def test_hash_does_not_reveal_the_masked_username(load_fixture):
    html = load_fixture("lydollar.html")
    a = by_id(parse_channel_page(html, "lydollar"))[21819]
    b = by_id(parse_channel_page(html.replace("@lydollar", "@another_channel"), "lydollar"))[21819]
    assert a["content_hash"] == b["content_hash"]


def test_tg_edited_comes_from_telegram_label(load_fixture):
    msgs = by_id(parse_channel_page(load_fixture("lydollar.html"), "lydollar"))
    # lydollar/21820 is the only post on this page that Telegram labels "edited".
    assert [k for k, m in msgs.items() if m["tg_edited"]] == [21820]
    suq = parse_channel_page(load_fixture("suqalmushir.html"), "suqalmushir")
    assert not any(m["tg_edited"] for m in suq)


def test_suqalmushir_first_page(load_fixture):
    msgs = parse_channel_page(load_fixture("suqalmushir.html"), "suqalmushir")
    assert len(msgs) == 20
    assert [m["message_id"] for m in msgs] == list(range(1549, 1569))
    assert all(m["channel"] == "suqalmushir" for m in msgs)

    m = by_id(msgs)[1554]
    assert m["message_date_utc"] == "2026-10-28T13:43:20+00:00"
    lines = m["text_raw"].split("\n")
    assert lines[0] == "#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا"
    assert "دولار =9.90" in lines
    assert "اليورو =10.97" in lines
    assert m["has_photo"] is False
    assert m["forwarded_from"] is None


def test_suqalmushir_non_price_post_is_kept_with_emoji(load_fixture):
    m = by_id(parse_channel_page(load_fixture("suqalmushir.html"), "suqalmushir"))[1568]
    assert m["text_raw"].startswith('"صلاة الفجر "\n')
    assert m["text_raw"].endswith("♥️")


def test_lydollar_price_post_keeps_emoji_inline_and_masks_handle(load_fixture):
    msgs = parse_channel_page(load_fixture("lydollar.html"), "lydollar")
    assert len(msgs) == 20
    m = by_id(msgs)[21819]
    assert m["message_date_utc"] == "2026-12-05T13:08:02+00:00"
    lines = m["text_raw"].split("\n")
    # Emoji stay on the same line as the price (no line break around <i class="emoji">).
    assert "💵الدولار=11.51دينار🔺🔥" in lines
    assert "💳الصك=11.87 دينار" in lines
    assert lines[-1] == "🌐 - [masked]"  # "@lydollar" masked
    assert "@" not in m["text_raw"]


def test_sticker_message_is_stored_with_empty_text(load_fixture):
    m = by_id(parse_channel_page(load_fixture("lydollar.html"), "lydollar"))[21818]
    assert m["text_raw"] == ""
    assert m["has_photo"] is False


def test_reply_quote_is_not_mixed_into_text(load_fixture):
    m = by_id(parse_channel_page(load_fixture("lydollar_with_reply.html"), "lydollar"))[21785]
    assert m["text_raw"].startswith("🚨عاجل|تعثر انعقاد جلسة المجلس الأعلى للدولة")
    assert "جلسة حاسمة" not in m["text_raw"]  # that sentence belongs to the quoted message


def test_photo_is_detected_and_phone_in_caption_masked(load_fixture):
    msgs = by_id(parse_channel_page(load_fixture("suqalmushir_with_photo.html"), "suqalmushir"))
    m = msgs[1471]
    assert m["has_photo"] is True
    assert "[masked]" in m["text_raw"]
    assert "091-0000000" not in m["text_raw"]
    assert sum(x["has_photo"] for x in msgs.values()) == 3


# Neither channel had a forwarded post in its last ~140 posts, so this one block is a
# hand-written snippet that mirrors Telegram's markup for forwarded posts.
FORWARDED_HTML = """
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message js-widget_message" data-post="lydollar/99">
 <div class="tgme_widget_message_bubble">
  <div class="tgme_widget_message_forwarded_from accent_color">Forwarded from
   <a class="tgme_widget_message_forwarded_from_name" href="https://t.me/otherchan/5"><span dir="auto">قناة أخرى</span></a></div>
  <div class="tgme_widget_message_text js-message_text" dir="auto">سطر1<br/>سطر2</div>
  <div class="tgme_widget_message_footer"><div class="tgme_widget_message_info">
   <span class="tgme_widget_message_meta"><a class="tgme_widget_message_date" href="https://t.me/lydollar/99">
   <time datetime="2026-12-05T10:00:00+00:00" class="time">10:00</time></a></span></div></div>
 </div></div></div>
"""


def test_forwarded_from_synthetic():
    [m] = parse_channel_page(FORWARDED_HTML, "lydollar")
    assert m["forwarded_from"] == "قناة أخرى"
    assert m["text_raw"] == "سطر1\nسطر2"


def test_page_without_messages_returns_empty_list():
    html = "<html><head><title>Telegram: Contact @nothing</title></head><body>no posts</body></html>"
    assert parse_channel_page(html, "nothing") == []


def test_phone_numbers_and_usernames_in_the_forwarded_name_are_masked():
    page = ('<div class="tgme_widget_message" data-post="lydollar/7"><div class="tgme_widget_message_bubble">'
            '<div class="tgme_widget_message_forwarded_from">Forwarded from '
            '<span class="tgme_widget_message_forwarded_from_name">علي 0912345678 @some_user</span></div>'
            '<div class="tgme_widget_message_text">x</div></div>'
            '<a class="tgme_widget_message_date"><time datetime="2026-12-13T09:00:00+00:00"></time></a></div>')
    [message] = parse_channel_page(page, "lydollar")
    assert message["forwarded_from"] == "علي [masked] [masked]"


def test_a_telegram_link_is_masked_in_the_text_and_the_post_keeps_its_channel():
    page = ('<div class="tgme_widget_message" data-post="lydollar/7"><div class="tgme_widget_message_bubble">'
            '<div class="tgme_widget_message_text">تابعونا <a href="https://t.me/some_user">https://t.me/some_user</a></div></div>'
            '<a class="tgme_widget_message_date" href="https://t.me/lydollar/7"><time datetime="2026-12-13T09:00:00+00:00"></time></a></div>')
    [message] = parse_channel_page(page, "lydollar")
    assert message["text_raw"] == "تابعونا https://t.me/[masked]"
    assert (message["channel"], message["message_id"]) == ("lydollar", 7)
