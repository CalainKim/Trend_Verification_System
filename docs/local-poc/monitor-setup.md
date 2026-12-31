# 로컬 모니터 설치와 데이터 연결

이 브랜치는 이슈 탐색 → 반응 검토 → 확산 비교 → 검증 기록 → 심층분석의 실행 코드, 공통 판독·분석 코드와 사전을 한 저장소에 포함한다. 기존 4197 통합 작업본은 그대로 유지한다. 형제 폴더 이름을 가정하던 모듈 경로는 이 저장소 기준으로 정리했다.

## 설치와 검증

Python 3.12 이상과 Node.js가 필요하다. React·Babel은 저장소의 기존 고정 런타임을 사용한다.

```bash
python -m venv .venv
# Windows: .venv/Scripts/activate
# macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-monitor.txt
python -m pytest -q tests/test_monitor_relation_signals.py tests/test_monitor_api.py tests/test_monitor_analysis.py tests/test_monitor_readings.py tests/test_december_corpus.py tests/test_patch_design.py tests/test_monitor_theme.py
```

판독·관계·분석·추천 분기 검사는 임시 메모리/SQLite를 사용하며 외부 모델을 호출하지 않는다. 15만 건 원본 바이트 보존 검사는 아래 로컬 보관본을 제공했을 때만 실행하고, 소스만 받은 환경에서는 해당 검사 하나를 건너뛴다.

## 기존 보관본 연결

DB·원문 수집본·모델 파일·인증 값은 Git에 포함하지 않는다. 팀의 기존 보관본을 아래 같은 상대 경로로 복사하거나 연결한다. 기존 원본을 이동하거나 덮어쓸 필요는 없다.

- `private/local_demo/theme_corpus_150k/`: `manifest.json`, `records.jsonl`, `records.sqlite3` 원본.
- `private/local_demo/december_20261208_v2/`와 `private/local_demo/active_corpus.json`: 확장 보관본과 활성 포인터. 원본만 있으면 `python scripts/theme_corpus/expand_20261208.py`로 확장본을 재생성할 수 있다.
- `private/discovery/published-panel.json`: 패션 출처 등록·기간·문서 보관본. 별도 위치라면 `INTEREST_PUBLISHED_PANEL`로 지정한다.
- `private/monitor/*/capture.json` 및 존재하는 `reviewed-reactions.json`: 추가 수집과 검토 기록.
- 기존 판독을 재사용하려면 `private/local_demo/model_readings.sqlite3`를 연결한다.

```bash
python -X utf8 scripts/preview_monitor.py --port 4197
```

[로컬 모니터](http://127.0.0.1:4197/app/)를 연다. 첫 실행은 보관본을 읽어 `data/signals.sqlite`를 구성한다. 이미 준비한 이 색인이 있으면 `--skip-prepare`로 재색인을 생략할 수 있다. 소스만 받은 상태에서는 수집 원문이 없으므로 기간별 반응을 재현할 수 없으며, 원문이 준비되지 않은 사실을 실제 관측 0건으로 바꾸지 않는다.

수집기는 `scripts/collect_monitor_*.py`다. 더쿠 패션·어미새 후기 어댑터도 `scripts/monitor_sources`에 포함했다. 실행 결과와 주소·누락·날짜·원문 이력은 `private/monitor`에 남고 웹 루트에는 올라가지 않는다. 신규 수집의 출처 선정은 [수집 적용 기준](../early-signal/수집과_신호검증_적용기준.md)을 따른다.

## 심층분석과 상품

외부 API를 실제 실행하려면 `requirements-poc.txt` 의존성을 설치하고 로컬 `.env` 또는 프로세스 환경에 `ISSUE_ANALYSIS_PROVIDER`와 접근 가능한 `ISSUE_ANALYSIS_MODEL`, 해당 공급자 키를 설정한다. Gemini는 `GEMINI_API_KEY` 또는 `GOOGLE_API_KEY`, Claude는 `ANTHROPIC_API_KEY`를 사용한다. 설정 조회·탐색·새로고침은 외부 모델을 호출하지 않는다. 브랜드 또는 구체 속성에서 사용자가 5차 분석을 실행해야 호출한다.

내부 상품 검색에는 `build/local-demo/catalog.sqlite`, `build/local-demo/models/e5/`, `fashion_mvp/collection_export/products.jsonl.gz`와 `numpy`, `onnxruntime`, `tokenizers`가 필요하다. 색인과 모델의 기존 고정 버전을 그대로 사용한다. CONFIRM은 추천, HOLD는 사유가 붙은 참고 상품이며 최대 5개다. REJECT·미완료·실패·취소에는 해당 분석의 상품 조회를 열지 않는다.

## PR 검증 기록

2026-12-08 독립 작업본에서 관련 테스트 **52개 통과, 원본 보관본 검사 1개 생략, 하위 검사 9개 통과**, JSX 빌드를 확인했다. 실제 보관본이 연결된 기존 통합 환경에서는 해당 원본 검사까지 포함한 핵심 테스트 **39개와 하위 검사 9개**가 통과했다. 로컬 화면에서 이름·긍정/부정/중립 표시와 근거 펼침을 확인했으며 콘솔 오류는 없었다. 외부 LLM 실호출은 API 키가 없어 검증하지 않았다.
