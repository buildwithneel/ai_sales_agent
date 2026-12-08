# Vidur AI Sales Agent — Frontend Performance Audit (Phase 0)

**Date:** 2026-12-08  
**Branch:** `perf/frontend-optimization` (branched from `frontend` at commit `5e60c1d`)  
**Stack:** React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.10` (`5.4.21` installed), Tailwind CSS `3.4.14`, React Router `6.28.0`, Framer Motion `11.11.11`, Three.js `0.187.0`, jsPDF `4.2.1`, SheetJS (`xlsx`) `0.18.5`, Lucide React `0.454.0` (`package.json` L12–36).  
**Status:** Phase 0 Baseline & Audit only — **zero application source edits applied**.

---

## 1. Executive Summary

Production builds (`npm run build`) currently emit a **2,953.79 kB minified (`794.17 kB` gzip)** monolithic entry JavaScript bundle (`dist/assets/index-DPAxoE3I.js`) plus a **2,382.97 kB** MP4 video (`dist/assets/index-BFjZMyz7.mp4`) loaded eagerly on `/` (`LandingPage`).

Verified runtime telemetry via headless Chrome DevTools Protocol against `vite preview` shows that a cold desktop load of `/` triggers:
- **First Contentful Paint (FCP):** `2,700 ms`
- **Largest Contentful Paint (LCP):** `3,000 ms`
- **5 main-thread Long Tasks (>50 ms)** totaling **`1,673 ms` blocking duration** (`1,121 ms` max single task), `1,887 ms` `ScriptDuration`, and **`3,439,621 B` (~3.44 MB)** transferred before user interaction.
- On an emulated mobile viewport (`390x844`, 4x CPU throttle), execution alone causes **7 Long Tasks**, **`918 ms` blocking time** (`359 ms` max task), and **`2,924 ms` LCP** even when cached locally.

The dominant bottlenecks fall into five confirmed root causes:
1. **Un-split route architecture & heavy libraries in initial entry bundle** (`three` = 2,083.7 KB unminified source / 30.3%, `xlsx` = 875.1 KB / 12.7%, `jspdf` = 335.6 KB / 4.9%, all 23+ route pages + mock datasets + all 4 i18n locale dictionaries bundled upfront).
2. **Synchronous procedural texture generation & continuous un-throttled Three.js simulation on landing** (`SilkTextureGenerator.ts` executes 65,536+ Canvas2D `fillRect` + template-string allocations synchronously on mount inside a `1024x1024` loop, while `SilkCurtain.tsx` runs `requestAnimationFrame` continuously without pausing when `document.hidden`).
3. **High-frequency React state updates for global cursor & typewriter effects** (`SpotlightCursor.tsx` stores pointer `{x, y}` in React state on `mousemove` and re-binds the global listener whenever `isVisible` changes).
4. **Service worker re-downloading content-hashed assets** (`public/service-worker.js` triggers background network `fetch()` even on cache hits for immutable `/assets/<hash>` files).
5. **Unoptimized oversized PNG branding/hero media & missing HTTP request cancellation** (`public/logo.png` `141,977 B`, `public/logo-icon.png` `98,698 B`, `video/index.mp4` `2,382,974 B` with `preload="auto"`, and `0` `AbortController` usages across all 316 TS/TSX files).

---

## 2. Architecture Overview

- **Entrypoint (`index.html`, `src/main.tsx`):** Loads Google Fonts `Inter` externally (`index.html` L24–29), runs an inline day/night theme initialization script (`L31–41`), mounts `<I18nProvider><App /></I18nProvider>`, and registers `/service-worker.js` on `window.load` (`src/main.tsx` L16–27).
- **Routing (`src/App.tsx`):** Wraps app in `ThemeProvider` -> `AuthProvider` -> `BusinessProvider` -> `BrowserRouter`. All routes (4 public routes, `/design-system`, 14+ workspace routes, and 6 `/admin/*` routes) are statically imported (`src/App.tsx` L3–40).
- **Authenticated Shell (`src/components/shell/AppShell.tsx`):** Renders sticky `<TopBar />`, `<PageContainer />` (Framer Motion `<motion.main>`), `<GlobalSearch />`, `<KeyboardShortcutsModal />`, `<SpotlightCursor />`, and `<AnimatedDock />`.
- **Service Worker (`public/service-worker.js`):** Manual SW (`vidur-cache-v4`) using network-first for navigation and cache-first with unconditional background `fetch()` for all same-origin static requests (`L111–126`).
- **Hosting Headers (`vercel.json`):** Rewrites all routes to `/index.html` and sets `Cache-Control: public, max-age=31536000, immutable` on `/assets/(.*)` (`L11–21`).

---

## 3. Initial Load & Rendering Path

On `/` (`LandingPage.tsx`):
1. `index.html` blocks/requests external stylesheet `https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap` (`271 ms` observed in CDP) alongside `/assets/index-9-ESXIOA.css` (`113.20 kB` / `18.39 kB` gzip) and `/assets/index-DPAxoE3I.js` (`2,953.79 kB` / `794.17 kB` gzip).
2. React parses all 714 bundled modules (including admin portal, XLSX parser, jsPDF generator, 287 KB of mock sales datasets, and all 4 languages) before mounting `App`.
3. `LandingPage` mounts `<CurtainIntro />` (`showIntro` defaults `true`, `L26`), locking `document.documentElement.style.overflow = 'hidden'`.
4. `CurtainIntro` synchronously mounts `<SilkCurtain />` (`three` WebGLRenderer + `ClothSimulation` + `createSilkTextureSet()`) and `<IntroVideo />` (`video/index.mp4` `2.38 MB` with `preload="auto"`).
5. `createSilkTextureSet()` (`SilkTextureGenerator.ts` L16–97) synchronously paints 3 `1024x1024` canvases (including nested 256×256 = 65,536 Canvas2D `fillRect` + `rgb(...)` allocations), delaying First Paint / FCP to `2,700 ms` and triggering a `1,121 ms` long task.

On `/login` (`Login.tsx`):
- Even though `/login` uses no 3D cloth or spreadsheet exports, it still downloads and parses the full `2.95 MB` monolithic bundle containing `three`, `xlsx`, `jspdf`, all 23 workspace/admin pages, and all mock datasets.

---

## 4. Bundle & Code-Splitting Analysis

Sourcemap attribution across the `714` modules (`6,875.8 KB` unminified source) inside the `2,953.79 kB` (`794.17 kB` gzip) main JS chunk:

| Source / Package | Unminified Size | Share of Main Chunk | Where Used | Status |
|---|---:|---:|---|---|
| `pkg:three` | `2,083.7 KB` | `30.3%` | Only `src/components/intro/*` (`CurtainIntro`, `SilkCurtain`, `ClothSimulation`, `SilkTextureGenerator`) | **Confirmed blocker** — loaded on `/login`, `/dashboard`, and all routes |
| `src/components` | `1,170.3 KB` | `17.0%` | All route-specific component trees | **Confirmed blocker** — statically pulled by eager route imports |
| `pkg:xlsx` | `875.1 KB` | `12.7%` | Only `src/utils/exportLeads.ts` -> `LeadDiscovery.tsx` export buttons | **Confirmed blocker** — loaded on Landing & Login |
| `pkg:framer-motion` + `motion-dom` | `441.1 KB` | `6.4%` | 61 `.tsx` files (`presets`, `ui/21st/*`, `Login`, `Register`, `PageContainer`) | Candidate for `LazyMotion` (`domAnimation`) + vendor splitting |
| `src/pages` | `420.2 KB` | `6.1%` | All 23+ route pages | **Confirmed blocker** — zero `React.lazy` splits in `src/App.tsx` |
| `pkg:jspdf` (+ `pako`/`fflate`/`fast-png`/`iobuffer`) | `699.5 KB` total (`335.6` + `224.3` + `88.8` + `32.6` + `18.8`) | `10.2%` | Only `src/services/pdfReportService.ts` called on click in `AnalyticsHeader`, `CallResultHeader`, `CallCompletedView` | **Confirmed blocker** — statically imported (`html2canvas`/`purify`/`index.es` split only inside jspdf internals) |
| `src/data` | `287.2 KB` | `4.2%` | Mock/fallback datasets (`leads.ts` 73.8 KB, `enterpriseDossiers.ts` 63.7 KB, `mockCallResults.ts` 39.2 KB, `mockAnalytics.ts` 30.8 KB, `mockCalls.ts` 28.9 KB, `dashboard.ts` 19.2 KB, `mockOpportunities.ts` 16.3 KB) | Eagerly bundled even when live API is used or route isn't visited |
| `pkg:@remix-run/router` + `react-router` + `react-router-dom` | `308.0 KB` | `4.5%` | Core routing | Normal framework runtime (can split into `vendor-router`) |
| `pkg:react` + `react-dom` | `138.5 KB` | `2.0%` | Core React runtime | Normal framework runtime (can split into `vendor-react`) |
| `src/i18n` | `105.9 KB` | `1.5%` | `en.ts` (16.5 KB), `hi.ts` (30.2 KB), `mr.ts` (30.0 KB), `gu.ts` (29.7 KB) | **Confirmed waste** — all 4 locales bundled synchronously (`locales/index.ts` L1–11) |
| `pkg:lucide-react` | `79.2 KB` | `1.2%` | Imported across `212` files | Tree-shaken individually; shared into app/vendor cleanly |

**Note on `recharts` (`package.json` L20):** Declared as a runtime dependency (`^2.13.0`), but `0` files across `src/` import `recharts` (Rollup excludes it from production output, though it remains an unused package in `package.json`).

---

## 5. React Rendering & State Bottlenecks

1. **`SpotlightCursor` (`src/components/ui/21st/SpotlightCursor.tsx` L14–53):**
   - Mounted globally inside both `LandingPage` (`L47`) and authenticated `AppShell` (`L97`).
   - Calls React `setPosition({ x: e.clientX, y: e.clientY })` directly on every `window` `mousemove` event (`L26`), triggering full React state reconciliation and inline radial-gradient string regeneration on every frame the pointer moves.
   - `useEffect` depends on `[isVisible]` (`L41`), tearing down and re-attaching `window`/`document` event listeners on state transitions.
2. **Coarse Context Coupling in Authenticated Workspace (`App.tsx`, `TopBar.tsx`, `AppShell.tsx`):**
   - `AppShell` (`L79`) keys `<PageContainer key={location.pathname}>`, remounting the wrapper + triggering `framer-motion` transitions on route navigation.
   - `I18nProvider` (`src/i18n/i18nContext.tsx` L36–40) allocates a fresh `{ language, setLanguage, t }` object every render instead of memoizing.
   - `BusinessContext` (`src/context/BusinessContext.tsx` L242) runs a `2500 ms` `setInterval` polling loop when analysis is pending (needs lifecycle & unmount safety verification).
3. **Heavy Page Components:**
   - `LeadDiscovery.tsx` (`46,385 B` / 1,137 lines) imports `mockDiscoveredLeads` (`73,780 B`) + `exportLeads` (`xlsx`) statically and renders filtered lead lists without memoized row callbacks or progressive/chunked rendering checks.
   - `AICalling.tsx` (`52,485 B`) combines `statusPollingRef` (`setInterval` L449) and `timerRef` (`setInterval` L634).

---

## 6. Animation & WebGL / Canvas Issues

1. **`SilkTextureGenerator.ts` (`src/components/intro/SilkTextureGenerator.ts` L16–97):**
   - Generates three `1024x1024` textures (`colorCanvas`, `roughCanvas`, `bumpCanvas`) using slow per-cell `ctx.fillRect` loops (`65,536` `bCtx.fillRect` + `512` `rCtx.fillRect` + `256` `cCtx.fillRect` calls with dynamic `rgb(...)` strings) synchronously during mount. Replacing the bump/roughness pattern with `ImageData` (`Uint32Array` buffer) or a tiled 64×64/128×128 `CanvasPattern` / smaller resolution will cut generation from hundreds of milliseconds to ~2 ms while producing the identical weave!
2. **`SilkCurtain.tsx` (`src/components/intro/SilkCurtain.tsx` L240–276):**
   - Runs continuous `requestAnimationFrame(animate)` performing `52×52` (or `32×32` mobile) Verlet physics steps (`4` iterations per frame) + `MeshPhysicalMaterial` with 5 scene lights (`AmbientLight`, `HemisphereLight`, 3 `DirectionalLight`s) even when the browser tab is hidden (`visibilitychange` not checked!) and uses `Math.min(window.devicePixelRatio || 1, 2)` without clamping lower on high-DPR mobile or low-end devices.
3. **Video + Curtain Overlap (`CurtainIntro.tsx`, `IntroVideo.tsx` L122):**
   - `IntroVideo.tsx` sets `preload="auto"` on `2.38 MB` `video/index.mp4` (`dist/assets/index-BFjZMyz7.mp4`) and blocks page scroll (`overflow = 'hidden'`). Even before interaction, Chrome downloads the entire `2,382,974 B` MP4 during initial page load.
4. **`VidurCrowdHero.tsx` (`src/components/landing/VidurCrowdHero.tsx` L136–419):**
   - Good patterns already exist here (`IntersectionObserver` + `visibilitychange` + `prefers-reduced-motion` pause `requestAnimationFrame`), **but** `setInterval` (`L136`) triggers React state updates (`setTypedLength`) every ~18–35 ms for the hero typewriter badge and `phase` transitions, re-rendering the entire `VidurCrowdHero` tree (719 lines!) on every typed character instead of isolating the typewriter badge into its own tiny memoized child component!
5. **`backdrop-blur` & Infinite CSS Keyframes (`src/`):**
   - `39` occurrences of `backdrop-blur` across `.tsx` files (including sticky headers `TopBar` / `LandingPage`, `AnimatedDock`, `IntroVideo` pills) and `89` occurrences of `animate-pulse`/`animate-ping`/`animate-bounce`/`animate-spin` (e.g., `AnimatedCardDiagram.tsx` L67–74 uses `animate-pulse` + `animate-ping` even off-screen).

---

## 7. API, Fetching & Caching Issues

1. **Zero Request Cancellation (`AbortController` count = `0` across 316 files):**
   - Pages such as `Dashboard.tsx`, `Analytics.tsx`, `Campaigns.tsx`, and `dataBackboneService.ts` issue `fetch()` calls without passing `AbortSignal`, risking stale state updates or wasted concurrent transfers if filters/routes change rapidly.
2. **Duplicate / Un-deduplicated Bootstrap Fetches:**
   - Need to inspect and protect `Dashboard.tsx` (`L207–214` fetches `/api/leads`, `/api/analytics/metrics`, `/api/calls/latest` cleanly in `Promise.all`) vs `dataBackboneService.ts` / `FollowUps.tsx` (`CalendlyFollowUpsSection.tsx` `15s` polling `L40` without visibility awareness) against overlapping in-flight requests and tab-hidden background polling.
3. **Service Worker Double-Downloading Hashed Immutable Assets (`public/service-worker.js` L111–126):**
   - Cache-first handler unconditionally calls `fetch(event.request)` in the background even when `cachedResponse` hits! For Vite content-hashed assets under `/assets/*` (which already carry `max-age=31536000, immutable` in `vercel.json`), background re-fetching defeats cache immutability and wastes client bandwidth/battery on every navigation.

---

## 8. Asset, Font & CSS Issues

1. **Oversized Raster Images in `public/`:**
   - `public/logo.png`: **`141,977 B` (~142 KB)** — rendered at `h-7`–`h-12` (~28–48 px tall) across `LandingPage`, `Login`, `Register`, `Sidebar`, `CurtainIntro`, yet served at full uncompressed PNG resolution with no WebP/resized variant and missing explicit `width`/`height` + `decoding="async"`.
   - `public/logo-icon.png`: **`98,698 B` (~99 KB)** — rendered at tiny icon dimensions in `VidurCrowdHero`, `PWAInstallBanner`, `Sidebar`, and `<link rel="icon">`.
   - `public/pwa-icon-512.png`: `98,698 B`, `public/pwa-maskable-512.png`: `78,947 B`.
2. **Video Payload (`video/index.mp4`):** `2,382,974 B` (`2.38 MB`) downloaded eagerly on `/` load (`69%` of total cold byte transfer on `/`!).
3. **CSS & Font Delivery (`index.html`, `src/styles/globals.css`):**
   - `src/styles/globals.css` builds cleanly to `113.20 kB` (`18.39 kB` gzip) with Tailwind CSS purging.
   - `index.html` links Google Fonts `Inter` externally (`271 ms` network round-trip in headless Chrome test). While `preconnect` is present (`L24–25`), font preload/fallback stability and `font-display: swap` are active via `&display=swap`.

---

## 9. Telemetry, Memory Leaks & Lifecycle Checks

- **Long-lived `setInterval` loops:** Verified 11 `setInterval` usages across `src/`. `CalendlyFollowUpsSection.tsx` (`15000 ms`), `AnimatedFeatureCarousel.tsx`, `AnimatedTextCycle.tsx`, `AnimatedTextScramble.tsx`, `AnimatedTypingEffect.tsx`, `IntentDetectionAnimation.tsx`, `VidurCrowdHero.tsx`, `BusinessContext.tsx` (`2500 ms`), `AICalling.tsx` (`449`, `634`). Several UI cyclers continue running even when scrolled out of view or when `document.hidden` is true.
- **Zero JS runtime errors:** Headless Chrome observed `errors: []` on `/`, `/login`, and mobile `/`.

---

## 10. Mobile & Tablet Bottlenecks

- On mobile (`390x844`, 4x CPU throttle), initial `/` load incurs **7 Long Tasks** (`918 ms` blocking over 50 ms; `359 ms` max task) and **2,924 ms LCP**, with `ScriptDurationMs = 1,230 ms` and `LayoutDurationMs + RecalcStyleDurationMs = 369 ms`.
- Removing `three`, `xlsx`, `jspdf`, `mock*` data, and unused locales from the critical path, eliminating the synchronous 65K `fillRect` canvas loop, isolating hero typewriter re-renders, and using hardware-friendly CSS/Framer GPU transforms (`transform`, `opacity`) instead of `filter: blur(...)` (`Login.tsx` L60 animates `filter: 'blur(6px)'` -> `blur(0px)`!) will dramatically reduce mobile CPU/GPU pressure.

---

## 11. Prioritized Issue Registry

| Priority | ID | Confirmed Bottleneck | Impact | Location |
|---|---|---|---|---|
| **P0** | PERF-01 | Zero route-level code splitting (`2.95 MB` monolithic entry JS) | Huge initial parse/compile + slow FCP/LCP on every route | `src/App.tsx`, `vite.config.ts` |
| **P0** | PERF-02 | `three` (`2.08 MB` source) bundled synchronously into entry chunk | Forces WebGL 3D engine onto `/login`, `/dashboard`, etc. | `src/pages/LandingPage.tsx`, `src/components/intro/*` |
| **P0** | PERF-03 | `SilkTextureGenerator` performs 66k+ synchronous Canvas2D `fillRect` calls | Causes `1,121 ms` Long Task and `2.7s` FCP on `/` | `src/components/intro/SilkTextureGenerator.ts` |
| **P0** | PERF-04 | `xlsx` (`875 KB`) & `jspdf` (`700 KB` stack) statically bundled at startup | Inflates initial JS by >1.5 MB raw (~350+ KB minified) | `src/utils/exportLeads.ts`, `src/services/pdfReportService.ts` |
| **P1** | PERF-05 | `SpotlightCursor` updates React state on every `mousemove` + re-binds effect | Continuous React re-renders across `/` and entire authenticated app | `src/components/ui/21st/SpotlightCursor.tsx` |
| **P1** | PERF-06 | `VidurCrowdHero` typewriter `setInterval` re-renders entire 719-line hero tree | Repeated React reconciliation while typing | `src/components/landing/VidurCrowdHero.tsx` |
| **P1** | PERF-07 | `SilkCurtain` rAF runs unconditionally when tab is hidden (`document.hidden`) | Wastes CPU/GPU & battery in background tabs | `src/components/intro/SilkCurtain.tsx` |
| **P1** | PERF-08 | All 4 i18n locale bundles (~106 KB raw) loaded eagerly | Unnecessary JS on initial boot when only 1 locale active | `src/i18n/locales/index.ts`, `src/i18n/i18nContext.tsx` |
| **P1** | PERF-09 | Uncompressed/oversized PNG assets (`logo.png` 142 KB, `logo-icon.png` 99 KB) + eager `2.38 MB` video `preload="auto"` | Excess cold network transfer (`3.44 MB` on `/`) & missing dimensions | `public/logo*.png`, `src/components/intro/IntroVideo.tsx` |
| **P1** | PERF-10 | Service Worker re-fetches immutable content-hashed `/assets/*` in background | Redundant network requests on repeat loads | `public/service-worker.js` |
| **P2** | PERF-11 | Zero `AbortController` usage across `fetch()` flows + unpaused offscreen intervals | Potential stale writes & wasted background work | `src/services/dataBackboneService.ts`, `src/pages/*`, `src/components/*` |
| **P2** | PERF-12 | `Login`/`Register` animate CSS `filter: blur(...)`; heavy `backdrop-blur` (39x) & off-viewport pulses (89x) | Non-composited GPU layer repaints on lower-end devices | `src/pages/Login.tsx`, `src/components/ui/21st/*` |

---

## 12. Phased Remediation Plan

- **Phase 1 — Build & Vite Manual Chunks:** Configure `vite.config.ts` manual vendor splitting (`vendor-react`, `vendor-router`, `vendor-motion`) and production build cleanliness (preserving all features & TS strictness).
- **Phase 2 — Route & Heavy-Library Code Splitting:** Convert `src/App.tsx` protected/workspace/admin/showcase/auth secondary routes to `React.lazy` + clean `<Suspense>` fallback; lazy-load `CurtainIntro` (`three`), dynamically import `jspdf` inside `PDFReportService.generateCallReport`, and dynamically import `xlsx` inside `exportToXLSX`/`exportToCSV` (or pure lightweight CSV builder for CSV!). Split lazy non-English i18n locales (`hi`, `mr`, `gu`) while keeping `'en'` synchronous for zero first-paint flash.
- **Phase 3 — Intro / WebGL / Animation Optimization:** Rewrite `SilkTextureGenerator.ts` using fast `ImageData` / tiled pattern (~20x–50x faster, identical visual output), pause `SilkCurtain` rAF cleanly on `visibilitychange`, clamp DPR sensibly (`<= 1.5` mobile, `<= 2` desktop), optimize `IntroVideo` loading behavior, rewrite `SpotlightCursor` to manipulate DOM CSS/transform via `requestAnimationFrame` with zero React re-renders, extract `VidurCrowdHero` typewriter pill into an isolated memoized subcomponent, and eliminate non-composited `filter: blur` animation in `Login`/`Register` while keeping identical entrance smoothness.
- **Phase 4 — React Re-Render & State Hygiene:** Memoize `I18nProvider` & `ThemeProvider` values, isolate shell header/dock selectors, stabilize callbacks & derived filters in heavy workspace pages (`Dashboard`, `LeadDiscovery`, `Analytics`, `Campaigns`, `AICalling`) where confirmed impactful.
- **Phase 5 — API Request Cancellation & Deduplication:** Add clean `AbortController` support + unmount cleanup across page data fetches and visibility-aware polling pause in `CalendlyFollowUpsSection` / `BusinessContext` while keeping exact API contracts intact.
- **Phase 6 — Asset, SW & PWA Optimization:** Generate lossless/high-efficiency resized/WebP companions or crisp optimized PNGs (checking if Sharp/Canvas/Chrome-less resize is needed; preserve original visual fidelity), add explicit `width`/`height` + `decoding="async"` on `<img>` logos, refine `public/service-worker.js` so content-hashed `/assets/*` use true cache-first without redundant network re-fetch while HTML remains network-first.
- **Phase 7–9 — Workspace Rendering, CSS/GPU Compositing, Memory Audits:** Verify off-viewport CSS animations (`AnimatedCardDiagram`, carousels, cyclers pause cleanly), check mobile layout responsiveness at `390x844` & `768x1024`, remove unused dependency references if safe (verify `recharts` usage first).
- **Phase 10 — Re-Measurement, Regression Verification & Final Audit:** Re-run `npm run lint`, `npm run build`, Chrome Headless CDP measurements on `/`, `/login`, mobile `/`, authenticated shell route sanity check, and author `docs/performance-final-report.md`.

---

## 13. Risk & Compatibility Notes

- All existing routes (`/`, `/landing`, `/login`, `/register`, `/design-system`, workspace & `/admin/*`), auth guards (`ProtectedRoute`, `AdminRoute`, `ForceChangePasswordModal`), multi-language (`en`, `hi`, `gu`, `mr`) selector behavior, and Day/Night theme persistence (`vidur_theme`) will remain 100% intact.
- Existing `tests/*.py` backend/security test suite and `backend/sales_platform.db` local user state remain completely untouched.

---

## 14. Verification Criteria

Before closing the mission:
- `npm run lint` (`tsc --noEmit`) passes with exit code `0`.
- `npm run build` completes cleanly with drastically reduced initial JS entry chunk vs `2,953.79 kB` (`794.17 kB` gzip) baseline.
- Chrome Headless CDP confirms reduced `FCP`, `LCP`, `Long Tasks`, `Total Transfer Bytes`, and `ScriptDurationMs`, with `0` console errors across desktop and mobile viewports.
- Visual review confirms intro curtain video, landing crowd canvas, login/register flow, day/night toggle, and language switcher behave identically.
