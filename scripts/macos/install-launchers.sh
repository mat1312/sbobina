#!/usr/bin/env bash
# Creates two double-clickable launchers in ~/Applications:
#   trascrivi-ultima-registrazione.command  transcribes the latest screen recording
#   trascrivi-file.command                  transcribes the file passed to it
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
target="${1:-$HOME/Applications}"
mkdir -p "$target"

if [[ ! -x "$repo/.venv/bin/sbobina" ]]; then
  echo "Install the project first: python3 -m venv .venv && .venv/bin/pip install -e ." >&2
  exit 1
fi

cat > "$target/trascrivi-ultima-registrazione.command" <<LAUNCHER
#!/usr/bin/env bash
cd "$repo"
./.venv/bin/sbobina
echo; read -n1 -rsp "Premi un tasto per chiudere..."
LAUNCHER

cat > "$target/trascrivi-file.command" <<LAUNCHER
#!/usr/bin/env bash
cd "$repo"
if [ -z "\${1:-}" ]; then echo "Trascina un file audio o video su questa icona."; read -n1 -rs; exit 1; fi
./.venv/bin/sbobina "\$1"
echo; read -n1 -rsp "Premi un tasto per chiudere..."
LAUNCHER

chmod +x "$target/trascrivi-ultima-registrazione.command" "$target/trascrivi-file.command"
echo "Launchers written to $target"
