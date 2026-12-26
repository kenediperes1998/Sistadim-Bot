#!/usr/bin/env python3
# /home/nitesane98/Documents/Sistadim-ERP/scripts/auto-header.py
"""
Koreksi otomatis header path di setiap file .py.

Prinsip:
  - Base folder = PWD (os.getcwd()) kalau tanpa argumen.
  - Header = os.path.abspath(file) -> SELALU path asli file tersebut.
  - Kalau sudah ada path comment -> di-update di posisinya.
  - Kalau belum ada -> ditambahkan di baris pertama
    (setelah shebang / coding declaration kalau ada).

Contoh:
    cd /home/nitesane98/Documents
    python fix_header.py
    # -> semua .py di Documents/ (rekursif) dikoreksi headernya
    #    header = /home/nitesane98/Documents/<subfolder>/.../<file>.py
"""

import os
import sys

EXCLUDE_DIRS = {
    '.git', '__pycache__', 'venv', '.venv', 'env', '.env',
    'node_modules', '.idea', '.vscode', 'build', 'dist',
    '.mypy_cache', '.pytest_cache', '.tox', 'site-packages',
}


def is_path_comment(line: str) -> bool:
    """
    Baris yang isinya HANYA path file .py.
    Match: '# /home/x/y.py' atau '# scripts/register_user.py'
    Skip : '# TODO: ...', '# see /path/x.py'
    """
    s = line.strip()
    if not s.startswith('#'):
        return False
    c = s.lstrip('#').strip()
    if not c or ' ' in c or not c.endswith('.py'):
        return False
    return '/' in c or '\\' in c


def find_path_comment_idx(lines):
    """Cari index baris path comment (kalau ada)."""
    for i, ln in enumerate(lines):
        if is_path_comment(ln):
            return i
    return -1


def process_file(path: str, dry_run: bool = False):
    abs_path  = os.path.abspath(path)
    new_line  = f"# {abs_path}\n"

    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
    except (UnicodeDecodeError, OSError) as e:
        print(f"[SKIP]     {path}: {e}")
        return

    idx = find_path_comment_idx(lines)

    if idx != -1:
        # Sudah ada -> update di tempat (tidak pindah baris)
        if lines[idx] == new_line:
            print(f"[OK]       {path}")
            return
        if dry_run:
            print(f"[WOULD-FIX] {path}")
            return
        lines[idx] = new_line
        status = "[UPDATED] "
    else:
        # Belum ada -> sisipkan setelah shebang/coding
        insert = 0
        while insert < len(lines):
            low = lines[insert].lower()
            if lines[insert].startswith('#!') or 'coding:' in low or 'coding=' in low:
                insert += 1
            else:
                break
        if dry_run:
            print(f"[WOULD-ADD] {path}")
            return
        lines.insert(insert, new_line)
        status = "[ADDED]   "

    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines(lines)
        print(f"{status} {path}")
    except OSError as e:
        print(f"[ERROR]    {path}: {e}")


def main():
    args     = [a for a in sys.argv[1:] if not a.startswith('--')]
    dry_run  = '--dry-run' in sys.argv or '-n' in sys.argv
    base_dir = os.path.abspath(args[0] if args else os.getcwd())

    if not os.path.isdir(base_dir):
        print(f"Error: '{base_dir}' bukan folder valid.")
        sys.exit(1)

    print(f"Base (PWD)  : {base_dir}")
    print(f"Dry-run     : {dry_run}")
    print("-" * 70)

    total = 0
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = sorted(d for d in dirs
                         if d not in EXCLUDE_DIRS and not d.startswith('.'))
        for name in sorted(files):
            if name.endswith('.py'):
                process_file(os.path.join(root, name), dry_run=dry_run)
                total += 1

    print("-" * 70)
    print(f"Selesai. {total} file .py diproses.")


if __name__ == '__main__':
    main()