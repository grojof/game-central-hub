#!/usr/bin/env bash
# setup-dev.sh — Entorno de desarrollo en WSL / Linux / macOS
# Uso: bash setup/setup-dev.sh

set -e

PYTHON_MIN="3.11"
VENV_DIR=".venv"

echo "=== Game Central Hub — Setup de desarrollo ==="
echo ""

# Verificar Python
if ! command -v python3 &>/dev/null; then
  echo "[ERROR] Python3 no encontrado. Instálalo con:"
  echo "  Ubuntu/WSL:  sudo apt update && sudo apt install python3 python3-pip python3-venv"
  echo "  macOS:       brew install python@3.12"
  exit 1
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "[OK] Python $PY_VER"

# Crear entorno virtual
if [ ! -d "$VENV_DIR" ]; then
  echo "[-] Creando entorno virtual en $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

# Activar e instalar dependencias
source "$VENV_DIR/bin/activate"
echo "[-] Instalando dependencias..."
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt
echo "[OK] Dependencias instaladas"

# Crear carpeta data si no existe
mkdir -p data

echo ""
echo "=== Listo ==="
echo ""
echo "Para arrancar el panel:"
echo "  source $VENV_DIR/bin/activate"
echo "  python run.py --reload        # host/puerto de config.yaml (9090 por defecto)"
echo ""
echo "Accede en:  http://localhost:9090"
echo "Login:      admin / admin  (cambia default_admin_password en config.yaml antes del primer arranque)"
echo "AVISO:      config.yaml apunta paths.* a C:\gamehub. En WSL/Linux cambialos a rutas locales (p. ej. ./data)."
echo ""
echo "NOTA: Los servidores de juego Windows-only (ej. Windrose) no funcionan en WSL."
echo "      Usa tools/mock_server.py para simular un servidor durante el desarrollo."
