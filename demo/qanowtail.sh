#!/usr/bin/env bash
tail -n "${1:-60}" "$(dirname "$0")/out/qa-now.log"
