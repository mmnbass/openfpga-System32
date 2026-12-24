#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Quartus in a container pinned by digest, for .github/workflows/quartus-repro.yml.
#
#   quartus.sh setup <env-dir>
#   quartus.sh run   <env-dir> <source-root> <project-dir> <tool> [args...]
#
# Environment (set by the workflow from its validated inputs):
#   QUARTUS_IMAGE    name@sha256:<digest> of the Quartus image (required)
#   DEVICE_IMAGE     name@sha256:<digest> of a data-only device image (optional)
#   DEVICE_PATH      the device directory that image provides (required with DEVICE_IMAGE)
#   DEVICE_LISTING   optional: audited device-file listing (.tsv.gz) and
#   DEVICE_CHECK     the script that checks the mounted device files against it
#   QUARTUS_VERSION  the expected "Version ..." string of quartus_sh --version
#
# The same hardening as the released builds' fits (experiments/V2-datapath-floor/ci_quartus.sh): images pulled by digest and the
# digests checked; Quartus runs with --network none, --cap-drop ALL, no-new-privileges, as the runner's non-root uid, HOME=/tmp,
# USER=LOGNAME=v2; the source root is mounted at /build, so every path Quartus sees is the one the released build's fit saw.
# Nothing here prints the environment; the image's own environment is not printed either.
set -euo pipefail

cmd="$1"; ENVD="$(mkdir -p "$2" && cd "$2" && pwd)"; shift 2
CNAME="repro-devinfo"
: "${QUARTUS_IMAGE:?}"

digest_ok() {   # the pulled image must carry exactly the requested digest
    grep -qxF "$1" <<<"$(docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$1")"
}
volumes_from() { [ -n "${DEVICE_IMAGE:-}" ] && printf -- '--volumes-from\n%s\n' "$CNAME" || true; }

case "$cmd" in
setup)
    docker pull -q "$QUARTUS_IMAGE" > /dev/null
    digest_ok "$QUARTUS_IMAGE" || { echo "Quartus image: digest mismatch"; exit 1; }
    echo "Quartus image: digest verified (${QUARTUS_IMAGE#*@})"
    if [ -n "${DEVICE_IMAGE:-}" ]; then
        : "${DEVICE_PATH:?DEVICE_PATH is required with DEVICE_IMAGE}"
        docker pull -q "$DEVICE_IMAGE" > /dev/null
        digest_ok "$DEVICE_IMAGE" || { echo "device image: digest mismatch"; exit 1; }
        echo "device image: digest verified (${DEVICE_IMAGE#*@})"
        docker rm -f "$CNAME" > /dev/null 2>&1 || true
        docker create --name "$CNAME" -v "$DEVICE_PATH" "$DEVICE_IMAGE" > /dev/null
        if [ -n "${DEVICE_LISTING:-}" ]; then
            docker run --rm --network none --cap-drop ALL --volumes-from "$CNAME" --entrypoint bash "$QUARTUS_IMAGE" \
                -c "cd / && find ${DEVICE_PATH#/} -type f -print0 | sort -z | xargs -0 sha256sum" > "$ENVD/devinfo_sha256.txt"
            python3 -I "$DEVICE_CHECK" "$ENVD/devinfo_sha256.txt" "$DEVICE_LISTING"
        fi
    fi
    docker run --rm --network none --entrypoint cat "$QUARTUS_IMAGE" /etc/passwd > "$ENVD/passwd"
    docker run --rm --network none --entrypoint cat "$QUARTUS_IMAGE" /etc/group  > "$ENVD/group"
    echo "v2:x:$(id -u):$(id -g):v2:/tmp:/bin/sh" >> "$ENVD/passwd"
    echo "v2:x:$(id -g):" >> "$ENVD/group"
    docker run --rm --network none --cap-drop ALL --user "$(id -u):$(id -g)" -e HOME=/tmp \
        -v "$ENVD/passwd:/etc/passwd:ro" -v "$ENVD/group:/etc/group:ro" \
        --entrypoint quartus_sh "$QUARTUS_IMAGE" --version > "$ENVD/quartus_version.txt"
    if [ -n "${QUARTUS_VERSION:-}" ]; then
        grep -qF "Version $QUARTUS_VERSION" "$ENVD/quartus_version.txt" || { echo "unexpected Quartus version"; exit 1; }
    fi
    # The licence agreement shipped in the image: identified by hash and title only (never copied out or published).
    docker run --rm --network none --cap-drop ALL --entrypoint bash "$QUARTUS_IMAGE" -c \
        'f=$(find /opt -maxdepth 4 -path "*/licenses/license.txt" -type f 2>/dev/null | sort | head -1);
         if [ -n "$f" ]; then printf "%s  licenses/license.txt\n" "$(sha256sum < "$f" | cut -d" " -f1)"; grep -m1 -i "agreement" "$f" | cut -c1-120;
         else echo "no licenses/license.txt found under /opt"; fi' > "$ENVD/license_id.txt" || true
    ;;
run)
    src="$(cd "$1" && pwd)"; proj="$(cd "$2" && pwd)"; shift 2
    rel="${proj#"$src"/}"
    [ "$rel" != "$proj" ] || { echo "project directory is not inside the source root"; exit 1; }
    tool="$1"; shift
    mapfile -t VF < <(volumes_from)
    exec docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges \
        --user "$(id -u):$(id -g)" -e HOME=/tmp -e USER=v2 -e LOGNAME=v2 \
        -v "$ENVD/passwd:/etc/passwd:ro" -v "$ENVD/group:/etc/group:ro" \
        "${VF[@]}" -v "$src:/build" -w "/build/$rel" \
        --entrypoint "$tool" "$QUARTUS_IMAGE" "$@"
    ;;
*)
    echo "usage: quartus.sh setup|run ..." >&2; exit 2;;
esac
