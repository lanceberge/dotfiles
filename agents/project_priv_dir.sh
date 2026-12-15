#!/usr/bin/env bash

root=$(jj root 2>/dev/null) || exit 0
project=$(basename "$root")
echo "~/priv-agents/$project"
