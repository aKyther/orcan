# Contributing

Start with the [Development overview](docs/en/development/overview.md) for
local setup, source locations and checks. Follow the
[documentation style guide](docs/STYLE_GUIDE.md) when editing the English docs.

Update `CHANGELOG.md` for user-visible changes and open a pull request against
`main`.

Repository instructions for coding agents live in [AGENTS.md](AGENTS.md).

## Choosing how to implement a change

For changes to how agents work, start with a short workspace instruction or
role-specific guidance. Check what the project tools, agent clients and
platform already support. For example, try the test runner's quiet mode
before adding a log filter.

When a requirement needs enforcement, such as keeping a test checkout
isolated from concurrent edits, use an existing mechanism that provides
that guarantee. Propose a new tool only when a gap remains. Describe the
gap, how you verified the benefit and what maintainers will need to support.
