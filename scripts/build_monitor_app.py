"""Build Doeun's original monitor with isolated local issue panels."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def scoped_css(source):
    """Scope component rules, including nested media rules, without touching v9."""
    out, pos = [], 0
    source = source.replace('animation:spin ', 'animation:monitorSpin ').replace('@keyframes spin', '@keyframes monitorSpin')
    while pos < len(source):
        start = source.find('{', pos)
        if start < 0:
            break
        head = source[pos:start].strip()
        depth, end = 1, start + 1
        while depth and end < len(source):
            depth += (source[end] == '{') - (source[end] == '}')
            end += 1
        body = source[start + 1:end - 1]
        if head.startswith(('@media', '@container', '@supports')):
            body = scoped_css(body)
        elif not head.startswith('@'):
            head = ','.join('.monitor-addon' if s.strip() in (':root', 'body')
                            else '.monitor-addon ' + s.strip() for s in head.split(','))
        out.append(head + '{' + body + '}')
        pos = end
    return '\n'.join(out)


def build(output):
    assets = ROOT / 'design/runtime'
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    def run(name, *args):
        subprocess.run([sys.executable, '-X', 'utf8', str(ROOT/'scripts'/name),
                        *map(str, args)], cwd=ROOT, check=True)
    with TemporaryDirectory(dir=ROOT/'build', prefix='monitor-bundle-') as temporary:
        work = Path(temporary)
        runtime = work/'runtime'
        shutil.copytree(assets, runtime)
        nav = runtime/'PillNavV.jsx'
        source = nav.read_text(encoding='utf-8')
        source = source.replace('const ICONS = {\n', "const ICONS = {\n  spark: ['M12 3v4M12 17v4M3 12h4M17 12h4'], flag: ['M5 21V4','M5 4h11l-2 4 2 4H5'],\n", 1)
        nav.write_text(source, encoding='utf-8')
        css = scoped_css((assets/'monitor-workflow.css').read_text(encoding='utf-8'))
        css += '\n' + (assets/'monitor-addon.css').read_text(encoding='utf-8')
        css += '\n' + (assets/'monitor-catalog.css').read_text(encoding='utf-8')
        module = "if(!document.getElementById('monitor-addon-style')){const style=document.createElement('style');style.id='monitor-addon-style';style.textContent=" + json.dumps(css) + ";document.head.appendChild(style);}\n"
        module += (assets/'monitor-integration-model.js').read_text(encoding='utf-8') + '\n'
        module += (assets/'MonitorQuestionBoard.jsx').read_text(encoding='utf-8') + '\n'
        module += (assets/'MonitorWorkflow.jsx').read_text(encoding='utf-8') + '\n'
        module += (assets/'MonitorCatalog.jsx').read_text(encoding='utf-8') + '\n'
        module += (assets/'MonitorAddon.jsx').read_text(encoding='utf-8')
        (runtime/'MonitorAddon.jsx').write_text(module, encoding='utf-8')
        patched = work/'patched.html'
        run('patch_design.py', ROOT/'design/Trend Monitor v9.dc.html', '-o', patched,
            '--allow-unscored', '--local-signals')
        html = patched.read_text(encoding='utf-8')
        html = html.replace('<head>', '<head><title>트렌드 시그널 검증 시스템</title>', 1)
        for old, new in [('assets/musinsa-logo.png', 'assets/tc-mark.png'),
                         ('alt="MUSINSA"', 'alt="TrendCheck"'), ('MUSINSA TrendCheck', 'TrendCheck')]:
            html = html.replace(old, new)
        patched.write_text(html, encoding='utf-8')
        run('bundle_design.py', patched, '--assets', runtime, '--relay', '--external-images', '-o', output)
        run('apply_monitor_theme.py', output)
        run('anonymize_web.py', output)


if __name__ == '__main__':
    import sys
    build(sys.argv[1])
