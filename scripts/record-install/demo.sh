#!/bin/bash
# Types each command like a person, then really runs it.
unset GH_TOKEN
PS="\033[1;38;5;179mchess@laptop\033[0m:\033[1;34m~\033[0m$ "
type_run() {
  printf "$PS"
  local s="$1"
  for ((i=0; i<${#s}; i++)); do printf '%s' "${s:$i:1}"; sleep 0.03; done
  sleep 0.6; printf '\n'
  eval "$1"
  sleep 1.2
}
clear; sleep 0.8
printf "\033[2m# A fresh machine: no uv, no Python, no Stockfish.\033[0m\n"; sleep 1.2
type_run 'curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh'
printf "\033[2m# As the installer says, put ~/.local/bin on the PATH (once):\033[0m\n"; sleep 1
type_run 'export PATH="$HOME/.local/bin:$PATH"'
type_run 'second doctor'
sleep 2.5
