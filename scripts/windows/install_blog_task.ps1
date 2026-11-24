# 블로그 낱말 빈도 수집을 3시간마다 돌리도록 작업 스케줄러에 등록한다.
#
#   등록   powershell -ExecutionPolicy Bypass -File scripts\windows\install_blog_task.ps1
#   해제   Unregister-ScheduledTask -TaskName "TrendSignal-Blog" -Confirm:$false
#   확인   Get-ScheduledTask -TaskName "TrendSignal-Blog" | Get-ScheduledTaskInfo
#   로그   Get-Content data\blog.log -Tail 30 -Encoding utf8
#
# 컴퓨터가 꺼져 있던 동안 놓친 실행은 켜진 뒤 한 번 따라잡는다 (StartWhenAvailable).
# 3시간 넘게 꺼져 있으면 "코디"처럼 글이 많은 검색어는 그 사이 글을 놓친다. 몇 번 놓쳤는지는
# 마감 때 metadata.gaps 에 남는다.

$TaskName = "TrendSignal-Blog"
$Script = (Resolve-Path (Join-Path $PSScriptRoot "collect_blog.ps1")).Path
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

$Action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Script`"" `
    -WorkingDirectory $Repo
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(0) `
    -RepetitionInterval (New-TimeSpan -Hours 3) -RepetitionDuration (New-TimeSpan -Days 3650)
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries `
    -AllowStartIfOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings `
    -Description "Trend Monitor: 네이버 블로그 패션 글 낱말 빈도 수집 (3시간마다)" -Force | Out-Null
Write-Output "등록했다: $TaskName (3시간마다, 0시 기준)"
Get-ScheduledTask -TaskName $TaskName | Get-ScheduledTaskInfo | Select-Object LastRunTime, NextRunTime
