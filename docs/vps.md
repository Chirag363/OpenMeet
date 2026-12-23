# Run OpenMeet on a VPS

A server gives OpenMeet a fixed address, so there is no tunnel to restart and calls work while your laptop is closed.

**What you need**

- A small Linux server with Docker and Compose. Idle, OpenMeet and its database used about 110 MB of memory in our test. 1 GB of RAM should be enough to run it. Building the image needs more, so add swap or use 2 GB. We have not yet run a long real call on a server this small.
- A domain or subdomain with an A record pointing at the server.
- Ports 80 and 443 open. Keep everything else closed except SSH.

## Install

```sh
git clone https://github.com/Chirag363/OpenMeet.git
cd OpenMeet
./bin/openmeet setup --domain meet.example.com
```

This creates `.env` with new secrets, starts OpenMeet, and starts [Caddy](https://caddyserver.com), which gets an HTTPS certificate and renews it. The operator token is printed at the end.

## Open the console

The public address only answers Recall. The console, the API, and agents are not available there. Reach them through SSH from your own computer:

```sh
ssh -L 8000:127.0.0.1:8000 you@meet.example.com
```

Then open [http://localhost:8000/console](http://localhost:8000/console) and follow **Set up**. Agents on your computer can use `http://127.0.0.1:8000/mcp` through the same connection.

**Without SSH.** A private network such as Tailscale works too. Give the server's port 8000 to that network, for example with `tailscale serve`. Names ending in `.ts.net` are already allowed.

**On the public address.** If you accept that the sign-in page is on the internet, add your domain to `.env` and run `docker compose up -d`. The operator token is then the only thing protecting it.

```sh
OPENMEET_CONSOLE_HOSTS=meet.example.com
```

## Keep it running

| Task | Command |
| --- | --- |
| Update | `git pull && docker compose up -d --build --remove-orphans` |
| Logs | `docker compose logs -f api` |
| Back up | [Back up and upgrade](operations.md#back-up-and-upgrade) |

Everything restarts with the server. End any call before updating.
