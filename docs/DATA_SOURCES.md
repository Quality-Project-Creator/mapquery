# Tracked data sources

How each provider's data route was found, what the request looks like, and what came back.
Every sample here was fetched from the live service and saved as a test fixture under
`tests/fixtures/`.

Date of trace: 2026-11-22. All three hosts answered from a plain sandbox with no login.

---

## Why trace at all

The documented WebService APIs all need a key. The front-ends of the three map sites call their
own backends with keys that are shipped inside public JavaScript bundles. Following those calls
gives a working data route with no account and no signup.

This tool therefore has two channels per provider:

- **direct** — the traced front-end route. Default. No key needed.
- **official** — the documented WebService API. Used when the user sets their own key.

---

## Baidu Maps

### How the route was found

`https://map.baidu.com/` calls `https://api.map.baidu.com/?qt=<command>&...`. The `qt` value
selects the operation. No credential is sent.

### Endpoints

| Purpose | Request |
|---|---|
| POI search | `https://api.map.baidu.com/?qt=s&wd={kw}&c={city}&pn=0&rn=10&ie=utf-8&oue=1&from=webmap` |
| Geocode | `https://api.map.baidu.com/?qt=gc&wd={address}&c={city}&ie=utf-8&oue=1&from=webmap` |
| Reverse geocode | `https://api.map.baidu.com/?qt=rgc&location={lat,lng}&c={city}&ie=utf-8&oue=1&from=webmap` |
| Suggest | `https://map.baidu.com/su?wd={kw}&cid=1&type=0&pc_ver=2` |

The city code for a Chinese city is the second half of the value `131` for Beijing.
`qt=gc` returns the city code for an address, which is what makes `qt=s` usable in the first
place.

### Samples

`qt=gc` for 天安门广场 returns the city code and the matched place:

```json
{"result":{"type":35,"qid":"2148480098","qt":"gc","wd":"天安门广场","c":"1","error":0},
 "content":{"cn":"","sc":0,"catalog":"北京市-东城区-天安门广场"}}
```

`su` returns a compact pipe-separated list:

```json
{"q":"天安门","p":false,"t":0,
 "s":["北京市$东城区$$天安门$131$65e1ee036c885190f60e77ff$",
      "北京市$东城区$$天安门广场$131$c9b5fb91d49345bc5d0d0262$"]}
```

### Notes

- `qt=s` is a large reply (about 280 KB) because it carries the full map-side payload. Only the
  `content` array holds the POI list; the rest must be ignored.
- Coordinates in the reply are **BD-09**, in `lat,lng` order.
- The old `v1` WebService endpoints are retired. Do not use them.
- Fixture files: `baidu_search.json`, `baidu_geocode.json`, `baidu_reverse.json`,
  `baidu_suggest.json`.

---

## Amap (Gaode)

### How the route was found

`https://www.amap.com/` loads the JS API from
`https://webapi.amap.com/maps?v=2.0&key={front-end key}` and the page sets:

```js
window._AMapSecurityConfig = { serviceHost: '/_AMapService' }
```

The JS API then calls its backends with two extras:

```
platform=JS&s=rsv3&logversion=2.0&sdkversion=2.0&cetype=unify
```

The `serviceHost` value is the key detail. Calls go to
`https://www.amap.com/_AMapService/v3/<command>` instead of `restapi.amap.com`, and the proxy
adds the security code on the server side. Without that prefix the same request is rejected
with `USERKEY_PLAT_NOMATCH`, because the key belongs to the Web platform, not to WebService.

### Endpoints

| Purpose | Request | Result |
|---|---|---|
| Geocode | `_AMapService/v3/geocode/geo?address={a}&city={c}&{common}` | works |
| Driving route | `_AMapService/v3/direction/driving?origin={lng,lat}&destination={lng,lat}&{common}` | works |
| POI search | `_AMapService/v3/place/text?keywords={k}&city={code}&{common}` | **403** |
| Reverse geocode | `_AMapService/v3/geocode/regeo?location={lng,lat}&{common}` | risk-control reply |

Where `{common}` is `key={front-end key}&platform=JS&s=rsv3&logversion=2.0&sdkversion=2.0&cetype=unify`.

### Samples

Geocode works and returns a normal WebService body:

```json
{"status":"1","info":"OK","infocode":"10000","count":"1",
 "geocodes":[{"formatted_address":"北京市东城区天安门广场","city":"北京市",
              "district":"东城区","adcode":"110101","location":"116.397755,39.908807"}]}
```

Driving route works and returns distance and duration:

```json
{"status":"1","info":"OK","count":"1",
 "route":{"origin":"116.397428,39.908823","destination":"116.39667,39.90864",
          "paths":[{"distance":"1066","duration":"588","strategy":"速度最快"}]}}
```

### Limits found

- `place/*` paths answer **403 Forbidden** through the proxy. POI search is protected harder
  than the other operations. The official channel is required for POI search.
- `geocode/regeo` answers with a risk-control body (`rgv587_flag`) that is not map data.
  The official channel is required for reverse geocoding.
- `restapi.amap.com` rejects the front-end key with `USERKEY_PLAT_NOMATCH`. Adding
  `platform=JS` moves the failure to `INVALID_USER_SCODE`, because the WebService API wants the
  security code as a request parameter and the front-end route only injects it server side.
- Fixture files: `amap_geocode.json`, `amap_driving.json`. `amap_search.json` and
  `amap_reverse.json` hold the rejected replies and exist so the failure paths stay tested.

---

## Tencent Location Service

### How the route was found

`https://map.qq.com/` loads `https://map.qq.com/api/js`, which contains two keys. One is the
JS API key. The other is a WebService key of the shape `XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`, and it
is accepted by `https://apis.map.qq.com/ws/...` for the whole feature set.

### Endpoints

| Purpose | Request | Result |
|---|---|---|
| POI search | `ws/place/v1/suggestion?keyword={k}&region={r}&key={key}` | works, 100 rows |
| Reverse geocode | `ws/geocoder/v1/?location={lat,lng}&get_poi=1&key={key}` | works |
| Geocode | `ws/geocoder/v1/?address={a}&key={key}` | works, often `rate_limited` |
| Driving route | `ws/direction/v1/driving?from={lat,lng}&to={lat,lng}&key={key}` | works, often `rate_limited` |
| POI search (alt) | `ws/place/v1/search?keyword={k}&boundary=region({r},0)&key={key}` | returns an empty set |

### Samples

Suggestion returns full POI rows:

```json
{"status":0,"message":"query ok","count":100,
 "data":[{"id":"15103389097764433256","title":"天安门",
          "address":"北京市东城区东华门街道西长安街","category":"旅游景点:国家级景点",
          "location":{"lat":39.908823,"lng":116.39747}}]}
```

Reverse geocode returns the address plus the administrative division:

```json
{"status":0,"message":"Success",
 "result":{"location":{"lat":39.908823,"lng":116.39747},
           "address":"北京市东城区西长安街",
           "ad_info":{"adcode":"110101","city_code":"156110000",
                      "name":"中国,北京市,北京市,东城区"}}}
```

### Limits found

- The key is shared with the live website, so it is often busy. Under load the API answers
  HTTP 200 with a body of `{"status":120,"message":"此key每秒请求量已达到上限"}`. This is a rate
  limit, not an error and not an empty result. It must be retried with backoff.
- `place/v1/search` answers `status 0` with an empty `data` array for this key. The search
  feature is therefore built on `place/v1/suggestion`, which returns the same POI fields.
- Coordinates are **GCJ-02**, in `lat,lng` order.
- Every reply carries quota headers: `current_qps`, `limit_qps`, `current_pv`, `limit_pv`.
- Fixture files: `tencent_suggest.json`, `tencent_reverse.json`, `tencent_geocode.json`,
  `tencent_search.json`, `tencent_driving.json`.

---

## Coordinate systems at a glance

| Provider | System | Order |
|---|---|---|
| Baidu | BD-09 | `lat,lng` |
| Amap | GCJ-02 | `lng,lat` |
| Tencent | GCJ-02 | `lat,lng` |

`mapquery` converts everything to GCJ-02 in `lng,lat` order inside the tool, and prints
whatever order the provider itself uses at the edges so the raw numbers can be checked.

---

## Reproducing the trace

`tools/trace_sources.py` re-runs every request above and refreshes the fixtures. It sleeps
between calls on purpose: the shared keys belong to live websites, and hammering them would
break the tool for everyone.
