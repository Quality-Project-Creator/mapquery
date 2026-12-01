"""The opening hours of a place, and whether it is open right now.

The opening hours of a place are a text in the page of the provider, such
as "10:00-22:00" or "周一至周五 07:00-18:00；周六至周日 09:00-20:00". The
text is read into the days that it names and the time ranges of each of
those days, and the ranges are compared with the time in China.

Every function is pure. There is no I/O and no network call.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

# The time zone of the places that the providers know.
CHINA_TIMEZONE = "Asia/Shanghai"

# The minutes of one hour.
MINUTES_PER_HOUR = 60

# The number of a day of a week, from the name that the provider writes.
# Python counts Monday as the first day of a week.
WEEKDAY_NUMBERS = {
    "一": 0,
    "二": 1,
    "三": 2,
    "四": 3,
    "五": 4,
    "六": 5,
    "日": 6,
    "天": 6,
    "1": 0,
    "2": 1,
    "3": 2,
    "4": 3,
    "5": 4,
    "6": 5,
    "7": 6,
}

# The words that mean that the place does not open that day.
CLOSED_WORDS = (
    "全天关闭",
    "今日关闭",
    "暂停开放",
    "暂停营业",
    "停止营业",
    "不营业",
    "闭馆",
    "休息",
    "关闭",
)

# The words that mean that the place stops taking visitors. The hours
# before such a word are the hours of the place.
STOP_WORDS = ("停止入场", "停止入馆", "停止售票")

# A time range, in minutes after midnight.
Range = Tuple[int, int]

# The pattern of one time range, such as "09:00-22:00". The dash can be
# written in many ways and the hours can use a full colon.
_TIME_RANGE = re.compile(
    r"(\d{1,2})[:：](\d{2})\s*[-~～–—至到]\s*(\d{1,2})[:：](\d{2})"
)

# The pattern of one day or of a range of days, such as "周一" or
# "周二至周日".
_DAY = re.compile(
    r"(?:周|星期|礼拜)([一二三四五六日天1-7])"
    r"(?:\s*[-~～–—至到]\s*(?:周|星期|礼拜)?([一二三四五六日天1-7]))?"
)

# The characters that hold nothing between two names of days.
_EMPTY = re.compile(r"^[\s，,、]*$")


def _minutes_of(hour: int, minute: int) -> int:
    """Return the moment of a day in minutes after midnight."""
    return hour * MINUTES_PER_HOUR + minute


def _days_of(matches: List[Any]) -> Set[int]:
    """Return the days that a group of names holds.

    Two names that stand next to each other, such as "周一,周三至周日",
    are one group. A range of days that runs over the end of the week,
    such as "周六至周一", holds the days in between.
    """
    days: Set[int] = set()
    for match in matches:
        first = WEEKDAY_NUMBERS.get(match.group(1))
        if first is None:
            continue
        days.add(first)
        second = match.group(2)
        if not second:
            continue
        last = WEEKDAY_NUMBERS.get(second)
        if last is None:
            continue
        step = 1 if last >= first else -1
        for number in range(first, last + step, step):
            days.add(number)
    return days


def _parts(text: str) -> List[Tuple[Optional[Set[int]], str]]:
    """Split the text into the days that it names and the text of each.

    Every part is the days of one part of the schedule and the text that
    belongs to those days. The days of a part are None when the text
    names no day, so that the part holds for every day of the week.
    """
    matches = list(_DAY.finditer(text))
    if not matches:
        return [(None, text)]

    groups: List[List[Any]] = []
    for match in matches:
        if groups and _EMPTY.match(text[groups[-1][1] : match.start()]):
            # The two names stand next to each other, so they are one
            # group of days.
            groups[-1][1] = match.end()
            groups[-1][2].append(match)
        else:
            groups.append([match.start(), match.end(), [match]])

    parts: List[Tuple[Optional[Set[int]], str]] = []
    head = text[: groups[0][0]]
    if head.strip():
        parts.append((None, head))
    for index, group in enumerate(groups):
        end = groups[index + 1][0] if index + 1 < len(groups) else len(text)
        parts.append((_days_of(group[2]), text[group[1] : end]))
    return parts


def _ranges_of(text: str) -> List[Range]:
    """Return the time ranges of a text, in minutes after midnight."""
    ranges: List[Range] = []
    for match in _TIME_RANGE.finditer(text):
        start_hour, start_minute, end_hour, end_minute = (
            int(part) for part in match.groups()
        )
        if start_hour > 24 or end_hour > 24:
            continue
        if start_minute > 59 or end_minute > 59:
            continue
        ranges.append(
            (_minutes_of(start_hour, start_minute), _minutes_of(end_hour, end_minute))
        )
    return ranges


class _Day:
    """What the text says about one day of a week."""

    def __init__(self) -> None:
        """Start with a day that the text says nothing about."""
        self.ranges: List[Range] = []
        self.closed = False
        self.unclear = False


def _schedule(text: Optional[str]) -> Optional[Dict[int, _Day]]:
    """Return what the text says about every day of a week.

    Return None when the text holds no schedule at all.
    """
    if not text:
        return None

    days: Dict[int, _Day] = {}
    unclear: Set[int] = set()

    for wanted, part in _parts(str(text)):
        # The words that stop the visitors cut the part of the text that
        # holds the hours of the place.
        cut = len(part)
        stopped = False
        for word in STOP_WORDS:
            found = part.find(word)
            if found >= 0:
                cut = min(cut, found)
                stopped = True
        hours = part[:cut]

        closed = any(word in part for word in CLOSED_WORDS)
        ranges = _ranges_of(hours)
        numbers = set(range(7)) if wanted is None else wanted

        for number in numbers:
            day = days.setdefault(number, _Day())
            if closed:
                day.closed = True
            if ranges:
                day.ranges.extend(ranges)
            elif stopped or wanted is not None:
                # The part names days but says nothing that can be read.
                unclear.add(number)

    if not days:
        return None

    # A day is only unclear when nothing else was read about it. The
    # order of the parts of the text must not matter.
    for number in unclear:
        day = days[number]
        if not day.ranges and not day.closed:
            day.unclear = True
    return days


def parse_business_hours(text: Optional[str]) -> List[Range]:
    """Return the time ranges of the text, in minutes after midnight.

    The ranges of every day of the text are returned, without the days
    that they belong to. Use is_open_now for the day of a moment.
    """
    schedule = _schedule(text)
    if not schedule:
        return []

    ranges: List[Range] = []
    for number in range(7):
        for start, end in schedule[number].ranges:
            if (start, end) not in ranges:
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

    Return None when the text does not say. The tool never guesses: a
    place whose hours cannot be read is not reported as closed.

    A text that names the days is the schedule of a week, so a day that
    it does not name is a day that the place is closed.
    """
    schedule = _schedule(text)
    if not schedule:
        return None

    if now is None:
        now = now_in_china()
    moment = now.hour * MINUTES_PER_HOUR + now.minute
    today = now.weekday()

    day = schedule.get(today)
    if day is None:
        # The text names the days of a week, and this one is not one of
        # them, so the place is closed that day.
        if any(entry.ranges for entry in schedule.values()):
            return False
        return None
    if day.closed:
        return False
    if day.unclear:
        return None
    if not day.ranges:
        return None

    for start, end in day.ranges:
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
