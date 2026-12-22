#!/usr/bin/env bash
# Every check of this repository, run inside the electronbot-ci container.
#
#   run-all.sh [STAGE...]
#
# Stages, in order (default: all of them):
#   workspace  Zephyr workspace in /work/ws from 2.Firmware/electronbot-zephyr/west.yml
#   sdk        the host SDK: Linux build with its tests and coverage, and the
#              Windows DLL cross-compiled with MinGW-w64
#   python     pytest over the Python code (the bring-up check included) and the
#              reference tests, with coverage
#   webcam     the webcam-follow app driving its emulated robot (log and animation)
#   zephyr     Twister on native_sim (emulated LCD, servos, USB host), with coverage
#   builds     firmware for the real boards, with memory use
#   renode     the head firmware's ELF booted on an emulated STM32F405 (Renode)
#   report     /reports/index.html from all of the above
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
STAGES=("$@")
[ ${#STAGES[@]} -eq 0 ] && STAGES=("${ALL[@]}")

mkdir -p "$REPORTS/status" "$REPORTS/logs" "$WORK"
export COVERAGE_FILE=$WORK/.coverage
# Where the webcam app and the imitation, and their tests, find their models
# (see fetch_models).
export WEBCAM_FOLLOW_MODELS=$WORK/models EBMIMIC_MODELS=$WORK/models
# The SDK library the Python code loads: the sdk stage's Linux build.
export ELECTRONBOT_SDK=$WORK/sdk/linux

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
	west twister -T "$REPO/2.Firmware" -p native_sim -O "$tw" --clobber-output \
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
	# What the emulated LCD showed at the end of the head test.
	local ppm
	ppm=$(find "$tw" -name lcd_frame.ppm -size +1k | head -1)
	[ -n "$ppm" ] && python3 "$REPO/6.Tests/ci/report.py" lcd "$ppm" "$out/lcd_frame.png"
	return $rc
}

build_app() { # name board app
	local name=$1 board=$2 app=$3 out=$REPORTS/builds
	mkdir -p "$out"
	west build -p -b "$board" -d "$WORK/build/$name" "$app" 2>&1 | tee "$out/$name.log"
	local rc=${PIPESTATUS[0]}
	grep -A4 "Memory region" "$out/$name.log" > "$out/$name.memory.txt"
	[ $rc -eq 0 ] && cp "$WORK/build/$name/zephyr/zephyr."{elf,bin,hex} "$out/" 2>/dev/null &&
		for f in elf bin hex; do mv "$out/zephyr.$f" "$out/$name.$f"; done
	return $rc
}

stage_builds() {
	rm -rf "$REPORTS/builds"
	cd "$WS" || return 1
	local rc=0
	build_app head electronbot_f405 "$HEAD_APP" || rc=1
	if [ -f "$SERVO_APP/CMakeLists.txt" ]; then
		build_app servo "$SERVO_BOARD" "$SERVO_APP" || rc=1
	fi
	return $rc
}

stage_renode() {
	local out=$REPORTS/renode elf=$WORK/build/head/zephyr/zephyr.elf
	rm -rf "$out" && mkdir -p "$out"
	[ -f "$elf" ] || { echo "no head ELF: run the builds stage first"; return 1; }
	# The renode-test wrapper always puts its results in the current folder.
	cd "$out" || return 1
	renode-test --variable "ELF:$elf" "$HEAD_APP/tests/renode/head.robot"
}

stage_report() {
	python3 "$REPO/6.Tests/ci/report.py" index "$REPORTS"
}

echo "${EB_REVISION:-unknown}" > "$REPORTS/status/revision"
overall=0
for stage in "${STAGES[@]}"; do
	if ! declare -f "stage_$stage" >/dev/null; then
		echo "unknown stage: $stage (stages: ${ALL[*]})" >&2
		exit 2
	fi
	printf '\n===== %s\n' "$stage"
	start=$(date +%s)
	( "stage_$stage" ) 2>&1 | tee "$REPORTS/logs/$stage.log"
	rc=${PIPESTATUS[0]}
	result=pass
	[ $rc -eq 0 ] || { result=fail; overall=1; }
	printf '%s %s %s\n' "$result" "$(( $(date +%s) - start ))" "$(date -Iseconds)" \
		> "$REPORTS/status/$stage"
	printf '===== %s: %s\n' "$stage" "$result"
done
exit $overall
