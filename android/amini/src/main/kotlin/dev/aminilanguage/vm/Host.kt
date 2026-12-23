package dev.aminilanguage.vm

import java.io.Closeable

/** Host services are supplied by the embedding application. */
interface MiniHost {
    fun output(value: Any?) { println(MiniValues.display(value)) }
    fun loadModule(path: String, from: String): MiniModule =
        throw MiniException("Module not available: $path")
    fun open(path: String, mode: String): MiniResource =
        throw MiniException("File resources are unavailable")
    fun environment(name: String, default: String): String = default
    fun utcNow(): String = java.text.SimpleDateFormat(
        "yyyy-MM-dd'T'HH:mm:ss'Z'", java.util.Locale.ROOT
    ).apply { timeZone = java.util.TimeZone.getTimeZone("UTC") }.format(java.util.Date())
    fun http(url: String, method: String, body: String?): String =
        throw MiniException("HTTP is unavailable")
    fun guiWindow(title: String, width: Int, height: Int): Long =
        throw MiniException("GUI is unavailable")
    fun guiWidget(window: Long, spec: Map<*, *>) { throw MiniException("GUI is unavailable") }
    fun guiText(window: Long, id: Int): String = throw MiniException("GUI is unavailable")
    fun guiAction(window: Long, action: String, options: Map<*, *>): Any? =
        throw MiniException("GUI is unavailable")
    fun guiRender(window: Long, commands: List<*>) { throw MiniException("GUI is unavailable") }
    fun guiNextEvent(window: Long): Map<*, *> = throw MiniException("GUI is unavailable")
    fun guiClose(window: Long) {}
}

interface MiniResource : Closeable {
    fun read(): String
    fun write(text: String)
}

data class MiniModule(val identity: String, val bytecode: String)

class MiniException(
    val detail: String,
    val line: Int = 0,
    val column: Int = 0,
    cause: Throwable? = null
) : RuntimeException(
    if (line > 0) "$detail at line $line, column $column" else detail, cause
)

data class MiniLimits(
    val maxSteps: Long = 100_000,
    val maxCallDepth: Int = 64,
    val maxCollectionItems: Int = 100_000,
    val maxStringChars: Int = 1_048_576,
    val maxIntegerBits: Int = 4096,
    val maxTasks: Int = 128,
    val maxWaitMillis: Long = 30_000
)
