# 블로그 낱말 빈도를 한 번 수집하고, 마감된 날의 스냅샷을 커밋해 올린다.
# 작업 스케줄러가 3시간마다 부른다 (install_blog_task.ps1 로 등록).
#
#   수동 실행   powershell -ExecutionPolicy Bypass -File scripts\windows\collect_blog.ps1
#   로그        data\blog.log
#
# 이 컴퓨터가 naver_blog 채널의 유일한 수집처다. 맥에서는 블로그를 수집하지 않는다.
# 글 지문과 하루 누적은 이 컴퓨터의 data\signals.sqlite 에만 있고 git 에 올라가지 않는다.
# 마감된 날(오늘 이전)만 data\snapshots\naver_blog\<날짜>.csv 로 올라간다.

$ErrorActionPreference = "Continue"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Repo
$env:PYTHONUTF8 = "1"
$Log = Join-Path $Repo "data\blog.log"
New-Item -ItemType Directory -Force -Path (Join-Path $Repo "data") | Out-Null

function Say($msg) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg" | Out-File -FilePath $Log -Append -Encoding utf8
}

# 파이썬: 저장소의 .venv 가 있으면 그것을, 없으면 py 런처를 쓴다
$Py = Join-Path $Repo ".venv\Scripts\python.exe"
$PyArgs = @()
if (-not (Test-Path $Py)) { $Py = "py"; $PyArgs = @("-3") }

Say "시작"
git pull -q --rebase --autostash origin main 2>&1 | ForEach-Object { Say "  git: $_" }

& $Py @PyArgs scripts\collect_blog_terms.py 2>&1 | Select-Object -Last 10 | ForEach-Object { Say "  $_" }
& $Py @PyArgs scripts\export_snapshots.py naver_blog 2>&1 | Select-Object -Last 1 | ForEach-Object { Say "  $_" }

git add data/snapshots/naver_blog
git diff --staged --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -q -m "chore(data): naver_blog snapshot $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
    for ($i = 0; $i -lt 3; $i++) {
        git push -q origin main 2>&1 | ForEach-Object { Say "  push: $_" }
        if ($LASTEXITCODE -eq 0) { Say "  올렸다"; break }
        # 맥의 일일 수집이 먼저 올렸으면 받아서 다시 올린다
        git pull -q --rebase origin main 2>&1 | ForEach-Object { Say "  git: $_" }
    }
} else {
    Say "  새로 마감된 날이 없어 올릴 것이 없다"
}
Say "끝"
