# 미국 AI 데이터센터 가동률 (ai_dc_power)

2026-11-30 요청. "계획 IT 전력 중 얼마나 켜졌나"를 매일 계산해 전략 봇(Brief Hub)과 GitHub Pages로 낸다.

- **지표**: 미국 AI 데이터센터 중 최대 IT 전력 도달 예정이 2026~2030년인 곳(코호트)의
  Σ(오늘 기준 가장 최근 타임라인 IT 전력) ÷ Σ(최대 IT 전력). 전력 가중, 계단식.
  Rafiki research 차트와 같은 정의 — 2026-11-30 기준 68곳 · 가동 11,063 / 계획 32,136 MW · 34.4% 일치.
- **데이터**: [Epoch AI, Frontier Data Centers](https://epoch.ai/data/frontier-data-centers) (CC BY 4.0) —
  위성사진·인허가·공시로 추정한 사이트별 타임라인. 실측 전력이 아니다. 예정 시점이 지나면 Epoch 갱신 없이도 값이 바뀐다.
- **발송**: Brief Hub `on_change`(08:20 이후) — `state` = 가동률(0.1%p) + 마지막 '일정 변화가 있던 Epoch 판'.
  매주 월요일 정기 1회 + 가동률이 바뀌었거나 새 Epoch 판에 지연·앞당김(28일 이상)·용량 변경(5% 이상)·편입·편출이 있는 날 즉시.
- **실행**: `.github/workflows/ai-dc-power.yml`. 아침에는 Brief Conductor가 workflow_dispatch로 깨운다(cron은 예비).
- **산출**: `data/latest.json`(message·photos·state) · `history.json`(일별) · `sites.json`(전일 기준값) ·
  `versions.json`(Epoch 판별 요약·일정 변화) · `docs/ai-dc-power/`(대시보드·차트)
- **로컬 점검**: `python ai_dc_power/dcpower.py --csv-dir <Epoch CSV 폴더> --now 2026-11-30T07:45` ·
  테스트 `python -m unittest discover -s ai_dc_power/tests`
