#!/usr/bin/env bash
# Builds the public read-only static demo (VITE_STATIC_DEMO=1) into frontend/dist-static/.
# Needs the snapshot in frontend/static-demo/demo/ (capture-static-demo.mjs + scripts/static_demo_previews.py).
# Nothing here reads .env; the default local build (dist/) is untouched.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f static-demo/demo/manifest.json ] || { echo "缺少快照：先运行 capture-static-demo.mjs"; exit 2; }
rm -rf dist-static
VITE_STATIC_DEMO=1 npx vite build --outDir dist-static --emptyOutDir --logLevel warn
cp -R static-demo/demo dist-static/demo
# SPA fallback; unknown /demo/* paths must stay 404 (never index.html), so missing files are reported honestly
printf '%s\n' '/demo/*  /demo/not-included.json  404' '/api/*  /demo/not-included.json  404' '/*  /index.html  200' > dist-static/_redirects
printf '%s\n' '{"error":{"code":"STATIC_DEMO_MISSING","message":"线上演示版未包含这项内容，本地运行可得（见 README）"}}' > dist-static/demo/not-included.json
printf '%s\n' '/*' '  X-Content-Type-Options: nosniff' '  Referrer-Policy: same-origin' '  X-Frame-Options: SAMEORIGIN' > dist-static/_headers
du -sh dist-static | awk '{print "dist-static: " $1}'
