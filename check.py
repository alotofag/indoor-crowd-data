"""
수집 상태 점검: 날짜별·장소별로 몇 행이 쌓였는지, 빈 칸이 많은 열이 있는지 확인.
사용법: 저장소를 내려받은 폴더에서  python check.py
"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path("data")
EXPECTED_PER_DAY = 144  # 10분 간격이면 하루 최대 약 144행


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


print("=== 인구(혼잡도) : 날짜별 · 장소별 행 수 ===")
for path in sorted((DATA / "ppltn").glob("*.csv")):
    counts = Counter(r["area_nm"] for r in read(path))
    line = ", ".join(f"{k} {v}({v / EXPECTED_PER_DAY:.0%})" for k, v in counts.items())
    print(f"{path.stem}: {line}")

print("\n=== 날씨·도로 : 빈 칸 비율 (높으면 필드 이름 확인 필요) ===")
empty = defaultdict(int)
total = 0
for path in sorted((DATA / "city").glob("*.csv")):
    for r in read(path):
        total += 1
        for k, v in r.items():
            if v in ("", None):
                empty[k] += 1
if total:
    for k, v in sorted(empty.items(), key=lambda x: -x[1]):
        print(f"{k}: {v / total:.0%} 비어 있음")
else:
    print("아직 데이터 없음")

err = DATA / "errors.csv"
if err.exists():
    rows = read(err)
    print(f"\n=== 오류 {len(rows)}건 (최근 5건) ===")
    for r in rows[-5:]:
        print(f"{r['collected_at']} {r['service']} {r['place']}: {r['message']}")
