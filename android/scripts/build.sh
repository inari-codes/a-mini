#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
: "${KOTLINC:?Set KOTLINC to the kotlinc executable}"
: "${ANDROID_JAR:?Set ANDROID_JAR to the Android SDK platform android.jar}"
temporary="$(mktemp -d)"
trap 'rm -rf "$temporary"' EXIT
source_dir="$root/android/amini/src/main/kotlin/dev/aminilanguage"
"$KOTLINC" "$source_dir"/vm/*.kt -jvm-target 1.8 -d "$temporary/amini-vm.jar"
"$KOTLINC" "$source_dir"/vm/*.kt "$source_dir"/android/*.kt -classpath "$ANDROID_JAR" -jvm-target 1.8 -d "$temporary/classes.jar"
cat > "$temporary/AndroidManifest.xml" <<'MANIFEST'
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="dev.aminilanguage.android">
    <uses-sdk android:minSdkVersion="26" />
</manifest>
MANIFEST
touch "$temporary/R.txt"
mkdir -p "$root/android/dist"
cp "$temporary/amini-vm.jar" "$root/android/dist/"
python3 - "$temporary" "$root/android/dist/amini-android.aar" <<'PY'
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
directory = Path(sys.argv[1])
with ZipFile(sys.argv[2], "w", ZIP_DEFLATED) as archive:
    for name in ("AndroidManifest.xml", "classes.jar", "R.txt"):
        archive.write(directory / name, name)
PY
echo "Built android/dist/amini-android.aar and android/dist/amini-vm.jar"
