# OCR·L2 라우팅 신기술 레이더 (tech_radar)

2026-12-01 요청. OCR(문서 파싱)과 L2(시맨틱) 라우팅의 새 모델·논문·릴리스를 하루 한 번 아침에 텔레그램 **@work_assi_my_bot**으로 보낸다.

- **원천**
  - arXiv — 주제별 검색 후 용어 점수로 거름(강한 용어 1개 이상). 기술보고서가 모델 공개보다 먼저 나오는 경우가 많다
    (Granite Docling V2: 논문 11/27 → 모델 11/30).
  - Hugging Face — 지켜보는 조직(IBM Granite·Docling·Ovis·PaddleOCR·GLM·MinerU·NVIDIA 등)의 새 모델 +
    `ocr`·`docling` 인기순 검색. 커뮤니티 양자화·재배포본, 좋아요가 적은 것, 오래된 인기작의 README 수정은 뺀다.
    비공개로 만들어 두었다가 공개한 모델(최근 수정 + 30일 내려받기 2,000 미만)도 잡는다. 같은 계열(-mlx 등)은 한 줄로.
  - GitHub — Docling·MinerU·PaddleOCR·olmOCR·marker·chandra / vLLM Semantic Router·RouteLLM·aurelio semantic-router·
    plano(구 archgw)·NVIDIA llm-router 릴리스(같은 저장소의 잇단 릴리스는 최신 하나로), transformers·vLLM 의 OCR·Docling 모델 지원 PR, OmniDocBench README(리더보드) 갱신.
  - arXiv 가 막힌 날(예: 12/02 HTTP 403)은 Hugging Face 논문 검색으로 보완한다(`papers_fallback`).
- **선별·정제** (`curate.py`, 2026-12-02 지적 "새로운 게 올라왔다고만 주면 안 돼" 반영)
  1. 원문 — 모델 카드의 소개·벤치·라이선스 절, 연결 논문 초록, 논문 초록, 릴리스 노트(+저장소 라이선스), PR 본문, 리더보드 변경분.
  2. 기준표 — 매번 새로 읽는 공식 리더보드: OCR = OmniDocBench README end-to-end 표, L2 = RouterArena README.
  3. 요약 — GitHub Models(`openai/gpt-4.1` → 한도 시 `gpt-4.1-mini`)를 워크플로 기본 토큰(`permissions: models: read`)으로 호출.
     새 시크릿 없음. 항목마다 **무엇 · SOTA 대비(릴리스는 성능 변화) · 핵심 차이 · 우리 과제** 와 중요도 1~5.
  4. 검증 — 근거(원문·기준표)에 없는 숫자가 들어간 문장은 지운다(반올림만 허용). 자체 발표 수치는 "(자체 발표)" 표시.
  5. 선별 — 중요도 3 이상만 보내고 5 는 [주목]. 나머지는 '제외 N건: 이름(사유)' 한 줄. 같은 저장소 잇단 릴리스는 최신 하나로.
  - 요약이 하나도 안 되면 나열해서 보내지 않는다 — 보류 후 다음 실행에서 다시, 이틀 연속이면 경보 1회.
    일부만 실패한 항목은 이틀까지 다시 시도하고 접는다.
- **규칙**: 발송 창 KST 07:00~12:00 의 첫 실행만 처리(하루 1회) · 주제별 별도 메시지 · 보낼 항목 없으면 안 보냄 ·
  매월 첫 월요일에 보낸 것이 없으면 생존 신고 1회 · 수집이 2회 연속 전부 실패할 때만 경보.
- **실행**: `.github/workflows/tech-radar.yml`. 아침에는 Brief Conductor 가 07:41 에 깨운다(cron 07:53 은 예비).
  공개 레포라 Actions 비용 없음. 시크릿 `WORK_BOT_TOKEN` + 기존 `TELEGRAM_CHAT_ID`.
- **모드**(Run workflow): `normal` · `dry_run`(미리보기) · `bootstrap`(첫 알림) · `force`(발송 창·하루 1회 무시) ·
  `redo`(force + 오늘 이미 본 항목도 다시 골라 보냄 — 형식을 바꾼 뒤 오늘 치를 다시 받을 때).
- **조정**: 키워드·조직·저장소·상한, 선별 기준(`brief.min_importance`)·요약 모델·우리 과제 설명(`focus`)·기준표(`reference`)는
  `settings.json` 만 고치면 된다.
- **산출**: `data/state.json`(본 항목·처리일·발송 기록·요약 재시도) · `data/latest.json`(마지막 실행 요약·선별 결과·메시지)
- **로컬 점검**: `python tech_radar/radar.py --mode dry_run --now 2026-12-02T07:45` ·
  테스트 `python -m unittest discover -s tech_radar/tests`
