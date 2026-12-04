"""Verify the package SHA256SUMS.txt using only Python's standard library."""
from pathlib import Path
import hashlib
import sys

root = Path(__file__).resolve().parents[1]
errors = []
count = 0
for line in (root / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
    if not line.strip():
        continue
    expected, relative = line.split('  ', 1)
    target = (root / relative).resolve()
    if root.resolve() not in target.parents or not target.is_file():
        errors.append(relative + ': missing or invalid path')
        continue
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    if actual != expected:
        errors.append(relative + ': hash mismatch')
    count += 1
print(f'Checked {count} files; {len(errors)} errors.')
for error in errors:
    print(error)
sys.exit(1 if errors else 0)
