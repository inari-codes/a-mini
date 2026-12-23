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
import android.app.Activity
import dev.aminilanguage.android.AndroidMiniHost

class MainActivity : Activity() {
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

## Project layout

A typical app keeps A Mini source with its Android source files.

```text
app/
  libs/amini-android.aar
  src/main/amini/main.mini
  src/main/amini/math.mini
  src/main/java/.../MainActivity.kt
  build/generated/aminiAssets/amini/main.amb
  build/generated/aminiAssets/amini/math.amb
```

The Gradle task generates the last two files. Edit the files in `src/main/amini`;
generated assets can be deleted and rebuilt. The task invokes Python 3.14 with
A Mini installed. The Kotlin compiler is used when building the library or app.
Neither compiler is required on the device.

For a module, write a normal A Mini import.

```mini
import "math.mini" as math
say math.twice(21)
```

The module must be under the source directory. Relative paths are resolved
from the importing asset. The Android host loads `math.amb` from the `amini`
asset prefix by default.

## Running without a GUI

A program can also use output, functions and collections without creating a
window. Create a host and run an asset from a worker thread.

```kotlin
val host = AndroidMiniHost(this, onOutput = { value ->
    android.util.Log.i("AMini", value.toString())
})

Thread {
    try {
        host.runAsset("main.amb")
    } catch (error: Exception) {
        android.util.Log.e("AMini", "Program failed", error)
    }
}.start()
```

The callback runs on the thread executing the VM. Use the Activity's
`runOnUiThread` if the callback updates Android views. Spawned A Mini tasks can
also call host callbacks from worker threads.

## Native GUI

The same low-level GUI calls used on desktop can create Android views. A window
uses the Activity's content area. The host dispatches view operations to the
main thread while the VM waits for events on its worker thread.

```mini
set window to gui_window("Counter", 360, 220)
gui_widget(window, {"id": 1, "kind": "label", "text": "Count: 0"})
gui_widget(window, {"id": 2, "kind": "button", "text": "Add one"})
set count to 0
set running to true
while running
    set event to gui_next_event(window)
    if event["type"] is equal to "close"
        set running to false
    else
        if event["type"] is equal to "widget" and event["id"] is equal to 2
            set count to count + 1
            gui_action(window, "value", {"id": 1, "value": "Count: " + to_string(count)})
        end
    end
end
gui_close(window)
```

Widget kinds include labels, buttons, inputs, checkboxes, frames, label frames,
notebooks, comboboxes, spinboxes, scales, progress indicators, text, lists,
trees, separators, menus and canvases. Frames and notebooks can contain child
widgets using the `parent` ID. A menu opens a native popup. A scrollbar can
enable the vertical indicator on a list or tree.

Widget events contain `type: "widget"` and an `id`. Checkbox events include
`checked`. Some controls include `value`. Use `gui_text` to read text, or
`gui_action` to update values and items. The host also supports timer events
through `after` and `cancel`.

Android uses native layouts and the system theme. Window dimensions, desktop
geometry, grid placement and theme switching do not change the Android layout.
Spinboxes use numeric text entry, and tree rows use a basic list layout.
The dialog adapter currently provides information and confirmation dialogs.
Desktop file picker and text-entry dialogs are not implemented on Android.
Canvas coordinates are device pixels in the current adapter.

See the [desktop GUI reference](../docs/desktop-gui.md) for the shared widget
and action vocabulary. Test your particular widget behavior on an emulator or
device before shipping.

## Host API

`AndroidMiniHost` accepts the following constructor arguments.

| Argument | Purpose |
| --- | --- |
| `activity` | Activity whose content area and assets the host uses. |
| `assetPrefix` | Asset directory, defaulting to `amini`. |
| `onOutput` | Callback for values written by `say`. |
| `httpHandler` | Optional callback taking URL, method and nullable body and returning response text. |

`runAsset(path, limits)` loads a compiled asset relative to `assetPrefix`.
`requestClose(window)` sends a close event to one window, and
`requestCloseAll()` sends it to all windows. `gui_close` releases a window's
views and pending timers.

File resources use the app's private files directory. Paths are resolved
relative to that directory. The host supports read, write and append modes.
Environment lookups return the supplied default. HTTP calls fail unless an
`httpHandler` is provided. The app supplies that callback and controls how it
handles requests and permissions.

The VM can be configured with `MiniLimits`.

```kotlin
import dev.aminilanguage.vm.MiniLimits

val limits = MiniLimits(maxSteps = 200_000, maxCallDepth = 32)
host.runAsset("main.amb", limits)
```

The available settings are `maxSteps`, `maxCallDepth`,
`maxCollectionItems`, `maxStringChars`, `maxIntegerBits`, `maxTasks` and
`maxWaitMillis`. Android limits use character counts for strings. The Kotlin
VM's task scheduling and limits differ from the Python runtime's.

## JVM embedding

The standalone `amini-vm.jar` contains the portable VM. Add it and the Kotlin
standard library to your JVM application's classpath. Implement `MiniHost` to
provide platform services.

```kotlin
import dev.aminilanguage.vm.MiniHost
import dev.aminilanguage.vm.MiniVm
import java.io.File

val host = object : MiniHost {
    override fun output(value: Any?) {
        println(value)
    }
}

MiniVm(host).run(File("hello.amb").readText(), identity = "hello.amb")
```

Override `loadModule` to return a `MiniModule` with an identity and bytecode
text. Override `open` to supply a `MiniResource` for file operations. GUI and
HTTP operations are unavailable in the default host. See
[Host.kt](amini/src/main/kotlin/dev/aminilanguage/vm/Host.kt) for the complete
interface.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Asset not found | Confirm the Gradle task ran, the generated asset directory is included and the path passed to `runAsset` is relative to `amini`. |
| Python cannot import `amini` | Install the checkout into the Python 3.14 environment used by the Gradle task. |
| Kotlin classes are missing | Include the AAR and the Kotlin standard library in the app dependencies. |
| GUI freezes | Run the VM on a worker thread. `gui_next_event` blocks until an event arrives. |
| Import fails | Check that the imported `.mini` file is under the source directory and that its relative path and case match. |
| HTTP is unavailable | Supply an `httpHandler` when constructing the host. |
| Activity closes or rotates | Manage the worker and host lifetime in the app's lifecycle. Send close events when stopping a GUI program. |

For desktop installation and language syntax, see the
[documentation index](../docs/README.md).
