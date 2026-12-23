"""福岡市中央卸売市場の「取引結果等の公表」から最新PDFを取り、文字にして保存する。

GitHub Actions（.github/workflows/fukuoka-market.yml）から毎日動かす。
- 一覧ページを開き、SK_/SG_/SN_（青果・鮮魚・食肉）× K（取引結果）・Y（翌日の入荷予定）の最新PDFを探す
- pdftotext -layout で文字にして fukuoka/latest/<種類>.txt に保存（日付ごとの控えを fukuoka/archive/ にも）
- 取得した日時・元URL・成否を fukuoka/latest/meta.json に書く
URLは推測せず、毎回一覧ページのリンクから取る。
"""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from urllib.parse import urljoin

LIST_URL = "https://www.city.fukuoka.lg.jp/nosui/shijo/life/torihikikekkatounokouhyou_2.html"
KINDS = {
    "SK_K": "青果 卸売数量及び金額等取引結果",
    "SG_K": "鮮魚 卸売数量及び金額等取引結果",
    "SN_K": "食肉 卸売数量及び金額等取引結果",
    "SK_Y": "青果 卸売予定数量",
    "SG_Y": "鮮魚 卸売予定数量",
    "SN_Y": "食肉 卸売予定数量",
}
UA = "kondate-market/1.0 (+https://github.com/hide100111010-spec/kondate-market)"
JST = datetime.timezone(datetime.timedelta(hours=9))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fukuoka")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def main():
    now = datetime.datetime.now(JST).replace(microsecond=0)
    latest_dir = os.path.join(ROOT, "latest")
    os.makedirs(latest_dir, exist_ok=True)
    meta = {"fetchedAt": now.isoformat(), "listPage": LIST_URL, "files": {}}

    html = get(LIST_URL).decode("utf-8", errors="replace")
    links = {}
    for href in re.findall(r'href="([^"]+\.(?:PDF|pdf))"', html):
        m = re.search(r"(S[KGN]_[KY])_(\d{14})\.pdf$", href, re.I)
        if not m:
            continue
        kind, stamp = m.group(1).upper(), m.group(2)
        if kind in KINDS and (kind not in links or stamp > links[kind][0]):
            links[kind] = (stamp, urljoin(LIST_URL, href))

    ok = 0
    for kind, label in KINDS.items():
        info = {"label": label}
        if kind not in links:
            info["error"] = "一覧ページにリンクが見つからない"
            meta["files"][kind] = info
            continue
        stamp, url = links[kind]
        info.update(url=url, publishedAt=datetime.datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=JST).isoformat())
        try:
            pdf = get(url)
            with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
                f.write(pdf)
                f.flush()
                text = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", f.name, "-"],
                                      check=True, capture_output=True).stdout.decode("utf-8", errors="replace")
            if len(text.strip()) < 50:
                info["error"] = "PDFから文字を取り出せない（画像だけの可能性）"
            else:
                header = f"# {label}\n# 元PDF: {url}\n# 公表: {info['publishedAt']}\n\n"
                with open(os.path.join(latest_dir, f"{kind}.txt"), "w", encoding="utf-8") as out:
                    out.write(header + text)
                arch = os.path.join(ROOT, "archive", stamp[:8])
                os.makedirs(arch, exist_ok=True)
                with open(os.path.join(arch, f"{kind}.txt"), "w", encoding="utf-8") as out:
                    out.write(header + text)
                info["chars"] = len(text)
                ok += 1
        except Exception as e:  # 1つ失敗しても残りは続ける
            info["error"] = f"{type(e).__name__}: {e}"
        meta["files"][kind] = info

    with open(os.path.join(latest_dir, "meta.json"), "w", encoding="utf-8") as out:
        json.dump(meta, out, ensure_ascii=False, indent=2)
        out.write("\n")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    if ok == 0:
        sys.exit("どのPDFも文字にできなかった")


if __name__ == "__main__":
    main()
