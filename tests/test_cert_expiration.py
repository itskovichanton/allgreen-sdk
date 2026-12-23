from datetime import datetime

from src.allgreen.apis.common.hc.backend.hc import (
    cert_expiration_raw,
    parse_cert_expiration_date,
)
from src.mybootstrap_mvc_itskovichanton.exceptions import CoreException


CRYPTOPRO_TWO_DATES = "07/02/2031  07:51:41 UTC\n03/09/2027  13:43:22 UTC"


def test_cryptopro_single_date_with_double_space():
    assert parse_cert_expiration_date("07/02/2031  07:51:41 UTC") == datetime(2031, 2, 7, 7, 51, 41)


def test_cryptopro_two_dates_uses_the_earliest():
    assert parse_cert_expiration_date(CRYPTOPRO_TWO_DATES) == datetime(2027, 9, 3, 13, 43, 22)


def test_openssl_enddate():
    assert parse_cert_expiration_date("Feb  7 07:51:41 2031 GMT") == datetime(2031, 2, 7, 7, 51, 41)


def test_raw_field_prefers_exp_date_then_expiration_date():
    info = {
        "exp_date": "Feb  7 07:51:41 2031 GMT",
        "expiration_date": CRYPTOPRO_TWO_DATES,
    }
    assert cert_expiration_raw(info) == "Feb  7 07:51:41 2031 GMT"
    assert "expiration_date" in info


def test_missing_expiration_date_raises():
    try:
        parse_cert_expiration_date("")
    except CoreException as ex:
        assert "expiration date" in (ex.message or "")
    else:
        raise AssertionError("expected CoreException")
