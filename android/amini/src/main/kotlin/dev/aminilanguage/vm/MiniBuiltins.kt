package dev.aminilanguage.vm

import java.math.BigInteger
import java.util.concurrent.TimeUnit

internal object MiniBuiltins {
    fun call(session: Session, name: String, args: List<Any?>): Any? {
        fun arity(min: Int, max: Int = min) {
            if (args.size !in min..max) throw MiniException("$name expects $min..$max arguments")
        }
        fun text(i: Int) = string(args[i])
        fun items(i: Int) = list(args[i])
        fun mapping(i: Int) = map(args[i])
        fun checked(value: List<Any?>): MutableList<Any?> {
            if (value.size > session.limits.maxCollectionItems) throw MiniException("Collection size limit exceeded")
            return value.toMutableList()
        }
        fun checkedText(value: String): String {
            if (value.length > session.limits.maxStringChars) throw MiniException("String size limit exceeded")
            return value
        }
        return when (name) {
            "length" -> {
                arity(1)
                when (val v = args[0]) {
                    is String -> MiniValues.chars(v).size.toLong()
                    is List<*> -> v.size.toLong()
                    is Map<*, *> -> v.size.toLong()
                    else -> throw MiniException("length expects a string, list or map")
                }
            }
            "length" -> {
                arity(1)
                when (val v = args[0]) {
                    is String -> v.codePointCount(0, v.length).toLong()
                    is List<*> -> v.size.toLong()
                    is Map<*, *> -> v.size.toLong()
                    else -> throw MiniException("length expects a string, list or map")
                }
            }
            "slice" -> {
                arity(3)
                val value = args[0]
                when (val seq = value) {
                    is String -> {
                        val size = seq.codePointCount(0, seq.length)
                        fun bound(i: Int): Int {
                            val n = MiniValues.integer(args[i])
                            if (n < BigInteger.valueOf(-size.toLong())) return 0
                            if (n > BigInteger.valueOf(size.toLong())) return size
                            val x = n.toInt()
                            return if (x < 0) size + x else x
                        }
                        // Convert code-point indices to char indices for substring.
                        fun charIndex(cpIndex: Int): Int {
                            var i = 0
                            var cp = 0
                            while (i < seq.length && cp < cpIndex) {
                                i += Character.charCount(seq, i)
                                cp++
                            }
                            return i
                        }
                        val start = charIndex(bound(1)); val end = charIndex(maxOf(start, bound(2)))
                        checkedText(seq.substring(start, end))
                    }
                    is List<*> -> {
                        val size = seq.size
                        fun bound(i: Int): Int {
                            val n = MiniValues.integer(args[i])
                            if (n < BigInteger.valueOf(-size.toLong())) return 0
                            if (n > BigInteger.valueOf(size.toLong())) return size
                            val x = n.toInt()
                            return if (x < 0) size + x else x
                        }
                        val start = bound(1); val end = maxOf(start, bound(2))
                        checked(seq.subList(start, end))
                    }
                    else -> throw MiniException("slice expects a string or list")
                }
            }
            "lower", "upper", "trim" -> {
                arity(1)
                checkedText(when (name) { "lower" -> text(0).lowercase(); "upper" -> text(0).uppercase(); else -> text(0).trim() })
            }
            "split" -> {
                arity(1, 2)
                val value = text(0)
                val parts = if (args.size == 1) {
                    if (value.isBlank()) emptyList() else value.trim().split(Regex("\\s+"))
                } else {
                    val sep = text(1)
                    if (sep.isEmpty()) throw MiniException("Empty separator")
                    value.split(sep)
                }
                checked(parts)
            }
            "join" -> {
                arity(2)
                checkedText(items(0).joinToString(text(1)) { string(it) })
            }
            "replace" -> {
                arity(3, 4)
                val text = text(0)
                val old = text(1)
                val new = text(2)
                val count = if (args.size == 4) {
                    val c = MiniValues.integer(args[3]).toInt()
                    if (c < 0) throw MiniException("replace count must be nonnegative")
                    c
                } else -1
                checkedText(text.replace(old, new, count))
            }
            "starts_with" -> { arity(2); text(0).startsWith(text(1)) }
            "ends_with" -> { arity(2); text(0).endsWith(text(1)) }
            "contains" -> {
                arity(2)
                when (val value = args[0]) {
                    is String -> value.contains(string(args[1]))
                    is List<*> -> value.any { MiniValues.equal(it, args[1]) }
                    is Map<*, *> -> value.containsKey(args[1])
                    else -> throw MiniException("contains expects a string, list or map")
                }
            }
            "get" -> { arity(2, 3); val m = mapping(0); if (m.containsKey(args[1])) m[args[1]] else args.getOrNull(2) }
            "has_key" -> { arity(2); mapping(0).containsKey(args[1]) }
            "merge" -> {
                arity(2)
                val result = LinkedHashMap(mapping(0)); result.putAll(mapping(1))
                if (result.size > session.limits.maxCollectionItems) throw MiniException("Collection size limit exceeded")
                result
            }
            "keys" -> { arity(1); checked(mapping(0).keys.toList()) }
            "values" -> { arity(1); checked(mapping(0).values.toList()) }
            "append" -> { arity(2); checked(items(0) + args[1]) }
            "extend" -> { arity(2); checked(items(0) + items(1)) }
            "remove" -> {
                arity(2)
                if (args[0] is Map<*, *>) LinkedHashMap(mapping(0)).apply { remove(args[1]) }
                else {
                    val result = items(0).toMutableList()
                    var i = index(args[1]); if (i < 0) i += result.size
                    if (i !in result.indices) throw MiniException("remove index out of range")
                    result.removeAt(i); checked(result)
                }
            }
            "reverse" -> { arity(1); checked(items(0).reversed()) }
            "unique" -> {
                arity(1)
                val result = mutableListOf<Any?>()
                for (v in items(0)) {
                    if (v is List<*> || v is Map<*, *>) throw MiniException("unique expects scalar values")
                    if (result.none { MiniValues.equal(it, v) }) result.add(v)
                }
                checked(result)
            }
            "sort" -> {
                arity(1)
                val result = items(0).toMutableList()
                if (result.all { it is String }) result.sortWith { a, b -> string(a).compareTo(string(b)) }
                else if (result.all { MiniValues.number(it) }) result.sortWith { a, b -> (a as Number).toDouble().compareTo((b as Number).toDouble()) }
                else throw MiniException("sort expects comparable numbers or strings")
                checked(result)
            }
            "range" -> {
                arity(1, 3)
                val values = args.map { MiniValues.integer(it) }
                var start = if (values.size == 1) BigInteger.ZERO else values[0]
                val stop = if (values.size == 1) values[0] else values[1]
                val step = if (values.size == 3) values[2] else BigInteger.ONE
                if (step == BigInteger.ZERO) throw MiniException("range step cannot be zero")
                val result = mutableListOf<Any?>()
                while (if (step.signum() > 0) start < stop else start > stop) {
                    if (result.size >= session.limits.maxCollectionItems) throw MiniException("Collection size limit exceeded")
                    result.add(MiniValues.compact(start)); start += step
                }
                result
            }
            "to_string" -> { arity(1); checkedText(MiniValues.display(args[0])) }
            "parse_int" -> {
                arity(1)
                val value = try { BigInteger(text(0).trim()) } catch (e: NumberFormatException) { throw MiniException("Invalid integer") }
                if (value.bitLength() > session.limits.maxIntegerBits) throw MiniException("Integer size limit exceeded")
                MiniValues.compact(value)
            }
            "parse_float" -> {
                arity(1)
                val value = text(0).trim().toDoubleOrNull() ?: throw MiniException("Invalid float")
                if (!value.isFinite()) throw MiniException("Non-finite number")
                value
            }
            "json_encode" -> { arity(1); checkedText(MiniJson.encode(args[0])) }
            "json_decode" -> { arity(1); MiniJson.decode(text(0)) }
            "utc_now" -> { arity(0); session.host.utcNow() }
            "env" -> { arity(1, 2); session.host.environment(text(0), if (args.size == 2) text(1) else "") }
            "open" -> { arity(2); session.host.open(text(0), text(1)) }
            "read" -> { arity(1); (args[0] as? MiniResource ?: throw MiniException("Expected a file")).read() }
            "write" -> { arity(2); (args[0] as? MiniResource ?: throw MiniException("Expected a file")).write(text(1)); null }
            "http_get" -> { arity(1); session.host.http(text(0), "GET", null) }
            "http_post" -> { arity(2); session.host.http(text(0), "POST", text(1)) }
            "sleep" -> {
                arity(1)
                val seconds = (args[0] as? Number)?.toDouble() ?: throw MiniException("Expected seconds")
                val millis = (seconds * 1000).toLong()
                if (seconds < 0 || !seconds.isFinite() || millis > session.limits.maxWaitMillis) throw MiniException("Invalid sleep duration")
                Deferred { Thread.sleep(millis); null }
            }
            "emit" -> {
                arity(2)
                if (!session.eventQueue(text(0)).offer(EventValue(args[1]))) throw MiniException("Event queue is full")
                null
            }
            "receive" -> {
                arity(1)
                val queue = session.eventQueue(text(0))
                Deferred { (queue.poll(session.limits.maxWaitMillis, TimeUnit.MILLISECONDS)
                    ?: throw MiniException("Event wait timed out")).value }
            }
            "gui_window" -> { arity(3); session.host.guiWindow(text(0), index(args[1]), index(args[2])) }
            "gui_widget" -> { arity(2); session.host.guiWidget(MiniValues.integer(args[0]).toLong(), mapping(1)); null }
            "gui_text" -> { arity(2); session.host.guiText(MiniValues.integer(args[0]).toLong(), index(args[1])) }
            "gui_action" -> { arity(3); session.host.guiAction(MiniValues.integer(args[0]).toLong(), text(1), mapping(2)) }
            "gui_render" -> { arity(2); session.host.guiRender(MiniValues.integer(args[0]).toLong(), items(1)); null }
            "gui_next_event" -> { arity(1); session.host.guiNextEvent(MiniValues.integer(args[0]).toLong()) }
            "gui_close" -> { arity(1); session.host.guiClose(MiniValues.integer(args[0]).toLong()); null }
            else -> throw MiniException("Unknown built-in '$name'")
        }
    }
}
