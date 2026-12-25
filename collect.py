"""
서울 실시간 도시데이터 혼잡도 수집기
- 10분마다 GitHub Actions가 실행
- 인구(혼잡도·12시간 예측): 매 실행마다 수집  -> data/ppltn/YYYY-MM-DD.csv
- 날씨·도로·행사: 30분마다 수집               -> data/city/YYYY-MM-DD.csv
- 원본 JSON: 3시간마다 압축 보관               -> data/raw/YYYY-MM-DD/HHMM_장소.json.gz
- 실패 기록                                     -> data/errors.csv
"""
import csv
import datetime as dt
import gzip
import json
import os
import time
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

# ------------------------------------------------------------------
# 설정
# ------------------------------------------------------------------
# GitHub Secrets(SEOUL_API_KEY)가 있으면 그걸 쓰고, 없으면 아래 값을 씀
API_KEY = os.environ.get("SEOUL_API_KEY") or "여기에_인증키_붙여넣기"

# 서울시 121장소 목록의 장소명과 글자 하나까지 똑같아야 함 (가운뎃점 · 포함)
PLACES = [
    "강남 MICE 관광특구",        # 코엑스
    "잠실롯데타워·석촌호수",      # 롯데월드몰
    "여의도",                    # 더현대 서울
    "고속터미널역",              # 신세계 강남
    "용산역",                    # 아이파크몰
    "영등포 타임스퀘어",          # 타임스퀘어
]

CITY_EVERY_MIN = 30     # 날씨·도로 수집 간격(분)
RAW_EVERY_HOUR = 3      # 원본 JSON 보관 간격(시간)

BASE = "http://openapi.seoul.go.kr:8088"
KST = ZoneInfo("Asia/Seoul")
DATA = Path("data")

PPLTN_FIELDS = [
    "collected_at", "data_time", "area_nm", "area_cd",
    "congest_lvl", "ppltn_min", "ppltn_max",
    "resnt_rate", "non_resnt_rate", "male_rate", "female_rate",
    "rate_0", "rate_10", "rate_20", "rate_30", "rate_40", "rate_50", "rate_60", "rate_70",
    "replace_yn", "fcst_yn", "fcst_json",
]
CITY_FIELDS = [
    "collected_at", "area_nm",
    "weather_time", "temp", "humidity", "wind_spd", "precipitation", "precpt_type",
    "pcp_msg", "pm10", "pm25",
    "road_time", "road_idx", "road_spd",
    "event_count", "event_names",
]


# ------------------------------------------------------------------
# 도우미
# ------------------------------------------------------------------
def fetch(service, place):
    """API 호출. 실패하면 3번까지 재시도."""
    url = f"{BASE}/{API_KEY}/json/{service}/1/5/{quote(place)}"
    last_err = None
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"요청 실패: {last_err}")


def find(obj, key):
    """중첩된 JSON 안에서 key를 가진 첫 번째 dict를 찾음 (응답 구조가 바뀌어도 버티도록)."""
    if isinstance(obj, dict):
        if key in obj:
            return obj
        for v in obj.values():
            hit = find(v, key)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = find(v, key)
            if hit is not None:
                return hit
    return None


def check_result(js):
    """API가 오류 코드를 돌려줬는지 확인. 정상(INFO-000)이 아니면 예외."""
    for code_key, msg_key in (("RESULT.CODE", "RESULT.MESSAGE"), ("CODE", "MESSAGE")):
        hit = find(js, code_key)
        if hit is not None:
            code = str(hit.get(code_key, ""))
            if code and code != "INFO-000":
                raise RuntimeError(f"{code} {hit.get(msg_key, '')}")
            return


def read_keys(path, key_fields):
    if not path.exists():
        return set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {tuple(row[k] for k in key_fields) for row in csv.DictReader(f)}


def append_row(path, fields, row, key_fields):
    """같은 키(장소+데이터 기준 시각)가 이미 있으면 저장하지 않음."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if tuple(str(row[k]) for k in key_fields) in read_keys(path, key_fields):
        return False
    new_file = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new_file:
            w.writeheader()
        w.writerow(row)
    return True


def log_error(now, service, place, msg):
    path = DATA / "errors.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists()
    with path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["collected_at", "service", "place", "message"])
        w.writerow([now.isoformat(timespec="seconds"), service, place, msg])
    print(f"[오류] {service} {place}: {msg}")


# ------------------------------------------------------------------
# 수집
# ------------------------------------------------------------------
def collect_ppltn(now, place):
    js = fetch("citydata_ppltn", place)
    check_result(js)
    p = find(js, "AREA_CONGEST_LVL")
    if p is None:
        raise RuntimeError("응답에 혼잡도(AREA_CONGEST_LVL)가 없음")
    row = {
        "collected_at": now.isoformat(timespec="seconds"),
        "data_time": p.get("PPLTN_TIME", ""),
        "area_nm": place,
        "area_cd": p.get("AREA_CD", ""),
        "congest_lvl": p.get("AREA_CONGEST_LVL", ""),
        "ppltn_min": p.get("AREA_PPLTN_MIN", ""),
        "ppltn_max": p.get("AREA_PPLTN_MAX", ""),
        "resnt_rate": p.get("RESNT_PPLTN_RATE", ""),          # 거주자 비율
        "non_resnt_rate": p.get("NON_RESNT_PPLTN_RATE", ""),  # 비거주자(방문객) 비율
        "male_rate": p.get("MALE_PPLTN_RATE", ""),
        "female_rate": p.get("FEMALE_PPLTN_RATE", ""),
        **{f"rate_{a}": p.get(f"PPLTN_RATE_{a}", "") for a in (0, 10, 20, 30, 40, 50, 60, 70)},
        "replace_yn": p.get("REPLACE_YN", ""),                # 대체 데이터 여부
        "fcst_yn": p.get("FCST_YN", ""),
        "fcst_json": json.dumps(p.get("FCST_PPLTN", []), ensure_ascii=False),
    }
    path = DATA / "ppltn" / f"{now:%Y-%m-%d}.csv"
    added = append_row(path, PPLTN_FIELDS, row, ["area_nm", "data_time"])
    print(f"[인구] {place} {row['data_time']} {row['congest_lvl']} {'저장' if added else '중복'}")


def collect_city(now, place, save_raw):
    js = fetch("citydata", place)
    check_result(js)
    weather = find(js, "TEMP") or {}
    road = find(js, "ROAD_TRAFFIC_IDX") or {}
    events_holder = find(js, "EVENT_STTS") or {}
    events = events_holder.get("EVENT_STTS") or []
    if isinstance(events, dict):
        events = [events]
    names = [e.get("EVENT_NM", "") for e in events if isinstance(e, dict)]
    row = {
        "collected_at": now.isoformat(timespec="seconds"),
        "area_nm": place,
        "weather_time": weather.get("WEATHER_TIME", ""),
        "temp": weather.get("TEMP", ""),
        "humidity": weather.get("HUMIDITY", ""),
        "wind_spd": weather.get("WIND_SPD", ""),
        "precipitation": weather.get("PRECIPITATION", ""),
        "precpt_type": weather.get("PRECPT_TYPE", ""),
        "pcp_msg": weather.get("PCP_MSG", ""),
        "pm10": weather.get("PM10", ""),
        "pm25": weather.get("PM25", ""),
        "road_time": road.get("ROAD_TRAFFIC_TIME", ""),
        "road_idx": road.get("ROAD_TRAFFIC_IDX", ""),
        "road_spd": road.get("ROAD_TRAFFIC_SPD", ""),
        "event_count": len(names),
        "event_names": " | ".join(n for n in names if n),
    }
    path = DATA / "city" / f"{now:%Y-%m-%d}.csv"
    append_row(path, CITY_FIELDS, row, ["area_nm", "weather_time", "road_time"])
    print(f"[도시] {place} 기온 {row['temp']} 도로 {row['road_idx']}")

    if save_raw:
        raw = DATA / "raw" / f"{now:%Y-%m-%d}" / f"{now:%H%M}_{place.replace(' ', '_').replace('·', '-')}.json.gz"
        raw.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(raw, "wt", encoding="utf-8") as f:
            json.dump(js, f, ensure_ascii=False)


def minutes_since_last(path):
    """오늘 파일의 마지막 수집 시각으로부터 몇 분 지났는지. 기록이 없으면 무한대."""
    if not path.exists():
        return float("inf")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return float("inf")
    last = dt.datetime.fromisoformat(rows[-1]["collected_at"])
    return (dt.datetime.now(KST) - last).total_seconds() / 60


def last_raw_hour(day_dir):
    """오늘 원본을 마지막으로 저장한 시각(시 단위). 없으면 None."""
    if not day_dir.exists():
        return None
    hours = [int(p.name[:2]) for p in day_dir.glob("*.json.gz")]
    return max(hours) if hours else None


def main():
    now = dt.datetime.now(KST)
    # 실행 시각이 들쭉날쭉해도 되도록 '마지막 수집 후 경과 시간'으로 판단
    do_city = minutes_since_last(DATA / "city" / f"{now:%Y-%m-%d}.csv") >= CITY_EVERY_MIN - 5
    last_hour = last_raw_hour(DATA / "raw" / f"{now:%Y-%m-%d}")
    save_raw = do_city and (last_hour is None or now.hour - last_hour >= RAW_EVERY_HOUR)
    print(f"실행 시각 {now:%Y-%m-%d %H:%M} KST / 날씨·도로 수집: {do_city} / 원본 보관: {save_raw}")

    for place in PLACES:
        try:
            collect_ppltn(now, place)
        except Exception as e:  # noqa: BLE001
            log_error(now, "ppltn", place, str(e))
        if do_city:
            try:
                collect_city(now, place, save_raw)
            except Exception as e:  # noqa: BLE001
                log_error(now, "city", place, str(e))


if __name__ == "__main__":
    main()
