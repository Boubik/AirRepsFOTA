#!/usr/bin/env bash
# First regression only: offline checks, read-only pair binding and evidence.
# Run from the repository root. Each stage uses a new private directory.
set -eu
umask 077
PYTHON="${PYTHON:-python}"

usage() {
    cat >&2 <<'EOF'
Usage (from repository root):
  bash scripts/first-regression.sh offline RUN_DIR [BullSuper.apk]
  bash scripts/first-regression.sh hardware RUN_DIR ADDRESS REFERENCE BACKUP_DIR
  bash scripts/first-regression.sh qualify RUN_DIR BullSuper.apk ORIGINAL.zip LEFT.bin RIGHT.bin

Use a new RUN_DIR for offline; later stages use that same directory.
Stop on failure and retain logs. No live update or restore.
EOF
    exit 2
}

[ "$#" -ge 2 ] || usage
[ -f VERSION ] && [ -d airreps ] || { echo 'Run from the repository root.' >&2; exit 2; }
mode="$1"
root="$2"
shift 2
case "$root" in ''|-*) usage;; esac
stage="$root/$mode"

step() {
    label="$1"
    shift
    printf 'Running %s ...\n' "$label"
    if "$PYTHON" "$@" >"$stage/$label.stdout" 2>"$stage/$label.stderr"; then
        printf 'OK: %s\n' "$label"
    else
        status=$?
        printf 'FAILED (%s): %s; logs: %s/%s.stdout and .stderr\n' "$status" "$label" "$stage" "$label" >&2
        return "$status"
    fi
}

case "$mode" in
    offline)
        [ "$#" -le 1 ] || usage
        if [ "$#" -eq 1 ]; then
            [ -f "$1" ] || { echo 'APK file not found.' >&2; exit 2; }
        fi
        mkdir -m 700 "$root"
        mkdir -m 700 "$stage"
        step version -m airreps --version
        step unit-tests -m unittest discover -s tests -v
        step self-test -m airreps ex1562-lab --self-test --journal-dir "$stage/virtual"
        if [ "$#" -eq 1 ]; then
            step source -m airreps ex1562-lab --source-only "$1"
        else
            echo 'Source-only check deferred; exact APK required for qualification.'
        fi
        ;;
    hardware)
        [ "$#" -eq 3 ] || usage
        [ -f "$root/offline/ok" ] || { echo 'Offline stage has not completed.' >&2; exit 2; }
        [ -f "$2/manifest.json" ] && [ -d "$3" ] || { echo 'Existing identity reference and backup directory required.' >&2; exit 2; }
        mkdir -m 700 "$stage"
        step binding -m airreps backup --check-only --address "$1" --reference "$2" --out "$3" --reconnects 0 --connect-attempts 1
        step bundle -m airreps diagnostic-bundle "$stage/diagnostics" --address "$1" --reference "$2" --out "$3" --cycles 3
        step inspect -m airreps diagnostic-inspect "$stage/diagnostics"
        ;;
    qualify)
        [ "$#" -eq 4 ] || usage
        [ -f "$root/hardware/ok" ] || { echo 'Hardware observation stage has not completed.' >&2; exit 2; }
        for file in "$@"; do
            [ -f "$file" ] || { echo "Missing qualification input: $file" >&2; exit 2; }
        done
        mkdir -m 700 "$stage"
        step qualification -m airreps ex1562-lab "$1" "$2" "$3" "$4" --bundle "$root/hardware/diagnostics"
        ;;
    *) usage;;
esac
printf 'completed\n' >"$stage/ok"
printf 'Stage completed: %s\nLogs retained privately: %s\nNo firmware write authorized.\n' "$mode" "$stage"
