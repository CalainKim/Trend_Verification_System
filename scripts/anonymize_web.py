#!/usr/bin/env python3
"""웹 배포판 모니터에서 수집 대상 쇼핑몰과 검색 서비스 이름을 지운다.

2026-11-19 무신사 담당자 피드백: 다른 쇼핑몰 순위를 모은다는 사실과 그 쇼핑몰
이름이 화면에 드러나면 약관, DB 권리, 부정경쟁 문제가 될 수 있다. 원본 디자인과
DB 와 연구 문서는 그대로 두고, 바깥에 나가는 배포판에서만 일반 이름으로 바꾼다.

  29CM            커머스 A
  네이버 계열      국내 검색
  구글 계열        해외 검색

바꾼 뒤에도 화면에 보일 이름이 남아 있으면 0 이 아닌 값으로 끝나 빌드를 멈춘다.
외부 주소(검색 링크, 상품 사진 주소)와 data: 로 넣은 사진은 바꾸면 깨지므로 건드리지 않는다.

  python scripts/anonymize_web.py build/web/app/index.html
"""
import re
import sys
from pathlib import Path

# 긴 것부터 바꾼다. 짧은 것을 먼저 바꾸면 긴 문구가 반쯤 바뀐 채 남는다.
REPLACE = [
    ("구글 트렌드에서 보기", "검색 추이에서 보기"),
    ("Google 검색(한국, 미국)", "검색 관심(국내, 해외)"),
    ("Google 검색 추이", "검색 추이"),
    ("Google Trends", "해외 검색 지수"),
    ("구글 트렌드", "해외 검색 지수"),
    ("구글 미국", "해외 검색"),
    ("구글 한국", "국내 검색"),
    ("네이버 데이터랩", "국내 검색"),
    ("네이버 쇼핑인사이트", "쇼핑 관심 지수"),
    ("네이버에서 검색", "포털에서 검색"),
    ("네이버와", "국내 검색과"),
    ("29CM 상품 페이지를 찾는 검색 링크", "상품 페이지를 찾는 검색 링크"),
    ("29CM 상품 페이지", "상품 페이지"),
    ("[29CM 단독]", "[단독]"),
    ("29CM 단독", "단독"),
    ("29CM", "커머스 A"),
    ("29cm", "ca"),          # 사례 번호(rise_..._29cm_...)와 내부 키. 모두 같이 바꿔 짝이 맞는다
    ("코오롱몰", "커머스 B"),
    ("하이버", "커머스 C"),
    ("Google", "검색"),
    ("네이버", "국내 검색"),
    ("구글", "해외 검색"),
]

# 화면에 보이면 안 되는 이름. 대소문자 무시
BANNED = re.compile(r"29cm|코오롱|kolon|하이버|hiver|네이버|naver|구글|google|데이터랩|쇼핑인사이트",
                    re.IGNORECASE)
# 외부 주소와 data: 로 넣은 사진, 글꼴은 건드리지도 검사하지도 않는다.
# base64 안에 우연히 29cm 같은 글자가 들어 있을 수 있어, 바꾸면 사진이 깨진다.
URL = re.compile(r"https?://[^\s'\"`)<>]+|data:[^'\"\s)]+")
# 라이브러리 코드 안의 이름(소스맵 키). 화면에 보이지 않는다
LIB = re.compile(r"x_google_ignoreList")
# 위 REPLACE 의 29cm → ca 가 주소 안의 img.29cm.co.kr 까지 바꾸지 않게 주소를 잠시 빼 둔다
HOLD = "\x00URL{}\x00"


def anonymize(text: str) -> str:
    """화면 글자의 이름을 바꾼다. 외부 주소는 손대지 않는다."""
    urls = []

    def keep(m):
        urls.append(m.group(0))
        return HOLD.format(len(urls) - 1)

    body = _hangul(URL.sub(keep, text))
    for old, new in REPLACE:
        body = body.replace(old, new)
    return re.sub(r"\x00URL(\d+)\x00", lambda m: urls[int(m.group(1))], body)


def _hangul(s: str) -> str:
    """\\uXXXX 로 적힌 한글 음절을 실제 글자로 되돌린다.

    묶을 때 JSON 문자열로 들어간 .jsx 와 Babel 이 만든 코드는 한글을 \\uB124 처럼
    적는다. 그대로 두면 이름 바꾸기와 검사를 모두 빠져나간다. 문자열 안에서 둘은
    같은 글자라 화면은 그대로다. 따옴표 같은 다른 글자는 되돌리지 않는다.
    """
    def one(m):
        cp = int(m.group(1), 16)
        return chr(cp) if 0xAC00 <= cp <= 0xD7A3 else m.group(0)
    return re.sub(r"\\u([0-9a-fA-F]{4})", one, s)


def _unescape(s: str) -> str:
    """\\uXXXX 를 글자로 되돌린다. 검사할 때만 쓴다."""
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)


def leftovers(text: str) -> list[str]:
    """외부 주소를 뺀 나머지에 남은 금지 이름을 앞뒤 문맥과 함께 돌려준다."""
    body = _unescape(LIB.sub("", URL.sub("", text)))
    out = []
    for m in BANNED.finditer(body):
        out.append(body[max(0, m.start() - 30): m.end() + 30].replace("\n", " "))
    return out


def main(argv=None) -> int:
    """파일을 제자리에서 바꾸고, 이름이 남았으면 1 로 끝난다."""
    paths = [Path(p) for p in (argv if argv is not None else sys.argv[1:])]
    if not paths:
        print(__doc__)
        return 2
    bad = 0
    for p in paths:
        src = p.read_text(encoding="utf-8")
        out = anonymize(src)
        p.write_text(out, encoding="utf-8")
        left = leftovers(out)
        print(f"  {p}: 바꾼 뒤 남은 이름 {len(left)}곳")
        for s in left[:10]:
            print(f"    ...{s}...")
        bad += len(left)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
