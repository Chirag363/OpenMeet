# OpenMeet CLI

Run [`./bin/openmeet`](../bin/openmeet) from the repository root with Python 3 installed. The CLI uses the operator API directly. A dashboard session, Python package install, and an OpenAI or Recall key on the CLI machine are unnecessary. The API must be running and configured with provider credentials. [Deployment and configuration](operations.md)

## Join, inspect, and leave

```sh
./bin/openmeet join
./bin/openmeet status
./bin/openmeet leave
```

| Command | Behavior |
| --- | --- |
| `join` | Prompts for a Google Meet or Zoom link with input hidden. `--name` sets the participant's display name. `--knowledge-id UUID` attaches an indexed base approved for spoken answers. The default is meeting conversation only. |
| `status [UUID]` | Shows the active meeting, or the latest meeting when none is active. Supply an ID to inspect a particular meeting. Add `--recover` to request a fresh Recall lookup. |
| `leave [UUID]` | Requests leave for the active meeting, or for the specified ID. Use `status` again to confirm `ended` or `failed`. |

The CLI defaults to `http://127.0.0.1:8000`. Set `OPENMEET_API_URL` or pass `--api-url` before the command to target a different API origin. HTTPS is required for remote origins. Use a private network or forward the API port over SSH. The public callback origin serves provider routes and is separate from the operator API origin.

If `OPENMEET_ADMIN_TOKEN` is unset and stdin is a terminal, the CLI prompts for the token without echoing it. Use the operator token from the API's configuration. The CLI reads the shell environment. Pass the token through that environment for unattended commands.

## Automation

Load `OPENMEET_ADMIN_TOKEN` from your secret store. Provide the link through stdin so meeting passcodes stay out of shell history and process arguments. Keep any link file private.

```sh
./bin/openmeet --json join --url-stdin < meeting-url.txt
./bin/openmeet --json status
./bin/openmeet --json leave
```

Put `--json` and `--api-url` before the command. JSON on stdout contains meeting metadata and status. Error messages and the join session ID go to stderr. `status` returns `null` if the instance has no meetings, and `leave` without an ID returns `null` if no meeting is active. An unknown explicit ID returns an API error. Exit code `0` means the request succeeded, including a join still in progress or a leave awaiting confirmation. Exit code `1` means an API or input error, or a join reporting `failed`. Argument parsing errors use `2`, and an interrupted command uses `130`.

## Recover an uncertain join

The CLI prints the session ID before sending the join request. If the command times out or reports `join_unconfirmed`, save that ID and check it before starting another join:

```sh
./bin/openmeet status --recover "$OPENMEET_SESSION_ID"
```

If you need to resend the same request, use the original link, bot name, and knowledge base with `join --session-id "$OPENMEET_SESSION_ID"`. Use the dashboard's **Release meeting slot** control if the join remains unresolved and you have checked the Recall workspace. [Recovery and troubleshooting](operations.md#troubleshooting)
