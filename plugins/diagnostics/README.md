# Diagnostics dashboard

See the [Diagnostics dashboard guide](../../docs/en/guides/settings.md#diagnostics-dashboard)
for configuration, local access, and interpretation.

## Operating rules

- The dashboard is disabled by default and binds the host port on IPv4 loopback.
- Keep a separate private host directory per instance for SQLite history.
- HTTP reads use stored observations. The supervised sampler runs independently.
- Record outcomes and measurements. Keep review text and provider output out of the database.
