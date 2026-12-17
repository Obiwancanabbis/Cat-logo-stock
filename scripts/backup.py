"""Backup consistente con SQLite en uso. Nunca copiar solamente .sqlite3 si hay WAL."""
import sqlite3,sys
from pathlib import Path
if len(sys.argv)!=3: raise SystemExit('Uso: python scripts/backup.py origen.sqlite3 destino.sqlite3')
src=Path(sys.argv[1]);dst=Path(sys.argv[2])
if not src.exists() or dst.exists(): raise SystemExit('Origen debe existir y destino debe ser nuevo.')
with sqlite3.connect(src) as source, sqlite3.connect(dst) as target: source.backup(target)
print('Respaldo creado:',dst)
