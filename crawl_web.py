"""
survivalism.kr/library 웹페이지 및 링크된 생존 가이드/PDF를 크롤링하여
war_kb.json 과 knowledge_base.js 지식베이스에 병합하는 스크립트
"""

import html as html_lib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

SYSTEM_DIR = Path(__file__).resolve().parent
DATA_DIR = SYSTEM_DIR / "data"
KB_JSON_PATH = SYSTEM_DIR / "war_kb.json"
KB_JS_PATH = SYSTEM_DIR / "knowledge_base.js"

BASE_URL = "https://survivalism.kr"
START_URL = "https://survivalism.kr/library"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def clean_html_to_text(raw_html: str) -> tuple[str, str]:
    title_m = re.search(r"<title>(.*?)</title>", raw_html, re.S | re.I)
    title = html_lib.unescape(re.sub(r"\s+", " ", title_m.group(1))).strip() if title_m else ""

    body_m = re.search(r"<main\b[^>]*>(.*?)</main>", raw_html, re.S | re.I)
    body = body_m.group(1) if body_m else raw_html

    body = re.sub(r"<(script|style|nav|footer|header|noscript)\b[^>]*>.*?</\1>", " ", body, flags=re.S | re.I)
    body = re.sub(r"<(br|p|div|li|h[1-6]|tr|section|article)\b[^>]*>", "\n", body, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", body)
    text = html_lib.unescape(text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 2]
    return title, "\n".join(lines)


def split_chunks(text: str, max_chars: int = 850, overlap: int = 120) -> list[str]:
    if not text:
        return []
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + max_chars)
        if end < n:
            nl = text.rfind("\n", start + max_chars // 2, end)
            if nl > start:
                end = nl
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks


def crawl_survivalism_library() -> list[dict]:
    print(f"1. 크롤링 시작: {START_URL}")
    main_html = fetch_bytes(START_URL).decode("utf-8", "ignore")

    # 1) /library/*.pdf 신규 파일 다운로드
    pdf_paths = sorted(set(re.findall(r"/library/[^\"' >]+\.pdf", main_html)))
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    downloaded_pdfs = []
    for p in pdf_paths:
        fname = Path(urllib.parse.unquote(p)).name
        dest = DATA_DIR / fname
        if not dest.exists():
            try:
                pdf_url = urllib.parse.urljoin(BASE_URL, p)
                dest.write_bytes(fetch_bytes(pdf_url))
                downloaded_pdfs.append(fname)
                print(f"   + PDF 저장: {fname}")
            except Exception as e:
                print(f"   ! PDF 다운로드 실패 ({fname}): {e}")
    print(f"   총 {len(pdf_paths)}개 PDF 확인 (신규 저장 {len(downloaded_pdfs)}개)")

    # 2) 웹페이지 본문 크롤링 (/library + 연결된 /archive, /bunker, /report 페이지)
    sub_paths = sorted(set(re.findall(r"href=[\"'](/(?:archive|bunker|report)[^\"'#?]+)[\"']", main_html)))
    target_urls = [START_URL] + [urllib.parse.urljoin(BASE_URL, sp) for sp in sub_paths]

    web_records: list[dict] = []
    for url in target_urls:
        try:
            page_html = fetch_bytes(url).decode("utf-8", "ignore")
            title, text = clean_html_to_text(page_html)
            chunks = split_chunks(text)
            source_name = url.replace("https://", "")
            for idx, chunk in enumerate(chunks, start=1):
                labeled = f"[{title or source_name} ({url})]\n{chunk}"
                web_records.append(
                    {
                        "id": 0,
                        "file_name": source_name,
                        "page": idx,
                        "lang": "ko",
                        "source_url": url,
                        "content": labeled,
                        "ko_text": labeled,
                        "en_text": "",
                    }
                )
            print(f"   - {source_name}: {len(chunks)}개 청크 추출")
        except Exception as e:
            print(f"   ! 페이지 크롤링 실패 ({url}): {e}")

    return web_records


def merge_into_kb(web_records: list[dict]) -> None:
    existing = []
    if KB_JSON_PATH.exists():
        existing = json.loads(KB_JSON_PATH.read_text(encoding="utf-8"))

    # 이전 survivalism.kr 크롤링 항목만 제거 후 최신 항목으로 교체 (PDF 지식베이스는 그대로 유지)
    kept = [r for r in existing if not str(r.get("file_name", "")).startswith("survivalism.kr")]
    merged = kept + web_records
    for i, rec in enumerate(merged):
        rec["id"] = i

    KB_JSON_PATH.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    KB_JS_PATH.write_text(
        "window.WAR_KB = " + json.dumps(merged, ensure_ascii=False) + ";",
        encoding="utf-8",
    )
    print(f"2. 지식베이스 병합 완료: 기존 PDF {len(kept)}개 + 웹 크롤링 {len(web_records)}개 = 총 {len(merged)}개 청크")


if __name__ == "__main__":
    records = crawl_survivalism_library()
    merge_into_kb(records)
