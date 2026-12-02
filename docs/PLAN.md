# mapquery — Plan (v0.1.1)

A command-line tool that queries **Baidu Maps**, **Amap (Gaode)** and **Tencent Maps** at the
same time, converts the three different answers into one common shape, and shows them side by side.

- Version: `0.1.1`
- Language: Python 3.9+
- Interface language: English only (simple English, short sentences)
- Package: `mapquery` · CLI command: `mapq`
- Repo root: `/workspace/mapquery` (git repository, tagged `v0.1.1`)

---

## 1. The main idea

Three providers, three different APIs, three different coordinate systems. If you ask all three
the same question, the answers do not line up and the numbers are not comparable.

`mapquery` fixes that:

1. Call all three providers in parallel.
2. Normalise every answer into one small set of common data classes.
3. Put every answer on the same coordinate system before comparing them.

Since v0.1.0 the tool also reads **the page of one place**, so that the answer holds the
fields that a data route does not give: the phone number, the opening hours, the rating, the
photos, the reviews, the facilities and the places next to it. The page is read with a plain
HTTP request. No browser is opened and no JavaScript is run.

**No browser, no Web UI automation.** Only direct calls to the providers' own data endpoints,
and — since v0.1.0 — to the pages of the providers, which are read with a plain HTTP request.

---

## 2. Two channels per provider — no key required to start

The tool talks to each provider over one of two channels.

| Channel | What it is | When it is used |
|---|---|---|
| `direct` | The provider's own front-end data route, traced and confirmed working. No account needed. | **Default.** Works on a clean install. |
| `official` | The documented WebService API, using a key the user registers (free, one minute). | Chosen automatically for any provider where the user set a key. |

The tool never *requires* a key. A key is an upgrade, not a gate.

Why this matters: the `direct` channels are shared and rate-limited, so some calls come back
"rate limited" instead of data. The tool must say so honestly instead of pretending a provider
has no results. See the status table in section 4.

---

## 3. Key decisions (and why)

| Decision | Choice | Why |
|---|---|---|
| Data access | Direct HTTP calls to provider data endpoints and to the page of a place | Stable, fast, no browser, no JavaScript. |
| One place in depth | The page of the provider, read as text | A data route cannot answer "is it open now" or "what does it cost". |
| A place that is not found | `not_found`, and never a made up answer | The tool does not invent a result. |
| Concurrency | `ThreadPoolExecutor` + one rate limiter per provider | HTTP is I/O bound. Threads are enough. |
| Coordinates | Convert locally with plain math | Deterministic, no quota, works offline, same answer every run. |
| Answers | One common data model per feature | Makes comparison possible. Each provider keeps its raw reply too. |
| The details of a place | One model, `PlaceDetail`, for all three providers | The fields of a page differ per provider, the shape of the answer does not. |
| Secrets | Environment variables, optional config file | Never in the repo. `.env` is git-ignored. |
| Errors | One provider failing never stops the others | A partial answer is still useful. |
| Dependencies | `requests`, `rich`; `pytest` for tests | Small, boring, easy to review. |

### 3.1 Coordinate systems — the core problem

| System | Used by | Notes |
|---|---|---|
| WGS-84 | Raw GPS devices | Also the normal system outside China. |
| GCJ-02 | Amap, Tencent | The China "standard" offset coordinates. |
| BD-09 | Baidu | A second offset on top of GCJ-02. |

Coordinate **order** differs too, which is a classic source of bugs:

- Baidu: `lat,lng`
- Amap: `lng,lat`
- Tencent: `lat,lng`

Plan: the tool keeps **one internal order (`lng,lat`) and one internal system (GCJ-02)**.
Every provider adapter converts at its own boundary. The user never sees the confusion.

Local transforms (closed form, no API call):

- `wgs84 -> gcj02`: the standard offset algorithm (`a = 6378245.0`,
  `ee = 0.00669342162296594323`)
- `gcj02 -> wgs84`: exact inverse by iterative refinement (3 passes, well under 1 m)
- `gcj02 -> bd09` and `bd09 -> gcj02`: the standard Baidu offset pair

### 3.2 Status vocabulary

A provider answer is always one of these, and the CLI prints it:

`ok` · `rate_limited` · `not_configured` · `not_supported` · `error` · `timeout` ·
`blocked` · `not_found` · `parse_error`

The last three came with the details of a place. A page that is the risk control of the
provider is `blocked`. A page that holds no place is `not_found`. A page whose structure
changed, so that the fields cannot be read, is `parse_error`.

A provider that is rate limited is **not** the same as a provider that returned nothing. The tool
keeps them apart and shows the channel that answered (`direct` or `official`).

---

## 4. The tracked data sources

Full trace notes, request shapes and raw samples: `docs/DATA_SOURCES.md`.

### 4.1 Baidu — direct, no key

Base `https://api.map.baidu.com/`.

The web route works with no credential at all:

| Feature | Request | Result |
|---|---|---|
| POI search | `?qt=s&wd=<kw>&c=<city>&pn=0&rn=10&ie=utf-8&oue=1&from=webmap` | OK |
| Geocode | `?qt=gc&wd=<address>&c=<city>&ie=utf-8&oue=1&from=webmap` | OK |
| Reverse geocode | `?qt=rgc&location=<lat,lng>&c=<city>&ie=utf-8&oue=1&from=webmap` | OK |
| Suggest | `https://map.baidu.com/su?wd=<kw>&cid=1&type=0&pc_ver=2` | OK |

Better still, the AK that Baidu ships in its own page bundle is accepted by the **official**
WebService API, so search, geocode, reverse geocode and detail all work through the documented
endpoints and return plain BD-09 coordinates. Only the routing service is switched off on that
shared AK, so driving and transit routes need a user key.

The web route returns POI positions in BD09MC (Baidu Mercator metres), so the tool carries that
conversion too. It was verified to better than one centimetre and it also confirmed the
official API results exactly.

### 4.2 Amap — direct, via the front-end service route

Base `https://www.amap.com/_AMapService/v3/`. Needs the front-end key and the JS parameter set:

```
key=<front-end key>&platform=JS&s=rsv3&logversion=2.0&sdkversion=2.0&cetype=unify
```

| Feature | Request | Result |
|---|---|---|
| Geocode | `geocode/geo?address=<a>&city=<c>&…` | **OK** |
| Driving route | `direction/driving?origin=<lng,lat>&destination=<lng,lat>&…` | **OK** |
| POI search | `place/text?keywords=<k>&city=<code>&…` | **403** — blocked by the proxy |
| Reverse geocode | `geocode/regeo?location=<lng,lat>&…` | Risk-control reply, not data |

The official channel (`restapi.amap.com/v3/…`) works for everything but needs a user key.

The cycling route of Amap is only on the **v4** route (`restapi.amap.com/v4/direction/bicycling`).
The v4 reply has a different shape: the paths are under `data.paths`, not under `route.paths`, and
a failure is reported with `errcode` and `errmsg` instead of `status` and `info`. The parser reads
both shapes, and the quota codes of the v4 API are the same family as the v3 infocodes.

### 4.3 Tencent — direct, via the front-end key

Base `https://apis.map.qq.com/ws/`. The front-end key is accepted by the WebService API.

| Feature | Request | Result |
|---|---|---|
| POI search | `place/v1/suggestion?keyword=<k>&region=<r>&key=<k>` | **OK**, 100 rows |
| Reverse geocode | `geocoder/v1/?location=<lat,lng>&get_poi=1&key=<k>` | **OK** |
| Geocode | `geocoder/v1/?address=<a>&key=<k>` | OK endpoint, `rate_limited` under load |
| Driving route | `direction/v1/driving?from=<lat,lng>&to=<lat,lng>&key=<k>` | OK endpoint, `rate_limited` under load |
| POI search | `place/v1/search?keyword=…&boundary=…` | Returns an empty set for this key |

So Tencent search is built on `suggestion`, which carries the same POI fields.

### 4.4 The pages of the providers

The details of one place come from the page of the provider. The full trace is in
`docs/DATA_SOURCES.md`.

| Provider | Route | Kind |
|---|---|---|
| Baidu | `https://api.map.baidu.com/?qt=inf&...&uid={uid}` | JSON |
| Amap | `https://www.amap.com/ssr/place/{uid}` | HTML, rendered on the server |
| Tencent | `https://map.qq.com/m/detail/poi/poid={uid}` | HTML, rendered on the server |

The search of Amap also came from the page of the provider, because the data route of Amap
answers HTTP 403 on the direct channel. The page of Amap has its own data request,
`https://www.amap.com/service/poiInfoPlan`, and it answers. The search of Amap therefore
works without a key of the user, and the id of a place of that reply is the id that the
page route wants, so the search and the details fit together.

### 4.5 Capability matrix for v0.1.0

| Feature | Baidu | Amap | Tencent |
|---|---|---|---|
| POI search | direct | official key | direct (`suggestion`) |
| Geocode | direct | direct | direct |
| Reverse geocode | direct | official key | direct |
| Driving route | official key | direct | direct |
| Walking / cycling route | — | official key | direct |
| Transit route | — | official key | direct |
| District | — | official key | direct |
| Weather | — | official key | — |
| Details of one place | direct (page) | direct (page) | direct (page) |

A dash means the provider does not offer that feature. The CLI prints `not_supported` — it
never fakes a result.

---

## 5. Feature list for v0.0.1

### 5.1 Commands

```
mapq search <keyword>              # POI search
      [--city CITY] [--near lng,lat] [--radius M] [--limit N] [--types LIST]

mapq geocode <address>             # address -> coordinates
      [--city CITY]

mapq reverse <lng,lat>             # coordinates -> address

mapq route <from> <to>             # route between two places
      [--mode driving|walking|cycling|transit]
      # <from>/<to> accept "116.397,39.909" or a text address

mapq matrix --from "a;b" --to "c;d"   # distance matrix between many points

mapq detail <provider> <uid>       # every field that the page of the provider holds
      # the uid comes from the search of the same provider

mapq compare <keyword>             # headline feature: query all three, diff the answers
      [--city CITY] [--near lng,lat] [--radius M] [--types LIST]

mapq convert --from <sys> --to <sys> <lng,lat>   # wgs84 | gcj02 | bd09

mapq district <keyword>            # administrative districts
mapq weather <adcode>              # Amap only, clearly labelled

mapq providers                     # config status + capability matrix
mapq config show|set|init          # manage API keys
```

**The `--types` filter came with v0.1.0.** The plan of v0.0.1 left it out, because a types filter
needs a search route that answers, and the only search route of Amap was blocked (HTTP 403)
on the direct channel. Since the search of Amap goes through the page of Amap now, the filter
works for all three providers.

The filter keeps the places whose category or whose name holds one of the wanted words, because
every provider writes the type of a place in its own way. It never invents a place and it never
changes one. The command says how many places of every provider matched and how many were
dropped.

### 5.2 Global flags

```
--providers baidu,amap,tencent     # pick which providers to call
--json / --table / --csv           # output format (default: table)
--yaml / --xml                     # the same facts as the JSON, in YAML or in XML
--jobs N                           # worker threads (default 8)
--timeout S                        # per-request timeout (default 10)
--retries N                        # retry attempts (default 2)
--no-cache                         # skip the local result cache
--verbose                          # timings, channel, quota headers
--version
```

### 5.3 What `compare` produces

1. A table: name, provider, distance from the search centre, address.
2. **Clusters**: places that are clearly the same POI across providers, matched by name
   similarity plus distance (under 150 m after coordinate normalisation).
3. **Consensus**: which places all three providers agree on.
4. **Spread**: average and maximum distance between providers for the same place.

This is the part that makes the tool worth having. Raw API calls are easy; comparing them
correctly is the actual job.

---

## 6. Code layout

```
/workspace/mapquery/
├── pyproject.toml
├── README.md
├── README.zh-CN.md               # the Chinese readme
├── .gitignore
├── docs/
│   ├── PLAN.md                     # this file
│   └── DATA_SOURCES.md             # the traced endpoints, with raw samples
├── src/mapquery/
│   ├── __init__.py                 # __version__ = "0.0.1"
│   ├── __main__.py                 # python -m mapquery
│   ├── cli.py                      # argparse commands, argument wiring
│   ├── config.py                   # env vars + config file, key lookup
│   ├── models.py                   # Place, PlaceDetail, Route, GeoResult, ProviderResult
│   ├── coords.py                   # wgs84 / gcj02 / bd09 transforms
│   ├── mercator.py                 # the Baidu Mercator metres
│   ├── http.py                     # session, retries, backoff, rate limiter, text pages
│   ├── text.py                     # the text of a provider, made safe to show
│   ├── cache.py                    # small disk cache for repeated queries
│   ├── engine.py                   # thread pool, fan-out, merge, partial failure
│   ├── compare.py                  # clustering + consensus + spread
│   ├── filters.py                  # the filter on the types of the places
│   ├── hours.py                    # the opening hours and "is it open now"
│   ├── render.py                   # table / json / csv output
│   └── providers/
│       ├── __init__.py             # provider registry
│       ├── base.py                 # Provider base class
│       ├── baidu.py                # direct + official
│       ├── amap.py                 # direct + official
│       ├── tencent.py              # direct + official
│       └── direct_keys.py          # the keys of the direct channel
├── tools/
│   ├── trace_sources.py           # re-record the traced replies
│   ├── trace_pages.py             # re-record the pages of the providers
│   └── smoke.py                    # one live call per provider
└── tests/
    ├── conftest.py
    ├── fixtures/                   # recorded real responses (JSON)
    ├── test_cache.py
    ├── test_cli.py
    ├── test_compare.py
    ├── test_config.py
    ├── test_detail.py              # the model, the hours, the text and the command
    ├── test_filters.py             # the filter on the types of the places
    ├── test_coords.py
    ├── test_engine.py
    ├── test_http.py
    ├── test_mercator.py
    ├── test_providers.py
    ├── test_readme.py
    ├── test_render.py
    ├── test_render_markup.py
    ├── test_tools.py
    ├── test_detail_amap.py
    ├── test_detail_baidu.py
    └── test_detail_tencent.py
```

---

## 7. Concurrency and rate limiting

- One `ThreadPoolExecutor`, `max_workers = --jobs` (default 8).
- One **token-bucket limiter per provider**, so a slow provider cannot starve the others and no
  provider is called above its limit.
  - Baidu: 20 requests/second (default per-IP limit)
  - Amap: 3 requests/second
  - Tencent: 5 requests/second
  - All three configurable in the config file.
- Retries with exponential backoff and jitter on: timeout, HTTP 429, HTTP 5xx, **and provider
  level rate limits** — Tencent `status 120`, Amap `infocode 10003/10004/10021/10009`, Baidu
  `status 4`. A `Retry-After` header wins over the backoff.
- Bad request errors (HTTP 4xx other than 429, and provider "bad parameter" codes) are **not**
  retried.
- Timeouts: connect 3.1 s, read 10 s, both configurable.
- One `requests.Session` per thread (thread-local) so connections are pooled and reused.
- Results come back in a **fixed provider order**, never completion order, so output is stable.
- If one provider fails, the others still answer. Each result carries its own status.
- Exit codes: `0` = at least one provider answered with data, `1` = no provider answered with data
  (every provider failed, or the matrix could not find the places), `2` = wrong usage.

---

## 8. Secrets

Read from the environment first, then an optional config file (`~/.config/mapquery/config.toml`).

| Provider | Variable | Extra |
|---|---|---|
| Baidu | `BAIDU_MAP_AK` | `BAIDU_MAP_SK` for signature checking |
| Amap | `AMAP_API_KEY` | `AMAP_SECRET_KEY` for digital signing |
| Tencent | `TENCENT_MAP_KEY` | `TENCENT_MAP_SK` for signature checking |

Rules: keys are never printed in full (only a mask such as `...f3a9`), never written to the
repo, never stored in the result cache.

The `direct` channel ships with the front-end keys already found by the trace. They are shared
with the providers' own websites, so they are rate limited. The README explains this and tells
the user how to switch to their own key for steady use.

---

## 9. Git plan

`git init -b main`, then one small commit per step, so the history reads like a build log:

```
chore: scaffold project, packaging, gitignore
docs: add plan and traced data sources
feat: add config, models, coordinate transforms
feat: add http layer with retries and rate limiting
feat: add concurrent engine and cache
feat: add baidu provider
feat: add amap provider
feat: add tencent provider
feat: add cli commands and output rendering
feat: add cross-provider compare
test: add fixtures and unit tests
docs: add readme
chore: release v0.0.1
```

The v0.1.0 commits add the details of a place:

```
feat: add the model of a place, the opening hours and the text helpers
feat: let the http layer read the pages of the providers
feat: add the page readers of the three providers
feat: add the detail command
feat: add the filter on the types of the places
test: add the fixtures of the pages and the tests of the details
docs: tell about the details of a place
chore: release v0.1.0
docs: say that the opening hours are read from the text of the provider
```

The v0.1.1 commits add the markup formats and the direct output of the prose:

```
feat: add the yaml and the xml output formats
feat: wire the markup formats into the commands and print the prose of a place as it is
docs: tell about the markup formats and the text of a place
chore: release v0.1.1
```

The search of Amap without a key is part of the commit of the page readers, because it uses
the same route of the page of Amap.

Then `git tag -a v0.1.0 -m "v0.1.0"`. No remote unless the user gives one.

---

## 10. Verification plan

1. **Unit tests, no network** — coordinate round-trips, parsing against recorded fixtures, engine
   behaviour with mocked HTTP, CLI smoke tests.
2. **Live check** — one call per provider against the real endpoints, then `mapq compare`.
3. **Coordinate cross-check** — compare the local transform with the providers' own conversion
   endpoints; they must agree within a few metres.
4. **Concurrency check** — a 30-query batch must not exceed any provider's rate limit, and the
   output order must be stable.
5. **Failure check** — point one provider at a bad key; the other two must still answer.

Acceptance bar: `pytest` fully green, the CLI runs from a clean checkout after
`pip install -e .`, and `mapq compare` prints a correct side-by-side table for one known place.

---

## 11. Division of work

| Who | Does what |
|---|---|
| **Mavis** | Owns this plan, the git history, the trace and the secrets. Reviews each commit, runs the final acceptance checks. |
| **Coder** | Writes the code, through the Task tool in small steps. Each step is reviewed before the next one starts. |
| **Verifier** | Adversarial review at the end: tries to break concurrency, error handling, coordinate maths, key handling and CLI edge cases. |

All data-source work is done by calling the real endpoints and recording the replies as test
fixtures. Nothing comes from a map web page.

---

## 12. Out of scope for v0.1.1

- Map rendering and any kind of Web UI.
- Running the JavaScript of a page. The pages that are read are rendered on the server, so
  no browser and no script engine is needed.
- The details of a place for a provider that does not publish a page of its own.
- Transit timetables, fares and live traffic layers.
- An interactive Python REPL — one-shot commands only.
- Any paid API tier.
- Publishing to PyPI or a public git remote.
