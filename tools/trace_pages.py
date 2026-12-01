"""Trace the page routes of the providers and record the replies as fixtures.

The data routes of the providers give the name, the address and the point
of a place. Their pages give much more: the phone number, the opening
hours, the rating, the photos, the reviews, the facilities and the places
next to it.

This script calls those pages once each and writes what comes back into
tests/fixtures. Run it when a provider changes the page.

It is deliberately gentle. It sleeps between the calls, because the pages
belong to the live websites of the providers.

Usage:
    python tools/trace_pages.py
"""

import json
import pathlib
import re
import time
import urllib.parse
from typing import Tuple

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

HERE = pathlib.Path(__file__).resolve().parent
FIXTURES = HERE.parent / "tests" / "fixtures"

# The places that are recorded. Every provider knows its own ids, so one
# place is recorded for every provider.
AMAP_UID = "B000A8VWES"
TENCENT_UID = "15103389097764433256"
BAIDU_UID = "a0e36ae1cb7d825785420e66"

# The names of the query string parameters that hold a key. A reply that
# echoes the request URL carries the key in one of them.
SECRET_PARAMS = (
    "key",
    "ak",
    "sk",
    "sig",
    "signature",
    "secret",
    "token",
    "authorization",
)

# The pattern of such a parameter in a reply.
# A name of a parameter stands behind a letter in a word such as
# "monkey", so it is only masked when no letter stands before it. The
# page of a provider holds the address of the request with an escaped
# "&" in front of it, so a name can stand behind a digit as well.
SECRET_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z])({0})=([^&\"'\s<>]+)".format("|".join(SECRET_PARAMS))
)

# The pattern of such a field in a JSON reply.
SECRET_JSON_PATTERN = re.compile(
    r"(?i)(\"({0})\"\s*:\s*\")([^\"]*)(\")".format("|".join(SECRET_PARAMS))
)

# The mask that is written instead of a key.
MASK = "MASKED-SECRET-KEY"

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})


def quote(text: str) -> str:
    """Return the text, ready to be put in a query string."""
    return urllib.parse.quote(text)


def _mask_param(match: "re.Match[str]") -> str:
    """Return one query string parameter with its value masked."""
    value = match.group(2)
    if value.startswith("MASKED"):
        return match.group(0)
    return "{0}={1}".format(match.group(1), MASK)


def _mask_json_field(match: "re.Match[str]") -> str:
    """Return one JSON field with its value masked."""
    value = match.group(3)
    if value.startswith("MASKED"):
        return match.group(0)
    return "{0}{1}{2}".format(match.group(1), MASK, match.group(4))


def scrub(text: str) -> str:
    """Return the reply without any key.

    A page can echo the request URL, and the URL holds the key. Every key
    value is replaced by a mask, so a recorded fixture can never hold a
    full key.
    """
    if not text:
        return text
    text = SECRET_PATTERN.sub(_mask_param, text)
    return SECRET_JSON_PATTERN.sub(_mask_json_field, text)


def grab(name: str, url: str, referer: str, sleep: float = 2.0) -> Tuple[int, str]:
    """Call one url and save the reply as a fixture.

    The reply is scrubbed before it is written, so the fixture never holds
    a full key.
    """
    time.sleep(sleep)
    try:
        response = SESSION.get(url, headers={"Referer": referer}, timeout=25)
        body = response.text
        code = response.status_code
    except Exception as exc:  # the script must not die on one bad call
        body = "ERROR {0}".format(type(exc).__name__)
        code = 0
    body = scrub(body)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    (FIXTURES / name).write_text(body, encoding="utf-8")
    print(
        "{0:28s} http={1} len={2:7d} {3}".format(
            name, code, len(body), body[:60].replace("\n", " ")
        )
    )
    return code, body


def main() -> None:
    """Call every page route once and record the replies."""
    print("Amap, the page of one place")
    grab(
        "amap_detail.html",
        "https://www.amap.com/ssr/place/{0}".format(quote(AMAP_UID)),
        "https://www.amap.com/",
    )

    print("\nAmap, the search of the page")
    grab(
        "amap_page_search.json",
        "https://www.amap.com/service/poiInfoPlan?keywords={0}&city=110000&dir=0"
        "&pagesize=5&pagenum=1&addr_poi_merge=false".format(quote("\u706b\u9505")),
        "https://www.amap.com/",
    )

    print("\nBaidu, the own request of the page")
    grab(
        "baidu_detail.json",
        "https://api.map.baidu.com/?qt=inf&ie=utf-8&oue=1&from=webmap&uid={0}".format(
            quote(BAIDU_UID)
        ),
        "https://map.baidu.com/",
    )

    print("\nTencent, the page of one place")
    grab(
        "tencent_detail.html",
        "https://map.qq.com/m/detail/poi/poid={0}".format(quote(TENCENT_UID)),
        "https://map.qq.com/",
        sleep=3.0,
    )

    print("\nfixtures:", ", ".join(sorted(p.name for p in FIXTURES.glob("*"))))


if __name__ == "__main__":
    main()
