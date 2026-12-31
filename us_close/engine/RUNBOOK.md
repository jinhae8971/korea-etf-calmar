# 미증시 마감 대시보드: 실행 절차 (v3, 2026-12-30)

- 요청(영길님)
  - 2026-12-30 "이제 보고하지마": 매일 06:30에 보내던 텔레그램 브리핑, 채팅 보고, 휴대폰 알림을 중지했다.
  - 2026-12-30 "대시보드는 계속업데이트되게해": 페이지는 미국 거래일마다 계속 갱신한다.
- 대시보드: https://jinhae8971.github.io/korea-etf-calmar/us-close/ (날짜별 보관)
- 실행: 예약 작업 `미증시 대시보드 갱신 (메시지 없음)`, 화~토 06:34 KST, 회차마다 새 세션. 이 런북과 코드는 레포 `us_close/engine/`에 있고 publish 때마다 백업된다.
- **메시지를 보내지 않는다.** `publish.py`는 기본값이 페이지 전용이다. `--send`는 영길님이 "다시 보내줘"라고 할 때만 쓴다. 성공한 날에는 SendUserMessage, SendUserFile, PushNotification을 쓰지 않는다.
- 페이지 구성: 헤드라인, 지수 타일, 요약, 종합 판단, 시장을 움직인 것, 시간외, 차트 8장, 표, 종목별 확률, 일정, 출처
- 분석 종목: QQQ·SPY·SOXX(반도체 ETF)·DRAM(Roundhill Memory ETF). 10/31 요청으로 AAPL을 빼고 SOXX·DRAM을 넣었다. DRAM은 2026-04-02 상장이라 주봉 EMA120·주봉 SuperTrend 이력이 짧으니 스윙 판단은 일봉 위주로 보고 note에 한계를 적는다.

## 0. 준비
- 엔진 복구(새 세션): 레포를 임시 폴더에 얕게 클론해 `us_close/engine/`을 /home/claude/market_brief로 복사하고, 그 클론은 바로 지운다(봇 커밋이 섞인 클론이 남으면 미검증 커밋 경고가 난다). pandas·numpy·matplotlib는 없을 때만 `pip install --break-system-packages`.
- `python3 /home/claude/market_brief/brief.py --due` → `{"session", "last_published", "due"}`
  - `due`가 false면 미국 휴장일이거나 이미 갱신된 날이다. 아무것도 하지 않고 끝낸다.
- NYSE 휴장일 표(brief.py)는 2027년까지 들어 있다. 2028년분은 2027년 12월에 추가한다. 표에 없는 휴장일은 collect가 `stale=True`로 걸러 준다.

## 1. 수집 (코드: /home/claude/market_brief/usclose/)
- `cd /home/claude/market_brief/usclose && python3 -W ignore collect.py`
  - 출력: 다이제스트 + `out/<session>/data.json` + `bars.pkl`
  - 대상: 크로스에셋 14종, 섹터 11, 테마 9, 팩터 4쌍, 대형주 97종(시총은 Nasdaq API, 14일 캐시 `state/shares.json`)
  - QQQ·SPY·SOXX·DRAM 보정 지표도 계산한다(brief.snapshot, state/snap 저장. 최근 2개는 레포에 백업돼 새 세션에서도 전일 대비 신호가 나온다).
- `stale=True`면 10분 뒤 1회 재실행한다. 그래도 stale이면 갱신하지 않고 끝낸다(휴장일 또는 데이터 지연).
- 시총 캐시 갱신(1/1 보완): Nasdaq API가 2종목 연속 응답하지 않으면 기존 주식 수 캐시를 쓰고 넘어간다(`[shares]` 로그). 다음 회차에 다시 시도한다.
- 시세는 세션 날짜로 정렬된다. 비트코인만 최신값을 쓴다.
- 일봉 빈 값 보정(12/23 추가): Yahoo가 최근 일봉을 null로 주면 fill_daily_gaps()가 60분봉으로 채우고 `[fill]`을 stderr로 남긴다. 채운 종가는 공식 종가와 소폭 다를 수 있다.
- 액면분할 보정(11/5 추가): Yahoo가 분할일 가격을 보정하지 않고 줄 때가 있다(11/5 SOXX 3:1, MTUM 4:1). adjust_splits()가 봉 사이 44% 이상 갭이 정수 비율에 가까우면 과거 가격을 나눠 맞추고 `[split-adjust]`를 stderr로 남긴다. 이 로그가 나오면 narrative에 보정 사실을 한 줄 적고, 그날 changes()의 해당 종목 '전일 대비' 신호는 무시한다.

## 2. 차트
- `python3 -W ignore charts.py <session>` → `out/<session>/img/01~08.png`
- 01_cross와 03_treemap은 Read로 한 번 보고 깨짐이 없는지 확인한다.
- 디자인 규칙: 다크 배경, 한국식 색(빨강 상승·파랑 하락), dataviz 팔레트, Noto Sans CJK KR.

## 3. 시간외·뉴스
- 시간외 가격: `python3 -W ignore afterhours.py` (QQQ SPY SOXX DRAM NVDA MU. 실적 발표 종목이 있으면 심볼을 인자로 준다)
- WebSearch 1~3회 + WebFetch 1~3회
  - "stock market today <ET 날짜>": 마감 원인, 섹터·종목 재료
  - 장 마감 후 실적·시간외 반응
  - 다가오는 일정: FOMC, CPI, PCE, 고용, 빅테크·반도체 실적
- 장중 스냅샷 기사와 마감 기사를 구분한다. 지수·종목 등락률은 다이제스트 값을 쓰고, 기사는 원인과 사건을 확인하는 데 쓴다.
- 서머타임 해제 기간(11월 초~3월 초)에는 미국 마감이 06:00 KST라 06:34에는 시간외가 30분치다. 서머타임 기간엔 마감이 05:00 KST.

## 4. narrative.json 작성
- 파일: `out/<session>/narrative.json`. 스키마와 문체는 `narratives/`의 가장 최근 파일을 그대로 따른다. 내용은 그날 것으로 새로 쓴다.
  - 필드: headline(70자 이내 1문장), breadth_note, drivers(3~5), after_hours, tech{QQQ,SPY,SOXX,DRAM: short, swing, short_d, swing_d, note, up, down}, calendar(3), view, summary(4줄, 각 45자 안팎), sources[{title,url}]
- 숫자는 다이제스트나 확인한 출처에 있는 것만 쓰고, 반올림 경계값은 data.json에서 다시 본다. 확인하지 못한 표현("몇 거래일 만에", "사상 최대" 등)은 쓰지 않는다. 음수는 "−"를 쓴다.
- 해석을 중심에 둔다: 무엇이 움직였나, 폭(브레드스·동일가중), 팩터 로테이션, 금리·유가·달러의 영향. 문체는 차분한 "~요"체, 장식 이모지 없음.

## 5. 확률 산정 원칙 (QQQ·SPY·SOXX·DRAM)
- 지표는 영길님 TradingView와 맞춰 두었다(10/16 검증, 36개 값 일치).
  - EMA50·EMA120
  - SuperTrend ATR 20(RMA) × 4
  - RSI 14 + SMA 14
  - MACD 12/26/9
  - 4H는 정규장 봉
- 출발점은 전 세션 확률(다이제스트의 prev probs)이다. short_d·swing_d는 전 세션 대비 변화이고, 바뀌면 근거를 note에 적는다.
- 단기(~1주)는 4H·1D 비중으로 본다.
  - RSI 30 미만이거나 지지 근접 → 반등을 올린다.
  - RSI 70 초과이거나 저항 근접 → 하락을 올린다.
- 스윙(2~4주)은 1D·1W 비중으로 본다: SuperTrend 방향, EMA50/120 위치, MACD 히스토그램 부호·기울기, 거래량. 주봉 EMA50 기준 판단은 주봉 종가(금요일)로 확정한다.
- 이벤트(실적·FOMC)가 구간 안에 있으면 반영한다.
- 하루 변동은 보통 ±0~10%p로 둔다.
  - 레짐 변화(일봉·주봉 SuperTrend 전환, EMA120 이탈·회복)일 때만 크게 움직인다.
  - 범위는 25~75로 제한한다.
- 1D 종가가 EMA50 아래면 단기 확률은 "반등"으로 표기한다(렌더러가 자동 처리).

## 6. 기록 → 게시
1. 확률 기록을 **publish 전에** 한다(publish가 state/probs_*를 레포에 백업한다. 순서가 바뀌면 다음 회차에서 직전 확률이 사라진다):
   `python3 /home/claude/market_brief/brief.py --record '{"session":"<session>","QQQ":{"short_up":N,"swing_up":N},"SPY":{...},"SOXX":{...},"DRAM":{...},"note":"근거 요약"}'`
2. `python3 -W ignore publish.py <session> out/<session>/narrative.json` (타임아웃 10분)
   - 렌더 → 임시 클론에 서명 커밋 → 푸시 → GitHub Pages에 이번 빌드가 뜰 때까지 확인 → `PAGE OK`
   - `us_close/data/latest.json`(Brief Hub 발송함)은 건드리지 않으므로 텔레그램으로 아무것도 가지 않는다.
   - `pushed ... but the page does not show`가 나오면 푸시는 된 것이다. 5분 뒤 페이지의 기준일만 다시 확인하고, 같은 내용을 또 푸시하지 않는다.
3. 실패하면 원인을 고쳐 한 번 더 시도한다. 그래도 안 될 때만 PushNotification으로 `미증시 대시보드 갱신 실패: <원인 한 줄>`을 보낸다. 성공한 날과 건너뛴 날에는 알리지 않는다.

## 7. 파일
- `brief.py`: 보정 지표, NYSE 달력, `--due`, `--record`, `--next-run`
- `usclose/`: `universe.py`(종목 구성), `collect.py`(수집·지표), `charts.py`(PNG), `afterhours.py`(시간외), `render.py`(HTML·텔레그램 본문), `publish.py`(게시)
- `narratives/`: 지난 원고, `state/`: 확률 기록과 최근 지표 스냅샷
- `earnings/`: 실적 페이지와 단발 발송(`send_outbox.py`). 매일 갱신에는 쓰지 않는다.

## 8. 텔레그램 발송을 다시 켤 때 (영길님 요청 시에만)
- `publish.py ... --send` → us_close outbox push → Brief Hub가 앨범과 본문을 보낸다 → `SENT OK`. 본문 1,500자, 캡션 1,000자를 넘으면 중단되니 narrative를 줄인다.
- 허브 야간 금지 시간(22~07시)에서 이 소스만 06:30부터 예외다(schedule.json `night_ok_from`).
- 중단 요청이 오면 `list_triggers`로 예약을 찾아 지우고, 페이지 갱신까지 멈출지 확인한다.
