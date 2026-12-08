"""저장소의 스냅샷으로 만든 모니터를 이 컴퓨터에서 비밀번호 없이 제공한다."""

import argparse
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
    pass

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4197)
    parser.add_argument("--skip-prepare", action="store_true", help="Use the current evidence index for a UI preview")
    args = parser.parse_args()

    def run(script, *arguments):
        subprocess.run([sys.executable, "-X", "utf8", ROOT / "scripts" / script, *arguments],
                       cwd=ROOT, check=True)

    (ROOT / "build").mkdir(exist_ok=True)
    if not args.skip_prepare:
        prepare()

    # 소개 화면과 모니터만 제공한다. 중간 결과와 SQLite는 문서 루트 밖에 둔다.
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
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
            print(f"http://127.0.0.1:{server.server_port}/app/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
