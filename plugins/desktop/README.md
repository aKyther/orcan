# Virtual Desktop (noVNC)

## Operating rules

In Optional services, toggle Virtual Desktop, review and confirm Save and sync.
Run `orcan up` with a desktop-capable image. Use `orcan url --desktop` and
`orcan url --desktop --password` in a private terminal. The username is
`orcan`. Each service start generates fresh credentials in private tmpfs.
Watch and Play share one display with every workspace and agent. Anyone with
the password can control it. Keep the instance and its other entry points
trusted. For a failed startup run `orcan plugins doctor --plugin desktop`.
See [the guide](../../docs/en/guides/plugins.md#virtual-desktop) for security and smoke checks.
