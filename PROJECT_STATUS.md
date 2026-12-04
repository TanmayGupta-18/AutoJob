# Project status

## Frontend npm audit remediation (2026-12-04)

### Before → After (lockfile resolved)

| Package | Type | Before | After |
| --- | --- | --- | --- |
| axios | direct | 1.8.4 | **1.22.0** |
| react-router-dom | direct | 7.4.0 | **7.18.7** |
| react-router | transitive | 7.4.0 | **7.18.7** |
| turbo-stream | transitive | 2.4.0 | **removed** |
| postcss | direct (dev) | 8.5.3 | **8.5.34** |
| vitest | direct (dev) | 3.0.9 | **4.1.9** (major, dev-only) |
| @vitest/mocker | transitive | 3.0.9 | **4.1.9** |
| tinypool | transitive | 1.1.1 | **removed** |

vitest 3.x still pulls tinypool 1.x (critical); vitest 4 drops it. Production app code unchanged. vite.config.ts remains compatible.

### Verification in this sandbox

- npm audit: registry endpoint 404 — could not re-score advisories here
- package-lock.json updated; tinypool/turbo-stream ABSENT from tree
- npm install / test / build: timed out (120s sandbox limit)

Re-run on Windows: `cd frontend && npm ci && npm audit && npm test && npm run build`

Backend/migrations/data unchanged. Phase 4 not started.

## Vitest patch (2026-12-04 evening)

- `vitest` **4.1.9 → 4.1.12** (exact)
- Resolved `@vitest/mocker` **4.1.12** (matches vitest)
- `package-lock.json` regenerated via `npm install vitest@4.1.12 --save-exact --package-lock-only`
- tinypool / turbo-stream still ABSENT
- `npm test` / `npm run build` / `npm audit` not re-run in this environment

## Lockfile registry URL fix (2026-12-04)

- Found **30** `resolved` URLs using `http://35.245.43.102/npm/...`
- Rewrote all to `https://registry.npmjs.org/...`
- After fix: **301/301** resolved URLs on `registry.npmjs.org`; **0** IP-based or `http://` tarball URLs
- Exact versions preserved (vitest 4.1.12, axios 1.22.0, react-router-dom 7.18.7, postcss 8.5.34)
- `npm ci` / install / tests not re-run in this environment

## Resume upload FormData fix (2026-12-04)

Root cause: axios default `Content-Type: application/json` serialized File to `{}`.
Fixed in httpClient + profileService/jobService FormData uploads. Backend unchanged.
