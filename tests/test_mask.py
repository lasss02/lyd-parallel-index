import pytest

from fetch import mask_text


@pytest.mark.parametrize(
    "phone",
    [
        "0912345678",
        "091-2345678",
        "094 365 1157",
        "+218912345678",
        "+218 91 234 5678",
        "00218912345678",
        "218943651157",
        "021-3334444",  # Tripoli landline
    ],
)
def test_libyan_phone_is_masked(phone):
    assert mask_text(f"للتواصل {phone} شكرا") == "للتواصل [masked] شكرا"


def test_whatsapp_link_number_is_masked():
    assert mask_text("wa.me/218943651157") == "wa.me/[masked]"


def test_username_is_masked():
    assert mask_text("تابعونا @lydollar و@Some_User1") == "تابعونا [masked] و[masked]"


@pytest.mark.parametrize(
    "text",
    [
        "دولار =10.13",
        "دولار بشيك حوالة تركيا =9.845",
        "نسبة سحب بطاقات الامان =1920$",
        "(اليوم السبت)2026/12/05{اخر تحديث}",
        "أونصة الذهب عالمياً=3,794.51$",
        "يرتفع 3.57% واليورو 3.28%",
        "https://almashhadlibya.com/economic-news/currency-prices/141449",
        "name@example.com",
        "@ab",  # too short to be a Telegram username
    ],
)
def test_prices_dates_urls_emails_are_untouched(text):
    assert mask_text(text) == text
