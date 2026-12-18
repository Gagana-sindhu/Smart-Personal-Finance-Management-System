from parsers.google_pay import GooglePayParser
from parsers.phonepe import PhonePeParser
from parsers.registry import detect_provider, parse_statement_text

GPAY_SAMPLE = """
Transaction statement
Sent
₹1,000
Date & time
Transaction details
Amount
03 Aug, 2025
07:40 AM
Paid to Example Merchant
UPI Transaction ID: 123456789012
Paid by Example Bank
₹250
04 Aug, 2025
10:00 AM
Received from Friend Name
UPI Transaction ID: 987654321098
Paid to Example Bank
₹500
"""

PHONEPE_SAMPLE = """
Transaction Statement for 9000000000
Date
Transaction Details
Type
Amount
Dec 20, 2025
08:43 pm
DEBIT
₹10
Paid to Example Kirana Store
Transaction ID T2512201412547798358753
UTR No. 024852207527
Paid by
XXXXXX1915
Dec 19, 2025
11:08 pm
CREDIT
₹200
Received from Example Person
Transaction ID T2512192308503037818331
"""


def test_detect_providers():
    assert detect_provider(GPAY_SAMPLE) == "google_pay"
    assert detect_provider(PHONEPE_SAMPLE) == "phonepe"


def test_google_pay_parses_debit_and_credit():
    result = GooglePayParser().parse(GPAY_SAMPLE)
    assert result.imported == 2
    directions = {t.direction for t in result.transactions}
    assert directions == {"debit", "credit"}
    assert result.transactions[0].upi_reference == "123456789012"


def test_phonepe_parses_rows():
    result = PhonePeParser().parse(PHONEPE_SAMPLE)
    assert result.imported == 2
    assert result.transactions[0].direction == "debit"
    assert result.transactions[1].direction == "credit"


def test_unsupported_format_raises():
    try:
        parse_statement_text("Random bank statement without known markers")
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "Unsupported" in str(exc)


def test_empty_statement_returns_zero_transactions():
    from parsers.google_pay import GooglePayParser

    result = GooglePayParser().parse("Transaction statement\nGoogle Pay\nSent\n₹0")
    assert result.imported == 0
