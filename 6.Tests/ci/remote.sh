#!/usr/bin/env bash
# Drive the CI on a Docker host over SSH, from a working copy of this repository.
#
#   6.Tests/ci/remote.sh HOST DIR sync          copy the working tree to DIR/repo
#   6.Tests/ci/remote.sh HOST DIR up            build the image and start the container
#   6.Tests/ci/remote.sh HOST DIR run [STAGE]   sync, then run every stage (or one)
#   6.Tests/ci/remote.sh HOST DIR down          stop and remove the container and volumes
#
# HOST is an ssh destination (an alias from ~/.ssh/config works). DIR is the
# folder on that host for this project; a DIR/local.override.yaml, if present,
# is added to the compose files (host-specific ports or labels belong there,
# not in this repository).
#
# Only what the CI reads is copied: this fork's folders, plus the original
# firmware and host-SDK sources the tests compare against. Files git ignores
# are not sent. The copy is updated in place, so the running container keeps
# seeing it.
set -euo pipefail

if [ $# -lt 3 ]; then
	sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
	exit 2
fi
host=$1 dir=$2 cmd=$3
shift 3

compose="docker compose -f repo/6.Tests/ci/compose.yaml \$( [ -f local.override.yaml ] && echo -f local.override.yaml )"

sync() {
	local paths=(2.Firmware 3.Software 4.CAD-Model 6.Tests
		legacy/2.Firmware legacy/3.Software/SDK/ElectronBotSDK-LowLevel/src)
	# Git-ignored local files some tests use when present.
	local extras=(legacy/4.CAD-Model/ElectronBot_STLs.zip)
	cd "$(git rev-parse --show-toplevel)"
	{
		git ls-files -z -c -o --exclude-standard -- "${paths[@]}"
		printf '%s\0' "${extras[@]}"
	} | while IFS= read -r -d '' f; do
		# Tracked files deleted in the working tree are left out.
		[ -f "$f" ] && printf '%s\0' "$f"
	done | tar --null -T - -czf - |
		ssh "$host" "set -e; mkdir -p '$dir/repo' '$dir/.incoming'; rm -rf '$dir/.incoming/'*;
			tar -xzf - -C '$dir/.incoming';
			rsync -a --delete --checksum '$dir/.incoming/' '$dir/repo/'; rm -rf '$dir/.incoming'"
	echo "synced to $host:$dir/repo"
}

case $cmd in
sync) sync ;;
up) ssh "$host" "cd '$dir' && $compose up -d --build" ;;
run)
	sync
	rev=$(git describe --always --dirty 2>/dev/null || echo unknown)
	ssh "$host" "cd '$dir' && $compose exec -T -e EB_REVISION='$rev' ci bash /repo/6.Tests/ci/run-all.sh $*"
	;;
down) ssh "$host" "cd '$dir' && $compose down -v" ;;
*)
	echo "unknown command: $cmd" >&2
	exit 2
	;;
esac
