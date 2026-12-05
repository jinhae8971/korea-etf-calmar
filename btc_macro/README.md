# BTC 매크로 레이더

비트코인 거시 환경(순풍/중립/역풍) 변화를 매일 관측해 트레이드채널로 보내는 모니터.

| 지표 | 원천(1순위 → 폴백) | 판정 기준(frozen 2026-09-06) |
|---|---|---|
| 글로벌 유동성 (US+EA M2 프록시, USD 환산) | Fed H.6 DDP → DBnomics / ECB BSI → DBnomics / Frankfurter FX | YoY ≥3% & 비둔화 🟢 · YoY <0 또는 둔화 🔴 |
| 미10Y 실질금리 | Treasury.gov XML → DBnomics(FED/TIPS) → FRED csv | <1.5% 🟢 · 1.5~2.0 🟡 · ≥2.0 🔴 |
| 달러 인덱스 | Yahoo DX-Y.NYB(q1/q2) → Fed 광의 달러지수(추세만) | <100 🟢 · 100~105 🟡 · ≥105 🔴 |
| 현물 ETF 순유입 | bitcoin-data.com (BTC 단위) | 20일·5일 부호 조합 |
| 나스닥 동조화 | CoinGecko + Yahoo ^NDX | 30일 상관 ≥0.5 면 NDX 20일 추세 따라 판정 |

- 실행: `python3 btc_macro/btc_macro.py` (stdlib only). 산출물 `btc_macro/data/{latest,history}.json`, `docs/btc-macro/index.html`
- 릴레이는 `latest.json` 의 `message` 를 그대로 전달한다 (포매팅 이중관리 금지)
- `data_status`: OK / DEGRADED(3~4개 성공) / FAIL(2개 이하, exit 1)
- 테스트: `cd btc_macro && python3 -m unittest discover -s tests`
- 유동성 프록시에서 일본·중국 M2는 공개 원천 지연(IMF IFS 18개월+)으로 제외

## 부속: BTC 분할매수 알림 (2026-12-05)

12/05 분할매수 계획(1차 지금 · 2차 $38,000~40,000 · 3차 주봉 종가가 실현가격 회복, 각 1/3)의 2·3차 조건 알림.
`btc_macro/tranche_alert.py` + `.github/workflows/btc-tranche-alert.yml` (10분 cron), 상태 `data/tranche_state.json`.

| 조건 | 판정 | 원천(1순위 → 폴백) |
|---|---|---|
| 2차 | 5분봉 저가가 $40,000 · $38,000 을 처음 밟을 때 수준별 1회 · 그 수준 +5% 회복 뒤 다시 장전 | Coinbase → Kraken → Bitstamp (24시간 창) |
| 3차 | 주봉 종가(월 09:00 KST 마감 = 일요일 일봉 종가) > 실현가격 · 미충족→충족으로 바뀐 주에만 1회 | 종가 동일 · 실현가격 Coin Metrics 커뮤니티 PriceUSD/CapMVRVCur → 12시간 뒤 bitcoin-data.com(7일 지연) |

- 발송: BTC 매크로 레이더와 같은 봇 @spytltgld_strategy_bot (`HUB_BOT_TOKEN`·`TELEGRAM_CHAT_ID`), 허브를 거치지 않고 바로
- 야간(22~07시) 발생분은 `pending` 에 두고 07시 이후 첫 실행에서 발송 + 발송 시점 시세 한 줄 · Brief Conductor 가 07:41 에 깨움
- 원화 줄은 업비트 KRW-BTC 와 계산 환율 KRW-USDT(테더 가격 기준)
- 설정 시점에 이미 끝난 주는 판정하지 않는다(실현가격을 깨기 전 주를 '회복'으로 오판 방지)
- 판정이 6시간 넘게 계속 실패하면 하루 1회 점검 알림, 데이터 오류로 잡을 실패시키지 않는다(10분 cron 실패 메일 방지)
- 수동: Actions → BTC Tranche Alert → mode=status 로 지금 상태 1회 발송, 또는 `ops/kick/btc-tranche.txt` 커밋
- 테스트: `cd btc_macro && python3 -m unittest discover -s tests -p "test_tranche_alert.py"`

## 참고 줄: 온체인 유동성 (2026-11-03)

지표 5개 아래에 같은 레포의 온체인 유동성 레이더(`onchain_liquidity/data/latest.json`) 최신 판정(상태·연속 일수·스테이블 총공급 7일/30일)을 붙이고, M2와 방향이 같은지 엇갈리는지 한 줄로 적는다. 순풍도·국면·임계값에는 넣지 않는다(고정일 유지). 온체인 값이 2일 이상 묵으면 "N일 전 값"으로 표시한다.
