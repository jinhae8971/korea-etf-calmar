# -*- coding: utf-8 -*-
"""Publish the AI security weekly brief.

python3 publish.py <week> <narrative.json> [--resend] [--no-send]
  docs/ai-security/<week>/{index.html,chart.png} + docs/ai-security/index.html (redirect)
  ai_security/data/latest.json outbox -> push -> Brief Hub (source ai_security) sends chart + text -> waits for "SENT OK"
  --no-send: page and engine backup only (outbox untouched)
"""
import argparse, atexit, json, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render  # noqa: E402

REPO = "jinhae8971/korea-etf-calmar"
CLONE = tempfile.mkdtemp(prefix="kec_aisec_")
atexit.register(shutil.rmtree, CLONE, True)
KST = timezone(timedelta(hours=9))
LIMIT = 1300


def sh(*cmd, check=True):
    r = subprocess.run(cmd, cwd=CLONE, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("week"); ap.add_argument("narrative")
    ap.add_argument("--resend", action="store_true"); ap.add_argument("--no-send", action="store_true")
    ap.add_argument("--maps-only", action="store_true", help="send only the valuation and SMH maps (implies a new outbox id)")
    a = ap.parse_args()
    d, n, text, caption = render.main(a.week, a.narrative)
    if d.get("stale"):
        sys.exit("data is stale: rerun collect.py")
    if len(text) > LIMIT:
        sys.exit(f"text {len(text)} chars > {LIMIT}: shorten news/read/next")
    odir = os.path.join(HERE, "out", a.week)
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "main", f"https://github.com/{REPO}", CLONE], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"clone failed (add_repo {REPO} push first?): {r.stderr.strip()[:300]}")
    base = os.path.join(CLONE, "docs", "ai-security")
    os.makedirs(os.path.join(base, a.week), exist_ok=True)
    imgs = [f for f in ("scorecard.png", "valmap.png", "rs_smh.png", "chart.png") if os.path.exists(os.path.join(odir, f)) and (f in ("chart.png", "scorecard.png") or d.get("_" + {"valmap.png": "valmap", "rs_smh.png": "rsmap"}[f]))]
    for f in ["index.html"] + imgs:
        shutil.copy(os.path.join(odir, f), os.path.join(base, a.week, f))
    if a.maps_only:                                        # one-off: send only the valuation / SMH maps with their text sections
        imgs = [f for f in imgs if f in ("valmap.png", "rs_smh.png")]
        text = f"<b>AI 보안 수혜주 주간</b> {render.md(d['week'])} 종가 · 추가 지표" + "\n".join(render.val_lines(d) + render.rs_lines(d)) + f"\n\n<a href=\"{render.PAGE}{a.week}/\">종목별 표·출처</a> · 매수·매도 추천이 아닌 참고 자료"
        caption = "<b>AI 보안 수혜주</b> 이익 대비 주가 맵 · SMH 대비 강도"
    open(os.path.join(base, "index.html"), "w").write(
        f"<!doctype html><meta charset='utf-8'><meta http-equiv='refresh' content='0; url={a.week}/'><a href='{a.week}/'>최신 AI 보안 수혜주 주간</a>")
    eng = os.path.join(CLONE, "ai_security", "engine")
    os.makedirs(os.path.join(eng, "narratives"), exist_ok=True)
    for f in os.listdir(HERE):
        if f.endswith((".py", ".md")) or f == "settings.json":
            shutil.copy(os.path.join(HERE, f), os.path.join(eng, f))
    shutil.copy(a.narrative, os.path.join(eng, "narratives", f"{a.week}.json"))
    shutil.copy(os.path.join(odir, "data.json"), os.path.join(eng, "narratives", f"{a.week}.data.json"))
    oid = f"ai_security:{a.week}" + (f":r{datetime.now(KST):%H%M}" if (a.resend or a.maps_only) else "")
    if not a.no_send:
        os.makedirs(os.path.join(CLONE, "ai_security", "data"), exist_ok=True)
        json.dump({"as_of_kst": datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00"), "week": a.week, "report": f"{render.PAGE}{a.week}/",
                   "outbox": {"id": oid, "kind": "weekly", "text": text, "caption": caption, "photos": [f"docs/ai-security/{a.week}/{f}" for f in imgs]}},
                  open(os.path.join(CLONE, "ai_security", "data", "latest.json"), "w"), ensure_ascii=False, indent=1)
    sh("git", "add", "docs/ai-security", "ai_security")
    if sh("git", "status", "--porcelain"):
        sh("git", "commit", "-m", f"data(ai-security): {a.week} weekly")
        for i in range(4):
            try:
                sh("git", "-c", "push.negotiate=true", "push", "origin", "HEAD:main"); break
            except RuntimeError:
                if i == 3:
                    raise
                sh("git", "pull", "--rebase", "--depth", "1", "origin", "main", check=False); time.sleep(5)
        print("pushed", sh("git", "rev-parse", "--short", "HEAD"), oid)
    if a.no_send:
        print("PAGE OK", f"{render.PAGE}{a.week}/"); return
    for _ in range(40):
        time.sleep(15)
        sh("git", "fetch", "--depth", "1", "origin", "main")
        try:
            st = json.loads(sh("git", "show", "origin/main:brief_hub/data/sent.json"))
        except Exception:  # noqa: BLE001
            st = {}
        if st.get("ai_security", {}).get("last_key") == oid:
            print("SENT OK", oid, "·", f"{render.PAGE}{a.week}/"); return
    sys.exit(f"hub did not record {oid} in sent.json — check Actions > Brief Hub (밤 22~07시 KST에는 허브가 보내지 않음)")


if __name__ == "__main__":
    main()
