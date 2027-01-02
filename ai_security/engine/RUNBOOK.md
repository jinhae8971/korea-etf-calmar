# AI 보안 수혜주 주간 브리프: 실행 절차

- 요청: 영길님 (2027-01-02). "시스코처럼 AI 보안 위협에 수혜주가 될 종목" 관련 소식을 매주 업데이트하고 투자 판단에 쓸 수 있게 전략 채널(Brief Hub, @spytltgld_strategy_bot)로 보낸다.
- 시각: 매주 토요일 08:23 KST (미국 금요일 종가 뒤, 야간 금지 창 22~07시 밖).
- 구성: 차트 4장(신호판, 이익 대비 주가 맵, SMH 대비 강도, 등락 막대) + 본문 1건 + 종목별 표 페이지 https://jinhae8971.github.io/korea-etf-calmar/ai-security/<week>/
- 시각화 우선(2027-01-02 영길님: "앞으로 전략채널은 시각화를 적극적으로 써줘, 텍스트는 한눈에 안 들어와"): 숫자·지표·순위는 모두 차트에 담고 본문에는 넣지 않는다. 본문은 소식 3~4줄, 해석 1~2줄, 다음 주 확인 2~3줄, 합계 1,300자 이내. 새 지표를 더할 때도 글이 아니라 차트(신호판 열 추가 등)로 더한다.
- 문체: 해요체, 장식 이모지 없음, 색 표시 없음. 매수·매도 추천을 쓰지 않는다(Claude는 투자자문 자격이 없다). 사실, 지표, 해석(해석이라고 표시), 확인 조건만 쓴다.

## 0. 준비 (새 세션)
1. `add_repo jinhae8971/korea-etf-calmar (push)`
2. `git clone -q --depth 1 https://github.com/jinhae8971/korea-etf-calmar /tmp/kec && cp -r /tmp/kec/ai_security/engine /home/claude/ai_security && rm -rf /tmp/kec`
3. pandas, matplotlib가 없을 때만 `pip install --break-system-packages pandas matplotlib`

## 1. 수집
- `cd /home/claude/ai_security && python3 -W ignore collect.py` → 다이제스트 + `out/<week>/data.json` (week = 마지막 뉴욕 거래일)
- `narratives/<week>.json`이 이미 있으면 같은 주를 이미 보낸 것이다(미국 휴장 등). "새 거래 주 없음" 한 줄로 끝낸다.
- stale=True거나 QQQ가 빠지면 1회 재실행, 그래도 안 되면 "데이터 미갱신" 한 줄로 끝낸다. 개별 종목 오류는 errors에 남기고 진행한다(상장폐지·인수 종목은 settings.json에서 뺀다).

- 다이제스트 아래쪽 valuation 표(선행 PER, EPS 성장률, PEG)와 "RS vs SMH" 줄을 확인한다. 이익 대비 주가 맵(2027-01-02 영길님 요청: "이익대비 주가 고평가를 판단할 수 있도록 2차원 표에서 매핑")은 x = 컨센서스 EPS 성장률, y = 선행 PER, 기준선 PEG 1·2·3이다. SMH 대비 강도(같은 날 요청)는 CIBR÷SMH 비율선과 종목별 초과수익 맵(x 4주, y 1주)이다.
- 추정치가 서로 맞지 않는 종목(다음 회계연도 EPS가 올해의 70% 미만: 액면분할·기준 혼재), 적자 추정, 이익 감소 추정 종목은 맵에서 자동 제외되고 본문 '맵 제외'에 이유가 붙는다. 제외 사유를 임의로 고쳐 맵에 넣지 않는다.
- valuation errors에 _crumb(429)가 나오면 1~2분 뒤 collect.py를 한 번 더 돌린다. 그래도 안 되면 맵 없이 보낸다(본문 해당 구역은 자동으로 빠진다).

## 2. 조사 (WebSearch 4~6회)
- 한 주 보안 섹터 뉴스("cybersecurity stocks this week <날짜>"), 급등락 상위 2~3종목의 원인, 실적 발표·가이던스(PANW, CRWD, FTNT, CSCO, ZS, OKTA, S, RBRK 등), 애널리스트 등급·목표가 변경, 대형 침해 사고·규제(NSA, CISA, SEC 공시), 인수합병, 다음 주 일정(실적 발표일, 콘퍼런스).
- 숫자와 날짜는 출처에서 확인한 것만 쓴다. 날짜를 확인하지 못한 일정은 쓰지 않는다. 출처 URL을 sources에 남긴다.
- 새로 수혜주로 거론되는 종목이 2주 연속 보이면 본문 '이번 주 소식'에 한 줄로 알리고 settings.json 추가를 제안한다(직접 추가하지 않는다).

## 3. narrative.json → 발송
- `out/<week>/narrative.json`: headline(1문장, 대비되는 두 숫자), news(3~4줄), read(1~2줄: 해석과 확인 조건), next(2~3줄), sources([{t,u}]). 직전 호 `narratives/`를 분량 기준으로 삼는다.
- 본문에 되풀이하는 등락·RSI 숫자는 마지막 수집의 data.json 값과 맞춘다.
- `python3 -W ignore render.py <week> out/<week>/narrative.json`으로 본문을 보고, chart.png를 Read로 한 번 확인한다.
- `python3 -W ignore publish.py <week> out/<week>/narrative.json` (타임아웃 10분) → `SENT OK`가 나와야 완료. 1,300자 초과 시 중단되니 news/read/next를 줄인다. 다시 보내려면 `--resend`.

## 4. 파일
- settings.json(유니버스) · collect.py(시세·지표) · render.py(본문·차트·페이지) · publish.py(Pages·outbox·발송 확인)
- Brief Hub의 `ai_security` 소스(mode outbox)가 `ai_security/data/latest.json` 푸시로 깨어나 차트와 본문을 보낸다.
