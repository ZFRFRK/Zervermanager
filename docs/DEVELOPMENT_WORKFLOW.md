# Development workflow and extension points

This guide supplements [ARCHITECTURE.md](ARCHITECTURE.md) and [FUNCTIONS.md](FUNCTIONS.md). It focuses on the conventions contributors should follow when adding or changing backend behaviour.

## 1. Repository layout

The current code is organised around:

| Path | Responsibility |
|---|---|
| `zervermanager.py` | Imports the `zm` modules, builds compatibility forwarding and launches the CLI entry point |
| `zm/` | Python implementation modules |
| `web_config/` | Static browser UI files served by the Web UI handler |
| `tests/` | Automated test suite and test runner |
| `docs/` | Architecture, API route inventory, function reference and subject guides |

The main entry point imports the modules listed in its `_MODULES` tuple. It builds a forwarding table so older code and tests can still access module-owned names through `zervermanager.<name>`.

## 2. Adding a module

When adding a new backend module:

1. Create the module under `zm/`.
2. Add it to the `_MODULES` tuple in `zervermanager.py` so the module is imported at startup.
3. Keep top-level exported names unique. The forwarding table uses the first module that owns a name.
4. Import related modules and call them through the module object, for example `core.run(...)`, rather than copying function references where tests need to replace them.
5. Add or update the function notes in `docs/FUNCTIONS.md`.
6. Update `docs/ARCHITECTURE.md` when the module changes the overall code map or introduces a new subsystem boundary.

The source comments in `zervermanager.py` and the existing architecture guide describe this forwarding compatibility layer. New features should not depend on private forwarding behaviour when a direct module import is clearer.

## 3. Safe command and file operations

Zervermanager runs with elevated privileges. Avoid direct, scattered shell commands and file writes in feature code.

The existing architecture rules recommend:

- Use `core.run(...)` or `core.run_live(...)` for subprocess operations.
- Use `core.write_file(...)` or `core.write_json(...)` for writes that must respect dry-run mode.
- Use `core.is_installed(...)` to check Debian package installation state.
- Use transaction helpers from `zm.safety` for managed changes that require snapshots, validation, service reloads or rollback.

For a managed multi-step change, prefer a transaction structure such as:

```python
from . import safety

with safety.change(
    description="Update example service configuration",
    scope=["/etc/example"],
    actor="cli",
    dry_run=core.DRY_RUN,
) as tx:
    tx.write("/etc/example/example.conf", rendered_config)
    tx.validate("example")
    tx.reload("example-service")
```

This is a pattern, not a complete implementation recipe. Use the actual validator names and service names supported by the target subsystem. Include an undo action for external commands when one is available, and explicitly identify irreversible operations.

## 4. Dry-run behaviour

The CLI recognises `--dry-run`. The entry point sets `core.DRY_RUN = True`. Shared wrappers in `core` and the transaction helpers are designed to print intended work without running the operation or writing the target file.

Example:

```bash
sudo python3 zervermanager.py --dry-run
```

Since 2.3.0, `zm/dryrun.py` adds a second layer: during `--dry-run` it blocks file writes, file system changes and direct `subprocess.run()` calls outside the temporary folder. It does not intercept `subprocess.Popen`, `os.system` or low-level `os.open`, so keep using the shared wrappers.

For each new feature:

- Route package/service commands through the established wrapper or transaction interface.
- Route configuration writes through the established helper.
- Do not run irreversible actions in dry-run mode.
- Add tests proving that dry-run produces no side effects.

Do not claim that the entire application is side-effect-free in dry-run mode without testing every relevant path.

## 5. Testing

The README's documented test command is:

```bash
python3 tests/run_tests.py
```

Run the suite before committing changes. For a feature that changes the host, add tests for both successful and failing paths.

Recommended test coverage for managed operations:

- Valid input and invalid input.
- Missing packages and missing configuration files.
- Existing configuration and first-time file creation.
- Command success and command failure.
- Validator failure before service reload.
- Probe failure after a change.
- Rollback success and rollback failure.
- Repeated invocation and operation-lock contention.
- Dry-run side-effect absence.
- Debian and Ubuntu-specific package/configuration differences where relevant.

Tests should replace command runners, filesystem paths and other external dependencies rather than modifying the developer's host.

## 6. Web API and frontend changes

When adding or changing a web route:

1. Add the handler to the correct routing layer in `zm/webserver.py`, `zm/webapi.py` or `zm/terminal.py`.
2. Validate and normalise all user-controlled input on the server.
3. Return explicit JSON and appropriate HTTP status codes.
4. Keep the route inventory in `docs/WEB_API.md` current.
5. Document request bodies, response shape and limitations in `docs/WEB_API_GUIDE.md`.
6. Add tests for allowed and rejected requests.
7. Review the authentication boundary in `SECURITY_MODEL.md`; do not assume that a helper function protects a route unless the request flow calls it.

When changing terminal behaviour, update `WEB_TERMINAL.md` and preserve shared-buffer cursor correctness or deliberately replace the shared PTY design with per-session isolation.

## 7. Branch and release workflow

The README states that active work happens on the `dev` branch and `main` is the public/stable branch.

Recommended workflow:

1. Implement and test on `dev`.
2. Keep a change focused and update subject documentation in the same change.
3. Run the test suite and any relevant manual Debian/Ubuntu checks.
4. Review destructive operations, security boundaries, rollback behaviour and user-facing errors.
5. Merge tested work into `main` when it is ready for a public release.

Do not use the README's advertised platform list as a substitute for testing the exact OS versions affected by a change.

## 8. Documentation maintenance

Use one document per subject:

- Architecture changes → `ARCHITECTURE.md`.
- Route additions/removals → `WEB_API.md` and `WEB_API_GUIDE.md`.
- Function/class additions → `FUNCTIONS.md`.
- Auth/access behaviour → `SECURITY_MODEL.md`.
- Backup scope or restore changes → `BACKUPS.md`.
- Transaction/snapshot/safe-mode changes → `TRANSACTIONS_AND_RECOVERY.md`.
- Watchdog/incident changes → `MONITORING_AND_INCIDENTS.md`.
- Terminal lifecycle/protocol changes → `WEB_TERMINAL.md`.

Describe implementation that exists today. Put proposed behaviour in a roadmap or design proposal rather than presenting it as an existing feature.
