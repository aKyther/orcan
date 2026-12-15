---
description: Keep personal terminal, Git and editor settings in Orcan.
---

# User dotfiles

Use **dotfiles**, small settings files, to keep your terminal shortcuts and
preferences when Orcan updates. Orcan reads these files from a folder on your
computer.

## Location

The default folder is `~/.config/orcan/dotfiles`. To find your folder, open
`orcan settings` and choose **Host paths**.

Run `orcan sync` to create the folder and copy example files. If you have an
existing settings file, edit it directly. Otherwise, copy the matching example
and remove `.example` from its name.

## What you can add

| File | What it changes |
| --- | --- |
| `aliases.sh` | Short names for commands in Bash or zsh |
| `zshrc.d/*.zsh` | Extra zsh settings |
| `bashrc.d/*.sh` | Extra Bash settings |
| `tmux.conf.local` | Terminal windows, shortcuts and status bar |
| `vimrc.local` | Vim editor settings |
| `starship.toml` | The shell prompt |
| `gitconfig.local` | Personal Git settings |

Open a new terminal pane in Orcan to see the changes. For tmux settings, run
`tmux source-file ~/.tmux.conf` in Orcan to reload them.

See [Terminal UI](terminal-ui.md) for Orcan's built-in appearance and shortcuts.
