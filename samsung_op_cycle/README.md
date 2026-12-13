# 삼성전자 영업이익 사이클

주가·분기 영업이익·영업이익 증가율(YoY)로 주가 고점·저점 구간을 가늠하는 주간 리포트 (2026-12-13 영길님 요청).

- `cycle.py` 계산·수집(Yahoo Finance 주가, 네이버 금융 분기 실적·컨센서스·시가총액) → `data/latest.json`, `docs/samsung-op-cycle/`
- `data/op_seed.json` 2009Q1~2025Q2 분기 영업이익 시드, `data/history.json` 이후 분기 자동 누적
- 발송: Brief Hub `samsung_op_cycle` (on_change, 08:20) — 월요일 정기 + 국면 변화·새 분기 실적/추정 시 즉시
- 대시보드: https://jinhae8971.github.io/korea-etf-calmar/samsung-op-cycle/
- 가정은 `settings.json`(고·저점 확정 폭, 이익 시나리오). 과거 관계에 현재 위치를 대입한 참고 자료이며 예측이 아니다.
