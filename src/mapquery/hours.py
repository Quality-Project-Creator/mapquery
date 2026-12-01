"""The opening hours of a place, and whether it is open right now.

The opening hours of a place are a text in the page of the provider, such
as "09:00-22:00" or "10:00-14:00, 17:00-22:00". The text is read into a
list of time ranges, and the ranges are compared with the time in China.

Every function is pure. There is no I/O and no network call.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

# The time zone of the places that the providers know.
CHINA_TIMEZONE = "Asia/Shanghai"

# The minutes of one hour, and the minutes of one day.
MINUTES_PER_HOUR = 60
MINUTES_PER_DAY = 24 * MINUTES_PER_HOUR

# The words that mean the place stops taking visitors. Everything after
# such a word is not an opening time.
STOP_WORDS = ("停止入场", "停止入馆", "停止售票")

# The separators between two time ranges.
_SPLIT = re.compile(r"[，,；;、\n]")

# The pattern of one time range, such as "09:00-22:00". The dash can be
# written in many ways and the hours can use a full colon.
_RANGE = re.compile(r"(\d{1,2})[:：](\d{2})\s*[-~～–—至到]\s*(\d{1,2})[:：](\d{2})")

# A time range, in minutes after midnight.
Range = Tuple[int, int]


def parse_business_hours(text: Optional[str]) -> List[Range]:
    """Return the time ranges of the text, in minutes after midnight.

    The list is empty when the text holds no time that can be read. A
    range that ends before it starts crosses midnight, such as a bar that
    is open from 18:00 until 02:00.
    """
    if not text:
        return []

    ranges: List[Range] = []
    for segment in _SPLIT.split(str(text)):
        for word in STOP_WORDS:
            if word in segment:
                segment = segment.split(word, 1)[0]
        match = _RANGE.search(segment)
        if not match:
            continue
        start_hour, start_minute, end_hour, end_minute = (int(part) for part in match.groups())
        if start_hour > 24 or end_hour > 24:
            continue
        if start_minute > 59 or end_minute > 59:
            continue
        start = start_hour * MINUTES_PER_HOUR + start_minute
        end = end_hour * MINUTES_PER_HOUR + end_minute
        ranges.append((start, end))
    return ranges


def now_in_china() -> datetime:
    """Return the current time in China."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo(CHINA_TIMEZONE))
    except Exception:  # noqa: BLE001 - the zone file may not be there
        return datetime.now(timezone(timedelta(hours=8)))


def is_open_now(text: Optional[str], now: Optional[datetime] = None) -> Optional[bool]:
    """Return True when the place is open at that moment.

    Return None when the text holds no time that can be read. The tool
    never guesses: a place with no opening hours is not reported as closed.
    """
    ranges = parse_business_hours(text)
    if not ranges:
        return None

    if now is None:
        now = now_in_china()
    moment = now.hour * MINUTES_PER_HOUR + now.minute

    for start, end in ranges:
        if start == end:
            # A range that starts and ends at the same time is open all
            # the day.
            return True
        if start < end:
            if start <= moment < end:
                return True
        elif moment >= start or moment < end:
            # The range crosses midnight.
            return True
    return False
