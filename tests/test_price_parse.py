"""src/parse.py: one test per hard case, on real lines from the archive.

Texts come from dev rows or from archive posts outside the labeled test rows.
"""

from __future__ import annotations

import dataclasses

import pytest

from parse import is_grounded, parse_post

SUQ_HEADER = "#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا\n\n"


def usd(result, instrument=None):
    return [p for p in result.prices if p.currency == "USD" and (instrument is None or p.instrument == instrument)]


# ------------------------------------------------------------ written forms


def test_time_in_text_is_not_a_price():  # suqalmushir 730
    r = parse_post(SUQ_HEADER + "(اليوم الاربعاء)2024/2/14{اخر تحديث}الساعة11:35\n\nدولار =7.05")
    assert r.usd_cash == 7.05 and [p.value for p in r.prices] == [7.05]


def test_colon_as_decimal_point():  # suqalmushir 1262 (dev row 3)
    r = parse_post(SUQ_HEADER + "(اليوم الخميس)2025/10/23{اخر تحديث}الساعة4:45\n\nدولار =7:55\n\nاليورو =8.57")
    assert r.usd_cash == 7.55
    assert r.usd_cash_price.source == "دولار =7.55"


def test_two_dots_in_a_price():  # suqalmushir 1477 (dev row 27)
    r = parse_post("دولار =8.55.50\n\nدولار بشيك =8.69")
    assert (r.usd_cash, r.usd_cheque) == (8.555, 8.69)


def test_slash_separator_and_one_digit_tail():  # suqalmushir 579
    r = parse_post("دولار طرابلس / 5.92\nدولار بنغازي / 5.94.5")
    assert r.usd_cash == 5.92
    assert [(p.value, p.city) for p in r.prices] == [(5.92, "طرابلس"), (5.945, "بنغازي")]


def test_range_takes_the_first_value():  # lydollar 2858 (dev row 32), value on the next line
    r = parse_post("اسعار العملات اليوم 26 يوليو 2023\nالدولار 🇺🇲\nب5.1525 ~ 5.1500 دينار\n\n"
                   "تحويل دولار لتركيا 🇹🇷🇺🇲\nب 5.1625 ~ 5.1600 دينار\n\nكسر ذهب 18\nب239.50 دينار")
    assert r.usd_cash == 5.1525
    transfer = usd(r, "transfer")
    assert [(p.value, p.destination) for p in transfer] == [(5.1625, "تركيا")]


def test_arrow_and_bare_values():  # suqalmushir 1201, 874
    assert usd(parse_post("*صك النوران        ⬅️  8.43*"))[0].bank == "النوران"
    assert parse_post("دولار 6.88").usd_cash == 6.88


def test_eastern_digits():
    assert parse_post("دولار =٧٫٣٤").usd_cash == 7.34


# ----------------------------------------------------- cheque and transfer


def test_turkey_cheque_is_not_the_general_cheque():  # suqalmushir 1454 (dev row 29)
    r = parse_post("دولار =8.46\n\nدولار بشيك تركيا=8.65\n\nاليورو =9.70")
    assert (r.usd_cash, r.usd_cheque) == (8.46, None)
    assert [(p.instrument, p.destination) for p in usd(r, "cheque")] == [("cheque", "تركيا")]


@pytest.mark.parametrize("line", ["دولار حواله تركيا =5.20", "💰حوالة تركيا=6.865دينار",
                                  "💰الدولار/حوالة تركيا=7.58 دينار", "دولار حوالةتركيا=5.11",
                                  "دولار بشيك حوالة تركيا =9.845", "💰حوالة دبي=6.875دينار"])
def test_transfers_are_never_cash(line):
    r = parse_post(line)
    assert r.usd_cash is None and r.usd_cheque is None
    assert usd(r)[0].instrument == "transfer" and usd(r)[0].destination in ("تركيا", "دبي")


@pytest.mark.parametrize(
    "line, bank",
    [
        ("دولار بشيك الوحدة =5.30", "الوحدة"),
        ("دولار بشيك التجارة والتنميه =8.20", "التجارة والتنمية"),
        ("دولار بشيك التجارةوالتنميه=8.42", "التجارة والتنمية"),  # suqalmushir 1133, glued
        ("💳الصك/تتمية=9.21 دينار", "التجارة والتنمية"),           # lydollar 15982, typo
        ("💳صك الجمهورية=10.55 دينار", "الجمهورية"),
        ("دولار بشيك الامان =7.75", "الأمان"),
    ],
)
def test_named_bank_cheque_is_not_the_general_cheque(line, bank):
    r = parse_post(line)
    assert r.usd_cheque is None
    assert usd(r, "cheque")[0].bank == bank


@pytest.mark.parametrize("line, value", [("دولار بشيك =8.73", 8.73), ("💳الصك=9.55 دينار", 9.55),
                                         ("💳الدولار بالصكوك=9.87 دينار", 9.87), ("دولار بشيك ارضه =8.60", 8.60)])
def test_general_cheque(line, value):
    r = parse_post(line)
    assert (r.usd_cheque, r.usd_cash) == (value, None)


def test_silver_paid_by_cheque_is_not_a_dollar_cheque():  # lydollar 20746
    r = parse_post("🪙فضة نادر تركية-صك=17.80دينار")
    assert r.prices == () and r.usd_cheque is None


# -------------------------------------------------------- denominations


@pytest.mark.parametrize(
    "text, cash",
    [
        ("💵الدولار=7.27دينار🔺\n💵الدولار=7.70دينار🔺(فئة50)", 7.27),          # lydollar 12413 (dev row 30)
        ("💵الدولار= 7.75دينار🔻\n💵الدولار= 7.89دينار(فئة 5)", 7.75),          # lydollar 13659
        ("💵الدولار=7.515دينار🔺\n💵الدولار=7.650دينار (مقابل فئة50)", 7.515),   # lydollar 6413
        ("💵الدولار= 9.115 دينار🔺⚡️\n💵الدولار= 8.90 دينار(أبيض)", 9.115),     # lydollar 17311
        ("دولار =5.96\n\nدولار ليبي خمسينات =6.01.25", 5.96),                  # suqalmushir 965 (dev row 7)
    ],
)
def test_denomination_price_is_not_the_general_price(text, cash):
    r = parse_post(text)
    assert r.usd_cash == cash
    assert any(p.denomination for p in r.prices)


def test_only_a_denomination_price_gives_no_cash():
    assert parse_post("💵الدولار=7.70دينار🔺(فئة50)").usd_cash is None
    assert parse_post("دولار = 8.34 دينار عشرينات").usd_cash is None


def test_ordinary_dinar_is_general():  # suqalmushir 1119
    assert parse_post(" دولار = 8.03 دينار عادي\n\nدولار = 8.34 دينار عشرينات").usd_cash == 8.03


# -------------------------------------------------------------------- cities


def test_benghazi_line_is_skipped_tripoli_and_zliten_counts():  # lydollar 4276 (dev row 18)
    r = parse_post("💵 الدولار =6.09 دينار  [ طرابلس & زليتن]\n💵 الدولار =6.10 دينار [ بنغازي ]")
    assert r.usd_cash == 6.09
    assert [p.city for p in r.prices] == ["طرابلس", "بنغازي"]


@pytest.mark.parametrize("text", [
    "💵الدولار= 7.32دينار🔻(بنغازي) \n💰دينار.ليبي=0.42دينار.تونسي",   # lydollar 12901
    "💵 الدولار = 6.18 دينار  🔺{ زليتن}",                               # Zliten alone is not Tripoli
    "💵الدولار= 7.06 دينار(مصراتة)",
])
def test_only_another_city_gives_no_cash(text):
    r = parse_post(text)
    assert r.usd_cash is None and r.kind == "price"


def test_city_named_in_a_header_line_applies_to_the_post():  # suqalmushir 408
    r = parse_post("#سوق_المشير_للعملات_والذهب_طرابلس_ليبيا2\n\nاسعار #بنغازي \n\n"
                   "دولار =5.24.50 ، 5.25\n\n دولار حواله تركيا =5.28 ، 5.28.50")
    assert r.usd_cash is None
    assert usd(r)[0].city == "بنغازي" and usd(r)[0].value == 5.245


def test_cities_separated_by_arabic_commas():  # lydollar 3375
    r = parse_post("💵الدولار =5.77 ~ 5.78 🔺 دينار\n{طرابلس، زليتن، ~ بنغازي}\n1 دينــار = 8.35 جنــيه مصــري")
    assert r.usd_cash == 5.77


def test_channel_name_is_not_a_city_hint():
    r = parse_post(SUQ_HEADER + "دولار =7.05")
    assert r.usd_cash == 7.05 and r.prices[0].city is None


def test_cash_and_turkey_together_is_cash():  # lydollar 3612
    r = parse_post("💵 الدولار (نقد&تركيا) =5.925 🔺دينار  {زليتن&طرابلس}")
    assert r.usd_cash == 5.925


# ------------------------------------------------------------- not prices


def test_central_bank_post_is_official():  # lydollar 11134 (dev row 34)
    r = parse_post("🟢 اليوم الخميس 23 - 01 - 2025. \n\n💲سعر الدولار بمصرف ليبيا المركزي لهذا اليوم 4.9334 دينار.🔺"
                   "\n\n🟢  يضاف إلى هذا السعر ضريبة 15%.\n\nأي أنه يساوي 5.67341 بعد إضافة الضريبة.")
    assert (r.kind, r.usd_cash, r.prices) == ("official", None, ())


def test_central_bank_post_with_card_deposits_is_official():  # suqalmushir 405 (dev row 28)
    r = parse_post(SUQ_HEADER + "سعر الدولار بمصرف #ليبيا_المركزي لهذا اليوم 4,7741\n"
                   "يعني تودع في بطاقة 10 دولار =47,741 دينار  \n\nإيداع البطاقات مصرف #الامان =47,791دينار ")
    assert (r.kind, r.usd_cash, r.prices) == ("official", None, ())


def test_central_bank_rate_inside_a_market_post_is_left_out():  # lydollar 1967
    r = parse_post("أسعار بداية التعاملات\nالدولار 🇺🇲\nب5.1125 ~5.1075 LYD\n"
                   "سعر الدولار في البنك المركزي 🏛️\nب4.8012 LYD \nاليورو 🇪🇺\nب5.4700 LYD")
    assert (r.kind, r.usd_cash) == ("price", 5.1125)
    assert 4.8012 not in [p.value for p in r.prices]


@pytest.mark.parametrize("text", [
    "🚨☜الاعتمادات تستحوذ على 55% وتراجع الأغراض الشخصية.. تقرير جديد للمركزي\n\nالتفاصيل 👇\n"
    "https://almashhadlibya.com/economic-news/132583",                                       # dev row 39
    "🚨🏦بعد ضخ 1.5 مليار دولار.. مصرف ليبيا المركزي يعلن خطوته القادمة\n\nالتفاصيــ.ـل 👇\n"
    "https://almashhadlibya.com/currency-prices/112764",                                     # dev row 14
    "🚨💵الدولار يواصل الصعود أمام الدينار الليبي بـ0.3 دينار خلال أسبوع تداول\nhttps://x.ly/1",  # lydollar 15412
])
def test_news_with_numbers_has_no_price(text):
    r = parse_post(text)
    assert (r.kind, r.usd_cash, r.usd_cheque) == ("news", None, None)


def test_a_year_is_not_a_price():  # lydollar 16743
    assert parse_post("🔴متداول|| الأغراض الشخصية الدولار 2026").usd_cash is None


@pytest.mark.parametrize("line", ["نسبة سحب البطاقات دولار =2.65% دبي", "نسبة سحب البطاقات دولار =2:85% الامان",
                                  "يعني تودع في بطاقة 10 دولار =47.741 دينار", "💵100دولار=339دينار.تونسي",
                                  "▫️1 دولار  =  32.99 ليرة تركية🇹🇷", "الدولار يتحرك بـ0.11%"])
def test_cards_rates_and_other_currencies_are_not_prices(line):
    assert parse_post(line).prices == ()


def test_tunisian_dinar_rates_are_a_price_post_without_dollar_price():  # suqalmushir 971 (dev row 1)
    r = parse_post(SUQ_HEADER + "سعر الصرف 🔄\n\n 100دينار ليبي =56 دينار تونسي \n\n100دولار=329 دينار تونسي ")
    assert (r.kind, r.usd_cash) == ("price", None)


def test_prayer_and_empty_post_are_other():
    assert parse_post('"صلاة الفجر"\nاللهم أجعلنا من اهلها دائماً وابداً').kind == "other"
    assert parse_post("").kind == "other"


def test_news_link_without_prices_is_news():  # lydollar 6150 (dev row 2)
    r = parse_post("💷💶تغيير جديد.. أسعار العملات مقابل الدينار في السوق السوداء اليوم الاحد 31 مارس 2024\n\n"
                   "التفاصيـــل👇\nhttps://almashhadlibya.com/economic-news/61555")
    assert r.kind == "news"


# ---------------------------------------------------------------- grounding


def test_every_price_is_grounded_in_the_normalized_text():
    r = parse_post("دولار =7:55\nدولار بشيك =8.55.50\n💵 الدولار =6.10 دينار [ بنغازي ]\nالدولار 🇺🇲\nب5.1525 ~ 5.1500")
    assert len(r.prices) == 4
    for p in r.prices:
        assert is_grounded(p, r.normalized)
        assert r.normalized[p.value_span[0]:p.value_span[1]] in p.source


def test_a_price_not_in_the_text_is_not_grounded():
    r = parse_post("دولار =7.55")
    p = r.prices[0]
    assert not is_grounded(dataclasses.replace(p, value=7.56), r.normalized)
    assert not is_grounded(dataclasses.replace(p, source="دولار =7.56"), r.normalized)
    assert not is_grounded(p, r.normalized.replace("7.55", "7.65"))


def test_raw_text_is_kept_unchanged():
    raw = "دولار =7:55"
    r = parse_post(raw)
    assert raw == "دولار =7:55" and r.normalized == "دولار =7.55"


# ---------------------------------------------------------------- dollar_ly


def test_cheque_word_written_with_marks():  # dollar_ly 983, 1407 (dev rows 3 and 20)
    r = parse_post("دولار 💵= 8.49 دينار ➖\nيورو 💶= 9.69 دينار ➖\nالباوند💷= 11.10 دينار ➖\nصُكـوك 💵= 8.60 دينار 🔺")
    assert (r.usd_cash, r.usd_cheque) == (8.49, 8.6)
    assert parse_post("دولار 💵= 9.53 دينار 🔻\nصُكـوك 💸= 9.70 دينار 🔻⚡️").usd_cheque == 9.7


def test_the_price_of_the_tripoli_rooms_is_a_cash_price():  # dollar_ly 748 (dev row 7)
    r = parse_post("غرف طرابلس يوم الأربعاء - 2026/04/29\n ⏰ 10:00\n\nدولار 💵= 7.80 دينار 🔻⚡️\nيورو 💶= 9.00 دينار 🔻⚡️")
    assert r.usd_cash == 7.8


def test_offers_and_requests_of_the_whatsapp_rooms_are_not_prices():  # dollar_ly 590
    r = parse_post("حركة تداول غرف الواتساب 💰⚡️\n ⏰ 11:00\n\nعـرض: 500 الف $\nالتسليم: أرضـه 💰\nمعـروض بـ 8,79 دينار\n\n"
                   "طلـب: 10 الف $\nالتسليم: أرضـه 💰\nمطلـوب بـ  8,75 دينار")
    assert (r.usd_cash, r.usd_cheque, r.prices) == (None, None, ())


@pytest.mark.parametrize("note", ["الدولار 50", "الدولار 5/20"])  # dollar_ly 19 (dev row 8) and 137
def test_the_price_of_small_notes_is_not_the_general_one(note):
    assert parse_post(f"{note} = 7.64 دينار 🔺").usd_cash is None
    assert parse_post(f"{note} = 7.64 دينار 🔺\nالدولار = 7.43 دينار 🔻").usd_cash == 7.43
