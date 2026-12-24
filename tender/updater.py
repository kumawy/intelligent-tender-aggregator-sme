"""Explicit, local installer handoff with integrity checking and rollback."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from . import maintenance

SCRIPT = r'''param([string]$Plan)
$ErrorActionPreference = 'Stop'
$p = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
function HashFile([string]$Path) {
  $stream = [System.IO.File]::OpenRead($Path)
  $algorithm = [System.Security.Cryptography.SHA256]::Create()
  try { return [System.BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
  finally { $stream.Dispose(); $algorithm.Dispose() }
}
try {
  Wait-Process -Id $p.pid -Timeout 180 -ErrorAction SilentlyContinue
  if (Get-Process -Id $p.pid -ErrorAction SilentlyContinue) { throw 'Application still running' }
  if ((HashFile $p.candidate) -ne $p.sha256) { throw 'Candidate hash changed' }
  if (-not $p.rollback) { Copy-Item -LiteralPath $p.target -Destination $p.previous -Force }
  $next = $p.target + '.next'
  Copy-Item -LiteralPath $p.candidate -Destination $next -Force
  $replaced = $false
  for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try { [System.IO.File]::Replace($next, $p.target, [System.Management.Automation.Language.NullString]::Value); $replaced = $true; break }
    catch { $replaceError = $_.Exception.Message; Start-Sleep -Milliseconds 500 }
  }
  if (-not $replaced) { throw ('Original EXE preserved. Replacement failed: ' + $replaceError) }
  if ((HashFile $p.target) -ne $p.sha256) { throw 'Installed hash mismatch' }
  $args = '--data-dir "' + $p.data_dir + '"'
  if ($p.no_browser) { $args = $args + ' --no-browser' }
  if ($p.classic) { $args = $args + ' --classic' }
  Start-Process -FilePath $p.target -ArgumentList $args -WindowStyle Hidden
  'installed' | Set-Content -LiteralPath $p.result -Encoding UTF8
} catch {
  $_.Exception.Message | Set-Content -LiteralPath $p.result -Encoding UTF8
}
'''


def status(work):
    directory=Path(work.app.root_dir)/'updates'
    result=directory/'result.txt'
    return {'portable_exe':bool(getattr(sys,'frozen',False)),'rollback_available':(directory/'previous.exe').is_file(),
            'result':result.read_text(encoding='utf-8-sig')[:1000] if result.exists() else '',
            'note':'Локальное обновление из доверенного EXE. SHA-256 проверяет целостность, но не подтверждает издателя. Автоматическая загрузка из интернета не настроена.'}


def stage(work,data):
    if not getattr(sys,'frozen',False) or os.name!='nt':raise ValueError('Обновление доступно в готовой Windows-программе')
    if data.get('trusted') is not True:raise ValueError('Подтвердите, что файл получен от доверенного автора программы')
    maintenance.idle(work)
    if (Path(work.app.data_dir)/'pending-restore.json').exists():raise ValueError('Сначала завершите восстановление данных')
    directory=Path(work.app.root_dir)/'updates';directory.mkdir(exist_ok=True)
    rollback=data.get('rollback') is True
    source=directory/'previous.exe' if rollback else maintenance.uploaded(work,data.get('upload_id'))
    expected=str(data.get('sha256','')).lower().strip()
    if rollback:expected=maintenance.sha(source)
    if not re.fullmatch(r'[a-f0-9]{64}',expected) or maintenance.sha(source)!=expected:raise ValueError('SHA-256 не совпадает. Получите контрольную сумму у автора файла.')
    with source.open('rb') as stream:
        if stream.read(2)!=b'MZ':raise ValueError('Ожидался Windows EXE')
    backup=maintenance.create(work)
    candidate=directory/'candidate.exe';shutil.copyfile(source,candidate)
    script=directory/'install.ps1';script.write_text(SCRIPT,encoding='utf-8-sig')
    plan=directory/'plan.json'
    target=Path(sys.executable).resolve()
    plan.write_text(json.dumps({'pid':os.getpid(),'target':str(target),'candidate':str(candidate),'previous':str(directory/'previous.exe'),
        'data_dir':str(Path(work.app.root_dir).resolve()),'result':str(directory/'result.txt'),'sha256':expected,'rollback':rollback,'no_browser':'--no-browser' in sys.argv,'classic':'--classic' in sys.argv}),encoding='utf-8')
    subprocess.Popen(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),'-Plan',str(plan)],
        creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        env={**os.environ,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
    return {'ok':True,'backup':backup['id'],'message':'Обновление подготовлено. Нажмите «Выход» в течение 3 минут: после закрытия программа заменит EXE и запустит новую версию. Откат EXE доступен здесь же; данные восстанавливаются отдельно из резервной копии.'}
