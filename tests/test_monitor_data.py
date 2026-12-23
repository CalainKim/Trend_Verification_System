from pathlib import Path
import hashlib
import json
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from monitor_data import destination, install, fingerprint


def bundle(path, files):
    with ZipFile(path, 'w') as archive:
        manifest = dict(files=[])
        for name, content, valid in files:
            archive.writestr(name, content)
            manifest['files'].append(dict(path=name, size=len(content), sha256=hashlib.sha256(content).hexdigest() if valid else 'broken'))
        archive.writestr('manifest.json', json.dumps(manifest))


def test_failed_validation_does_not_apply_any_files(tmp_path):
    zipfile=tmp_path/'bundle.zip';target=tmp_path/'restored'
    bundle(zipfile,[('data/signals.sqlite',b'first',True),('private/monitor/analyses.sqlite3',b'broken',False)])
    with pytest.raises(ValueError):install(zipfile,target)
    assert not (target/'data/signals.sqlite').exists()


def test_restore_preserves_existing_data_by_default(tmp_path):
    zipfile=tmp_path/'bundle.zip';target=tmp_path/'restored'
    bundle(zipfile,[('data/signals.sqlite',b'original',True)])
    install(zipfile,target)
    with pytest.raises(FileExistsError):install(zipfile,target)
    assert (target/'data/signals.sqlite').read_bytes()==b'original'


@pytest.mark.parametrize('name',['../outside','/outside','C:/outside','folder\\outside'])
def test_unsafe_destination_rejected(tmp_path,name):
    with pytest.raises(ValueError):destination(tmp_path,name)


def test_export_blocks_credential_content(tmp_path):
    path=tmp_path/'secret';path.write_bytes(b'sk-proj-'+b'x'*48)
    with pytest.raises(ValueError):fingerprint(path)
