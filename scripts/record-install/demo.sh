#!/bin/bash
# Types each command like a person, then really runs it.
unset GH_TOKEN
PS="\033[1;38;5;179mchess@laptop\033[0m:\033[1;34m~\033[0m$ "
type_command() {
  printf "$PS"
  local s="$1"
  for ((i=0; i<${#s}; i++)); do printf '%s' "${s:$i:1}"; sleep 0.022; done
  sleep 0.6; printf '\n'
}
type_run() {
  type_command "$1"
  eval "$1"
  sleep 1.2
}
clear; sleep 0.8
printf "\033[2m# A fresh machine: no uv, no Python, no Stockfish.\033[0m\n"; sleep 1.2
PS="\033[1;38;5;179m$\033[0m " type_run 'curl -LsSf https://raw.githubusercontent.com/Mohammed-Ashour/second/main/install.sh | sh'
printf "\033[2m# Stay in this terminal.\033[0m\n"
type_run 'export PATH="$HOME/.local/bin:$PATH"'
type_run 'second doctor'
type_command 'second --open'
second --open &
server=$!
trap 'kill -TERM "$server" 2>/dev/null || true' EXIT
status=$(curl -fs --retry 10 --retry-connrefused --retry-delay 1 http://127.0.0.1:8765/api/setup/status)
[[ $status == *'"stockfish_found":true'* && $status == *'"weights":true'* ]] || exit 1
sleep 4
kill -TERM "$server"
wait "$server"
trap - EXIT
