# 윈도우 컴퓨터에서 블로그 수집 돌리기

맥은 오전에 꺼져 있을 때가 많아서, 3시간마다 도는 블로그 수집은 늘 켜 둔 윈도우 컴퓨터에서 돌린다.
이 컴퓨터가 `naver_blog` 채널의 유일한 수집처다. 맥에서는 블로그를 수집하지 않는다.

수집기(`scripts/collect_blog_terms.py`)는 파이썬 기본 기능만 쓴다. 파이썬만 있으면 패키지를 따로 설치할
필요가 없다.

## 한 번만 하는 준비

1. **Git 과 Python 설치**
   - Git for Windows: https://git-scm.com/download/win (설치 중 "Git Credential Manager" 를 켠다)
   - Python 3.12 이상: https://www.python.org/downloads/ (설치 첫 화면에서 "Add python.exe to PATH" 체크)
2. **저장소 받기** (비공개 저장소라 처음 받을 때 GitHub 로그인 창이 뜬다. CalainKim 계정으로 로그인)
   ```powershell
   cd $HOME
   git clone https://github.com/CalainKim/Trend_Verification_System.git
   cd Trend_Verification_System
   git config user.name "CalainKim"
   git config user.email "102831828+CalainKim@users.noreply.github.com"
   ```
3. **키 넣기**: 저장소 폴더에 `.env` 파일을 만들고 네이버 키 두 줄을 넣는다. 값은 맥의 `.env` 에서
   직접 옮긴다(메신저나 채팅에 붙이지 않는다).
   ```
   NAVER_CLIENT_ID=...
   NAVER_CLIENT_SECRET=...
   ```
   이 키는 NAVER API HUB 앱 "TrendSignal" 의 것이고, 앱에 블로그 검색이 켜져 있다(2026-11-24).
4. **한 번 손으로 돌려 보기**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\collect_blog.ps1
   Get-Content data\blog.log -Tail 20 -Encoding utf8
   ```
   로그에 검색어마다 "새 글 N개"가 찍히면 된다. 첫 실행은 오늘 글만 쌓이고, 올릴 것은 다음 날부터 생긴다.
5. **3시간마다 돌게 등록**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\windows\install_blog_task.ps1
   ```

## 하는 일

- 3시간마다 검색어 8개(코디, 데일리룩, OOTD, 오오티디, 공항패션, 하울, 요즘 유행, 패션 추천)의 최신 글을
  받는다. 이미 본 글에 닿으면 멈춘다. 한 번에 50~100번, 하루 수백 번 호출이다(한도 25,000번).
- 원문은 저장하지 않는다. 글 주소의 지문과 작성일만 기억하고, 낱말의 "나온 글 수"만 날짜별로 더한다.
- 오늘 이전 날짜는 다음 실행 때 마감해 `data/snapshots/naver_blog/<날짜>.csv` 로 내보내고 커밋해 올린다.
  맥의 일일 수집과 동시에 올려 충돌이 나면 받아서 다시 올린다.

## 확인과 문제 해결

| 증상 | 확인 |
| --- | --- |
| 로그에 HTTP 401 | `.env` 키가 틀렸거나, API HUB 앱에서 블로그 검색이 꺼졌다 |
| 로그에 HTTP 429 | 호출 한도 초과. 다음 실행에서 이어진다 |
| push 실패가 반복 | `git pull --rebase origin main` 을 손으로 한 번 돌리고 다시 실행 |
| 몇 시간 꺼져 있었다 | 놓친 구간은 되찾을 수 없다. 마감 행의 `metadata.gaps` 에 횟수가 남는다 |
| 작업 해제 | `Unregister-ScheduledTask -TaskName "TrendSignal-Blog" -Confirm:$false` |
