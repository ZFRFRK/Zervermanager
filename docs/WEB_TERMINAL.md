# Browser terminal

Zervermanager's Web UI includes a terminal backed by a pseudo-terminal (PTY). This document explains the current implementation and the constraints that frontend changes must preserve or deliberately redesign.

## 1. Session model

The implementation creates one module-level `_TermSession` instance for the running Zervermanager process.

**All Web UI clients share the same long-lived PTY shell and output buffer.** The server does not currently create a separate shell for each browser, account or user.

This means:

- Two connected browsers see the same shell and command output.
- Input from one browser is sent to that shared shell.
- Commands and working-directory changes affect the same process.
- The terminal must not be treated as a multi-user feature or as an isolated per-user session.

The Web UI process normally runs with root privileges. The terminal therefore provides highly privileged access to the host.

## 2. Shell lifecycle

The PTY starts when the frontend calls the start endpoint or sends input while no shell is alive.

The server:

1. Attempts to use the executable path in `$SHELL`.
2. Falls back to `bash`, then `sh`, then `/bin/sh` if the configured shell is unavailable.
3. Uses `pty.fork()` to create the child process.
4. Sets `TERM=xterm-256color` in the child and starts the shell with `--login`.
5. Starts a background reader thread that copies PTY output into the shared buffer.

The implementation requires a Unix-like host with PTY support. It returns an error if the `pty` module cannot be imported.

The default terminal size is 80 columns by 24 rows. Requested dimensions are clamped to 20–500 columns and 5–200 rows.

## 3. Output buffering and streaming

The server keeps up to 300,000 bytes of terminal scrollback in memory. When the limit is exceeded, older bytes are removed and the absolute base offset is advanced.

The stream endpoint uses numeric byte offsets so the browser can request only output after its last received position. When the browser asks for an offset that has already been discarded, it can only receive the remaining retained buffer.

Positive offsets may wait up to 12 seconds for new output. Negative offsets are used to request a tail of recent output without waiting.

The stream response contains Base64-encoded terminal bytes:

```json
{
  "ok": true,
  "data": "BASE64_ENCODED_BYTES",
  "next": 1234,
  "alive": true
}
```

`next` is the next absolute byte offset the client should use. `data` must be Base64-decoded before rendering as terminal output.

## 4. Endpoints

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/terminal/state` | GET | Report whether the PTY is alive, any spawn error and current size |
| `/api/terminal/stream?after=N` | GET | Read output after byte offset `N` |
| `/api/terminal/start` | POST | Start the PTY shell |
| `/api/terminal/input` | POST | Send text/input bytes to the shared shell |
| `/api/terminal/size` | POST | Update terminal dimensions |
| `/api/terminal/stop` | POST | Send hangup to the shell and close the PTY descriptor |

### State response

```json
{
  "ok": true,
  "alive": false,
  "error": "",
  "cols": 80,
  "rows": 24
}
```

### Input request

```json
{"data":"ls -la\n"}
```

If the PTY is not alive, the input handler attempts to start it before writing. If the shell cannot start, the endpoint returns `503` with an error.

### Resize request

```json
{"cols":120,"rows":36}
```

### Start response

The response includes `ok`, `alive` and `error` fields.

## 5. Frontend implementation notes

- Keep the stream cursor as an integer byte offset, not a character count.
- Base64-decode `data` before passing bytes to the terminal emulator.
- Use the returned `next` offset for the next poll.
- Expect scrollback truncation after enough output has accumulated.
- Handle `alive: false` and a non-empty `error` without assuming that the server process itself has stopped.
- Avoid creating independent polling loops that race to update one shared cursor.
- Treat terminal input and output as privileged administrative content.
- Do not persist passwords or secrets typed into the shell in frontend state or logs.

## 6. Security and multi-user limitations

The terminal inherits the privilege of the server process. Because all clients share one PTY, the current design has no per-user session isolation, independent shell lifecycle or separate command history.

The current Web API also assigns a synthetic administrator actor after the outer request gate. See [SECURITY_MODEL.md](SECURITY_MODEL.md) for the complete access model.

A future multi-user implementation would need, at minimum:

- A separately authorized terminal session per user/client.
- Server-side ownership checks on every terminal endpoint.
- Independent PTY, output buffer, cursor and lifecycle for each session.
- Session expiry and cleanup.
- Explicit limits on concurrent sessions and retained output.
- Auditing that does not capture terminal secrets.

Adding account names to the UI without these server-side changes would not create genuine terminal isolation.
