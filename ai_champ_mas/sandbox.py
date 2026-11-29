"""macOS Seatbelt + restricted Python surface; never fall back to host execution."""
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
import time

from .code_worker import check_source


def execute_python(entry, codes, payload):
    for code in [codes[entry]]:
        try:
            check_source(code)
        except (ValueError, SyntaxError) as error:
            return {"ok": False, "error": type(error).__name__ + ": " + str(error)[:300], "executed": []}
    if sys.platform != "darwin" or not Path('/usr/bin/sandbox-exec').exists():
        raise RuntimeError("Required OS sandbox unavailable; no host-code fallback")
    executable = Path(sys.executable).resolve()
    worker = Path(__file__).with_name('code_worker.py').resolve()
    roots = {str(Path(sys.prefix).resolve()), str(Path(sysconfig.get_path('stdlib')).resolve()),
             '/System/Library', '/usr/lib', '/Library/Apple/System/Library'}
    # JSON quoting is also valid for these literal SBPL path strings (not shell text).
    reads = ' '.join('(subpath '+json.dumps(p)+')' for p in sorted(roots))
    with tempfile.TemporaryDirectory(prefix='ai-champ-code-') as directory:
        folder = Path(directory).resolve()
        profile = folder/'policy.sb'
        stdout, stderr, input_file = folder/'stdout.json', folder/'stderr.txt', folder/'input.json'
        policy = ('(version 1) (deny default) '
                  '(allow process-exec (subpath '+json.dumps(str(Path(sys.prefix).resolve()))+')) '
                  '(allow file-read* '+reads+' (literal '+json.dumps(str(worker))+') (literal '+json.dumps(str(input_file))+') (literal "/") (literal "/dev/null")) '
                  '(allow file-write* (literal '+json.dumps(str(stdout))+') (literal '+json.dumps(str(stderr))+')) '
                  '(allow file-read-metadata) (allow sysctl-read)')
        profile.write_text(policy)
        encoded = json.dumps({"entry": entry, "codes": codes, "payload": payload}, ensure_ascii=False).encode()
        if len(encoded) > 250000:
            return {"ok": False, "error": "payload_limit", "executed": []}
        input_file.write_bytes(encoded)
        with input_file.open('rb') as inp, stdout.open('wb') as out, stderr.open('wb') as err:
            process = subprocess.Popen(['/usr/bin/sandbox-exec', '-f', str(profile), str(executable), '-S', str(worker)],
                stdin=inp, stdout=out, stderr=err, cwd=folder,
                env={'PATH':str(executable.parent)+':/usr/bin', 'LANG':'en_US.UTF-8', 'PYTHONHASHSEED':'0', 'PYTHONDONTWRITEBYTECODE':'1'}, close_fds=True)
            deadline = time.monotonic() + 5
            # Darwin rejects address-space rlimits here; enforce a sampled RSS watchdog.
            while process.poll() is None:
                rss = subprocess.run(['/bin/ps', '-o', 'rss=', '-p', str(process.pid)], capture_output=True, text=True).stdout.strip()
                failure = 'memory_limit' if rss.isdigit() and int(rss) > 262144 else 'execution_timeout' if time.monotonic() > deadline else None
                if failure:
                    process.kill()
                    process.wait()
                    return {"ok": False, "error": failure, "executed": []}
                time.sleep(.02)
        diagnostics = stderr.read_text(errors='replace')[:1000]
        if 'sandbox_apply' in diagnostics or 'sandbox-exec:' in diagnostics:
            raise RuntimeError("OS sandbox could not be initialized; execution stopped")
        if process.returncode:
            return {"ok": False, "error": "worker_exit_"+str(process.returncode), "executed": []}
        try:
            result = json.loads(stdout.read_text())
            if not isinstance(result, dict) or 'ok' not in result:
                raise ValueError()
            return result
        except (ValueError, UnicodeError):
            return {"ok": False, "error": "invalid_worker_output", "executed": []}
