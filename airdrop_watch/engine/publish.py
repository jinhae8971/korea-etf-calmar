# -*- coding: utf-8 -*-
"""Publish the perp airdrop watch weekly brief.

python3 publish.py <date> <narrative.json> [--resend] [--no-send]
  docs/airdrop-watch/{index.html,card.png,trend.png} (최신판 덮어쓰기)
  airdrop_watch/data/latest.json outbox -> push -> Brief Hub (source airdrop_watch) sends card + text -> waits for "SENT OK"
  --no-send: page and engine backup only (outbox untouched)
"""
import argparse, atexit, json, os, shutil, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render  # noqa: E402

REPO = "jinhae8971/korea-etf-calmar"
CLONE = tempfile.mkdtemp(prefix="kec_airdrop_")
atexit.register(shutil.rmtree, CLONE, True)
KST = timezone(timedelta(hours=9))
LIMIT = 900


def sh(*cmd, check=True):
    r = subprocess.run(cmd, cwd=CLONE, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("week", help="date of collect.py run (YYYY-MM-DD)"); ap.add_argument("narrative")
    ap.add_argument("--resend", action="store_true"); ap.add_argument("--no-send", action="store_true")
    a = ap.parse_args()
    d, n, text, caption = render.main(a.week, a.narrative)
    if d["prices"].get("LIT") is None or not d["prices"].get("USDTKRW"):
        sys.exit(f"price missing {d['errors']}: rerun collect.py")
    if len(text) > LIMIT:
        sys.exit(f"text {len(text)} chars > {LIMIT}: shorten headline/status/todo")
    odir = os.path.join(HERE, "out", a.week)
    cfgv = json.load(open(os.path.join(HERE, "venues.json"), encoding="utf-8"))
    r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "main", f"https://github.com/{REPO}", CLONE], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"clone failed (add_repo {REPO} push first?): {r.stderr.strip()[:300]}")
    base = os.path.join(CLONE, "docs", "airdrop-watch")          # 한 주소에 최신판을 덮어쓴다(추이는 페이지 안 표)
    os.makedirs(base, exist_ok=True)
    imgs = ["card.png"]
    for f in ("index.html", "card.png", "trend.png"):
        shutil.copy(os.path.join(odir, f), os.path.join(base, f))
    eng = os.path.join(CLONE, "airdrop_watch", "engine")
    os.makedirs(os.path.join(eng, "narratives"), exist_ok=True)
    for f in os.listdir(HERE):
        if f.endswith((".py", ".md", ".json")):
            shutil.copy(os.path.join(HERE, f), os.path.join(eng, f))
    shutil.copy(a.narrative, os.path.join(eng, "narratives", f"{a.week}.json"))
    shutil.copy(os.path.join(odir, "data.json"), os.path.join(eng, "narratives", f"{a.week}.data.json"))
    oid = f"airdrop_watch:{a.week}" + (f":r{datetime.now(KST):%H%M}" if a.resend else "")
    if not a.no_send:
        os.makedirs(os.path.join(CLONE, "airdrop_watch", "data"), exist_ok=True)
        json.dump({"as_of_kst": datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00"), "week": a.week, "report": render.PAGE, "total": d["total"], "venues": {k: {"status": cfgv["venues"][k]["status"], "tge_date": cfgv["venues"][k]["tge_date"], "points": x["points"], "ref_usd": x["ref_usd"]} for k, x in d["venues"].items()},
                   "outbox": {"id": oid, "kind": "weekly", "text": text, "caption": caption, "photos": [f"docs/airdrop-watch/{f}" for f in imgs]}},
                  open(os.path.join(CLONE, "airdrop_watch", "data", "latest.json"), "w"), ensure_ascii=False, indent=1)
    sh("git", "add", "docs/airdrop-watch", "airdrop_watch")
    if sh("git", "status", "--porcelain"):
        sh("git", "commit", "-m", f"data(airdrop-watch): {a.week} weekly")
        for i in range(4):
            try:
                sh("git", "-c", "push.negotiate=true", "push", "origin", "HEAD:main"); break
            except RuntimeError:
                if i == 3:
                    raise
                sh("git", "pull", "--rebase", "--depth", "1", "origin", "main", check=False); time.sleep(5)
        print("pushed", sh("git", "rev-parse", "--short", "HEAD"), oid)
    if a.no_send:
        print("PAGE OK", render.PAGE); return
    for _ in range(40):
        time.sleep(15)
        sh("git", "fetch", "--depth", "1", "origin", "main")
        try:
            st = json.loads(sh("git", "show", "origin/main:brief_hub/data/sent.json"))
        except Exception:  # noqa: BLE001
            st = {}
        if st.get("airdrop_watch", {}).get("last_key") == oid:
            print("SENT OK", oid, "·", render.PAGE); return
    sys.exit(f"hub did not record {oid} in sent.json — check Actions > Brief Hub (밤 22~07시 KST에는 허브가 보내지 않음)")


if __name__ == "__main__":
    main()
