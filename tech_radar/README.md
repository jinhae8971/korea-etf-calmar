# OCR·L2 라우팅·도메인 특화 sLLM·특화 VLM·스웜 에이전트·특화 툴·임베딩 신기술 레이더 (tech_radar)

2026-12-01 요청. OCR(문서 파싱)과 L2(시맨틱) 라우팅의 새 모델·논문·릴리스를 하루 한 번 아침에 텔레그램 **@work_assi_my_bot**으로 보낸다.
2026-12-08 추가 요청 두 가지:
- 세 번째 주제 **도메인 특화 sLLM**("엔비디아 칩네모같은 특화모델도 추가") — ChipNeMo 유형의 산업 특화 모델과 DAPT·CPT·
  토크나이저 확장 같은 도메인 적응 방법. arXiv(도메인 적응·반도체·칩 설계·EDA·제조 + LLM)와 Hugging Face(SemiKong·
  Verilog·반도체·제조 검색, NVIDIA 의 칩·도메인 모델)를 본다. 공식 리더보드가 없어 기준표 없이 원문이 비교한 상대로 요약한다.
  논문 창은 주제별 설정 `lookback_days` 로 30일 — 넣은 날 최근 4주 치를 한 번에 보고, 본 항목은 다시 안 나오니 이후엔 새 항목만.
- 같은 브리프를 메일로도 — 예약 Claude 작업이 텔레그램 발송 확인 뒤 Gmail 로 한 통 보낸다(Actions 는 텔레그램만, 받는 주소는 예약 작업에만 둔다).

2026-12-09 추가 요청("특화 브이엘엠과 스웜에이전트오케스트레이션도 추가해줘") — 주제 두 개:
- **특화 VLM**(`vlm`) — 문서 OCR(별도 주제) 밖의 목적별 특화 VLM: 제조 검사·결함·이상 탐지, 도면·회로도·CAD, 차트,
  현미경 이미지와 VLM 도메인 적응 방법. arXiv(VLM·MLLM × 산업·결함·검사·도면·차트·도메인 적응)와 Hugging Face
  (anomaly·defect·industrial·inspection·wafer·Cosmos-Reason 검색, VLM 파이프라인만)를 본다. 의료·위성·GUI 에이전트는 거른다.
- **스웜 에이전트 오케스트레이션**(`swarm`) — LLM 멀티에이전트 협업·조정(감독자·스웜·핸드오프·토폴로지·에이전트 간 통신)과
  프레임워크. arXiv(멀티에이전트·오케스트레이션·스웜·agentic workflow × LLM, 점수 기준 7), GitHub 릴리스(OpenAI Agents SDK·
  LangGraph·LangGraph Swarm·Microsoft Agent Framework·CrewAI·Google ADK·Strands Agents·A2A·Swarms), Hugging Face
  (orchestrator·swarm·multi-agent 검색)를 본다. MARL·드론 군집·입자 군집 최적화는 거른다.
- 둘 다 공식 리더보드가 없어 기준표 없이 원문이 비교한 상대로 요약한다. 논문 창 30일(넣은 날은 최근 몇 주 치 중 점수 상위부터 —
  상한 밖은 다음 날 다시 다루고 이틀 뒤 접는다). 여러 주제에 걸리는 항목은 앞 주제에 둔다(ocr → l2 → domain → vlm → swarm → tools → embed).
  swarm 은 논문이 상한(12)을 매일 채워 프레임워크 릴리스가 밀려 접히지 않도록 `reserve_non_paper: 4`(릴리스·PR·리더보드 몫 4자리).
- **연구개발·사무 특화 툴**(`tools`, 같은 날 "연구개발 및 사무업무에 특화된 툴도 추가해줘") — 툴 콜링(함수 호출)·MCP 서버·
  툴 검색·툴 보안과 연구개발(시뮬레이션·데이터 분석·문헌 검색·실험 자동화)·사무(문서·스프레드시트·슬라이드·DB 조회) 툴.
  arXiv(툴 사용·함수 호출·MCP × LLM, 또는 스프레드시트·사무 자동화·실험 자동화 × 에이전트), HF(xLAM·ToolACE·Hammer 등
  함수 호출 모델), GitHub 릴리스(MCP Python SDK·MCP 사양·MarkItDown·PaperQA·UFO·Gorilla/BFCL)를 본다. 로봇의 도구 사용은 거른다.
  기준표는 **BFCL** 공식 리더보드(`data_overall.csv`, 갱신일은 리더보드 페이지) — 툴 콜링 정확도와 라이선스를 함께 싣는다.
  릴리스 몫 `reserve_non_paper: 3`.

2026-12-15 추가 요청("임베딩모델도 포함" → "추가해줘") — 일곱 번째 주제:
- **임베딩·리랭커**(`embed`) — 특화 모델 포트폴리오의 특화 임베딩 백본 선별: 텍스트·멀티모달(문서 이미지) 임베딩, 리랭커,
  late interaction(ColBERT·ColPali), 도메인 특화 임베딩 학습 방법(대조 학습·하드 네거티브·SPECTER 같은 과학 문헌 임베딩).
  arXiv(임베딩 모델·문장 임베딩·dense retrieval·리랭커·MTEB/BEIR, 점수 기준 6 — 추천 시스템·그래프·단어 임베딩·음성·의료는 거름),
  Hugging Face(BAAI·Qwen·intfloat·jina·nomic·Snowflake·Alibaba GTE·NVIDIA·mixedbread·Google·IBM Granite·LightOn·ViDoRe·
  Salesforce·Microsoft·Tencent·OpenBMB·Ai2·Contextual AI, 한국어 nlpai-lab KURE·dragonkue·telepix PIXIE + embed·rerank·colbert·
  retriev 검색), GitHub 릴리스(sentence-transformers·text-embeddings-inference·FlagEmbedding·PyLate·colpali-engine)를 본다.
  공식 MTEB 리더보드는 원시 결과를 앱이 집계하는 구조라 기계로 읽을 정적 표가 없어 기준표 없이 원문 수치(자체 발표)로 요약한다.
  툴 검색은 tools, 라우터 임베딩은 l2 가 먼저 가져간다. 릴리스 몫 `reserve_non_paper: 2`.
  임베딩은 한 번에 여러 크기로 나와(WeMM-Embedding-Omni 5종·SPECTER3 4종) 주제 설정 `group_sizes` 로 크기만 다른 모델을
  한 항목으로 묶는다(대표는 좋아요가 가장 많은 크기, 나머지는 '+변형 N'). 다른 주제는 예전처럼 크기별로 둔다.
- 같은 날 고친 것: NVIDIA 처럼 본 모델을 `-BF16`, 양자화본을 `-NVFP4` 로만 올리는 계열(Nemotron-3.5-Embed-8B-BF16)은 두 이름이
  모두 '양자화본'으로 잡혀 계열째 빠진다 — 전정밀(BF16·FP16·FP32) 표기만 붙은 이름은 본 모델로 본다(모든 주제 공통).

- **원천**
  - arXiv — 주제별 검색 후 용어 점수로 거름(강한 용어 1개 이상). 기술보고서가 모델 공개보다 먼저 나오는 경우가 많다
    (Granite Docling V2: 논문 11/27 → 모델 11/30).
  - Hugging Face — 지켜보는 조직(IBM Granite·Docling·Ovis·PaddleOCR·GLM·MinerU·NVIDIA 등)의 새 모델 +
    `ocr`·`docling` 인기순 검색. 커뮤니티 양자화·재배포본, 좋아요가 적은 것, 오래된 인기작의 README 수정은 뺀다.
    비공개로 만들어 두었다가 공개한 모델(최근 수정 + 30일 내려받기 2,000 미만)도 잡는다. 같은 계열(-mlx 등)은 한 줄로.
  - GitHub — Docling·MinerU·PaddleOCR·olmOCR·marker·chandra / vLLM Semantic Router·RouteLLM·aurelio semantic-router·
    plano(구 archgw)·NVIDIA llm-router 릴리스(같은 저장소의 잇단 릴리스는 최신 하나로), transformers·vLLM 의 OCR·Docling 모델 지원 PR, OmniDocBench README(리더보드) 갱신.
  - arXiv 가 막힌 날(예: 12/02 HTTP 403)은 Hugging Face 논문 검색으로 보완한다(`papers_fallback`).
- **선별·정제** (`curate.py`, 2026-12-02 지적 "새로운 게 올라왔다고만 주면 안 돼" 반영) — 두 단계.
  1. 수집(Actions `normal`, 07:41) — 새 항목마다 원문(모델 카드의 소개·벤치·라이선스 절, 연결 논문 초록, 논문 초록,
     릴리스 노트+저장소 라이선스, PR 본문, 리더보드 변경분)과 공식 리더보드 기준표(OCR = OmniDocBench README,
     L2 = RouterArena README, 특화 툴 = BFCL CSV — 매번 새로 읽음)를 `data/inbox.json` 에 올린다. 이 단계는 소식을 보내지 않는다.
  2. 요약(예약 Claude 작업 "기술 레이더 선별·요약", 07:52) — [`BRIEF_RULES.md`](BRIEF_RULES.md) 대로 항목마다
     **무엇 · SOTA 대비(릴리스는 성능 변화) · 핵심 차이 · 우리 과제** 와 중요도 1~5를 `data/briefs.json` 에 쓰고,
     `radar.py --mode check` 로 점검한 뒤 `tech_radar/.run` 을 `send <날짜>` 로 바꿔 push 한다.
  3. 발송(Actions `send`) — 근거에 없는 숫자가 든 문장은 지우고(반올림만 허용) 중요도 3 이상만 보낸다(5 는 [주목]).
     나머지는 '제외 N건: 이름(사유)' 한 줄. 같은 저장소 잇단 릴리스는 최신 하나로.
     항목마다 머리줄 맨 앞에 `발표 MM/DD`(KST)를 붙인다(2026-12-04 지적) — 논문=arXiv 게재 · 릴리스=공개 · PR=등록 ·
     모델=지켜보는 조직은 마지막 수정 시각(비공개로 만들고 나중에 공개하는 일이 많아서), 그 밖은 생성 시각.
  - 요약이 없으면 나열해서 보내지 않는다. 요약이 빠진 항목은 이틀까지 다시 다루고 접는다. 요약 단계가 이틀 연속 비면 경보 1회.
  - 텔레그램 연결 실패·429·5xx 는 2·10·30·60초 뒤 다시 보낸다(일일·주간 공통, 2026-12-23 연결이 한 번 끊겨 7건 중 2건이 빠진 일).
    보낸 뒤 응답만 못 받은 경우는 이미 전달됐을 수 있어 다시 보내지 않는다. 그래도 빠진 주제가 있으면 `tech_radar/.run` 을
    `send <날짜> resume` 으로 push — 같은 날 이미 나간 주제는 건너뛰고 빠진 주제만 보낸다.
- **주간 요약** (2026-12-14 요청 "매주 월요일에는 직전 한주 요약해서 가장 중요한 정보들만 모아서 다시 한번 보내줘") — 일일 발송은 그대로.
  1. 보관(Actions `send`) — 실제로 보낸 항목(중요도 3 이상)을 검증된 요약 그대로 `data/archive.json` 에 쌓는다(21일 보관).
  2. 선별(예약 Claude 작업 "기술 레이더 주간 요약", 월요일 아침) — [`WEEKLY_RULES.md`](WEEKLY_RULES.md) 대로 지난주(월~일)
     보관분에서 핵심(최대 10건·주제당 3건)과 주제별 이번 주 한 줄을 `data/weekly.json` 에 쓰고 `radar.py --mode weekly_check` 로
     점검한 뒤 `tech_radar/.run` 을 `weekly <날짜>` 로 push 한다.
  3. 발송(Actions `weekly`) — picks·한 줄을 다시 검증해(지난주 발송분이 아닌 항목·상한 밖·근거 없는 숫자는 뺌) 보낸다.
     항목 줄은 일일 메시지와 같은 모양, 길면 여러 통(1/2). weekly.json 이 없거나 틀리면 중요도 순 기본 선별로 보내고 그렇다고 적는다.
     같은 주는 한 번만. 결과는 `data/weekly_latest.json` 에만 쓴다(일일 상태 파일과 분리). 메일 사본은 예약 작업이 보낸다.
  - 새 시크릿 없음. (GitHub Models 로 요약하려 했으나 2026-07-30 서비스가 종료돼 이 구조로 바꿈.)
- **규칙**: 발송 창 KST 07:00~12:00 의 첫 실행만 처리(하루 1회) · 주제별 별도 메시지 · 보낼 항목 없으면 안 보냄 ·
  매월 첫 월요일에 보낸 것이 없으면 생존 신고 1회 · 수집이 2회 연속 전부 실패할 때만 경보.
- **실행**: `.github/workflows/tech-radar.yml`. 아침에는 Brief Conductor 가 07:41 에 깨운다(cron 07:53 은 예비).
  공개 레포라 Actions 비용 없음. 시크릿 `WORK_BOT_TOKEN` + 기존 `TELEGRAM_CHAT_ID`.
- **모드**(Run workflow 또는 `tech_radar/.run` 첫 단어): `normal`(수집→inbox) · `dry_run`(수집 미리보기) · `bootstrap`(첫 알림) ·
  `force`(창 무시 수집) · `redo`(오늘 본 항목도 다시 모아 오늘 치를 다시 받을 때) · `redo_dry` · `send`(inbox+요약 → 발송) ·
  `check`(요약 점검, 로컬 전용) · `weekly`(지난주 보관분+weekly.json → 주간 요약 발송) · `weekly_check`(주간 후보·점검·미리보기, 로컬 전용).
- **조정**: 키워드·조직·저장소, 선별 기준(`brief.min_importance`)·요약 대상 상한·우리 과제 설명(`focus`)·기준표(`reference`)는
  `settings.json`, 요약 문체·규칙은 `BRIEF_RULES.md` 만 고치면 된다.
- **산출**: `data/inbox.json`(오늘 요약 재료) · `data/briefs.json`(요약) · `data/state.json`(본 항목·처리일·발송 기록·요약 재시도) ·
  `data/latest.json`(마지막 단계 결과 — send 면 선별 결과·메시지·message_id) · `data/archive.json`(발송분 보관, 주간 요약 재료) ·
  `data/weekly.json`(주간 선별) · `data/weekly_latest.json`(주간 발송 결과 — 주·선별·메시지·message_id)
- **로컬 점검**: `python tech_radar/radar.py --mode dry_run --now 2026-12-02T07:45` ·
  테스트 `python -m unittest discover -s tech_radar/tests`
