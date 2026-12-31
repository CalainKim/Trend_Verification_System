"""Navigation compatibility and reporting boundaries, independent of private data."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'design/runtime/monitor-workspace-model.js'


def model(expression):
    script = "require(process.argv[1]);console.log(JSON.stringify(" + expression + "));"
    return json.loads(subprocess.check_output(['node', '-e', script, str(MODEL)], encoding='utf-8'))


def test_legacy_links_open_the_equivalent_v9_work_area():
    routes = model("[1,2,3,4,5].map(stage=>MonitorWorkspaceModel.route('?stage='+stage))")
    assert [r['view'] for r in routes] == ['list', 'trend', 'trend', 'ledger', 'bench']
    assert routes[1]['detail'] == 'reactions'
    assert routes[2]['detail'] == 'diffusion'


def test_selected_issue_period_and_run_survive_url_roundtrip():
    result = model("(()=>{const m=MonitorWorkspaceModel;const url=m.url({dataset:'all',center:'detail.sheer_shell',start:'2026-12-02',end:'2026-12-08'},{view:'bench',detail:'reactions',run:'saved-run'});return {route:m.route(url),query:Object.fromEntries(new URLSearchParams(url))};})()")
    assert result['route'] == dict(view='bench', detail='reactions', run='saved-run')
    assert result['query']['center'] == 'detail.sheer_shell'
    assert result['query']['start'] == '2026-12-02'
    assert result['query']['end'] == '2026-12-08'
    assert 'stage' not in result['query']


def test_summary_does_not_sum_overlapping_tag_counts_or_mix_periods():
    result = model("MonitorWorkspaceModel.summary({total:12,candidates:[{id:'a',now:10,rankable:true,analysisEligible:true},{id:'b',now:9,rankable:false,analysisEligible:false}]},[{center:'a',dataset:'all',start:'2026-12-02',end:'2026-12-08',status:'completed',verdict:'HOLD'},{center:'a',dataset:'all',start:'2026-12-02',end:'2026-12-08',status:'completed',verdict:'CONFIRM'},{center:'b',dataset:'all',start:'2026-11-25',end:'2026-12-01',status:'completed',verdict:'CONFIRM'},{center:'c',dataset:'observed',start:'2026-12-02',end:'2026-12-08',status:'completed',verdict:'CONFIRM'}],{dataset:'all',start:'2026-12-02',end:'2026-12-08'})")
    assert result['documents'] == 12
    assert [r['id'] for r in result['candidates']] == ['a']
    assert result['verdicts'] == dict(CONFIRM=0, HOLD=1, REJECT=0)


def test_unknown_route_has_a_safe_default():
    assert model("MonitorWorkspaceModel.route('?view=missing&detail=missing')") == dict(view='list', detail='connections', run='')


def test_saved_result_must_match_the_selected_issue_and_period():
    result = model("(()=>{const run={center:'brand:salomon',dataset:'all',start:'2026-12-02',end:'2026-12-08'};const m=MonitorWorkspaceModel;return [m.matchesRun(run,run),m.matchesRun(run,{...run,center:'detail.sheer_shell'}),m.matchesRun(run,{...run,end:'2026-12-07'})];})()")
    assert result == [True, False, False]
