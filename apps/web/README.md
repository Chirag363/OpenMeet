# OpenMeet Web Platform (`apps/web`)

Next.js 16 + React 19 product landing page and operator console using Tailwind CSS v4, `shadcn/ui` primitives, `@react-bits` animated components, Motion (`motion/react`), GSAP (`@gsap/react` + `ScrollTrigger`), and Lenis smooth scrolling, and offline-bundled variable fonts (`Archivo`, `Instrument Sans`, `Fragment Mono`).

All authenticated operator calls flow through a same-origin BFF proxy (`/api/workspace/*`) so the operator token stays inside an `HttpOnly`, `SameSite=Strict` cookie and FastAPI never needs to be exposed directly to browsers.

## Routes

- **`/`** — Product landing page: splash intro, letter-animated hero with the speakerphone that spins and fires a beam on scroll, agent gateway merge, pinned call walkthrough, safety model, self-host tabs, horizontal roadmap, and footer.
- **`/console`** — Authenticated operator console (`?view=meetings|knowledge|settings`) with light and dark themes and a token sign-in gate.

## Authentication & Proxy Flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant N as Next.js (/api/workspace/*)
    participant A as FastAPI (/transport/*)

    B->>N: POST /api/workspace/login (token)
    Note over N: Verifies Origin matches Host
    N->>A: GET /transport/settings (Bearer token)
    A-->>N: 200 OK
    N-->>B: Set HttpOnly, SameSite=Strict cookie
    B->>N: GET /api/workspace/sessions
    N->>A: GET /transport/sessions (Bearer from cookie)
    A-->>N: Session list (Cache-Control: no-store)
    N-->>B: JSON response (safe non-JSON fallback)
```

## Directory Layout

```text
apps/web/
├── .mcp.json                                # shadcn MCP server configuration
├── components.json                          # shadcn/ui + @react-bits registry config
├── postcss.config.mjs                       # Tailwind CSS v4 PostCSS plugin
└── src/
    ├── app/
    │   ├── api/workspace/[...path]/route.ts # Allowlisted BFF proxy + CSRF origin check
    │   ├── console/page.tsx                 # Operator console shell (smart polling, sidebar)
    │   ├── globals.css                      # Light and dark theme tokens & console utilities
    │   ├── om.css                           # Landing page tokens, beam, and spread effects
    │   ├── icon.svg                         # Speakerphone triangle app icon
    │   ├── layout.tsx                       # Fonts, pre-paint theme script, MotionConfig, Toaster
    │   └── page.tsx                         # Product landing page
    ├── components/
    │   ├── ui/                              # shadcn/ui primitives (AlertDialog, Select, Sheet, etc.)
    │   ├── AcousticWaveform.tsx             # Dual-tone harmonic SVG/CSS equalizer bars
    │   ├── AnimatedContent.tsx              # @react-bits scroll reveal wrapper
    │   ├── BrandLogo.tsx                    # Triangle mark & wordmark
    │   ├── LogoLoop.tsx                     # @react-bits marquee
    │   ├── MotionProvider.tsx               # Root MotionConfig reducedMotion="user"
    │   ├── Noise.tsx                        # @react-bits film grain overlay
    │   ├── SpotlightCard.tsx                # @react-bits cursor-tracked card
    │   ├── StatusPill.tsx                   # Semantic accessible status badge
    │   └── ThemeToggle.tsx                  # Light / dark switch for the console
    ├── features/
    │   ├── auth/SignInPanel.tsx             # Auth gate with reveal toggle & offline recovery
    │   ├── v2/Speakerphone.tsx              # The speakerphone device shared by landing and console
    │   ├── v2/landing/                      # Landing sections, splash, beam, gateway, roadmap, footer
    │   ├── meetings/                        # Join form, searchable history, live detail & transcript
    │   ├── knowledge/KnowledgeView.tsx      # Vault CRUD, egress approval dialogs, drop-zone upload
    │   └── settings/SettingsView.tsx        # Encrypted vault form + per-service diagnostics matrix
    └── lib/
        ├── api.ts                           # Typed fetch helper with safe non-JSON error handling
        └── utils.ts                         # cn() Tailwind class merge helper
```

## Local Development

Run from `apps/web/` (Node.js 24):

```sh
npm ci
npm run dev
```

By default, the proxy forwards to `OPENMEET_BACKEND_URL=http://127.0.0.1:8000`. Set `OPENMEET_DASHBOARD_HTTPS=1` when terminating TLS at a reverse proxy so session cookies receive the `Secure` attribute.

## Checks

```sh
npm run typecheck
npm run build
npm audit --audit-level=moderate
```
