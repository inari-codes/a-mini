package dev.aminilanguage.vm

import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.Future
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

/** Executes A Mini bytecode v1/v2. A VM can be reused for multiple runs.
 * Host callbacks may be called from worker threads for spawned tasks.
 */
class MiniVm(private val host: MiniHost = object : MiniHost {}, private val limits: MiniLimits = MiniLimits()) {
    fun run(bytecode: String, identity: String = "<main>") {
        val session = Session(host, limits)
        try {
            session.module(MiniModule(identity, bytecode))
            session.finish()
        } finally { session.close() }
    }
}

internal fun map(value: Any?): MutableMap<Any?, Any?> =
    @Suppress("UNCHECKED_CAST") (value as? MutableMap<Any?, Any?>)
        ?: throw MiniException("Expected a map")

internal fun list(value: Any?): MutableList<Any?> =
    @Suppress("UNCHECKED_CAST") (value as? MutableList<Any?>)
        ?: throw MiniException("Expected a list")

internal fun index(value: Any?): Int {
    val n = MiniValues.integer(value)
    if (n.bitLength() > 31) throw MiniException("Index out of range")
    return n.toInt()
}
internal fun string(value: Any?): String = value as? String ?: throw MiniException("Expected a string")
internal fun bool(value: Any?): Boolean = value as? Boolean ?: throw MiniException("Expected a boolean")

internal class ModuleState(val identity: String, doc: MutableMap<Any?, Any?>) {
    val globals = linkedMapOf<Any?, Any?>()
    val functions = map(doc["functions"] ?: linkedMapOf<Any?, Any?>())
    val active = linkedMapOf<String, String>()
    val imports = linkedMapOf<String, ModuleState>()
    val code = list(doc["code"])
    val ticks = doc["step_metering"] == "statements"
    init {
        if (doc["format"] != "amini-bytecode" || index(doc["version"]) !in 1..2)
            throw MiniException("Unsupported A Mini bytecode")
    }
}

internal class Deferred(val action: () -> Any?)
internal class Task(val future: Future<Any?>)
internal data class FunctionRef(val module: ModuleState, val id: String)
internal data class Handler(val target: Int, val name: String, val stack: Int, val scopes: Int, val resources: Int)
internal data class EventValue(val value: Any?)

internal class Session(val host: MiniHost, val limits: MiniLimits) {
    private val steps = AtomicLong()
    private val taskCount = AtomicInteger()
    private val executor = Executors.newCachedThreadPool { r -> Thread(r, "amini-task").apply { isDaemon = true } }
    private val tasks = java.util.Collections.synchronizedList(mutableListOf<Future<Any?>>())
    private val modules = mutableMapOf<String, ModuleState>()
    private val loading = mutableSetOf<String>()
    private val events = mutableMapOf<String, LinkedBlockingQueue<EventValue>>()

    fun module(source: MiniModule): ModuleState {
        synchronized(modules) {
            modules[source.identity]?.let { return it }
            if (!loading.add(source.identity)) throw MiniException("Circular module import")
        }
        try {
            val state = ModuleState(source.identity, map(MiniJson.decode(source.bytecode)))
            Frame(this, state, state.code, null, 0).execute()
            synchronized(modules) { modules[source.identity] = state }
            return state
        } finally { synchronized(modules) { loading.remove(source.identity) } }
    }
    fun tick() {
        if (steps.incrementAndGet() > limits.maxSteps) throw MiniException("Execution step limit exceeded")
    }
    fun invoke(ref: FunctionRef, args: List<Any?>, depth: Int): Any? {
        if (depth > limits.maxCallDepth) throw MiniException("Function call depth limit exceeded")
        val descriptor = map(ref.module.functions[ref.id])
        val params = list(descriptor["parameters"])
        if (params.size != args.size) throw MiniException("Function expects " + params.size + " arguments")
        val bindings = mutableMapOf<String, String>()
        val typeParams = (descriptor["type_parameters"] as? List<*>)?.map { string(it) }?.toSet() ?: emptySet()
        val types = descriptor["parameter_types"] as? List<*>
        val locals = linkedMapOf<Any?, Any?>()
        params.forEachIndexed { i, p ->
            checkType(types?.get(i), args[i], typeParams, bindings)
            locals[string(p)] = args[i]
        }
        val run = {
            val result = Frame(this, ref.module, list(descriptor["code"]), locals, depth).execute()
            checkType(descriptor["return_type"], result, typeParams, bindings)
            result
        }
        return if (descriptor["is_async"] == true) Deferred(run) else run()
    }
    private fun checkType(type: Any?, value: Any?, params: Set<String>, bindings: MutableMap<String, String>) {
        if (type == null) return
        val ref = list(type)
        val name = string(ref[0])
        val args = list(ref[1])
        val actual = when {
            value == null -> "Void"
            value is Boolean -> "Boolean"
            MiniValues.integral(value) -> "Integer"
            value is Double -> "Float"
            value is String -> "String"
            value is List<*> -> "List"
            value is Map<*, *> -> "Map"
            else -> "Any"
        }
        if (name in params) {
            val prior = bindings.getOrPut(name) { actual }
            if (prior != actual) throw MiniException("Type $name must be $prior")
            return
        }
        val ok = when (name.lowercase()) {
            "any", "object" -> true
            "number" -> MiniValues.number(value)
            "integer", "int" -> MiniValues.integral(value)
            "float" -> value is Double
            "string", "text" -> value is String
            "boolean", "bool" -> value is Boolean
            "void" -> value == null
            "list", "array" -> value is List<*>
            "map", "dictionary" -> value is Map<*, *>
            else -> false
        }
        if (!ok) throw MiniException("Expected $name, got $actual")
        if (value is List<*> && args.size == 1) value.forEach { checkType(args[0], it, params, bindings) }
        if (value is Map<*, *> && args.size == 2) value.forEach { (k, v) ->
            checkType(args[0], k, params, bindings); checkType(args[1], v, params, bindings)
        }
    }
    fun spawn(value: Any?): Any? {
        val deferred = value as? Deferred ?: throw MiniException("spawn requires an async call")
        if (taskCount.incrementAndGet() > limits.maxTasks) {
            taskCount.decrementAndGet(); throw MiniException("Async task limit exceeded")
        }
        val future = executor.submit(Callable {
            try { deferred.action() } finally { taskCount.decrementAndGet() }
        })
        tasks.add(future)
        return Task(future)
    }
    fun await(value: Any?): Any? = when (value) {
        is Deferred -> value.action()
        is Task -> try { value.future.get(limits.maxWaitMillis, TimeUnit.MILLISECONDS) }
            catch (e: Exception) { throw MiniException("Async task failed or timed out", cause = e) }
        else -> throw MiniException("await requires an async operation")
    }
    fun eventQueue(name: String): LinkedBlockingQueue<EventValue> = synchronized(events) {
        events.getOrPut(name) { LinkedBlockingQueue(limits.maxCollectionItems.coerceAtLeast(1)) }
    }
    fun builtin(name: String, args: List<Any?>): Any? = MiniBuiltins.call(this, name, args)
    fun finish() {
        var i = 0
        while (i < tasks.size) {
            try { tasks[i++].get(limits.maxWaitMillis, TimeUnit.MILLISECONDS) }
            catch (e: Exception) { throw MiniException("Async task failed or timed out", cause = e) }
        }
    }
    fun close() { executor.shutdownNow() }

    private class Frame(
        val session: Session, val module: ModuleState, val code: MutableList<Any?>,
        locals: MutableMap<Any?, Any?>?, val depth: Int
    ) {
        val stack = mutableListOf<Any?>()
        val scopes = mutableListOf<MutableMap<Any?, Any?>>().apply { if (locals != null) add(locals) }
        val resources = mutableListOf<MiniResource>()
        val handlers = mutableListOf<Handler>()
        var pc = 0
        fun pop(): Any? {
            if (stack.isEmpty()) throw MiniException("Bytecode stack underflow")
            return stack.removeAt(stack.lastIndex)
        }
        fun take(n: Int): List<Any?> {
            if (n < 0 || n > stack.size) throw MiniException("Bytecode stack underflow")
            val result = stack.subList(stack.size - n, stack.size).toList()
            repeat(n) { stack.removeAt(stack.lastIndex) }
            return result
        }
        fun scope() = scopes.lastOrNull() ?: module.globals
        fun lookup(name: String): Any? {
            for (s in scopes.asReversed()) if (s.containsKey(name)) return s[name]
            if (module.globals.containsKey(name)) return module.globals[name]
            throw MiniException("Undefined variable '$name'")
        }
        fun ref(name: String): FunctionRef = FunctionRef(module,
            module.active[name] ?: throw MiniException("Undefined function '$name'"))
        fun imported(alias: String): ModuleState = module.imports[alias]
            ?: throw MiniException("Unknown module '$alias'")
        fun get(collection: Any?, key: Any?): Any? = when (collection) {
            is Map<*, *> -> if (collection.containsKey(key)) collection[key] else throw MiniException("Missing map key")
            is List<*> -> collection[normalize(index(key), collection.size)]
            is String -> MiniValues.charAt(collection, normalize(index(key), collection.codePointCount(0, collection.length)))
            else -> throw MiniException("Value is not indexable")
        }
        fun normalize(i: Int, size: Int): Int {
            val n = if (i < 0) size + i else i
            if (n !in 0 until size) throw MiniException("Index out of range")
            return n
        }
        fun store(collection: Any?, key: Any?, value: Any?) {
            when (collection) {
                is MutableList<*> -> {
                    val items = list(collection)
                    items[normalize(index(key), items.size)] = value
                }
                is MutableMap<*, *> -> {
                    val items = map(collection)
                    if (!items.containsKey(key) && items.size >= session.limits.maxCollectionItems)
                        throw MiniException("Collection size limit exceeded")
                    items[key] = value
                }
                else -> throw MiniException("Invalid collection assignment")
            }
        }
        fun jump(target: Any?) {
            val next = index(target)
            if (next !in code.indices) throw MiniException("Invalid jump target")
            pc = next
        }
        fun unwind(resourceDepth: Int, scopeDepth: Int) {
            while (resources.size > resourceDepth) resources.removeAt(resources.lastIndex).close()
            while (scopes.size > scopeDepth) scopes.removeAt(scopes.lastIndex)
        }
        fun execute(): Any? {
            try {
                while (pc < code.size) {
                    val ins = list(code[pc++])
                    val op = string(ins[0])
                    val line = if (ins.size >= 3) index(ins[ins.size - 2]) else 1
                    val col = if (ins.size >= 3) index(ins[ins.size - 1]) else 1
                    try {
                        if (!module.ticks || op == "TICK") session.tick()
                        when (op) {
                            "TICK", "NOP", "EXPR_ENTER", "EXPR_EXIT" -> {}
                            "CONST" -> stack.add(ins[1])
                            "LOAD" -> stack.add(lookup(string(ins[1])))
                            "STORE" -> scope()[string(ins[1])] = pop()
                            "STORE_INDEX" -> { val key = pop(); val value = pop(); store(lookup(string(ins[1])), key, value) }
                            "STORE_INDEX_VALUE" -> { val key = pop(); val collection = pop(); store(collection, key, pop()) }
                            "GET" -> { val key = pop(); stack.add(get(pop(), key)) }
                            "LIST" -> {
                                val n = index(ins[1]); collectionLimit(n); stack.add(take(n).toMutableList())
                            }
                            "MAP" -> {
                                val n = index(ins[1]); collectionLimit(n)
                                val entries = take(n * 2); val result = linkedMapOf<Any?, Any?>()
                                for (i in 0 until n) result[entries[i * 2]] = entries[i * 2 + 1]
                                stack.add(result)
                            }
                            "CHECK_COLLECTION" -> collectionLimit(index(ins[1]))
                            "MAP_NEW" -> stack.add(linkedMapOf<Any?, Any?>())
                            "MAP_SET" -> { val value = pop(); val key = pop(); val m = map(pop()); store(m, key, value); stack.add(m) }
                            "UNARY" -> {
                                val value = pop()
                                stack.add(when (ins[1]) {
                                    "NOT" -> !bool(value)
                                    "NEGATE" -> MiniValues.binary("SUBTRACT", 0L, value, session.limits)
                                    else -> throw MiniException("Unknown unary operation")
                                })
                            }
                            "BINARY" -> { val b = pop(); stack.add(MiniValues.binary(string(ins[1]), pop(), b, session.limits)) }
                            "ASSERT_BOOL", "ASSERT_LOGICAL" -> { val value = pop(); bool(value); stack.add(value) }
                            "JUMP" -> jump(ins[1])
                            "JUMP_FALSE", "JUMP_TRUE" -> {
                                val value = bool(pop())
                                if (value == (op == "JUMP_TRUE")) jump(ins[1])
                            }
                            "BRANCH" -> {
                                val value = bool(pop())
                                val kind = string(ins[1])
                                if ((kind == "or" && value) || (kind in listOf("if", "while", "and") && !value)) jump(ins[2])
                            }
                            "DEFINE_FUNCTION" -> module.active[string(ins[1])] = string(ins[2])
                            "PREPARE_USER" -> stack.add(ref(string(ins[1])))
                            "PREPARE_MODULE" -> {
                                val m = imported(string(ins[1])); val name = string(ins[2])
                                stack.add(FunctionRef(m, m.active[name] ?: throw MiniException("Undefined function '$name'")))
                            }
                            "CALL", "CALL_USER", "CALL_PREPARED", "CALL_MODULE", "CALL_MODULE_PREPARED" -> {
                                if (op == "CALL_MODULE") {
                                    val m = imported(string(ins[1])); val name = string(ins[2]); val args = take(index(ins[3]))
                                    stack.add(session.invoke(FunctionRef(m, m.active[name] ?: throw MiniException("Undefined function '$name'")), args, depth + 1))
                                } else {
                                    val name = string(ins[1]); val args = take(index(ins[2]))
                                    val result = when (op) {
                                        "CALL" -> session.builtin(name, args)
                                        "CALL_USER" -> session.invoke(ref(name), args, depth + 1)
                                        else -> session.invoke(pop() as? FunctionRef ?: throw MiniException("Invalid function reference"), args, depth + 1)
                                    }
                                    stack.add(result)
                                }
                            }
                            "AWAIT" -> stack.add(session.await(pop()))
                            "SPAWN" -> stack.add(session.spawn(pop()))
                            "IMPORT" -> {
                                val source = session.host.loadModule(string(ins[1]), module.identity)
                                module.imports[string(ins[2])] = session.module(source)
                            }
                            "TRY_BEGIN" -> handlers.add(Handler(index(ins[1]), string(ins[2]), stack.size, scopes.size, resources.size))
                            "TRY_END" -> if (handlers.isNotEmpty()) handlers.removeAt(handlers.lastIndex) else throw MiniException("Invalid exception stack")
                            "THROW" -> throw MiniException(MiniValues.display(pop()))
                            "WITH_ENTER" -> {
                                val resource = pop() as? MiniResource ?: throw MiniException("Expected a file resource")
                                resources.add(resource); scopes.add(linkedMapOf(string(ins[1]) to resource))
                            }
                            "WITH_EXIT" -> {
                                if (resources.isEmpty() || scopes.isEmpty()) throw MiniException("Invalid resource scope")
                                resources.removeAt(resources.lastIndex).close(); scopes.removeAt(scopes.lastIndex)
                            }
                            "PRINT" -> session.host.output(pop())
                            "POP" -> pop()
                            "RETURN" -> return pop()
                            "HALT" -> return null
                            else -> throw MiniException("Unknown opcode $op")
                        }
                    } catch (e: Exception) {
                        val problem = if (e is MiniException && e.line > 0) e else MiniException(
                            if (e is MiniException) e.detail else e.message ?: "Runtime error", line, col, e)
                        if (handlers.isEmpty()) throw problem
                        val handler = handlers.removeAt(handlers.lastIndex)
                        unwind(handler.resources, handler.scopes)
                        while (stack.size > handler.stack) stack.removeAt(stack.lastIndex)
                        scope()[handler.name] = problem.message
                        jump(handler.target)
                    }
                }
                return null
            } finally { unwind(0, 0) }
        }
        fun collectionLimit(n: Int) {
            if (n < 0 || n > session.limits.maxCollectionItems) throw MiniException("Collection size limit exceeded")
        }
    }
}
