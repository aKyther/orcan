---
description: Answers about AI accounts, everyday use, updates and uninstalling Orcan.
---

# FAQ

## Does Orcan choose AI models?

Choose a model in your assistant's own settings. The assistant provider handles
your account, sign-in and billing.

## Which agents can I use?

See [Your first session](getting-started/quickstart.md#3-prepare-your-agent)
for the first-time choices and [Image profiles](guides/image-profiles.md) for all
supported clients. `orcan status` reports clients in the current local image.
See [missing agent](guides/troubleshooting.md#agent-or-claude-missing) to
check which client is available in a running container.

## Can I work in my usual terminal?

Yes. Use the [local terminal](guides/workflows.md#local-terminal) on the computer
running Orcan. You can also set up [browser access](guides/workflows.md#browser-access).

## Why does the browser say “reconnecting”?

See [Browser reconnects](guides/troubleshooting.md#frequent-reconnecting-on-phone-mobile-network)
for what happens to your session and how to get back to it.

## How do I switch projects?

Follow [Switch workspaces or open another project](guides/daily-use.md#switch-workspaces-or-open-another-project).

## Why haven't my settings taken effect?

Run `orcan sync` after saving changes. Some settings also require a new
image or a recreated container. See the [Configuration guide](getting-started/configuration.md).

## Will I stay signed in after restarting Orcan?

Orcan saves agent logins between restarts. See [where Orcan keeps your
files](getting-started/configuration.md#configuration-and-data-directories) for login and cache locations.

## Can I send my changes to a Git remote?

See [Git access](guides/workflows.md#scenario-git-pushpull-from-inside-the-container)
for the SSH setup.

## Can I customize my terminal?

See [User dotfiles](guides/dotfiles.md) for personal shell and editor settings
and [Daily use](guides/daily-use.md#adjust-tmux) for terminal windows and history.

## Is there a published Docker image?

Orcan's automated builds do not publish an image. Follow [Your first session](getting-started/quickstart.md#3-prepare-your-agent) to prepare the tools on your computer.
For manual publishing, see the [CLI reference](reference/cli.md).

## How do I update?

Follow [Upgrade or downgrade Orcan](guides/workflows.md#upgrade-downgrade-orcan).

## How do I uninstall? { #uninstall }

See [Uninstall](guides/workflows.md#uninstall) for removal options and which data
each option preserves.

## How do I report a bug?

Follow [Ask for help](guides/troubleshooting.md#ask-for-help) for what to include
in an Orcan issue.

## How do I contribute?

See the [Development overview](development/overview.md).
