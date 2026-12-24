"""Build-time model download. The installed application never downloads OCR models."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent / 'assets' / 'ocr'
for model in json.loads((ROOT / 'models.json').read_text(encoding='utf-8')).values():
    target = ROOT / model['file']
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == model['sha256']:
        print('Verified: ' + model['file'], flush=True)
        continue
    with urllib.request.urlopen(model['url'], timeout=90) as response:
        data = response.read(80 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != model['sha256']:
        raise RuntimeError('Model hash mismatch: ' + model['file'])
    target.write_bytes(data)
    print('Downloaded and verified: ' + model['file'], flush=True)
