"""Build the local evidence workflow using the repository's pinned React runtime."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    assets = ROOT / 'design/runtime'
    script = "const fs=require('fs');const babel=require(process.argv[1]);process.stdout.write(babel.transform(fs.readFileSync(process.argv[2],'utf8'),{presets:['react'],filename:'MonitorWorkflow.jsx'}).code);"
    compiled = subprocess.run(['node', '-e', script, str(assets/'vendor/babel.min.js'),
                               str(assets/'MonitorWorkflow.jsx')], check=True, capture_output=True,
                              encoding='utf-8').stdout
    scripts = [(assets/'vendor'/name).read_text(encoding='utf-8') for name in
               ('react.production.min.js', 'react-dom.production.min.js')]
    scripts += [compiled, "ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(MonitorWorkflow));"]
    html = '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>트렌드 시그널 검증 시스템</title><style>'
    html += (assets/'monitor-workflow.css').read_text(encoding='utf-8') + '</style></head><body><div id="root"></div>'
    html += ''.join('<script>'+source.replace('</script', '<\\/script')+'</script>' for source in scripts)
    html += '</body></html>'
    Path(output).write_text(html, encoding='utf-8')


if __name__ == '__main__':
    import sys
    build(sys.argv[1])
