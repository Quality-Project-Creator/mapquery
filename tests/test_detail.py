"""Tests for the details of a place.

These tests cover the parts that every provider shares: the model, the
opening hours, the cleaning of the text of a provider, the recognition of
a blocked page and the command that shows the details.

Every test is offline. The provider layer is patched, so no test touches
the network.
"""

import json
from datetime import datetime
from typing import Any, Dict, Optional

import pytest

from mapquery.cli import main
from mapquery.coords import CoordSystem
from mapquery.hours import is_open_now, parse_business_hours
from mapquery.http import is_blocked_page, is_good_page
from mapquery.models import DETAIL_FIELDS, PlaceDetail, missing_detail_fields
from mapquery.text import clean_text, csv_safe, dedupe, one_line, to_float, to_int


# ----------------------------------------------------------------------
# The opening hours
# ----------------------------------------------------------------------


def test_the_hours_are_read_as_ranges() -> None:
    """A text of hours becomes a list of ranges in minutes."""
    ranges = parse_business_hours("10:00-22:00")

    assert ranges == [(600, 1320)]


def test_two_ranges_in_one_text_are_both_found() -> None:
    """A text with two ranges gives two ranges."""
    ranges = parse_business_hours("10:00-14:00, 17:00-22:00")

    assert ranges == [(600, 840), (1020, 1320)]


def test_a_text_without_hours_gives_nothing() -> None:
    """A text that holds no time gives no range."""
    assert parse_business_hours("随时营业") == []
    assert parse_business_hours("") == []
    assert parse_business_hours(None) == []


def test_a_place_is_open_inside_its_hours() -> None:
    """A moment inside the hours means that the place is open."""
    now = datetime(2026, 12, 1, 12, 0)

    assert is_open_now("10:00-22:00", now) is True


def test_a_place_is_closed_outside_its_hours() -> None:
    """A moment outside the hours means that the place is closed."""
    now = datetime(2026, 12, 1, 23, 0)

    assert is_open_now("10:00-22:00", now) is False


def test_hours_that_cross_midnight_are_read() -> None:
    """A bar that is open until the morning is open after midnight."""
    now = datetime(2026, 12, 1, 1, 0)

    assert is_open_now("18:00-02:00", now) is True


def test_a_place_without_hours_is_not_called_closed() -> None:
    """Hours that cannot be read give None, never False."""
    assert is_open_now("随时营业") is None
    assert is_open_now(None) is None


def test_the_days_of_the_week_are_read() -> None:
    """A text that names the days holds for those days only."""
    monday = datetime(2026, 12, 7, 10, 0)
    tuesday = datetime(2026, 12, 1, 10, 0)

    # The museum is open on Monday and closed on Tuesday.
    assert is_open_now("周一,周三至周日 09:00-17:00；周二 全天关闭", monday) is True
    assert is_open_now("周一,周三至周日 09:00-17:00；周二 全天关闭", tuesday) is False


def test_a_day_that_the_text_does_not_name_is_closed() -> None:
    """A text that names the days is the schedule of a week."""
    monday = datetime(2026, 12, 7, 10, 0)
    saturday = datetime(2026, 12, 5, 10, 0)

    # The text of the shop holds the hours of the working days only.
    assert is_open_now("周一至周五 07:00-18:00", monday) is True
    assert is_open_now("周一至周五 07:00-18:00", saturday) is False


def test_the_hours_of_a_day_end_with_that_day() -> None:
    """A moment after the hours of the day is not open."""
    evening = datetime(2026, 12, 7, 19, 0)

    assert is_open_now("周一至周五 07:00-18:00", evening) is False


def test_hours_that_cannot_be_read_give_none() -> None:
    """A text that stops the visitors gives None, never a wrong answer."""
    tuesday = datetime(2026, 12, 1, 10, 0)

    text = "周二至周日停止入场16:00 开放时间09:00-17:00"

    assert is_open_now(text, tuesday) is None


def test_the_order_of_the_days_and_the_hours_does_not_matter() -> None:
    """A text that names the days after the hours is read as well."""
    monday = datetime(2026, 12, 7, 10, 0)

    assert is_open_now("09:00-17:00 周一至周五", monday) is True


def test_two_ranges_that_are_not_separated_by_a_comma_are_read() -> None:
    """Two ranges of one day are read, whatever holds between them."""
    afternoon = datetime(2026, 12, 1, 14, 0)

    assert is_open_now("09:00-12:00 13:00-18:00", afternoon) is True
    assert is_open_now("09:00-12:00/13:00-18:00", afternoon) is True


def test_a_period_of_the_hours_is_read() -> None:
    """A part of a schedule that holds a period only counts inside it."""
    tuesday = datetime(2026, 12, 1, 10, 0)
    monday = datetime(2026, 12, 7, 10, 0)
    summer = datetime(2026, 6, 1, 10, 0)

    text = "11/16-12/31 周二至周日 09:00-16:30开放；11/16-12/31 周一 全天不开放"

    # The moment is inside the period, and it is a Tuesday.
    assert is_open_now(text, tuesday) is True
    # The moment is inside the period, and it is a Monday.
    assert is_open_now(text, monday) is False
    # The moment is outside the period, so the text says nothing.
    assert is_open_now(text, summer) is None


def test_a_day_that_the_text_closes_with_a_date_is_closed() -> None:
    """A day that the text closes with a date is closed that day only."""
    closed_day = datetime(2026, 11, 15, 10, 0)
    other_day = datetime(2026, 12, 1, 10, 0)

    assert is_open_now("11/15 全天不开放", closed_day) is False
    assert is_open_now("11/15 全天不开放", other_day) is None


def test_the_hours_of_a_holiday_do_not_hold_for_an_ordinary_day() -> None:
    """The hours of a holiday are not the hours of an ordinary day."""
    monday = datetime(2026, 12, 7, 10, 0)

    text = "1/1-12/31 周一 全天不开放 劳动节 10:00-20:00开放"

    assert is_open_now(text, monday) is False


def test_a_day_that_is_closed_is_never_open() -> None:
    """A day that the text closes is closed, even with hours of its own."""
    tuesday = datetime(2026, 12, 1, 10, 0)

    assert is_open_now("周二 09:00-17:00 全天关闭", tuesday) is False


# ----------------------------------------------------------------------
# The text of a provider
# ----------------------------------------------------------------------


def test_the_control_characters_are_dropped() -> None:
    """A control character never reaches the terminal."""
    assert clean_text("a\x1b[31mb\x07") == "a[31mb"


def test_a_line_of_text_folds_into_one_line() -> None:
    """The white space of a field becomes a single space."""
    assert one_line("  a\n\tb   c  ") == "a b c"


def test_a_cell_that_looks_like_a_formula_is_kept_safe() -> None:
    """A cell that a spreadsheet reads as a formula gets a quote."""
    assert csv_safe("=1+1") == "'=1+1"
    assert csv_safe("+1") == "'+1"
    assert csv_safe("normal") == "normal"


def test_the_values_are_kept_once() -> None:
    """A value that is already there is not added again."""
    assert dedupe(["a", "a", " b ", "", None, "c"]) == ["a", "b", "c"]


def test_the_numbers_are_read() -> None:
    """A number is read from a number or from a text."""
    assert to_float("1.5") == 1.5
    assert to_float(2) == 2.0
    assert to_float("no") is None
    assert to_int("3") == 3
    assert to_int("no") is None


# ----------------------------------------------------------------------
# The model
# ----------------------------------------------------------------------


def _detail(**kwargs: Any) -> PlaceDetail:
    """Return a place detail with the wanted fields."""
    values: Dict[str, Any] = {"provider": "amap", "name": "A place"}
    values.update(kwargs)
    return PlaceDetail(**values)


def test_the_fields_that_the_page_did_not_hold_are_named() -> None:
    """The missing fields name the fields that are empty."""
    detail = _detail(rating=4.5, images=["a.jpg"])

    missing = missing_detail_fields(detail)

    assert "rating" not in missing
    assert "images" not in missing
    assert "transit" in missing
    assert "announcement" in missing


def test_every_field_of_the_list_can_be_missing() -> None:
    """An empty page names every field of the list."""
    missing = missing_detail_fields(_detail())

    assert missing == list(DETAIL_FIELDS)


# ----------------------------------------------------------------------
# The pages that are blocked
# ----------------------------------------------------------------------


def test_a_risk_control_page_is_found() -> None:
    """A page that holds a marker of the risk control is blocked."""
    assert is_blocked_page('<html><script>{"rgv587_flag":1}</script></html>') is True
    assert is_blocked_page("please FAIL_SYS_USER_VALIDATE") is True


def test_a_normal_page_is_not_blocked() -> None:
    """A page without a marker is not blocked."""
    assert is_blocked_page("<html><body>a place</body></html>") is False


def test_a_blocked_page_is_never_kept_in_the_cache() -> None:
    """A blocked page is not worth keeping."""
    assert is_good_page('<html>{"x5sec":1}</html>') is False
    assert is_good_page("<html>a place</html>") is True
    assert is_good_page("") is False


# ----------------------------------------------------------------------
# The command
# ----------------------------------------------------------------------


class FakeDetailProvider:
    """A provider that answers with a place detail."""

    name = "amap"
    display_name = "Amap (Gaode)"
    key_env_var = "AMAP_API_KEY"

    def __init__(self, detail: Optional[PlaceDetail] = None) -> None:
        """Store the detail of the provider."""
        self.place = detail

    def active_channel(self) -> Any:
        """Return the channel of the provider."""
        from mapquery.models import Channel

        return Channel.OFFICIAL

    def supports(self, feature: str) -> bool:
        """Return True when the provider can do the feature."""
        return feature == "detail"

    def missing_feature_error(self, feature: str) -> Any:
        """Return the error for a feature the provider cannot do."""
        from mapquery.models import ProviderError, ProviderStatus

        return ProviderError("cannot do it", ProviderStatus.NOT_SUPPORTED)

    def detail(self, uid: str) -> PlaceDetail:
        """Return the detail of the place."""
        if self.place is None:
            raise RuntimeError("no detail")
        return self.place


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the settings of the tests the same every time."""
    monkeypatch.setenv("MAPQUERY_CONFIG", "/nonexistent/mapquery-config.toml")
    for name in ("AMAP_API_KEY", "AMAP_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)


def _patch_provider(monkeypatch: pytest.MonkeyPatch, provider: FakeDetailProvider) -> None:
    """Make the command use the fake provider."""

    def fake_get_provider(name: str, *args: Any, **kwargs: Any) -> FakeDetailProvider:
        return provider

    monkeypatch.setattr("mapquery.cli.get_provider", fake_get_provider)


def test_the_detail_command_shows_the_fields(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The command shows the details of the place."""
    detail = _detail(
        uid="B000A8VWES",
        address="王府井大街1号",
        phone=["010-59785688"],
        lng=116.411345,
        lat=39.908882,
        coord_system=CoordSystem.GCJ02,
        rating=4.5,
        rating_count=120,
        business_hours="10:00-22:00",
        open_now=True,
        images=["a.jpg"],
        missing_fields=["transit"],
    )
    _patch_provider(monkeypatch, FakeDetailProvider(detail))

    code = main(["detail", "amap", "B000A8VWES"])

    assert code == 0
    text = capsys.readouterr().out
    assert "王府井大街1号" in text
    assert "010-59785688" in text
    assert "4.5" in text
    assert "Missing" in text


def test_the_detail_command_answers_in_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The JSON output of the command holds every field."""
    detail = _detail(uid="B000A8VWES", rating=4.5, images=["a.jpg"])
    _patch_provider(monkeypatch, FakeDetailProvider(detail))

    code = main(["--json", "detail", "amap", "B000A8VWES"])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["command"] == "detail"
    assert payload["query"] == {"provider": "amap", "uid": "B000A8VWES"}
    assert payload["results"][0]["rating"] == 4.5
    assert payload["providers"]["amap"]["status"] == "ok"


def test_the_detail_command_always_uses_the_direct_channel(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The details come from the page, so the channel is the direct one."""
    detail = _detail(uid="B000A8VWES")
    _patch_provider(monkeypatch, FakeDetailProvider(detail))

    main(["--json", "detail", "amap", "B000A8VWES"])

    payload = json.loads(capsys.readouterr().out)
    assert payload["providers"]["amap"]["channel"] == "direct"


def test_an_empty_uid_is_a_usage_error(capsys: pytest.CaptureFixture) -> None:
    """A uid that is empty gives the exit code 2."""
    code = main(["detail", "amap", "  "])

    assert code == 2
    assert "uid" in capsys.readouterr().err


def test_a_uid_with_a_control_character_never_reaches_the_terminal() -> None:
    """A uid that a user typed never puts a control character in a message."""
    from mapquery.config import Config
    from mapquery.http import HttpClient
    from mapquery.models import ProviderError
    from mapquery.providers import get_provider

    config = Config()
    for name in ("amap", "tencent"):
        provider = get_provider(name, config, HttpClient(config))
        with pytest.raises(ProviderError) as info:
            provider.parse_detail("<html></html>", "\x1b[31mEVIL\x1b[0m")
        assert "\x1b" not in str(info.value)


def test_the_prose_of_a_place_is_printed_as_it_is(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """A text that a provider wrote in prose is printed as one line.

    The text is not put into a table, because a table breaks a long text
    into lines that cannot be read.
    """
    hours = "周一,周三至周日 09:00-17:00；周二 全天关闭"
    detail = _detail(name="首都博物馆", business_hours=hours, open_now=False)
    _patch_provider(monkeypatch, FakeDetailProvider(detail))

    main(["detail", "amap", "B000A76B0A"])

    text = capsys.readouterr().out
    assert "Text:" in text
    assert "  business_hours: {0}".format(hours) in text


def test_the_table_of_a_place_does_not_carry_the_prose(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """The table holds the short facts, the text has its own place."""
    detail = _detail(name="首都博物馆", business_hours="10:00-22:00")
    _patch_provider(monkeypatch, FakeDetailProvider(detail))

    main(["detail", "amap", "B000A76B0A"])

    text = capsys.readouterr().out
    table = text.split("Text:")[0]
    assert "business_hours" not in table


def test_the_row_of_a_place_never_holds_a_control_character() -> None:
    """A provider that forgets to clean its text cannot break the table."""
    from mapquery.cli import _detail_row

    evil = "\x1b[31mRED\x07\x00END"
    detail = _detail(
        name=evil,
        address=evil,
        phone=[evil],
        category=evil,
        business_hours=evil,
    )

    row = _detail_row(detail)

    for value in row.values():
        assert "\x1b" not in str(value)
        assert "\x07" not in str(value)


def test_a_provider_that_is_not_in_the_list_is_a_usage_error(
    capsys: pytest.CaptureFixture,
) -> None:
    """The provider of the place has to be one of the chosen providers."""
    code = main(["--providers", "tencent", "detail", "amap", "B000A8VWES"])

    assert code == 2
    assert "tencent" in capsys.readouterr().err
