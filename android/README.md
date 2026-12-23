# A Mini on Android

The Android library runs portable A Mini bytecode on a Kotlin/JVM VM. Write
`.mini` files in your Android project and compile them to `.amb` assets during
the app build. The device needs the VM and Android adapter. The A Mini compiler
runs on the development machine.

## Build the library

Install JDK 17, the Kotlin command-line compiler, and an Android SDK platform.
Set the following variables to your local paths, then run from the repository root.

```bash
export JAVA_HOME=/path/to/jdk-17
export KOTLINC=/path/to/kotlinc/bin/kotlinc
export ANDROID_JAR=/path/to/Android/Sdk/platforms/android-XX/android.jar
bash android/scripts/build.sh
```

This produces `android/dist/amini-android.aar` for Android and
`android/dist/amini-vm.jar` for JVM embedding. The Android library targets
API 26 and above. The AAR needs the Kotlin standard library, normally supplied
by the Kotlin Android plugin.

## Add it to an Android app

Copy the AAR into your app's `libs` directory. In the app's
`build.gradle.kts`, add the dependency and build task below. Set
`aminiRepo` to the location of your A Mini checkout. Install A Mini in the
Python 3.14 environment used by Gradle with `python3.14 -m pip install -e /path/to/a-mini`.

```kotlin
val aminiRepo = file("/path/to/a-mini")
val miniSources = layout.projectDirectory.dir("src/main/amini")
val miniAssets = layout.buildDirectory.dir("generated/aminiAssets")

dependencies {
    implementation(files("libs/amini-android.aar"))
}

android.sourceSets["main"].assets.srcDir(miniAssets)

val compileMiniAssets by tasks.registering(Exec::class) {
    inputs.dir(miniSources)
    inputs.files(aminiRepo.resolve("android/scripts/compile_assets.py"))
    inputs.dir(aminiRepo.resolve("src/amini"))
    outputs.dir(miniAssets)
    commandLine(
        "python3.14", aminiRepo.resolve("android/scripts/compile_assets.py").absolutePath,
        "--source", miniSources.asFile.absolutePath,
        "--output", miniAssets.get().dir("amini").asFile.absolutePath
    )
}
tasks.named("preBuild") { dependsOn(compileMiniAssets) }
```

Put the example `android/example/src/main/amini/main.mini` in your app's
`src/main/amini/main.mini`, or write your own. Subdirectories are preserved.
Imports of `.mini` modules resolve to the corresponding `.amb` assets.

In an Activity, create and retain the host, then run the program on a worker
thread. Android view operations are dispatched to the main thread by the host.

```kotlin
import android.os.Bundle
import android.util.Log
import androidx.appcompat.app.AppCompatActivity
import dev.aminilanguage.android.AndroidMiniHost

class MainActivity : AppCompatActivity() {
    private lateinit var mini: AndroidMiniHost

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        mini = AndroidMiniHost(this, onOutput = { Log.i("AMini", it.toString()) })
        Thread {
            try {
                mini.runAsset("main.amb")
            } catch (error: Exception) {
                Log.e("AMini", "Program failed", error)
            }
        }.start()
    }

    @Deprecated("Use the app's back dispatcher when available")
    override fun onBackPressed() {
        mini.requestCloseAll()
        super.onBackPressed()
    }
}
```

The sample forwards the back action and finishes the Activity. For an app
that keeps the Activity open, handle back through its own dispatcher and
forward the close event to the host. Activity recreation and worker lifetime
remain the app's responsibility.

## Host services

The VM supports functions, types, imports, collections, exceptions, resources,
async operations and the standard library. Android widgets use native views
and the Activity's system theme. Window dimensions, desktop geometry, grid
placement and theme switching have no effect on Android. Tabs and table rows
use basic native layouts. Desktop GUI behavior can differ.

File resources are stored in the app's private files directory. Environment
lookups return the supplied default. HTTP is available only when the app
supplies an `httpHandler` callback. The app controls networking and permissions.
Spawned tasks use JVM worker threads. Host callbacks can therefore run on
multiple threads.

For JVM use, instantiate `MiniVm` with a `MiniHost` implementation and call
`run(bytecodeText, identity)`. Override host methods for modules, I/O or GUI
services as needed. The VM applies configurable `MiniLimits`.

## Verify the VM

With Kotlin, Java and the Python package installed, generate reference
outputs and run the parity suite from the repository root.

```bash
PYTHONPATH=src python3.14 android/tests/generate_fixtures.py /tmp/amini-fixtures.json
kotlinc android/amini/src/main/kotlin/dev/aminilanguage/vm/*.kt \
  android/tests/ParityMain.kt -include-runtime -d /tmp/amini-parity.jar
java -jar /tmp/amini-parity.jar /tmp/amini-fixtures.json
```

The suite compares optimized and unoptimized programs against the Python VM.
The Android build additionally compiles the adapter against the SDK. Native
view behavior still requires an emulator or device test.
