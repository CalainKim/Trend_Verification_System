# 로컬 구현 검토와 데이터 적용

2026-12-09 공유본. 도은님 `design/Trend Monitor v9.dc.html`의 전체 디자인, 실제 상품 순위·사진·차트를 유지하고, 초기 신호의 관계 탐색과 4번 분석 기록, 5번 종합 결과를 연결했다. 현재 구현을 검토하는 PR이며 운영 배포나 병합을 포함하지 않는다.

## 빠르게 실행하기

Python 3.12 또는 3.13과 Node.js가 필요하다. 확인 환경은 Windows, Python 3.13, Node 24다. 모든 명령은 이 저장소 최상위에서 실행한다. 다른 `Trend_Verification_System` 폴더나 작성자의 로컬 설정은 필요하지 않다.

```powershell
git clone --branch codex/ontology-product-map https://github.com/CalainKim/Trend_Verification_System.git
cd Trend_Verification_System
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-monitor.txt
.venv\Scripts\python.exe -X utf8 scripts/monitor_data.py install --download runtime
.venv\Scripts\python.exe -X utf8 scripts/preview_monitor.py --skip-prepare --port 4197
```

macOS/Linux에서는 `python3 -m venv .venv`와 `.venv/bin/python`으로 바꾸면 된다. 해당 OS의 전체 동작 검증은 아직 수행하지 않았다. 4197이 사용 중이면 `--port 4207`처럼 빈 포트를 지정한다.

[시어쉘 확인 화면](http://127.0.0.1:4197/app/?dataset=all&start=2026-12-02&end=2026-12-08&center=detail.sheer_shell)을 열고 **4 검증 기록 → 왼쪽의 ‘확정 시어쉘 / 2026-12-02 ~ 2026-12-08’ → 5번에서 종합 결과 보기** 순서로 확인한다. 저장 결과와 상품 5개를 읽는 데 API 키나 재분석은 필요 없다. 상품 사진은 기존 외부 이미지 주소를 사용하므로 인터넷 연결과 판매처 응답에 따라 표시가 달라질 수 있다.

## 화면별 사용법

| 위치 | 사용 방법 |
|---|---|
| 1 초기 신호 | 기간과 중심 이슈 선택. 이름과 반응 방향으로 관계를 탐색하고, `연결 상품 N개 / 지도 보기`로 같은 개념의 상품 지도를 연다. 비교 자료가 부족하면 관측 연결 목록이 펼쳐지고 `관측 연결 보기`로 그래프를 탐색한다. 원문과 기간 비교는 반응 검토·확산 비교에서 본다. |
| 2 유형과 상품 | 기존 유형별 상품 순위·사진·차트를 유지한다. 개요의 `온톨로지 상품 지도`에서 품목군·속성 분류를 펼쳐 고유 상품 수와 저장된 분류 근거를 본다. 상품 상세의 기존 4번 분석 연결도 유지한다. |
| 3 급상승 상품 | 기존 실제 상품 랭킹과 상세를 유지한다. 분석 후 추천 상품 순위와 구분한다. |
| 4 검증 기록 | 왼쪽에 기간·이슈별 저장 분석 목록, 오른쪽에 실행·판정 요약과 접이식 분기 지도. 질문을 누르면 답·연결 이유·원문 근거를 확인한다. 기존 상품 순위 검증 기록은 별도 접이식 영역으로 보존한다. |
| 5 이번 주 할 일 | 완료된 분석의 주장·기간·판정·이유·한계와 내부 상품 최대 5개를 함께 본다. 품목을 펼치면 추가 적격 상품을 조회한다. 기존 이번 주 할 일도 유지한다. |

분기 지도에서 같은 의존 단계의 독립 질문은 같은 높이에서 좌우로 펼친다. 여러 답을 받아야 이어지는 질문은 그 아래에 둔다. `전체`는 가로 폭을 맞추며 `− / +`로 크기를 조절한다. 좁은 창에서는 답 패널이 지도 아래로 내려간다. 실제 실행된 질문만 보여주고, 분석 중 들어온 답변은 초안·근거 대조·검토 완료 상태를 구분한다. 화면 배치는 질문 간 독립성을 나타내며 API 요청을 질문마다 병렬 호출한다는 뜻이 아니다.

질문 수는 12개로 고정하지 않는다. 대상·시점·증가·독립 확산·반응의 대상·반례·상품 적용 범위를 검토하고, 새 쟁점과 자료 공백에 따라 후속 질문이 달라진다. 저장된 예전 12문항 분석도 열 수 있지만 현재 실행 규칙은 적응형이다.

## DB 구성과 복원

### 온톨로지 상품 지도

지도는 아래 runtime 묶음의 상품 86,465개를 사용하며 추가 API 호출이나 임베딩 준비가 필요 없다. 73,806개에 세부 속성 근거가 있다. 1번에서 지도로 이동해도 이슈·기간·검색·반응 필터와 페이지·그래프 확대·분석 결과를 유지한다. 지도에서 `초기 신호` 버튼을 누르면 돌아온다. 상품 수는 판매처와 상품 ID의 조합을 기준으로 중복 제거하며 여러 태그가 붙은 상품은 상위 분류에서 한 번 센다. 현재 재고나 판매 가능 수, 분석 후 추천 수와는 다르다.

시어쉘은 기존 `outerwear.market_name.sheer_shell` 분류의 12개와 원문 근거를 그대로 연결한다. 브랜드는 저장된 브랜드 필드를 사용하며 인물에게 상품 수를 직접 귀속하지 않는다. 새 표현은 지도 오른쪽 `새 표현 연결`에서 기존 속성에 연결하거나 속성 분류·적용 품목군·특정 품목·의미를 입력해 등록한다. 새 속성은 상품 근거를 연결하기 전까지 `미집계`다. 확인된 빈 결과는 `0개`로 구분한다.

등록은 기존 사전과 같은 `private/term_discovery_review/registry.json`에 기록한다. 다른 사전 서버와 같은 저장소를 쓰려면 두 실행 환경에서 `RELATION_REGISTRY`를 같은 절대 경로로 설정한다. 기존 ID·관측 근거·변경 이력을 보존하고 버전이 뒤처진 저장은 409로 거절한다. 이 변경은 상품 DB를 다시 분류하거나 분석 허용 기준을 자동으로 바꾸지 않는다.

기간을 9일에서 10일로 늘리면 이전 두 비교 기간까지 길어져 비교 자료가 부족해질 수 있다. 증가 판정은 그대로 제한하지만, 관측된 관계와 원문은 계속 탐색할 수 있다. 자료 부족을 `연결 없음`으로 표시하거나 비교 기간을 몰래 줄이지 않는다.

추가 검사:

```powershell
.venv\Scripts\python.exe -m pytest tests/test_monitor_catalog.py tests/test_monitor_relation_signals.py -q
node tests/monitor_catalog.test.cjs
```

### 복원 파일

실제 파일은 [검토용 데이터 릴리스](https://github.com/CalainKim/Trend_Verification_System/releases/tag/monitor-review-20261209)에 첨부한다. ZIP 안의 파일별 SHA-256·크기·테이블 건수와 저장소의 [다운로드 명세](../../data/monitor-bundles.json)를 함께 검증한다. 대용량 SQLite를 Git 이력에 직접 넣지 않는다. [GitHub 대용량 파일 안내](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github).

| 묶음 | 적용 위치 | 내용 |
|---|---|---|
| runtime, 약 162 MiB | `data/signals.sqlite` | 상거래 원시 행 378,922건과 반응 색인. `monitor_documents` 175,650행에는 비교용 panel/menswear 행 566개가 포함된다. 기본 통합 화면의 고유 문서 분모는 175,084건이다. |
| runtime | `build/frontend_data.js` | 현재 로컬에서 사용하던 실제 상품 순위·사진·차트의 화면용 스냅샷. |
| runtime | `build/local-demo/catalog.sqlite` | 내부 상품 86,465개, 설명 벡터 10,330개, E5 모델·버전 정보. |
| runtime | `fashion_mvp/collection_export/products.jsonl.gz` | 브랜드·기존 상품 분류·시어쉘 일치 근거 원본. |
| runtime | `private/monitor/analyses.sqlite3` | 실제 완료 분석 2건과 이전 실패 4건, 질문·판정·호출 이력·추천 결과. 실패는 완료 결과로 바꾸지 않는다. |
| archive, 약 131 MiB | `private/local_demo/theme_corpus_150k/` | 최초 150,000건 SQLite·JSONL·manifest. |
| archive | `private/local_demo/december_20261208_v2/` | 174,328건 확장본과 출처 등록, 원본 150,000건을 앞부분에 그대로 보존. |
| archive | `private/local_demo/model_readings.sqlite3` | 기존 대상별 판독 캐시. BERT·Kanana를 새로 실행하지 않고 호환 판독만 재사용한다. |
| archive | `private/monitor/*/capture.json` 등 | 실제 패션 수집 보관본·검토 반응·표현 등록·고정 패널·활성 원본 포인터. |

기사·저장 반응·합성 문장은 같은 판독과 집계를 적용한다. 출처·생성 이력은 감사 정보로 유지한다. **통합 자료의 분석 결과를 실제 시장만의 관측 성과로 해석하지 않는다.** 원본 수, 색인 문서 수와 선택 기간의 반응 수는 다른 분모다.

원본·수집 보관본까지 받으려면:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/monitor_data.py install --download archive
```

수동으로 ZIP을 받았다면 `install <ZIP 경로>`로 적용할 수 있다. 설치는 파일을 모두 검증한 뒤 적용하고 기존 파일이 있으면 중단한다. `--force`는 의도적으로 복원할 때만 사용하며 먼저 서버를 종료한다. API 키와 `.env`, 모델 가중치, 브라우저 로그인 정보는 어느 묶음에도 포함하지 않는다.

원본에서 다시 색인하려면 archive 설치 후 서버를 종료하고 실행한다. 현재 색인을 바꾸므로 `data/signals.sqlite`와 분석 이력을 먼저 백업한다.

```powershell
.venv\Scripts\python.exe -X utf8 scripts/monitor_index.py
.venv\Scripts\python.exe -X utf8 scripts/preview_monitor.py --skip-prepare --port 4197
```

새 수집 보관본은 승인된 패션 섹션·게시판별 `private/monitor/<배치>/capture.json`에 저장한 뒤 색인을 갱신한다. `collect_monitor_fashion.py`, `collect_monitor_menswear.py`, `collect_monitor_news.py`, `collect_monitor_reviews.py`의 `--help`에서 기간·표본 설정을 확인한다. 자동 수집은 서버 시작·새로고침 때 실행되지 않는다. 팬덤 게시판은 신규 수집 대상에서 제외하고, 댓글은 원글 주제만 상속하며 품목·감정을 복제하지 않는다.

실제 상품 랭킹 화면을 새 스냅샷으로 갱신하려면 기존 수집 절차 후 `scripts/export_frontend.py`를 실행한다. `signals.sqlite` 반응 색인, E5 내부 상품 색인, 화면용 순위 스냅샷은 역할이 다르며 서로 덮어쓰지 않는다.

## 새 OpenAI 분석 실행

`.env.monitor.example`을 `.env`로 복사한 뒤 **로컬 파일에만** `OPENAI_API_KEY`를 입력한다. 다른 폴더에 이미 설정이 있다면 서버에 `--settings-root <.env가 있는 폴더>`를 지정한다. 키를 브라우저·PR·공유 ZIP에 넣지 않는다.

```powershell
Copy-Item .env.monitor.example .env
# 편집기로 .env에 자신의 키를 입력한 뒤
.venv\Scripts\python.exe -X utf8 scripts/preview_monitor.py --skip-prepare --port 4197 --provider openai --model gpt-6.2-astra --thinking-level medium --max-output-tokens 18000
```

모델은 해당 API 계정에서 사용 가능한 모델 ID로 조정할 수 있다. 저장된 반응 구절·집계·상품 적용 근거가 새 분석 시 OpenAI로 전송된다. 정상 분석은 통합 질문·판정 1회와 독립 근거 대조 1회로 묶는다. 저장 입력 재사용, 동시 중복 실행 방지, OpenAI 자동 재시도 0회를 적용했다. 실패·취소·보류와 자료 부족을 그대로 보존한다. 비용은 모델과 입력·출력량에 따라 달라진다.

상품 임베딩은 로컬 CPU에서 실행한다. 새 추천을 계산하기 전 다음 명령으로 고정 E5 모델을 한 번 내려받을 수 있다. 첫 준비에 인터넷과 여유 디스크가 필요하고 이후 재사용한다.

```powershell
.venv\Scripts\python.exe -X utf8 -c "import sys; sys.path[:0]=['scripts/reaction_demo','src']; import shop; shop.prepare_model()"
```

브랜드 또는 사전에 정리된 구체 속성 하나를 분석한다. 인물·큰 품목은 탐색만 가능하다. CONFIRM은 추천 상품, HOLD는 보류 사유와 참고 상품, REJECT·실패·미완료·취소는 상품을 열지 않는다. 선택 이슈와 필수 적용 조건을 먼저 확인하고 E5 유사도 1위, 보조 특징이 다양한 나머지 최대 4개를 고른다. 시어쉘의 기존 동일 개념 분류는 일치 근거이며 겉감 설명 문장을 추가로 강제하지 않는다.

## 현재 시어쉘 결과와 검토 범위

- 저장 분석: `analysis-2b36af46a30546888dd12c1a`, 선택 기간 2026-12-02~08, 실제 질문 6개, OpenAI 2회, `gpt-6.2-astra` medium.
- 결론: 비교 가능한 공통 패널에서 **관심 증가 확인**. 시어쉘 겉감 선호·구매 증가·시장 전반 확산을 모두 확정한 것은 아니다. 12월 8일은 수집 미완료여서 기간 비교에는 제외했다.
- 내부 상품: 전체 86,465개 → 확인된 패딩 범위 786개 → 시어쉘 적격 12개 → 최초 표시 5개. 첫 상품은 `29cm/4206263`이다.
- 이 답변을 만든 뒤 사전 정의를 분석 입력에 명시하는 정책 v2가 추가됐다. 저장 결과는 당시 v1 실행 기록으로 남으며 v2 답변으로 바꾸지 않는다. 공유 준비에서 새 유료 분석은 수행하지 않았다.
- 이전 12문항 HOLD 기록은 구 버전 동작 이력이다. 현재 질문 수의 기준이나 최대치가 아니다.

## 개발·검증 지점

`MonitorQuestionBoard.jsx`는 실제 질문 상태와 의존 관계를 렌더링한다. `MonitorAddon.jsx`가 기존 화면에 기능을 붙이고 추가 CSS는 `.monitor-addon` 안으로 제한한다. `monitor_analysis.py`는 저장·판정·상품 조회, `monitor_adaptive.py`는 가변 질문과 독립 검토, `monitor_products.py`는 로컬 E5 비교를 담당한다. `issue_analysis/`와 원문 판독 모듈은 기존 로컬 백엔드에서 이 저장소로 함께 옮겼다.

조회 API는 `/api/monitor/issues`, `/api/monitor/analyses`, `/api/monitor/analysis?id=…`, `/api/monitor/products?analysis=…&category=…`다. 읽기 요청으로 새 유료 분석을 실행하지 않는다. 실행·취소·재개는 `/api/monitor/analysis`, `/api/monitor/analysis/cancel`, `/api/monitor/analysis/resume`에 명시적으로 POST한다. 로컬 서버는 127.0.0.1에만 바인딩하며 운영 인증·외부 공개 배포는 이 검토본 범위 밖이다.

```powershell
.venv\Scripts\python.exe -X utf8 -m pytest tests/test_monitor_analysis.py tests/test_monitor_api.py tests/test_monitor_integration.py tests/test_monitor_questionnaire.py tests/test_monitor_readings.py tests/test_monitor_relation_signals.py tests/test_monitor_workspace.py tests/test_december_corpus.py tests/test_patch_design.py tests/test_monitor_data.py -q
node tests/monitor_question_board.test.cjs
```

`test_december_corpus.py`의 원본 보존 검사에는 archive 묶음이 필요하다. 새 가상환경과 별도 폴더에 복원해 실행·재색인·저장 결과·로컬 E5 추천을 확인했다. 자세한 분석 설계와 논문 참고는 [적응형 심층분석 구현 기록](../design/2026-12-09-적응형-심층분석.md)을 따른다.
