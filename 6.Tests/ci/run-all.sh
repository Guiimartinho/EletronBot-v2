#!/usr/bin/env bash
# Every check of this repository, run inside the electronbot-ci container.
#
#   run-all.sh [STAGE...]
#
# Stages (default: all of them). Those that do not need each other run at the
# same time, in three lanes, each on its own share of the processors:
#   workspace  Zephyr workspace in /work/ws from 2.Firmware/electronbot-zephyr/west.yml
#   sdk        the host SDK: Linux build with its tests and coverage, and the
#              Windows DLL cross-compiled with MinGW-w64
#   python     pytest over the Python code (the bring-up check included) and the
#              reference tests, with coverage
#   webcam     the webcam-follow app driving its emulated robot (log and animation)
#   zephyr     Twister on native_sim (emulated LCD, servos, USB host), with coverage
#   builds     firmware for the real boards, with memory use: the head's with its
#              bootloader, and the file that updates it by the cable
#   renode     the head's bootloader and firmware on an emulated STM32F405 (Renode)
#   report     /reports/index.html from all of the above
#
# The lanes: sdk, python and webcam; zephyr; builds and renode. The workspace
# comes before them, and the report after.
#
# Results go to /reports (served by the container); each stage also writes
# /reports/status/STAGE (pass/fail and duration) and /reports/logs/STAGE.log.
set -uo pipefail

REPO=${REPO:-/repo}
WORK=${WORK:-/work}
REPORTS=${REPORTS:-/reports}
WS=$WORK/ws
HEAD_APP=$REPO/2.Firmware/electronbot-zephyr
SERVO_APP=$REPO/2.Firmware/servodrive-zephyr
SERVO_BOARD=${SERVO_BOARD:-nucleo_g431rb}
WEBCAM_APP=$REPO/3.Software/webcam-follow
SDK=$REPO/3.Software/electronbot-sdk

ALL=(workspace sdk python webcam zephyr builds renode report)
LANES=("sdk python webcam" "zephyr" "builds renode")
STAGES=("$@")
[ ${#STAGES[@]} -eq 0 ] && STAGES=("${ALL[@]}")
for stage in "${STAGES[@]}"; do
	if [[ " ${ALL[*]} " != *" $stage "* ]]; then
		echo "unknown stage: $stage (stages: ${ALL[*]})" >&2
		exit 2
	fi
done

mkdir -p "$REPORTS/status" "$REPORTS/logs" "$WORK"
export COVERAGE_FILE=$WORK/.coverage
# Where the webcam app and the imitation, and their tests, find their models
# (see fetch_models).
export WEBCAM_FOLLOW_MODELS=$WORK/models EBMIMIC_MODELS=$WORK/models
# The SDK library the Python code loads: the sdk stage's Linux build.
export ELECTRONBOT_SDK=$WORK/sdk/linux
# The bootloader's tool that signs firmwares, for the tests that make some.
export EB_IMGTOOL=$WS/bootloader/mcuboot/scripts/imgtool.py

# The webcam app's face-detection model and the imitation's three, downloaded
# once (pinned and checksummed). Without them their tests are skipped, and the
# webcam app uses Haar.
fetch_models() {
	python3 "$WEBCAM_APP/models/fetch.py" --dest "$WEBCAM_FOLLOW_MODELS" \
		|| echo "no YuNet model: its tests are skipped"
	python3 "$REPO/3.Software/mimic/ebmimic/models.py" --dest "$EBMIMIC_MODELS" \
		|| echo "no pose models: their tests are skipped"
}

stage_workspace() {
	mkdir -p "$WS/manifest"
	local update=0
	if ! cmp -s "$HEAD_APP/west.yml" "$WS/manifest/west.yml"; then
		cp "$HEAD_APP/west.yml" "$WS/manifest/west.yml"
		update=1
	fi
	cd "$WS" || return 1
	[ -d .west ] || west init -l manifest || return 1
	if [ $update -eq 1 ] || [ ! -d zephyr ]; then
		west update --narrow -o=--depth=1 || return 1
	fi
	west list -f "{name} {revision}"
}

stage_sdk() {
	local out=$REPORTS/sdk linux=$WORK/sdk/linux win=$WORK/sdk/win64 rc=0
	rm -rf "$out" "$linux" && mkdir -p "$out/windows-x64"
	# Linux, built afresh with coverage: the C tests and the tool against the
	# emulated robot. The Python stage loads this build too.
	cmake -S "$SDK" -B "$linux" -G Ninja -DEB_COVERAGE=ON &&
		cmake --build "$linux" &&
		ctest --test-dir "$linux" --output-on-failure --output-junit "$out/junit.xml" || rc=1
	lcov --quiet --capture --directory "$linux" --output-file "$out/all.info" 2>/dev/null &&
		lcov --quiet --extract "$out/all.info" "$SDK/src/*" --output-file "$out/sdk.info" &&
		genhtml --quiet --prefix "$REPO" --title "ElectronBot SDK" "$out/sdk.info" \
			--output-directory "$out/coverage" &&
		lcov --summary "$out/sdk.info" 2>&1 | tee "$out/summary.txt"
	rm -f "$out/all.info"
	# Windows x64, cross-compiled: the DLL and the tool, to download. libusb is
	# built in, from its pinned source (downloaded once into the build folder).
	cmake -S "$SDK" -B "$win" -G Ninja --toolchain "$SDK/cmake/mingw-w64-x86_64.cmake" \
		-DEB_BUILD_TESTS=OFF &&
		cmake --build "$win" &&
		cp "$win/electronbot.dll" "$win/electronbot-cli.exe" "$out/windows-x64/" &&
		(cd "$out/windows-x64" && sha256sum electronbot.dll electronbot-cli.exe > SHA256SUMS) || rc=1
	x86_64-w64-mingw32-objdump -p "$win/electronbot.dll" | grep "DLL Name" | tee "$out/windows-x64/imports.txt"
	return $rc
}

stage_python() {
	local out=$REPORTS/python
	rm -rf "$out" && mkdir -p "$out"
	fetch_models
	cd "$REPO" || return 1
	python3 -m pytest 2.Firmware 3.Software 4.CAD-Model 6.Tests/bring-up -q -p no:cacheprovider \
		--junitxml="$out/junit.xml" \
		--cov=2.Firmware --cov=3.Software --cov=4.CAD-Model --cov=6.Tests/bring-up \
		--cov-report=term --cov-report=html:"$out/coverage" \
		--cov-report=json:"$out/coverage.json"
}

stage_webcam() {
	local out=$REPORTS/webcam
	rm -rf "$out" && mkdir -p "$out"
	fetch_models
	cd "$out" || return 1
	# The emulator's scripted visit is 14 s: 420 frames at 30 fps.
	python3 "$WEBCAM_APP/main.py" --sim --no-vcam --frames 420 \
		--log "$out/run.json" --record "$out/run.webp"
}

stage_zephyr() {
	local out=$REPORTS/zephyr tw=$WORK/twister-out
	rm -rf "$out" && mkdir -p "$out"
	cd "$WS" || return 1
	west twister -T "$REPO/2.Firmware" -p native_sim -O "$tw" --clobber-output -j "$(nproc)" \
		--coverage --coverage-tool lcov --coverage-basedir "$REPO" \
		--inline-logs -v
	local rc=$?
	cp "$tw"/twister.json "$tw"/twister_report.xml "$out"/ 2>/dev/null
	# Coverage of this repository's firmware sources only.
	if [ -f "$tw/coverage.info" ]; then
		lcov --quiet --ignore-errors unused,empty --extract "$tw/coverage.info" \
			"$REPO/2.Firmware/*/src/*" --output-file "$out/firmware.info" &&
			genhtml --quiet --ignore-errors unused,empty --prefix "$REPO" \
				--title "ElectronBot firmware" "$out/firmware.info" --output-directory "$out/coverage" &&
			lcov --summary "$out/firmware.info" 2>&1 | tee "$out/summary.txt"
	fi
	# What the emulated LCD showed at the end of the head test, and the robot's own faces.
	local picture ppm
	for picture in lcd_frame robot_faces; do
		ppm=$(find "$tw" -name $picture.ppm -size +1k | head -1)
		[ -n "$ppm" ] && python3 "$REPO/6.Tests/ci/report.py" lcd "$ppm" "$out/$picture.png"
	done
	return $rc
}

build_app() { # name board app [more for west build]
	local name=$1 board=$2 app=$3 out=$REPORTS/builds
	shift 3
	mkdir -p "$out"
	west build -p -b "$board" -d "$WORK/build/$name" "$@" "$app" 2>&1 | tee "$out/$name.log"
	local rc=${PIPESTATUS[0]}
	# With its bootloader there are two programs, each after its name.
	awk '/Performing build step for/ { print $NF ":" } /Memory region/ { n = 5 } n-- > 0' \
		"$out/$name.log" > "$out/$name.memory.txt"
	return $rc
}

# The head's files are for people: what updates a robot by its cable (.bin) and, for a robot
# that has no bootloader yet, the bootloader and the firmware for a programmer (.hex).
stage_builds() {
	rm -rf "$REPORTS/builds"
	cd "$WS" || return 1
	local rc=0 out=$REPORTS/builds head=$WORK/build/head servo=$WORK/build/servo name
	# The working copy may come from Windows, with a carriage return at the end of each line.
	name=electronbot-head-$(awk '{ sub(/\r$/, "") } /MAJOR|MINOR|PATCHLEVEL/ { v = v dot $3; dot = "." } END { print v }' "$HEAD_APP/VERSION")
	build_app head electronbot_f405 "$HEAD_APP" --sysbuild &&
		cp "$head"/electronbot-zephyr/zephyr/zephyr.signed.bin "$out/$name.bin" &&
		cp "$head"/merged_electronbot_f405*.hex "$out/$name.hex" &&
		cp "$head"/electronbot-zephyr/zephyr/zephyr.elf "$out/$name.elf" || rc=1
	if [ -f "$SERVO_APP/CMakeLists.txt" ]; then
		build_app servo "$SERVO_BOARD" "$SERVO_APP" || rc=1
		for f in elf bin hex; do cp "$servo/zephyr/zephyr.$f" "$out/servo.$f" || rc=1; done
	fi
	return $rc
}

stage_renode() {
	local out=$REPORTS/renode head=$WORK/build/head card=$WORK/card updates=$WORK/updates hex
	rm -rf "$out" && mkdir -p "$out"
	hex=$(ls "$head"/merged_electronbot_f405*.hex) || { echo "no head firmware: run the builds stage first"; return 1; }
	python3 "$HEAD_APP/tests/card/make_card.py" "$card" || return 1
	python3 "$HEAD_APP/tests/renode/make_updates.py" "$EB_IMGTOOL" "$head/electronbot-zephyr/zephyr/zephyr.bin" \
		"$updates" || return 1
	# The renode-test wrapper always puts its results in the current folder.
	cd "$out" || return 1
	renode-test -j 3 --variable "HEX:$hex" --variable "CARD:$card/card.img" --variable "UPDATES:$updates" \
		"$HEAD_APP"/tests/renode/{head,card,update}.robot
}

stage_report() {
	python3 "$REPO/6.Tests/ci/report.py" index "$REPORTS"
}

# Run stages one after another; 1 if any of them fails. With `whole`, each one's
# output is shown in one piece when it ends, because other lanes have theirs.
run_stages() { # whole|live STAGE...
	local how=$1 failed=0 stage start rc result
	shift
	for stage in "$@"; do
		local log=$REPORTS/logs/$stage.log
		start=$(date +%s)
		if [ "$how" = whole ]; then
			( "stage_$stage" ) > "$log" 2>&1
			rc=$?
		else
			printf '\n===== %s\n' "$stage"
			( "stage_$stage" ) 2>&1 | tee "$log"
			rc=${PIPESTATUS[0]}
		fi
		result=pass
		[ $rc -eq 0 ] || { result=fail; failed=1; }
		printf '%s %s %s\n' "$result" "$(( $(date +%s) - start ))" "$(date -Iseconds)" \
			> "$REPORTS/status/$stage"
		(
			flock 9
			[ "$how" = whole ] && { printf '\n===== %s\n' "$stage"; cat "$log"; }
			printf '===== %s: %s\n' "$stage" "$result"
		) 9> "$WORK/.console"
	done
	return $failed
}

# The processors this container may use at the same time: those it sees, or its
# limit if that is lower.
processors() {
	local n quota period
	n=$(nproc)
	if read -r quota period < /sys/fs/cgroup/cpu.max 2>/dev/null && [ "$quota" != max ]; then
		quota=$(( quota / period ))
		[ "$quota" -lt "$n" ] && n=$(( quota > 0 ? quota : 1 ))
	fi
	echo "$n"
}

# The stages asked for, of those given, in the given order.
asked() {
	local stage
	for stage in "$@"; do
		[[ " ${STAGES[*]} " == *" $stage "* ]] && printf '%s ' "$stage"
	done
}

echo "${EB_REVISION:-unknown}" > "$REPORTS/status/revision"
overall=0
run_stages live $(asked workspace) || overall=1

lanes=()
for lane in "${LANES[@]}"; do
	wanted=$(asked $lane)
	[ -n "$wanted" ] && lanes+=("$wanted")
done
share=$(( ${#lanes[@]} > 0 ? $(processors) / ${#lanes[@]} : 0 ))
if [ ${#lanes[@]} -lt 2 ] || [ $share -lt 2 ]; then
	run_stages live ${lanes[*]} || overall=1
else
	# Each lane on processors of its own: the builds, which take all they can get,
	# neither slow down the tests that measure time nor use up the container's limit.
	mapfile -t cpus < <(python3 -c 'import os; print(*sorted(os.sched_getaffinity(0)), sep="\n")')
	running=()
	for i in "${!lanes[@]}"; do
		mine=$(IFS=,; echo "${cpus[*]:i * share:share}")
		echo "lane $((i + 1)): ${lanes[i]}(processors $mine)"
		( taskset -cp "$mine" "$BASHPID" > /dev/null; run_stages whole ${lanes[i]} ) &
		running+=($!)
	done
	for pid in "${running[@]}"; do
		wait "$pid" || overall=1
	done
fi

run_stages live $(asked report) || overall=1
exit $overall
