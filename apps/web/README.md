# OpenMeet Dashboard (`apps/web`)

Next.js 16 + React 19 operator dashboard with zero runtime UI dependencies. Uses a same-origin BFF proxy (`/api/workspace/*`) so the operator token stays inside an `HttpOnly` cookie and the FastAPI server never needs to be exposed directly to browsers.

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
    N-->>B: JSON response
```

## Directory Layout

```text
src/
├── app/
│   ├── api/workspace/[...path]/route.ts   # Allowlisted proxy + CSRF origin check + body limits
│   ├── globals.css                        # Design tokens and responsive layout
│   ├── layout.tsx                         # Root HTML shell & metadata
│   └── page.tsx                           # Dashboard container (auth, polling, navigation)
├── features/
│   ├── auth/SignInPanel.tsx               # Operator token sign-in form
│   ├── meetings/
│   │   ├── types.ts                       # Session types, status labels, transcript export
│   │   ├── JoinMeetingForm.tsx            # Join link, bot name, approved KB selector
│   │   ├── MeetingHistory.tsx             # Sidebar session history list
│   │   └── MeetingDetail.tsx              # Controls, recovery, Q&A, summary, transcript
│   ├── knowledge/KnowledgeView.tsx        # KB CRUD, spoken-answer approval, doc upload/retry
│   └── settings/SettingsView.tsx          # Encrypted provider keys, check connections, storage status
└── lib/
    └── api.ts                             # Shared API types, ApiError, and typed fetch helper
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
```
