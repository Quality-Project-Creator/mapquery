# mapquery

`mapquery` asks Baidu Maps, Amap and Tencent Maps the same question at the same time.
It turns the three different answers into one common shape and puts them side by side.
Then it tells you where the providers agree and where they do not.

No API key is needed to start.

---

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

After that the command `mapq` is available.

You can also run the tool without installing it:

```bash
PYTHONPATH=src python -m mapquery --version
```

The tool needs Python 3.9 or later. It uses `requests` and `rich`, and nothing else.

---

## Quick start

Three commands and what they really print.

### 1. Search for places

```bash
mapq search 天安门 --city 北京 --limit 3
```

```
baidu: ok (direct, 469 ms) | amap: ok (direct, 579 ms) | tencent: ok (direct, 365 ms)

 provider ┃ name            ┃ address                                  ┃ category              ┃        lng ┃       lat 
━━━━━━━━━━╇━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━
 baidu    │ 天安门          │ 北京市东城区长安街                       │ 旅游景点;文物古迹     │  116.39759 │ 39.908776 
 baidu    │ 天安门广场      │ 北京市东城区东长安街                     │ 旅游景点;文物古迹     │ 116.397799 │ 39.903307 
 baidu    │ 天安门东        │ 地铁1号线八通线                          │ 交通设施;地铁站       │  116.40154 │ 39.907736 
 amap     │ 天安门          │ 长安街北侧                               │ 110202                │ 116.397463 │ 39.909187 
 amap     │ 天安门广场      │ 东长安街                                 │ 110210|110105         │ 116.397755 │ 39.903182 
 amap     │ 天安门(南门)    │ 长安街北侧天安门(天安门东地铁站A西北入口 │ 991400                │ 116.397495 │ 39.907991 
          │                 │ 步行210米)                               │                       │            │           
 tencent  │ 天安门          │ 北京市东城区东华门街道西长安街           │ 旅游景点:国家级景点   │  116.39747 │ 39.908823 
 tencent  │ 天安门广场      │ 北京市东城区东长安街                     │ 旅游景点:风景名胜     │ 116.397827 │  39.90374 
 tencent  │ 天安门广场-国旗 │ 北京市东城区东长安街与广场东侧路交叉口西 │ 旅游景点:其它旅游景点 │  116.39757 │  39.90693 
          │                 │ 南方向174米左右                          │                       │            │           
```

The first line is the status of every provider. It says who answered, on which
channel, and how long it took.

### 2. Compare the answers

```bash
mapq compare 天安门 --city 北京 --limit 5
```

```
baidu: ok (direct, 546 ms) | amap: ok (direct, 493 ms) | tencent: ok (direct, 365 ms)

                                                     Places                                                     
 provider ┃ name             ┃ address                                                 ┃        lng ┃       lat 
━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━
 baidu    │ 天安门           │ 北京市东城区长安街                                      │  116.39759 │ 39.908776 
 baidu    │ 天安门广场       │ 北京市东城区东长安街                                    │ 116.397799 │ 39.903307 
 baidu    │ 天安门东         │ 地铁1号线八通线                                         │  116.40154 │ 39.907736 
 baidu    │ 天安门西         │ 地铁1号线八通线                                         │ 116.391652 │ 39.907463 
 baidu    │ 天安门-城楼      │ 北京市东城区西长安街天安门                              │ 116.397573 │ 39.908744 
 amap     │ 天安门           │ 长安街北侧                                              │ 116.397463 │ 39.909187 
 amap     │ 天安门广场       │ 东长安街                                                │ 116.397755 │ 39.903182 
 amap     │ 天安门(南门)     │ 长安街北侧天安门(天安门东地铁站A西北入口步行210米)      │ 116.397495 │ 39.907991 
 amap     │ 天安门东(地铁站) │ 1号线/八通线                                            │ 116.401216 │  39.90778 
 amap     │ 天安门-城楼      │ 东长安街天安门(天安门东地铁站A西北入口步行290米)        │ 116.397488 │ 39.908717 
 tencent  │ 天安门           │ 北京市东城区东华门街道西长安街                          │  116.39747 │ 39.908823 
 tencent  │ 天安门广场       │ 北京市东城区东长安街                                    │ 116.397827 │  39.90374 
 tencent  │ 天安门广场-国旗  │ 北京市东城区东长安街与广场东侧路交叉口西南方向174米左右 │  116.39757 │  39.90693 
 tencent  │ 天安门东[地铁站] │ 地铁1号线八通线                                         │ 116.401273 │ 39.907773 
 tencent  │ 天安门城楼       │ 北京市东城区东长安街天安门广场北侧                      │ 116.397513 │ 39.908739 

                                           Clusters                                            
 id ┃ name            ┃ providers            ┃ members ┃        lng ┃       lat ┃ spread_max_m 
━━━━╇━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━
  1 │ 天安门          │ amap, baidu, tencent │       7 │ 116.397513 │ 39.908711 │        133.0 
  2 │ 天安门广场      │ amap, baidu, tencent │       3 │ 116.397794 │  39.90341 │         62.4 
  3 │ 天安门东        │ amap, baidu, tencent │       3 │ 116.401343 │ 39.907763 │         28.1 
  4 │ 天安门西        │ baidu                │       1 │ 116.391652 │ 39.907463 │          0.0 
  5 │ 天安门广场-国旗 │ tencent              │       1 │  116.39757 │  39.90693 │          0.0 

                       Consensus                       
 id ┃ name       ┃ providers            ┃ spread_max_m 
━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━
  1 │ 天安门     │ amap, baidu, tencent │        133.0 
  2 │ 天安门广场 │ amap, baidu, tencent │         62.4 
  3 │ 天安门东   │ amap, baidu, tencent │         28.1 

Spread: 3 clusters with more than one place, max 133.0 m, mean 74.5 m
```

### 3. Change a point from one coordinate system to another

```bash
mapq convert --from bd09 --to gcj02 116.403963,39.915119
```

```
 from_system ┃ to_system ┃         lng ┃        lat
━━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━━━━━
 bd09        │ gcj02     │ 116.3975904 │ 39.9087759
```

---

## The three providers

| Name | Provider | Home |
|---|---|---|
| `baidu` | Baidu Maps | https://map.baidu.com |
| `amap` | Amap (Gaode) | https://www.amap.com |
| `tencent` | Tencent Maps | https://map.qq.com |

Every provider has two channels.

### The direct channel

The direct channel is the default. It needs no account and no key.
It uses the data routes that the providers' own websites call.
Those routes carry keys that are shipped inside the public page bundles of
the providers.

Those keys are shared with millions of other people. That has two results:

- The routes are fast and free, and they work right after the install.
- The routes are rate limited. A busy minute gives you `rate_limited`, not
  data. The tool says so, it does not pretend the answer was empty.

The direct channel of Baidu uses the official WebService API with the AK
from Baidu's own page bundle. The web route of `map.baidu.com` is the
fallback for it. The direct channel of Tencent uses the WebService API of
`apis.map.qq.com` with the front-end key. The direct channel of Amap uses
the service route of `www.amap.com`.

The details of one place come from the page of the provider itself. The
page of Amap and the page of Tencent are rendered on the server, so the
fields are in the HTML. Baidu sends its own request for the details, and
that request is used. No browser is opened and no JavaScript is run.

### The official channel

The official channel is the documented WebService API of the provider.
It needs a key of your own. You get one for free from the website of the
provider, in about a minute.

Put the key in the environment and that provider switches to the official
channel. The official channel has a better quota, it is not shared with
anybody, and it can do more:

| Provider | Environment variable | Extra |
|---|---|---|
| Baidu | `BAIDU_MAP_AK` | `BAIDU_MAP_SK` |
| Amap | `AMAP_API_KEY` | `AMAP_SECRET_KEY` |
| Tencent | `TENCENT_MAP_KEY` | `TENCENT_MAP_SK` |

```bash
export AMAP_API_KEY="your key here"
mapq providers
```

The `providers` command shows the channel of every provider and what it
can do. A key is never printed in full. You only ever see the last four
characters, such as `...f3a9`.

You can also keep the keys in a file:

```bash
mapq config init          # writes ~/.config/mapquery/config.toml
mapq config set amap key "your key here"
mapq config show          # shows the settings, the keys are masked
```

A new config file starts with the settings of the tool:

```toml
timeout = 10
connect_timeout = 3.1
retries = 2
jobs = 8
```

The connect timeout is the time that the tool waits for the connection,
the timeout is the time that it waits for the answer.

The environment always wins over the file.

The file is written with the rights of your user only, because it holds
the keys. A file that cannot be parsed is never used and never
overwritten: the tool names the file, says that it is ignored and keeps
working with the environment.

---

## The commands

### `mapq search <keyword>`

Search for places.

```bash
mapq search 天安门 --city 北京 --limit 3
```

Options: `--city`, `--near lng,lat`, `--radius M`, `--limit N`, `--types LIST`.

With `--near` the tool also shows the distance from that point. A nearby
search is not possible on the direct channel of Baidu, of Amap and of
Tencent, so those three report `not_supported` and the other providers
still answer. With a key of your own, Amap can do it.

With `--types` the tool keeps only the places that are of one of the
wanted types, such as `--types 景点,博物馆`. The
[next section](#the-type-filter) explains how the filter decides.

A search without a keyword, a geocode without an address, an empty
`--city` and an empty `--providers` are usage mistakes. The tool stops
with the exit code 2 and says what is wrong, before it calls a provider.

### `mapq geocode <address>`

Turn an address into a point.

```bash
mapq geocode 天安门广场 --city 北京
```

```
baidu: ok (direct, 207 ms) | amap: ok (direct, 193 ms) | tencent: rate_limited (the rate limit was hit)

 provider ┃ address                ┃        lng ┃        lat ┃ level
━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━
 baidu    │ -                      │   116.3978 │ 39.903307 │ 旅游景点
 amap     │ 北京市东城区天安门广场 │ 116.397755 │ 39.903182 │ 兴趣点
```

### `mapq reverse <lng,lat>`

Turn a point into an address. The point is written as `lng,lat`.

```bash
mapq reverse 116.3975904,39.9087759
```

```
baidu: ok (direct, 123 ms) | amap: not_configured (no AMAP_API_KEY) | tencent: ok (direct, 153 ms)

 provider ┃ address                            ┃        lng ┃       lat ┃ level
━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━
 baidu    │ 北京市东城区东华门街道中华路甲10号 │ 116.397591 │ 39.908776 │ 东城区
 tencent  │ 北京市东城区西长安街               │  116.39759 │ 39.908776 │ -
```

A point that is not `lng,lat` is a usage mistake. The tool stops with the
exit code 2 and says what the format should be.

### `mapq route <from> <to>`

Find a route between two places. Each end is either `lng,lat` or a text
address. An address is geocoded first, with the same provider.

```bash
mapq route 天安门 116.39667,39.90864 --mode driving
```

```
baidu: not_supported (the channel cannot do this) | amap: ok (direct, 381 ms) | tencent: rate_limited (Tencent Maps could not find the start point: the provider rate limit was hit for https://apis.map.qq.com/ws/geocoder/v1/)

 provider ┃ mode    ┃ distance_m ┃ distance_km ┃ duration_min
━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━
 amap     │ driving │     1026.0 │       1.026 │          9.1

Steps:
  amap (driving):
    1. 向北行驶396米左转 (396 m)
    2. 沿东华门路向西行驶101米左转 (101 m)
    3. 向南行驶157米向左前方行驶 (157 m)
    4. 向东南行驶7米靠左 (7 m)
    5. 向东南行驶21米向右前方行驶 (21 m)
```

Modes: `driving`, `walking`, `cycling`, `transit`. Every provider has its
own name for a mode, so `cycling` becomes `bicycling` for Amap and for
Tencent. A provider that cannot do the mode says so.

The route of Baidu needs a key of your own. The routing service is switched
off on the shared AK, so the direct channel of Baidu reports `not_supported`.
Baidu has no walking, cycling or transit route at all, so it reports
`not_supported` for those modes on every channel.

### `mapq matrix --from "a;b" --to "c;d"`

Straight line distances between many points. The points are `lng,lat` or
addresses. The distances are computed on your own machine.

```bash
mapq matrix --from "116.397428,39.908823;天安门" --to "116.39667,39.90864;天安门广场"
```

```
baidu: ok (direct, 11 ms) | amap: ok (direct, 9 ms) | tencent: ok (direct, 3604 ms)

  Straight line distance in metres. This is not a road
                       distance.
 from                 ┃ 116.39667,39.90864 ┃ 天安门广场
━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━
 116.397428,39.908823 │               67.8 │      614.2
 天安门               │               79.9 │      608.4
```

These are straight line distances. They are not road distances and they are
not walking distances.

An address in the matrix is geocoded with a provider that really answers.
The providers are tried in turn, so a rate limited provider does not stop
the others. The status line shows every provider that was asked, with its
own status. When no provider can find a place, the command says so and
stops with the exit code 1. That is the same exit code as "every provider
failed": it means that no provider answered with data.

### `mapq compare <keyword>`

The headline feature. It asks every provider, groups the answers that are
the same place, and measures the distance between the providers. The
[next section](#the-compare-feature) explains the numbers.

```bash
mapq compare 天安门 --city 北京 --limit 5
```

Options: `--city`, `--near lng,lat`, `--radius M`, `--limit N`, `--types LIST`.

The `--types` filter works here too. The places that it drops are not
compared, so the clusters hold only the wanted types.

### `mapq detail <provider> <uid>`

Show every field that the page of the provider holds for one place.

```bash
mapq detail baidu a0e36ae1cb7d825785420e66
```

```
baidu: ok (direct, 213 ms)

                                                    Details                                                     
 provider ┃ name                     ┃ address          ┃ phone                        ┃        lng ┃       lat 
━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━
 baidu    │ 海底捞火锅(北京合生汇店) │ 西大望路合生汇B2 │ (010)85550662; (010)85550663 │ 116.482244 │ 39.894129 

                                                        Extra                                                        
 provider ┃ category    ┃ business_hours ┃ open_now ┃ rating ┃ rating_count ┃ avg_cost ┃ images_count ┃ review_count 
━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━
 baidu    │ 美食;中餐厅 │ 10:00-07:00    │ yes      │    5.0 │           12 │    140.4 │            4 │            1 

Missing: announcement, transit, description
```

The place is found by its own id, so the id has to come from the same
provider. `mapq search` gives the id of every place that it finds.

A uid belongs to one provider, so the provider is named on the command
line. A uid of Amap is not a uid of Tencent.

The details always come from the page of the provider, so the channel of
the answer is always `direct`. A key of your own is not needed, and it
does not change the route.

The fields that the page did not hold are named under the table, so you
know what the provider did not say. The JSON output holds every field,
including the photos, the reviews and the places next to it.

A text that the provider wrote in prose is printed as it is, under the
tables. The opening hours of a museum are one line there, and not a cell
of the table that breaks it into pieces that cannot be read:

```
Text:
  business_hours: 周一,周三至周日 09:00-17:00；周二 全天关闭
  description: 首都博物馆。地址：复兴门外大街16号。电话：010-63370491。营业时间：周一,周三至周日 09:00-17:00；周二 全天关闭
```

### `mapq convert --from <system> --to <system> <lng,lat>`

Change a point from one coordinate system to another. This one is local,
so it always works and it never needs a network.

```bash
mapq convert --from bd09 --to gcj02 116.403963,39.915119
```

Systems: `wgs84`, `gcj02`, `bd09`.

### `mapq district <keyword>`

Show the administrative districts of a place.

```bash
mapq district 北京
```

### `mapq weather <adcode>`

Show the weather of an area code. Only Amap can do this.

```bash
mapq weather 110101
```

The weather is always Amap. If you use `--providers`, Amap must be in the
list. Otherwise the command stops with the exit code 2 and says that the
selected providers cannot do the weather.

If Amap is not configured the tool says so and stops. It does not fail
the other work.

### `mapq providers`

Show the providers, the channel that will be used, the key status and the
capability matrix.

```bash
mapq providers
```

```
                                                   Providers                                                    
 provider ┃ name         ┃ channel ┃ key     ┃ search ┃ geocode ┃ reverse ┃ route ┃ district ┃ weather ┃ detail 
━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━╇━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━
 baidu    │ Baidu Maps   │ direct  │ not set │ yes    │ yes     │ yes     │ no    │ no       │ no      │ yes    
 amap     │ Amap (Gaode) │ direct  │ not set │ yes    │ yes     │ no      │ yes   │ no       │ no      │ yes    
 tencent  │ Tencent Maps │ direct  │ not set │ yes    │ yes     │ yes     │ yes   │ yes      │ no      │ yes    
```

### `mapq config show|set|init`

Look at the settings and manage the keys. See
[the channels](#the-direct-channel).

---

## Output formats

Every command that talks to the providers prints one status line:

```
baidu: ok (direct, 142 ms) | amap: not_configured (no AMAP_API_KEY)
```

The line is always there, so you always know who answered.

An answer that came from the local cache says so:

```
tencent: ok (direct, cached, 3 ms)
```

The cache lives in `~/.cache/mapquery`. Put it somewhere else with the
environment variable `MAPQUERY_CACHE_DIR`, or turn it off with `--no-cache`.

| Format | Flag | Where it goes |
|---|---|---|
| Table | `--table` (the default) | The status line and the table go to the standard output. |
| JSON | `--json` | The status of every provider is under the `providers` key. |
| CSV | `--csv` | The rows go to the standard output. The status line goes to the error output, so the file stays clean. |
| YAML | `--yaml` | The same facts as the JSON, in YAML. The status line goes to the error output. |
| XML | `--xml` | The same facts as the JSON, in XML. The status line goes to the error output. |

The table is the default, and it stays the default. The table is for a
human who reads the answer in a terminal. The other four formats are for
a file that another program reads.

A value that a provider wrote in prose, such as the opening hours of a
museum, stays one value in every format. The YAML and the XML formats
quote it, so a value that holds a colon, a dash or a line break never
becomes two values.

```bash
mapq search 天安门 --city 北京 --json
mapq search 天安门 --city 北京 --csv > places.csv
```

The JSON output holds the facts of every call: the status, the channel, the
time, the number of attempts, the flag `cached` and the quota headers of
the answer.

The CSV output of the compare command holds the places first, then the
clusters, then the consensus. A row with `[places]`, `[clusters]` or
`[consensus]` in the first column marks the section that comes after it.
The cluster rows use the same columns as the place rows: the provider
column holds the providers of the cluster, the point columns hold the
centre of the cluster, and the two extra columns hold the number of places
and the largest distance.

The global options work before the command and after it:

```bash
mapq --json search 天安门
mapq search 天安门 --json
```

Only one format can be used. `--json` together with `--csv` stops the
command with the exit code 2. The same goes for `--yaml` and `--xml`.

Other global options:

| Option | Meaning |
|---|---|
| `--providers baidu,amap` | Call only these providers. An empty list is a usage mistake. |
| `--jobs N` | How many providers are called at the same time. The default is 8. |
| `--timeout S` | The read timeout of one request in seconds. The default is 10. |
| `--retries N` | How many times a failed request is tried again. The default is 2. |
| `--no-cache` | Do not use the local cache. |
| `--verbose` | Print more about what happens. |
| `--version` | Print the version. |

The verbose mode adds one line for every provider under the status line.
It holds the channel, the time, the number of attempts, the place the
answer came from and the quota headers, when there are any:

```
baidu: channel direct, 142 ms, 1 attempt(s), from the network
tencent: channel direct, 90 ms, 3 attempt(s), from the network, quota current_qps=3, limit_qps=500
```

### Exit codes

| Code | Meaning |
|---|---|
| 0 | At least one provider answered with data, or the matrix could be computed. |
| 1 | No provider answered with data: every provider failed, or the matrix could not find the places. |
| 2 | The command was used in the wrong way, such as a bad point or an empty keyword. |

---

## Coordinate systems

The three providers use two coordinate systems and two different orders:

| Provider | System | Order |
|---|---|---|
| Baidu | BD-09 | `lat,lng` |
| Amap | GCJ-02 | `lng,lat` |
| Tencent | GCJ-02 | `lat,lng` |

BD-09 is a second offset on top of GCJ-02. The two together move a point
by a few hundred metres, which is more than enough to break a comparison.

The tool keeps one order and one system inside: the order is `lng,lat` and
the system is GCJ-02. Every provider converts at its own border, so you
never see the mess.

One more thing about Baidu. The web route of Baidu does not give a plain
latitude and longitude for a place. It gives Baidu Mercator metres. The
tool carries the conversion for it, in `src/mapquery/mercator.py`, and the
numbers agree with the official API to the centimetre.

---

## The compare feature

`mapq compare` is the reason this tool exists. Three APIs answer the same
question in three different ways. The raw answers are easy to get. The
hard part is to say whether they mean the same place.

The tool does this in four steps.

**1. Normalise the names.** Every name is put in the normal form of
Unicode, the spaces are taken away and the letters are made small. So
`"Tiananmen  Square"` and `"tiananmen square"` are the same name.

The name matcher works inside one script. It cannot bridge two scripts:
`"Tiananmen Square"` and `"天安门广场"` have a name ratio of 0.000, so
they are never matched by name. A Latin query against Chinese names is
matched by position and by the 25 metre rule, and the position based
rule is what carries it.

**2. Match the places.** Two places of different providers are the same
place when both of these are true:

- they are less than 150 metres apart, and
- the names look alike, with a similarity of 0.55 or more.

Two places that are less than 25 metres apart are the same place, even when
the names are different. That is the same building. This rule holds for
any two places, no matter which provider they came from, so two places of
one provider that are 25 metres apart are the same place too.

**3. Build the clusters.** The matched places are grouped. A cluster holds
the places that are all the same place. A cluster can hold several places
of one provider, because a provider can answer with the same place twice.

**4. Measure the spread.** Every cluster gets a centre, which is the mean
of the places in it, and two numbers:

- `spread_max_m`: the largest distance between two places of the cluster.
  This is the worst case.
- `spread_mean_m`: the mean distance between the places of the cluster.
  This is the usual case.

A cluster is a chain of matches, so the spread of a cluster can be bigger
than the distance that was used to match. The `spread_max_m` column is the
number to look at.

### What the output means

| Name | Meaning |
|---|---|
| Places | The rows that the providers returned. |
| Clusters | The groups of places that are the same place. |
| Consensus | The clusters that hold every provider that answered. |
| Spread | The summary over all the clusters with more than one place: the count, the largest spread and the mean spread. |
| Skipped | The providers that did not answer, and why. |

The consensus is only judged against the providers that really answered.
If Amap cannot search, the consensus is about Baidu and Tencent only. The
tool tells you that Amap was skipped, and why.

A spread of a few metres is normal. Baidu and Tencent are both in GCJ-02,
so they should be close. A spread of 50 metres means that the two
providers point at slightly different things, such as the gate and the
square.

---

## The type filter

Every provider uses its own words for the type of a place. Baidu calls a
museum "旅游景点;博物馆", Tencent calls it "文化场馆:博物馆" and Amap
gives the code of the type, such as "140100", on the direct channel. A
filter that asked every provider for a type in its own way would ask
three different questions, and the answers could not be compared.

So the filter works on the words that the provider itself gave:

- a place is kept when one of the wanted words is in its category,
- or when one of the wanted words is in its name.

```bash
mapq search 博物馆 --city 北京 --types 博物馆 --limit 5
```

```
Types: 博物馆
  baidu: 5 of 10 places match, 5 dropped
  amap: 2 of 10 places match, 8 dropped
  tencent: 2 of 10 places match, 8 dropped
```

The filter never invents a place and it never changes a place. A place
that the provider gave without a category and without a name is dropped,
because there is nothing to match it on, and the count of those is in the
report.

Amap gives the code of the type on the direct channel, so the filter
matches the name of the place there. With a key of your own, Amap gives
the words of the type, and the category matches as well.

A run that had a filter and that kept no place at all gives the exit
code 1, the same code as a run where every provider failed. The status
line tells the two apart.

---

## The details of a place

A data route gives the name of a place, its address and its point. That
is enough to compare the providers, and it is not enough to answer the
question that a person asks about a place: is it open now, what does it
cost, what is the phone number, what do the reviews say.

So the tool reads the page of the provider for one place. The page of
Amap and the page of Tencent are rendered on the server, so the fields
are in the HTML. Baidu sends its own request for the details, and that
request is used. No browser is opened and no JavaScript is run.

| Field | What it is |
|---|---|
| `name` | The name of the place. |
| `address` | The address as the provider writes it. |
| `phone` | The phone numbers. A place can have more than one. |
| `lng`, `lat` | The point in GCJ-02, the system that the tool keeps. |
| `raw_lng`, `raw_lat` | The point in the system of the provider. |
| `coord_system` | The system of that point, such as `gcj02` or `bd09`. |
| `category`, `category_tags` | What kind of place it is. |
| `business_hours` | The opening hours, as the provider writes them. |
| `open_now` | Whether the place is open right now, in the time of China. |
| `rating` | The rating of the place. |
| `rating_count` | How many reviews there are. |
| `avg_cost` | The average cost of one visit. |
| `images` | The addresses of the photos of the place. |
| `review_summary` | A short text about the reviews. |
| `review_samples` | A few reviews of the place. |
| `announcement` | The notice of the place. |
| `facilities` | What the place has, such as a parking or a charging point. |
| `nearby` | The places next to it. |
| `transit` | How to get there by bus or by metro. |
| `description` | The text about the place. |
| `missing_fields` | The fields that the page did not hold. |

The three providers do not publish the same fields. Baidu holds the most
of them, Amap holds the opening hours and the photos, and Tencent holds
the reviews and the description. A field that a provider does not publish
is `null`, and it is named in `missing_fields`. The tool does not fill a
field with a guess.

### The opening hours

The opening hours are a text, such as "10:00-22:00" or
"周一至周五 07:00-18:00；周六至周日 09:00-20:00". The tool reads the days
that the text names and the time ranges of each of those days, and it
compares them with the time in China. So `open_now` says whether the
place is open right now, and a museum that is closed on Mondays is
closed today.

A text that names the days is the schedule of a week, so a day that it
does not name is a day that the place is closed.

A text can hold a period as well, such as
"01/01-11/14 周二至周日 09:00-16:30开放". Such a part only counts inside
that period. The year of the period is the year of the moment.

The hours of a holiday, such as "劳动节 10:00-20:00开放", do not hold
for an ordinary day. The tool has no holiday calendar, so it does not
use them.

A place whose hours cannot be read gets `null` for `open_now`, never
`false`. The tool does not call a place closed when it does not know.

The tool reads the times that are in the text, and it does not keep a
calendar. A holiday is not known, so a place that opens on a holiday is
read as closed that day. The text of the provider is the only source.

---

## Limits and honesty

This is what works without a key of your own, on the direct channel:

| Feature | Baidu | Amap | Tencent |
|---|---|---|---|
| POI search | yes | yes | yes |
| Geocode | yes | yes | yes |
| Reverse geocode | yes | needs `AMAP_API_KEY` | yes |
| Driving route | needs `BAIDU_MAP_AK` | yes | yes |
| Walking route | no | needs `AMAP_API_KEY` | yes |
| Cycling route | no | needs `AMAP_API_KEY` | yes |
| Transit route | no | needs `AMAP_API_KEY` | yes |
| District | no | needs `AMAP_API_KEY` | yes |
| Weather | no | needs `AMAP_API_KEY` | no |
| Details of one place | yes | yes | yes |

"Needs a key" means that the feature is only there on the official
channel, so you have to set the key of that provider. A "no" means that
the provider does not have that feature at all. Baidu only has driving
routes in this tool.

The details of one place are read from the page of the provider, so they
work on the direct channel and need no key. The search of Amap is read
from the page of Amap as well, because the data route of Amap answers
HTTP 403 on the direct channel.

The cycling route of Amap is on the v4 route of the official channel, and
the cycling route of Tencent is on `direction/v1/bicycling`. The name of
the mode is `bicycling` for both of them.

A few more honest notes:

- A provider that is rate limited is reported as `rate_limited`. That is
  not the same as a provider with no results. The tool never turns a
  rate limit into an empty answer.
- A provider that cannot do a feature is reported as `not_supported`.
  A provider that could do it but has no key is reported as
  `not_configured`.
- The shared keys of the direct channel belong to the live websites of the
  providers. They are busy. If a command answers `rate_limited`, wait a
  moment and try again, or set a key of your own.
- The tool only calls the data routes and the pages of the providers. It
  never opens a browser and it never runs the JavaScript of a page. The
  pages that are read are rendered on the server.
- The messages of the providers are not shown in the interface, because
  they can be in Chinese. The tool says what happened in English.

---

## Development

Run the tests:

```bash
pip install -e ".[dev]"
python -m pytest tests/ -q
```

Every test is offline. The tests read the recorded answers in
`tests/fixtures/`, so they never touch the network.

Run the smoke script to check the live providers:

```bash
python tools/smoke.py
```

The script calls every provider once and prints one status line for each
of them. It sleeps between the calls on purpose, because the shared keys
belong to live websites.

---

## Project layout

```
mapquery/
├── pyproject.toml
├── README.md
├── README.zh-CN.md                # the Chinese readme
├── docs/
│   ├── PLAN.md                     # the plan of the version
│   └── DATA_SOURCES.md             # the traced routes, with raw samples
├── src/mapquery/
│   ├── __init__.py                 # the version
│   ├── __main__.py                 # python -m mapquery
│   ├── cli.py                      # the commands and the options
│   ├── config.py                   # the keys, from the environment and the file
│   ├── models.py                   # Place, PlaceDetail, Route, GeoResult, ProviderResult
│   ├── coords.py                   # wgs84, gcj02 and bd09
│   ├── mercator.py                 # the Baidu Mercator metres
│   ├── http.py                     # the session, the retries and the rate limits
│   ├── cache.py                    # the small disk cache
│   ├── engine.py                   # the thread pool and the fan out
│   ├── compare.py                  # the clusters, the consensus and the spread
│   ├── filters.py                  # the filter on the types of the places
│   ├── hours.py                    # the opening hours and "is it open now"
│   ├── text.py                     # the text of a provider, made safe to show
│   ├── render.py                   # the table, the JSON and the CSV
│   └── providers/
│       ├── __init__.py             # the registry
│       ├── base.py                 # the interface of every provider
│       ├── baidu.py                # both channels of Baidu
│       ├── amap.py                 # both channels of Amap
│       ├── tencent.py              # both channels of Tencent
│       └── direct_keys.py          # the keys of the direct channel
├── tools/
│   ├── trace_sources.py           # re-record the traced replies
│   ├── trace_pages.py             # re-record the pages of the providers
│   ├── smoke.py                   # one live call per provider
│   └── check_readmes.py           # check that the two readmes agree
└── tests/
    ├── conftest.py
    ├── fixtures/                   # the recorded real answers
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
    ├── test_render_markup.py         # the yaml and the xml formats
    ├── test_tools.py
    ├── test_detail_amap.py
    ├── test_detail_baidu.py
    └── test_detail_tencent.py
```

---

## License

MIT.
