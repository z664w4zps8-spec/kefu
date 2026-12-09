#!/bin/bash
pkill -f "uvicorn api.main:app" 2>/dev/null || true
nginx -s quit 2>/dev/null || true
echo "stopped"
