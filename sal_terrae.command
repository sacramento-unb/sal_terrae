#!/bin/bash
# Duplo-clique para abrir o Sal Terrae no macOS (Terminal.app / iTerm2)
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1
./sal_terrae "$@"
