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
- **규칙**: 발송 창 KST 07:00~12:00 의 첫 실행만 처리(하루 1회) · 주제별 별도 메시지 · 새 항목 없으면 안 보냄 ·
  매월 첫 월요일에 보낸 것이 없으면 생존 신고 1회 · 수집이 2회 연속 전부 실패할 때만 경보.
- **실행**: `.github/workflows/tech-radar.yml`. 아침에는 Brief Conductor 가 07:41 에 깨운다(cron 07:53 은 예비).
  공개 레포라 Actions 비용 없음. 시크릿 `WORK_BOT_TOKEN` + 기존 `TELEGRAM_CHAT_ID`.
- **모드**(Run workflow): `normal` · `dry_run`(미리보기) · `bootstrap`(첫 알림) · `force`(발송 창·하루 1회 무시).
- **조정**: 키워드·조직·저장소·상한은 `settings.json` 만 고치면 된다.
- **산출**: `data/state.json`(본 항목·처리일·발송 기록) · `data/latest.json`(마지막 실행 요약·메시지)
- **로컬 점검**: `python tech_radar/radar.py --mode dry_run --now 2026-12-02T07:45` ·
  테스트 `python -m unittest discover -s tech_radar/tests`
