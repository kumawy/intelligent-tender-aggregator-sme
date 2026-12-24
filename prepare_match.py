"""Build-time download of the multilingual text model. The running application never downloads it."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent / 'assets' / 'match'
LIMIT = 200 * 1024 * 1024


def main():
    (ROOT / 'models').mkdir(parents=True, exist_ok=True)
    for model in json.loads((ROOT / 'models.json').read_text(encoding='utf-8')).values():
        target = ROOT / 'models' / model['file']
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == model['sha256']:
            print('Verified: ' + model['file'], flush=True)
            continue
        with urllib.request.urlopen(model['url'], timeout=120) as response:
            data = response.read(LIMIT)
        if hashlib.sha256(data).hexdigest() != model['sha256']:
            raise RuntimeError('Model hash mismatch: ' + model['file'])
        target.write_bytes(data)
        print('Downloaded and verified: ' + model['file'], flush=True)


if __name__ == '__main__':
    main()
