"""Windows system tools and Codex installation discovery."""

import os
import subprocess
from pathlib import Path

import psutil


def system_program(name):
    return str(Path(os.environ['SystemRoot']) / name)


def powershell(script):
    result = subprocess.run(
        [
            system_program('System32/WindowsPowerShell/v1.0/powershell.exe'),
            '-NoProfile',
            '-NonInteractive',
            '-Command',
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + script,
        ],
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=20,
    )
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip())
    return result.stdout.strip()


def codex_exe():
    """Prefer explicit PATH directories, then a running Store app or its registered location."""
    cwd = Path.cwd()
    for entry in os.environ.get('PATH', '').split(os.pathsep):
        folder = Path(entry.strip('"'))
        if folder.is_absolute() and folder != cwd:
            candidate = folder / 'codex.exe'
            if candidate.is_file():
                return str(candidate)

    for process in psutil.process_iter(['exe']):
        path = Path(process.info.get('exe') or '.')
        if 'openai.codex_' in str(path).lower():
            candidate = path.parent / 'resources' / 'codex.exe'
            if candidate.is_file():
                return str(candidate)

    location = powershell('(Get-AppxPackage OpenAI.Codex | Select-Object -First 1).InstallLocation')
    candidate = Path(location) / 'app/resources/codex.exe'
    if candidate.is_absolute() and candidate.is_file():
        return str(candidate)
    raise FileNotFoundError('Codex')
