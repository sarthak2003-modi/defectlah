#!/usr/bin/env bash
# Show the end of the QA log.
tail -n "${1:-40}" "$(dirname "$0")/out/qa.log"
