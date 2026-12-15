from src.allgreen.apis.common.hc.backend.hc import late_logger_rows, logger_check_name


def test_only_late_loggers_become_checks():
    rows = late_logger_rows({
        "http": 41236,
        "sql": 8895105,
        "outgoing_http_cbr": 8908517,
        "fresh": None,
    }, lambda name: 300)
    assert [name for name, _row in rows] == [
        logger_check_name("sql"),
        logger_check_name("outgoing_http_cbr"),
    ]
    assert rows[0][1]["sql"]["idle_too_long"] is True
    assert "http" not in rows[0][1]
