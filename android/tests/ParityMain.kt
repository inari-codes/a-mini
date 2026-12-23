import dev.aminilanguage.vm.MiniHost
import dev.aminilanguage.vm.MiniModule
import dev.aminilanguage.vm.MiniJson
import dev.aminilanguage.vm.MiniVm
import java.io.File

fun main(args: Array<String>) {
    val cases = MiniJson.decode(File(args.single()).readText()) as List<*>
    var failures = 0
    for (case in cases) {
        val fixture = case as Map<*, *>
        val output = mutableListOf<Any?>()
        val host = object : MiniHost {
            override fun output(value: Any?) { output.add(value) }
            override fun utcNow() = "2024-01-01T00:00:00Z"
            override fun loadModule(path: String, from: String): MiniModule {
                val modules = fixture["modules"] as? Map<*, *> ?: error("No modules")
                return MiniModule(path, MiniJson.encode(modules[path] ?: error("Missing $path")))
            }
        }
        try {
            MiniVm(host).run(MiniJson.encode(fixture["bytecode"]))
            check(MiniJson.encode(output) == MiniJson.encode(fixture["output"])) {
                "expected " + MiniJson.encode(fixture["output"]) + ", got " + MiniJson.encode(output)
            }
            println("PASS " + fixture["name"])
        } catch (error: Throwable) {
            failures++
            System.err.println("FAIL " + fixture["name"] + ": " + error)
            error.printStackTrace()
        }
    }
    check(failures == 0) { "$failures parity cases failed" }
}
