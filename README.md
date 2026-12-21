# indoor-crowd-data

대형 복합몰 실내 길찾기 앱 프로젝트의 혼잡도 예측 모델 학습용 데이터 수집 저장소.

- 출처: 서울 열린데이터광장 「서울시 실시간 도시데이터」, 「서울시 실시간 인구데이터」 (공공누리 1유형, 출처표시)
- 대상 장소: 강남 MICE 관광특구, 잠실롯데타워·석촌호수, 여의도, 고속터미널역, 용산역, 영등포 타임스퀘어
- 수집: GitHub Actions로 10분마다 실행

| 경로 | 내용 | 주기 |
|---|---|---|
| `data/ppltn/YYYY-MM-DD.csv` | 혼잡도 단계, 인구 범위, 12시간 예측 | 10분 |
| `data/city/YYYY-MM-DD.csv` | 날씨, 도로 소통, 행사 | 30분 |
| `data/raw/YYYY-MM-DD/` | 원본 JSON (gzip) | 3시간 |
| `data/errors.csv` | 실패 기록 | 발생 시 |

점검: `python check.py`
