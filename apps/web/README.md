# OpenMeet Web Platform (`apps/web`)

Next.js 16 + React 19 product landing page and operator console using Tailwind CSS v4, `shadcn/ui` primitives, `@react-bits` animated components, Motion (`motion/react`), GSAP (`@gsap/react` + `ScrollTrigger`), and Lenis smooth scrolling, and offline-bundled variable fonts (`Archivo`, `Instrument Sans`, `Fragment Mono`).

Production builds are plain files in `out/`, served by the API, so there is no Node.js server. The browser calls `/api/workspace/*` on the same address with an `HttpOnly`, `SameSite=Strict` cookie. The API turns that into its own token check ([`console.py`](../api/openmeet_api/console.py)).

## Routes

- **`/`** — Product landing page: splash intro, letter-animated hero with the speakerphone that spins and fires a beam on scroll, agent gateway merge, pinned call walkthrough, safety model, self-host tabs, horizontal roadmap, and footer.
- **`/console`** — Authenticated operator console with light and dark themes and a token sign-in gate. Opens the latest meeting.
- **`/console?meeting=<id>`**, **`/console/setup`**, **`/console/approvals`**, **`/console/agents`**, **`/console/knowledge`**, **`/console/connectors`**, **`/console/settings`** — Console pages. Older `?view=` links redirect here.

## Signing In

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API

    B->>A: POST /api/workspace/login (operator token, device name)
    Note over A: Checks that Origin matches the address
    A-->>B: HttpOnly, SameSite=Strict cookie with a new sign-in token
    B->>A: GET /api/workspace/sessions (cookie)
    A-->>B: The same answer as GET /transport/sessions
```

## Directory Layout

```text
apps/web/
├── .mcp.json                                # shadcn MCP server configuration
├── components.json                          # shadcn/ui + @react-bits registry config
├── postcss.config.mjs                       # Tailwind CSS v4 PostCSS plugin
└── src/
    ├── app/
    │   ├── console/                         # Console layout and one page per address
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
    │   ├── console/                         # Shared console state, live events, polling, sidebar and header
    │   ├── actions/                         # Drafted tickets and messages, and their approval
    │   ├── agents/                          # Outside agents: tokens, limits, approvals, handover, and private chat
    │   ├── proactive/                       # Notes OpenMeet finds by itself, and trying that on a past meeting
    │   ├── auth/SignInPanel.tsx             # Auth gate with reveal toggle & offline recovery
    │   ├── v2/Speakerphone.tsx              # The speakerphone device shared by landing and console
    │   ├── v2/landing/                      # Landing sections, splash, beam, gateway, roadmap, footer
    │   ├── meetings/                        # Join form, searchable history, live detail & transcript
    │   ├── knowledge/KnowledgeView.tsx      # Vault CRUD, egress approval dialogs, drop-zone upload
    │   ├── setup/                           # Steps from an empty install to a first answer
    │   └── settings/                        # Provider keys, connection check, signed-in devices
    └── lib/
        ├── api.ts                           # Typed fetch helper with safe non-JSON error handling
        ├── openapi.ts                       # Generated API types. Run `npm run types` to update
        └── utils.ts                         # cn() Tailwind class merge helper
```

## Local Development

Run from `apps/web/` (Node.js 24):

```sh
npm ci
npm run dev
```

`npm run dev` passes `/api/workspace/*` on to `OPENMEET_BACKEND_URL`, which defaults to `http://127.0.0.1:8000`.

## Checks

```sh
npm run typecheck
npm run build
npm audit --audit-level=moderate
```
