"""저장소의 스냅샷으로 만든 모니터를 이 컴퓨터에서 비밀번호 없이 제공한다."""

import argparse
import os
import shutil
import subprocess
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from monitor_index import prepare
from monitor_api import MonitorHandler
from build_monitor_app import build as build_monitor_app


class Handler(MonitorHandler, SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".html": "text/html; charset=utf-8"}


class LocalServer(ThreadingHTTPServer):
    # Windows may otherwise let two previews bind the same endpoint and serve
    # different builds/configurations to different connections.
    allow_reuse_address = False

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4197)
    parser.add_argument("--skip-prepare", action="store_true", help="Use the current evidence index for a UI preview")
    parser.add_argument("--settings-root", type=Path, help="Read the existing analysis .env here without copying credentials")
    parser.add_argument("--model", help="Override the model for this local server only")
    parser.add_argument("--provider", choices=('gemini', 'claude', 'openai'), help="Select the analysis provider for this server")
    parser.add_argument("--max-output-tokens", type=int, help="Bound generated output for this server")
    parser.add_argument("--thinking-level", choices=('none','minimal','low','medium','high','xhigh'))
    args = parser.parse_args()
    if args.settings_root:
        settings_root = args.settings_root.resolve()
        if not (settings_root / '.env').is_file():
            parser.error('The analysis settings directory must contain an existing .env file.')
        os.environ['REASONING_API_SETTINGS_ROOT'] = str(settings_root)
    if args.max_output_tokens is not None and not 1 <= args.max_output_tokens <= 65536:
        parser.error('--max-output-tokens must be between 1 and 65536')
    for key,value in [('PROVIDER',args.provider),('MODEL',args.model),('MAX_OUTPUT_TOKENS',args.max_output_tokens),('THINKING_LEVEL',args.thinking_level)]:
        if value is not None: os.environ['ISSUE_ANALYSIS_'+key]=str(value)

    def run(script, *arguments):
        subprocess.run([sys.executable, "-X", "utf8", ROOT / "scripts" / script, *arguments],
                       cwd=ROOT, check=True)

    if not args.skip_prepare:
        prepare()

    # 소개 화면과 모니터만 제공한다. 중간 결과와 SQLite는 문서 루트 밖에 둔다.
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as work:
        work = Path(work)
        public = work / "public"
        app = public / "app"
        app.mkdir(parents=True)
        landing = ROOT / "design/landing"
        for name in ("index.html", "offline.html", "manifest.webmanifest", "sw.js"):
            shutil.copyfile(landing / name, public / name)
        shutil.copytree(landing / "assets", public / "assets")
        fonts = public / "assets/fonts"
        fonts.mkdir(exist_ok=True)
        for font in (ROOT / "design/runtime/_ds").glob("*/assets/fonts/PretendardVariable.woff2"):
            shutil.copy(font, fonts)
        build_monitor_app(app / "index.html")
        handler = partial(Handler, directory=public)
        with LocalServer(("127.0.0.1", args.port), handler) as server:
            print(f"http://127.0.0.1:{server.server_port}/app/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
