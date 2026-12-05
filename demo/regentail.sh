#!/usr/bin/env bash
tail -n "${1:-40}" "$(dirname "$0")/out/regen.log"
