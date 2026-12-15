"""Service-only private archive, exact-membership paging, no retention action.

Never run via a public artifact upload or mirror. Default output is gitignored,
mode 0600. The independent PGlite restore must pass before the bundle is usable.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from common import rpc

ROOT=Path(__file__).resolve().parents[1]


def verification_environment():
    """The offline verifier needs a runtime, not database or Git credentials."""
    allowed=('PATH','HOME','TMPDIR','TMP','TEMP','LANG','LC_ALL','TZ',
             'LD_LIBRARY_PATH','SYSTEMROOT','WINDIR')
    return {key:os.environ[key] for key in allowed if key in os.environ}


def export(path, *, call=rpc, ledger_output=None, sealed=()):
    snapshot=call('begin_original_side_archive')
    raw=snapshot['payload']
    if hashlib.sha256(raw.encode()).hexdigest()!=snapshot['sha256']:
        raise ValueError('private archive membership hash mismatch')
    manifest=json.loads(raw)
    packets=[]
    for entity in manifest['entities']:
        rows=entity.get('mutable_snapshot',[])
        ids=entity.get('immutable_ids',[])
        for i in range(0,len(ids),25):
            rows+=call('read_original_side_archive_rows',{'p_table':entity['table'],'p_ids':ids[i:i+25]})
        if len(rows)!=entity['rows']:
            raise ValueError('private archive row count mismatch')
        packets.append(dict(table=entity['table'],rows=rows))
    data=dict(manifest={k:snapshot[k] for k in ('payload','sha256')},packets=packets)
    if 'history' in snapshot:
        data['history']=snapshot['history']
    body=json.dumps(data,separators=(',',':'))
    document=json.dumps(dict(payload=body,sha256=hashlib.sha256(body.encode()).hexdigest()),separators=(',',':'))
    path=Path(path).resolve()
    if path.is_relative_to(ROOT) and not path.is_relative_to(ROOT/'.private'):
        raise ValueError('private evidence cannot be written into tracked/public repository paths')
    path.parent.mkdir(parents=True,exist_ok=True)
    # A final filename is evidence that offline verification completed. Never
    # leave an apparently usable bundle when the verifier fails or is killed.
    if path.exists():
        raise FileExistsError(path)
    fd,temporary=tempfile.mkstemp(prefix='.'+path.name+'.',suffix='.unverified',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as fh:
            fh.write(document)
            fh.flush()
            os.fsync(fh.fileno())
        command=['node',str(ROOT/'tools/restore_original_sides.cjs'),temporary]
        if ledger_output is not None:
            ledger_output=Path(ledger_output).resolve()
            if ledger_output.is_relative_to(ROOT) and not ledger_output.is_relative_to(ROOT/'.private'):
                raise ValueError('private ledger assets cannot enter public source')
            command+=['--ledger-output',str(ledger_output)]
        # Committed sealed parts restore together with the rolling rows.
        for part in sealed:
            command+=['--sealed',str(part)]
        subprocess.run(command,cwd=ROOT,
                       check=True,capture_output=True,timeout=300,env=verification_environment())
        # Hard-link publication is atomic and refuses a concurrently created
        # target; os.replace would silently overwrite a different archive.
        os.link(temporary,path)
    finally:
        os.unlink(temporary)
    return dict(verified=True,tables=len(packets),rows=sum(len(x['rows']) for x in packets),sha256=hashlib.sha256(body.encode()).hexdigest())


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',default=str(ROOT/'.private/original-sides.json'))
    print(export(parser.parse_args().output))
