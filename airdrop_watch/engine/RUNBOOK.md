# 퍼프 에어드랍 감시: 실행 절차

- 요청: 영길님 (2027-01-02). Pacifica, Variational, Arcus, Lighter RH(로빈후드 체인) 네 곳의 에어드랍 확정 시점이 나왔는지, 보유 포인트의 현재 예상 가치가 얼마인지를 매주 전략 채널(Brief Hub, @spytltgld_strategy_bot)로 보내고 대시보드를 둔다.
- 시각: 매주 토요일 08:41 KST. 대시보드 https://jinhae8971.github.io/korea-etf-calmar/airdrop-watch/
- 구성: 카드 1장(확정 여부, D-day, 우리 포인트, 예상 가치 범위와 기준) + 본문(한 줄 결론, 거래소별 확정 여부, 할 일) 900자 이내. 숫자는 카드에, 글은 짧게(전략 채널 시각화 우선 규칙).
- 문체: 해요체, 장식 이모지 없음. 매수·매도·청구 후 처분 같은 투자 권유를 쓰지 않는다. 사실(출처 확인), 가정(가정이라고 표시), 추정값만 쓴다.
- 매일 아침 나가는 "퍼프 에어드랍 데일리"(로컬 PC 도커, swing-rebalancer/airdrop-radar)와 "퍼프덱스 레이더"(전환 신호 감시)와는 별개다. 이 브리프는 주 1회 확정 여부와 가치 요약만 맡는다. 시나리오 FDV·몫은 airdrop-radar/backend/config/venues.yaml과 같은 값에서 출발하고, 공식 발표로 바뀐 것만 venues.json에서 근거와 함께 고친다.

## 0. 준비 (새 세션)
1. `add_repo jinhae8971/korea-etf-calmar (push)`, `add_repo jinhae8971/swing-rebalancer (read)` 후 각각 `/home/claude/<repo>`에 clone (이미 있으면 `git pull`). swing-rebalancer는 읽기만 한다. 그 레포의 파일을 고치지 않는다.
2. `cp -r /home/claude/korea-etf-calmar/airdrop_watch/engine /home/claude/airdrop_watch` · matplotlib가 없을 때만 `pip install --break-system-packages matplotlib`

## 1. 수집
- `cd /home/claude/airdrop_watch && python3 collect.py` → 다이제스트 + `out/<date>/data.json`
- 포인트는 swing-rebalancer `ops-atlas/state/oipoints.json` 최신 날짜 값이다. Pacifica와 Variational은 수동 입력이라 기준일이 오래될 수 있다. 14일이 넘으면 카드에 "갱신 필요"가 붙고 본문 할 일에 한 줄 넣는다. 영길님이 대화에서 새 값을 주면 `holdings_override.json`(`{"pacifica": {"points": 0, "as_of": "YYYY-MM-DD"}}`)에 적는다.
- swing-rebalancer를 붙이지 못하면 직전 호 `narratives/<date>.data.json`의 포인트를 `--points` 대신 쓸 수 없으므로 "포인트 미갱신"을 본문에 밝히고 holdings_override.json에 직전 값을 넣어 진행한다.
- LIT 또는 USDT 시세가 빠지면 한 번 다시 돌리고, 그래도 안 되면 "시세 미수집" 한 줄로 끝낸다.

## 2. 조사 (WebSearch 4~6회, 거래소마다 1회 이상)
- 확인할 것: 토큰·TGE·청구 날짜의 공식 발표 여부, 에어드랍 몫, 포인트 프로그램 종료일, 등록·서명 마감, 총 포인트 수치, 상장 후에는 토큰 가격과 FDV.
- 공식 출처(프로젝트 문서·블로그·X 공지)를 인용한 보도만 사실로 쓴다. 2차 출처의 예상(예: "25% 이상 예상")은 facts에 "보도"라고 밝히고 기준 가정은 바꾸지 않는다.
- 상태가 바뀌면 venues.json을 고친다: status(none → pending → target → confirmed), tge_date, status_text, facts, key_dates, total_points, scenarios, sources. 고친 이유와 출처를 facts와 sources에 남긴다.
- TGE가 지난 거래소는 시나리오 대신 실제 토큰 가격으로 바꾼다(type "pool"처럼 pool_tokens = 에어드랍 토큰 수, price_key 추가, collect.prices()에 시세 한 줄 추가). 영길님이 받은 수량을 알려주면 그 값을 쓴다.
- 가짜 청구 사이트·"체커" 계정이 자주 돈다. 링크는 공식 도메인만 sources에 넣고, 청구 링크를 본문에 넣지 않는다.

## 3. narrative.json → 발송
- `out/<date>/narrative.json`: headline(1문장: 이번 주 확정 여부의 변화), status{variational, arcus, lighter, pacifica}(각 1줄), todo(0~3줄: 마감, 갱신 필요한 값), sources([{t,u}]). 직전 호 `narratives/`를 분량 기준으로 삼는다.
- `python3 -W ignore render.py <date> out/<date>/narrative.json`으로 본문을 보고 `out/<date>/card.png`를 Read로 한 번 확인한다.
- `python3 -W ignore publish.py <date> out/<date>/narrative.json` (타임아웃 10분) → `SENT OK`가 나와야 완료. 다시 보내려면 `--resend`. 밤 22~07시 KST에는 허브가 보내지 않는다.
- 상태 변화(날짜 확정, 마감 임박 7일 이내)가 있으면 headline 맨 앞에 쓴다. 변화가 없으면 "지난주와 같음"이라고 쓰고 그대로 보낸다.

## 4. 파일
- venues.json(사실·가정) · collect.py(포인트·시세·가치) · render.py(카드·본문·페이지) · publish.py(Pages·outbox·발송 확인) · history.json(주별 합계 추이) · narratives/(지난 호)
- Brief Hub의 `airdrop_watch` 소스(mode outbox)가 `airdrop_watch/data/latest.json` 푸시로 깨어나 카드와 본문을 보낸다.
