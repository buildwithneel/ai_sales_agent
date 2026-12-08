# Vidur AI Sales Agent — Performance Baseline (Phase 0)

**Recorded At:** 2026-12-08  
**Branch / Commit:** `perf/frontend-optimization` at `5e60c1d` (zero source code edits)  
**Environment:** Windows 11 local workspace, Node `v24.4.1`, Chrome (`--headless=new --use-gl=angle --use-angle=swiftshader`), `vite preview --port 4174`

---

## 1. Typecheck & Production Build Baseline

- **`npm run lint` (`tsc --noEmit`):** Exit code `0`
- **`npm run build` (`tsc && vite build`):** Exit code `0` (`2602` modules transformed in `8.14s`)

| Dist Asset | Minified Size | Gzip Size | Notes |
|---|---:|---:|---|
| `dist/assets/index-DPAxoE3I.js` | **2,953.79 kB** (`2,997,616 B` raw) | **794.17 kB** | Monolithic entry chunk (`714` modules / `6,875.8 KB` source) |
| `dist/assets/html2canvas.esm-CBrSDip1.js` | `201.42 kB` | `48.03 kB` | Dynamic chunk internal to `jspdf` |
| `dist/assets/index.es-BFh0OX2s.js` | `150.81 kB` | `51.59 kB` | Dynamic chunk internal to `jspdf` |
| `dist/assets/purify.es-DDpmou9H.js` | `29.05 kB` | `11.18 kB` | Dynamic chunk internal to `jspdf` |
| `dist/assets/index-9-ESXIOA.css` | `113.20 kB` | `18.39 kB` | Tailwind + globals bundle |
| `dist/assets/index-BFjZMyz7.mp4` | **2,382.97 kB** (`2,382,974 B`) | — | Intro curtain video (`preload="auto"`) |
| `dist/index.html` | `2.45 kB` | `1.00 kB` | Entry HTML |

### Main Bundle Sourcemap Composition (`6,875.8 KB` unminified across `714` modules)

- `three`: `2,083.7 KB` (`30.3%`)
- `src/components`: `1,170.3 KB` (`17.0%`)
- `xlsx`: `875.1 KB` (`12.7%`)
- `framer-motion` + `motion-dom`: `441.1 KB` (`6.4%`)
- `src/pages`: `420.2 KB` (`6.1%`)
- `jspdf` (`+pako/fflate/fast-png/iobuffer`): `699.5 KB` (`10.2%`)
- `src/data`: `287.2 KB` (`4.2%`)
- `@remix-run/router` + `react-router` + `react-router-dom`: `308.0 KB` (`4.5%`)
- `react` + `react-dom`: `138.5 KB` (`2.0%`)
- `src/i18n`: `105.9 KB` (`1.5%`)
- `lucide-react`: `79.2 KB` (`1.2%`)

---

## 2. Static Asset Baseline (`public/` & `video/`)

| Asset | Exact Size | Usage |
|---|---:|---|
| `video/index.mp4` | `2,382,974 B` | Intro Three.js `VideoTexture` |
| `public/logo.png` | `141,977 B` | Header, Login, Register, Curtain, Sidebar |
| `public/logo-icon.png` | `98,698 B` | Favicon, Hero chip, PWA banner, Collapsed sidebar |
| `public/pwa-icon-512.png` | `98,698 B` | PWA manifest icon |
| `public/pwa-maskable-512.png` | `78,947 B` | PWA maskable icon |
| `public/pwa-icon-192.png` | `23,723 B` | PWA manifest icon |
| `public/apple-touch-icon.png` | `17,923 B` | Apple touch icon |
| `public/favicon.svg` | `17,849 B` | Vector icon fallback |
| `public/pwa-maskable-192.png` | `16,938 B` | PWA maskable icon |

---

## 3. Headless Chrome DevTools Runtime Telemetry

Measured via Chrome DevTools Protocol (`Network.setCacheDisabled: true`) on `http://127.0.0.1:4174`:

| Scenario | Cold/Warm Cache Note | FCP | LCP | CLS | Long Tasks (>50 ms) | Blocking (>50 ms) | Max Task | Total Transfer | Script Duration | Heap Used | JS Errors |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Landing `/` Desktop (1440×900, 1x CPU)** | Cold first visit | **2,700 ms** | **3,000 ms** | `0.0017` | **5** | **1,673 ms** | **1,121 ms** | **3,439,621 B** (`11` req) | **1,887 ms** | `9.70 MB` | `0` |
| **Login `/login` Desktop (1440×900, 1x CPU)** | Local assets served by newly-registered SW (`transferSize=0` except Google Fonts `1,042 B`); full `2.95 MB` bundle still required on true cold visit | `436 ms` | `1,672 ms` | `0` | `0` | `0 ms` | `0 ms` | `1,042 B` (SW hit) | `36 ms` | `13.52 MB` | `0` |
| **Landing `/` Mobile (390×844, 4x CPU throttle)** | Local assets served by SW (`transferSize=0` except Google Fonts `1,042 B`); measures JS eval/DOM/Canvas/WebGL cost | `736 ms` | **2,924 ms** | `0.001` | **7** | **918 ms** | **359 ms** | `1,042 B` (SW hit) | **1,230 ms** | `19.72 MB` | `0` |

### Cold Landing `/` Initial Network Requests (`11` requests, `3,439,621 B` total)
- `/assets/index-BFjZMyz7.mp4` (`2,383,274 B`, `575 ms`)
- `/assets/index-DPAxoE3I.js` (`794,467 B`, `78 ms`)
- `/logo.png` (`142,277 B`, `4 ms`)
- `/logo-icon.png` (`98,998 B`, `3 ms`)
- `/assets/index-9-ESXIOA.css` (`18,689 B`, `12 ms`)
- `https://fonts.googleapis.com/css2?family=Inter:...` (`1,042 B`, `271 ms`)
- `/manifest.json` (`874 B`, `11 ms`) + icon requests (`/favicon.svg`, duplicate `/logo-icon.png`)

---

## 4. Toolchain & Measurement Notes

- Local `lighthouse` and `playwright` Node packages are not installed globally, so runtime metrics were collected directly via Chrome Headless (`chrome.exe --headless=new`) and Chrome DevTools Protocol (`Performance`, `Network`, `Page`, `Emulation` APIs) with `PerformanceObserver` (`largest-contentful-paint`, `layout-shift`, `longtask`).
- Note for Phase 10 final comparison: `cdp_measure.mjs` will be run with isolated fresh profiles per route (`/` cold Desktop, `/login` cold Desktop, and `/` cold Mobile 4x CPU) so Service Worker warm-cache effects do not mask `/login` or mobile initial download transfer measurements.
