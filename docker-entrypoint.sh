#!/usr/bin/env bash
set -e

STORAGE_ROOT="${STORAGE_DIR:-/storage}"

if [ -d "$STORAGE_ROOT" ]; then
  mkdir -p "$STORAGE_ROOT/data" "$STORAGE_ROOT/uploads" "$STORAGE_ROOT/exports"
  rm -rf /app/data /app/uploads /app/exports
  ln -s "$STORAGE_ROOT/data" /app/data
  ln -s "$STORAGE_ROOT/uploads" /app/uploads
  ln -s "$STORAGE_ROOT/exports" /app/exports
else
  mkdir -p /app/data /app/uploads /app/exports
fi

exec uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1