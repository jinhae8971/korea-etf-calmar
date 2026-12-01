"""tech_radar 선별·정제 단계 테스트 — 원문 발췌·기준표 파싱·수치 검증·모델 호출 대체·메시지 형식 (네트워크 없음)."""
import os
import re
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import curate  # noqa: E402
import radar  # noqa: E402
from test_radar import FakeHttp, FakeLLM, brief  # noqa: E402

KST = radar.KST
CFG = radar.load_json(radar.SETTINGS)
OCR = next(t for t in CFG["topics"] if t["id"] == "ocr")
L2 = next(t for t in CFG["topics"] if t["id"] == "l2")
NOW = datetime(2026, 12, 2, 7, 45, tzinfo=KST)

CARD = """---
license: other
base_model: Qwen/Qwen3.5-4B
---
<p align="center"><img src="logo.png"/> <a href="https://x">Blog</a></p>

OCRia-1 is a 4B vision-language model for document parsing. It reads a page image and writes Markdown.

## Installation
pip install something-long

## Benchmarks
| Model | olmOCR-bench | PulseBench-Tab |
|---|---:|---:|
| Infinity-Parser2-Pro (35B) | 90.2 | 82 |
| **OCRia-1 (4B)** | **90.5** | **84** |

## Citation
@article{x}
"""

ODB = """## Updates

[2026/11/26] Added Sangfor-OCR leaderboard results.

[2026/11/23] Added OvisOCR3 leaderboard results.

- [End-to-End Evaluation](#end-to-end-evaluation)

### End-to-End Evaluation

<table>
<caption>Comprehensive evaluation of document parsing on OmniDocBench (v1.6_full)</caption>
<thead><tr><th>Model Name</th><th>Methods</th><th>Size</th><th>Overall&#x2191;</th><th>Text<sup>Edit</sup>&#x2193;</th>
<th>Formula<sup>CDM</sup>&#x2191;</th><th>Table<sup>TEDS</sup>&#x2191;</th><th>Table<sup>TEDS-S</sup>&#x2191;</th>
<th>Read Order<sup>Edit</sup>&#x2193;</th></tr></thead>
<tbody>
<tr><td>Youtu-Parsing-Omni</td><td>Omni-modal Parser</td><td>5B</td><td><ins>97.11</ins></td><td>0.026</td><td>96.84</td><td><strong>97.13</strong></td><td>98.55</td><td>0.11</td></tr>
<tr><td>Sangfor-OCR</td><td>Specialized VLMs</td><td>1.2B</td><td><strong>97.12</strong></td><td>0.0288</td><td>98.5932</td><td>95.6527</td><td>97.5051</td><td>0.1174</td></tr>
""" + "".join(f"<tr><td>Filler-{i}</td><td>Specialized VLMs</td><td>1B</td><td>{90 - i}.00</td><td>0.05</td><td>90</td><td>90</td><td>90</td><td>0.2</td></tr>\n"
              for i in range(10)) + """<tr><td>MinerU2.5-Pro</td><td>Specialized VLMs</td><td>1.2B</td><td>75.75</td><td>0.036</td><td>97.45</td><td>93.42</td><td>95.92</td><td>0.120</td></tr>
<tr><td>Broken row</td><td>x</td><td>1B</td><td>-</td><td></td><td></td><td></td><td></td><td></td></tr>
</tbody>
</table>
"""

ARENA = """# Current Leaderboard

| Rank | Router | Affiliation | Acc-Cost Arena | Accuracy | Cost/1K Queries | Optimal Selection | Optimal Cost | Optimal Accuracy | Latency | Robustness |
|------|--------------------|-----------------------------|--------|----------|---------|-----------------|--------------|----------------|---------|------------|
| 🥇 | [Divyam](https://divyam.ai) | 👤&nbsp;[@samikd](https://github.com/samikd) | 77.19 | 80.83 | $0.66 | 17.06 | 19.96 | 93.29 | — | 75.71 |
| 🥈 | [BizRouter](https://bizrouter.ai) | 💼&nbsp;BizRouter | 77.08 | 81.66 | $1.00 | — | — | — | — | 97.38 |
| 10 | [vLLM‑SR](https://vllm-semantic-router.com/)&nbsp;[[Code]](https://github.com/vllm-project/semantic-router)&nbsp;[[HF]](https://huggingface.co/llm-semantic-router) | 🎓&nbsp;vLLM SR Team | 74.24 | 77.30 | $0.67 | 20.40 | 29.18 | 89.37 | — | 67.62 |
| 4 | [R\\*\\*2: Reasonometry Router]() | 👤&nbsp;[@sashakolpakov](https://github.com/sashakolpakov) | 76.16 | 78.97 | $0.48 | — | — | — | — | 99.76 |

> **Under review:** something
"""


def model_item(mid="llamaindex/OCRia-1", likes=286, arx="2611.00092"):
    return radar.Item(f"hf:{mid}", "ocr", "model", mid, f"https://huggingface.co/{mid}", NOW - timedelta(days=2), likes,
                      ["라이선스 별도 확인", "5.17B", f"좋아요 {likes}", f"논문 {arx}"],
                      {"tags": ["base_model:Qwen/Qwen3.5-4B", "license:other", f"arxiv:{arx}"], "arxiv": [arx],
                       "pipeline": "image-text-to-text"})


def release_item(repo, tag, days, body="Bug fixes."):
    return radar.Item(f"gh-rel:{repo}@{tag}", "ocr", "release", f"{repo} {tag}", f"https://github.com/{repo}/releases/tag/{tag}",
                      NOW - timedelta(days=days), 0, [(NOW - timedelta(days=days)).strftime("%m/%d")],
                      {"repo": repo, "body": body})


class TextTest(unittest.TestCase):
    def test_focus_card_keeps_intro_and_benchmarks(self):
        txt = curate.focus_card(CARD, 9000)
        self.assertIn("OCRia-1 is a 4B vision-language model", txt)
        self.assertIn("OCRia-1 (4B) | 90.5 | 84", txt)          # 표는 셀 단위로 남는다
        self.assertNotIn("pip install", txt)                       # 설치·인용 절은 뺀다
        self.assertNotIn("@article", txt)
        self.assertNotIn("license: other", txt)                    # 앞머리(태그로 이미 앎)
        self.assertNotIn("<img", txt)
        self.assertLessEqual(len(curate.focus_card(CARD * 30, 2000)), 2400)

    def test_md_to_text_html_table(self):
        self.assertEqual(curate.md_to_text("<tr><td>A</td><td>1.5</td></tr><tr><td>B</td><td>2</td></tr>"), "A | 1.5\nB | 2")

    def test_parse_json_obj(self):
        self.assertEqual(curate.parse_json_obj('```json\n{"importance": 4}\n```')["importance"], 4)
        with self.assertRaises(ValueError):
            curate.parse_json_obj("no json here")


class ReferenceTest(unittest.TestCase):
    def test_omnidocbench(self):
        ref = curate.parse_omnidocbench(ODB)
        self.assertEqual(ref["version"], "v1.6_full")
        self.assertEqual(ref["updated"], "2026-11-26")
        self.assertEqual([r["name"] for r in ref["rows"][:2]], ["Sangfor-OCR", "Youtu-Parsing-Omni"])   # Overall 순으로 다시 정렬
        self.assertEqual(ref["rows"][0]["rank"], 1)
        self.assertEqual(ref["rows"][0]["table_teds"], "95.6527")                                     # TEDS-S 와 섞이지 않음
        self.assertNotIn("Broken row", [r["name"] for r in ref["rows"]])
        self.assertEqual(curate.ref_headline(ref), "기준표: OmniDocBench v1.6_full 1위 Sangfor-OCR Overall 97.12 (11/26 갱신)")

    def test_routerarena(self):
        ref = curate.parse_routerarena(ARENA)
        names = [r["name"] for r in ref["rows"]]
        self.assertEqual(names[0], "Divyam")
        self.assertEqual(ref["rows"][0]["aff"], "@samikd")
        self.assertIn("vLLM‑SR", names)
        self.assertIn("R**2: Reasonometry Router", names)
        self.assertEqual([r["rank"] for r in ref["rows"]], [1, 2, 4, 10])
        self.assertEqual(curate.ref_headline(ref), "기준표: RouterArena 1위 Divyam Acc-Cost Arena 77.19")

    def test_reference_block_family_and_absent(self):
        ref = curate.parse_omnidocbench(ODB)
        ref["top"] = 5
        blk = curate.reference_block(ref, "opendatalab/MinerU mineru-4.3.0-released")
        self.assertIn("[기준표 중 이 항목과 같은 계열]", blk)                 # 상위 밖이어도 같은 계열 행은 붙인다
        self.assertIn("MinerU2.5-Pro (1.2B, Specialized VLMs) Overall 75.75", blk)
        self.assertIn("(이 항목은 기준표에 아직 없음)", curate.reference_block(ref, "llamaindex/OCRia-1"))
        arena = curate.parse_routerarena(ARENA)
        arena["top"] = 2
        self.assertIn("vLLM‑SR", curate.reference_block(arena, "vllm-project/semantic-router v0.4.0"))

    def test_load_reference_failure_is_soft(self):
        log = []
        h = FakeHttp([("raw.githubusercontent.com", RuntimeError("HTTP 404"))])
        self.assertIsNone(curate.load_reference(OCR, h, log.append))
        self.assertTrue(any("기준표" in x for x in log))


class VerifyTest(unittest.TestCase):
    def test_numbers_must_come_from_evidence(self):
        pool = curate.number_pool("OCRia-1 85.24 vs 78.50, 2,078 pages, rank 7 of 61")
        s = {"what": "4B 문서 VLM", "perf": "ParseBench 2 85.24 vs 78.50 (자체 발표)", "diff": "2078쪽", "for_us": ""}
        self.assertEqual(curate.verify(s, pool), [])
        s = {"what": "x", "perf": "85.2 로 61개 중 7위", "diff": "", "for_us": ""}       # 반올림·한 자리 정수 허용
        self.assertEqual(curate.verify(s, pool), [])
        s = {"what": "x", "perf": "기존보다 +6.74 높음", "diff": "1,288px 입력", "for_us": ""}
        removed = curate.verify(s, pool)
        self.assertEqual([k for k, _ in removed], ["perf", "diff"])
        self.assertEqual(s["perf"], curate.NO_BENCH)                             # 계산한 차이는 지운다
        self.assertEqual(s["diff"], "")
        self.assertEqual(curate.numbers("Qwen3.5-4B 와 PaddleOCR-VL-1.6"), ["4", "1.6"])   # 글자에 붙은 3.5 는 이름으로 보고 뺀다


class FakeModelsHttp(FakeHttp):
    """GitHub Models 응답 대본: [(코드, 페이로드, 헤더)] 를 차례로 돌려준다."""

    def __init__(self, script):
        super().__init__([])
        self.script, self.bodies, self.slept = list(script), [], []
        self.sleep = self.slept.append

    def post_json(self, url, obj, headers=None, timeout=90):
        self.bodies.append(obj)
        return self.script.pop(0)


def ok(content):
    return 200, {"choices": [{"message": {"content": content}}]}, {}


class GHModelsTest(unittest.TestCase):
    def test_rate_limit_falls_back_to_next_model(self):
        h = FakeModelsHttp([(429, {"error": {"code": "RateLimitReached", "message": "rate limit"}}, {"Retry-After": "5"}),
                            (429, {"error": {"message": "rate limit"}}, {"Retry-After": "86400"}),
                            ok('{"importance": 4, "what": "a"}')])
        llm = curate.GHModels(h, "tok", ["openai/gpt-4.1", "openai/gpt-4.1-mini"], 7, out=lambda *_: None)
        self.assertEqual(llm.chat_json("s", "u")["importance"], 4)
        self.assertEqual(llm.used, "openai/gpt-4.1-mini")
        self.assertEqual([b["model"] for b in h.bodies], ["openai/gpt-4.1", "openai/gpt-4.1", "openai/gpt-4.1-mini"])
        self.assertIn(5, h.slept)                                   # Retry-After 를 지킨다
        self.assertEqual(h.bodies[0]["response_format"], {"type": "json_object"})

    def test_non_json_200_is_reported_not_crash(self):
        bad = (200, radar.json_body(b"<html>sign in</html>", {"Content-Type": "text/html"}, "https://x"), {})
        h = FakeModelsHttp([bad, bad, bad, bad, bad, bad])
        log = []
        llm = curate.GHModels(h, "t", ["m1", "m2"], 0, out=log.append)
        with self.assertRaises(curate.LLMError) as cm:
            llm.chat_json("s", "u")
        self.assertIn("JSON 아닌 응답(type text/html", str(cm.exception))
        self.assertEqual(len(h.bodies), 6)                          # 모델마다 3번까지 다시
        self.assertEqual(radar.json_body(b"", {}), {"message": "빈 응답"})
        self.assertEqual(radar.json_body(b'\xef\xbb\xbf{"a": 1}', {}), {"a": 1})

    def test_permission_error_is_fatal_and_token_hidden(self):
        h = FakeModelsHttp([(403, {"error": {"message": "no models permission for ghs_SECRET123456"}}, {})])
        llm = curate.GHModels(h, "ghs_SECRET123456", ["openai/gpt-4.1"], 0, out=lambda *_: None)
        with self.assertRaises(curate.LLMError) as cm:
            llm.chat_json("s", "u")
        self.assertTrue(cm.exception.fatal)
        self.assertIn("models: read", str(cm.exception))
        self.assertNotIn("SECRET123456", str(cm.exception))

    def test_response_format_unsupported_retries_without_it(self):
        h = FakeModelsHttp([(400, {"error": {"message": "response_format is not supported"}}, {}),
                            ok('{"importance": 3}')])
        llm = curate.GHModels(h, "t", ["m1"], 0, out=lambda *_: None)
        self.assertEqual(llm.chat_json("s", "u")["importance"], 3)
        self.assertNotIn("response_format", h.bodies[1])

    def test_too_long_shrinks_evidence(self):
        h = FakeModelsHttp([(413, {"error": {"code": "tokens_limit_reached", "message": "Request body too large"}}, {}),
                            ok('{"importance": 5, "what": "OCRia-1", "perf": "olmOCR-bench 90.5 vs 90.2 (자체 발표)"}')])
        llm = curate.GHModels(h, "t", ["m1"], 0, out=lambda *_: None)
        ev = curate.focus_card(CARD, 9000) + "\n" + "filler " * 600
        s = curate.summarize(model_item(), ev, None, OCR, llm, CFG, out=lambda *_: None)
        self.assertEqual(s["importance"], 5)
        self.assertEqual(s["perf"], "olmOCR-bench 90.5 vs 90.2 (자체 발표)")      # 근거에 있는 수치는 그대로
        self.assertLess(len(h.bodies[1]["messages"][1]["content"]), len(h.bodies[0]["messages"][1]["content"]))


class CurateTest(unittest.TestCase):
    def test_prompt_has_focus_reference_and_rules(self):
        llm = FakeLLM([("OCRia-1", brief(5, "LlamaIndex 의 4B 문서 VLM"))])
        h = FakeHttp([("/raw/main/README.md", CARD.encode()),
                      ("api/papers/2611.00092", {"summary": "We introduce OCRia-1, a 4B VLM for document parsing."})])
        ref = curate.parse_omnidocbench(ODB)
        ref["top"] = 10
        res = curate.curate_topic(OCR, [model_item()], h, llm, ref, CFG, out=lambda *_: None)
        self.assertEqual(len(res.kept), 1)
        user = llm.prompts[0]
        self.assertIn("[모델 카드 발췌]", user)
        self.assertIn("OCRia-1 (4B) | 90.5 | 84", user)
        self.assertIn("[연결된 논문 2611.00092 초록]", user)
        self.assertIn("base_model: Qwen/Qwen3.5-4B", user)
        self.assertIn("[기준표] OmniDocBench v1.6_full 공식 리더보드(2026-11-26 갱신)", user)
        self.assertIn("(이 항목은 기준표에 아직 없음)", user)

    def test_keep_drop_group_and_order(self):
        items = [release_item("docling-project/docling-core", "v2.109.0", 1, "Fixed typing."),
                 release_item("docling-project/docling-core", "v2.108.0", 3, "Added a field."),
                 model_item(),
                 radar.Item("arxiv:2611.1", "ocr", "paper", "A New Table Parser", "https://arxiv.org/abs/2611.1",
                            NOW - timedelta(days=1), 9, ["12/01"], {"abstract": "We parse tables. TEDS 93.1."})]
        llm = FakeLLM([("이름: llamaindex/OCRia-1", brief(4, "4B VLM")), ("A New Table Parser", brief(5, "표 파서", "TEDS 93.1 (자체 발표)")),
                       ("docling-core v2.109.0", {"importance": 2, "drop_reason": "타입 수정 위주"})])
        res = curate.curate_topic(OCR, items, FakeHttp([]), llm, None, CFG, out=lambda *_: None)
        self.assertEqual([i.title for i, _ in res.kept], ["A New Table Parser", "llamaindex/OCRia-1"])   # 중요도 순
        self.assertEqual([(i.title, r) for i, r in res.dropped], [("docling-project/docling-core v2.109.0", "타입 수정 위주")])
        self.assertEqual([i.title for i in res.covered], ["docling-project/docling-core v2.108.0"])      # 같은 저장소 이전 릴리스는 묶음
        self.assertIn("+이전 1개", res.dropped[0][0].facts)
        self.assertIn("Added a field.", llm.prompts[-1])                                             # 묶인 릴리스 노트도 근거로
        self.assertEqual(set(res.judged_ids()), {i.id for i in items})

    def test_release_evidence_has_custom_license(self):
        import base64
        lic = "## MinerU Open Source License\nApache 2.0 with additional terms: commercial license if monthly revenue exceeds USD 20 million."
        h = FakeHttp([("repos/opendatalab/MinerU/license", {"license": {"spdx_id": "NOASSERTION"},
                                                              "content": base64.b64encode(lic.encode()).decode()}),
                      ("repos/docling-project/docling-core/license", {"license": {"spdx_id": "MIT"}, "content": ""})])
        ev = curate.gather_evidence(release_item("opendatalab/MinerU", "mineru-4.3.0-released", 1, "Table parsing improved."), h, 9000)
        self.assertIn("Table parsing improved.", ev)
        self.assertIn("monthly revenue exceeds USD 20 million", ev)
        ev = curate.gather_evidence(release_item("docling-project/docling-core", "v2.109.0", 1), h, 9000)
        self.assertIn("[저장소 라이선스] MIT", ev)

    def test_cap_and_fatal_error(self):
        items = [model_item(f"org/ocr-{i}", likes=100 - i) for i in range(4)]
        cfg = dict(CFG, brief=dict(CFG["brief"], max_llm_calls_per_topic=2))
        res = curate.curate_topic(OCR, items, FakeHttp([]), FakeLLM([("ocr-", brief(3, "x"))]), None, cfg, out=lambda *_: None)
        self.assertEqual(len(res.kept), 2)
        self.assertEqual(len(res.skipped), 2)                      # 상한 밖은 다음 실행으로
        res = curate.curate_topic(OCR, items, FakeHttp([]), FakeLLM(fail_all="x"), None, CFG, out=lambda *_: None)
        self.assertEqual(len(res.failed), 4)

        class Fatal(FakeLLM):
            def chat_json(self, system, user, max_tokens=900):
                self.calls += 1
                raise curate.LLMError("권한 없음", fatal=True)
        f = Fatal()
        res = curate.curate_topic(OCR, items, FakeHttp([]), f, None, CFG, out=lambda *_: None)
        self.assertEqual((f.calls, len(res.failed)), (1, 4))        # 권한 문제는 한 번만 부딪히고 멈춘다
        res = curate.curate_topic(OCR, items, FakeHttp([]), None, None, CFG, out=lambda *_: None)
        self.assertEqual(len(res.failed), 4)

    def test_unverified_number_removed_in_summary(self):
        llm = FakeLLM([("OCRia-1", brief(5, "4B VLM", "OmniDocBench 98.9 로 1위 (자체 발표)", "차트를 표로"))])
        log = []
        res = curate.curate_topic(OCR, [model_item()], FakeHttp([("/raw/main/README.md", CARD.encode())]), llm, None, CFG, log.append)
        s = res.kept[0][1]
        self.assertEqual(s["perf"], curate.NO_BENCH)                  # 카드에 없는 98.9 → 지움
        self.assertEqual(s["diff"], "차트를 표로")
        self.assertTrue(any("[검증]" in x and "98.9" in x for x in log))


class MessageTest(unittest.TestCase):
    def brief_of(self, n_kept=2):
        b = curate.Brief()
        b.kept = [(model_item(), dict(brief(5, "LlamaIndex 의 4B 문서 VLM <b>", "olmOCR-bench 90.5 vs 90.2 (자체 발표)",
                                            "차트 → 데이터 표", "라이선스 확인 필요 & 상업 제한"), removed=[]))]
        for i in range(n_kept - 1):
            b.kept.append((release_item("opendatalab/MinerU", f"mineru-4.{i}.0-released", 1),
                           dict(brief(3, "MinerU 새 버전", diff="새 백엔드"), removed=[])))
        b.dropped = [(model_item("opendatalab/MinerU-HTML-v1.1-qwen3.5-0.8B-compact", 4), "웹 HTML 본문 추출용")]
        return b

    def test_format(self):
        ref = curate.parse_omnidocbench(ODB)
        msg = curate.build_brief(OCR, self.brief_of(), 3, ref, NOW, note="일부 수집 실패: arXiv 2건")
        self.assertTrue(msg.startswith("<b>OCR·문서 파싱 신기술</b> · 12/02(수)\n후보 3건 중 2건 선별\n"
                                       "기준표: OmniDocBench v1.6_full 1위 Sangfor-OCR Overall 97.12 (11/26 갱신)"))
        self.assertIn("<b>1. [주목] llamaindex/OCRia-1</b> · 라이선스 별도 확인 · 5.17B · 좋아요 286", msg)
        self.assertNotIn("논문 2611.00092 ·", msg)                      # 논문은 링크로
        self.assertIn("무엇 — LlamaIndex 의 4B 문서 VLM &lt;b&gt;", msg)
        self.assertIn("SOTA 대비 — olmOCR-bench 90.5 vs 90.2 (자체 발표)", msg)
        self.assertIn("우리 과제 — 라이선스 확인 필요 &amp; 상업 제한", msg)
        self.assertIn('<a href="https://huggingface.co/llamaindex/OCRia-1">모델</a> · <a href="https://arxiv.org/abs/2611.00092">논문</a>', msg)
        self.assertIn("<b>2. MinerU mineru-4.0.0-released</b>", msg)
        self.assertIn("핵심 변경 — 새 백엔드", msg)                       # 릴리스는 변경 이름표
        self.assertIn("성능 변화 — 공개 벤치 수치 없음", msg)
        self.assertIn("제외 1건: MinerU-HTML-v1.1-qwen3.5-0.8B-compact(웹 HTML 본문 추출용)", msg)
        self.assertTrue(msg.endswith("일부 수집 실패: arXiv 2건"))

    def test_length_limit_moves_low_items_to_excluded(self):
        b = self.brief_of(14)
        for _, s in b.kept:
            s["what"] = "가" * 85
            s["diff"] = "나" * 85
        msg = curate.build_brief(OCR, b, 15, None, NOW, limit=1500)
        self.assertLessEqual(len(re.sub(r"<[^>]+>", "", msg)), 1500)
        self.assertIn("(중요도 낮아 생략)", msg)
        self.assertIn("[주목] llamaindex/OCRia-1", msg)                # 가장 중요한 것은 남는다


if __name__ == "__main__":
    unittest.main(verbosity=1)
