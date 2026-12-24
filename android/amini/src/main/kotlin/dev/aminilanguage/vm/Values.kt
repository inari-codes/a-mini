package dev.aminilanguage.vm

import java.math.BigInteger

internal object MiniValues {
    fun integer(value: Any?): BigInteger = when (value) {
        is BigInteger -> value
        is Long -> BigInteger.valueOf(value)
        is Int -> BigInteger.valueOf(value.toLong())
        else -> throw MiniException("Expected an integer")
    }
    fun integral(value: Any?) = value is BigInteger || value is Long || value is Int
    fun number(value: Any?) = integral(value) || value is Double
    fun compact(value: BigInteger): Any = if (value.bitLength() < 63) value.toLong() else value
    fun display(value: Any?, nested: Boolean = false, seen: MutableSet<Any> = java.util.Collections.newSetFromMap(java.util.IdentityHashMap())): String {
        return when (value) {
            null -> "None"
            true -> "True"
            false -> "False"
            is String -> if (nested) "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'" else value
            is List<*> -> {
                if (!seen.add(value)) return "[...]"
                val result = value.joinToString(", ", "[", "]") { display(it, true, seen) }
                seen.remove(value); result
            }
            is Map<*, *> -> {
                if (!seen.add(value)) return "{...}"
                val result = value.entries.joinToString(", ", "{", "}") {
                    display(it.key, true, seen) + ": " + display(it.value, true, seen)
                }
                seen.remove(value); result
            }
            else -> value.toString()
        }
    }
    fun chars(text: String): List<String> {
        val result = ArrayList<String>()
        var i = 0
        while (i < text.length) {
            val cp = Character.codePointAt(text, i)
            result.add(String(Character.toChars(cp)))
            i += Character.charCount(cp)
        }
        return result
    }
    fun charAt(text: String, index: Int): String {
        var i = 0
        var cpIndex = 0
        while (i < text.length) {
            val cp = Character.codePointAt(text, i)
            if (cpIndex == index) return String(Character.toChars(cp))
            i += Character.charCount(cp)
            cpIndex++
        }
        throw MiniException("Index out of range")
    }
    fun equal(a: Any?, b: Any?): Boolean {
        if (number(a) && number(b)) {
            return if (integral(a) && integral(b)) integer(a) == integer(b)
            else (a as Number).toDouble() == (b as Number).toDouble()
        }
        return a == b
    }
    fun binary(op: String, a: Any?, b: Any?, limits: MiniLimits): Any? {
        fun checked(n: BigInteger): Any {
            if (n.bitLength() > limits.maxIntegerBits) throw MiniException("Integer size limit exceeded")
            return compact(n)
        }
        if (op == "EQUAL") return equal(a, b)
        if (op == "NOT_EQUAL") return !equal(a, b)
        if (op in listOf("LESS", "LESS_EQUAL", "GREATER", "GREATER_EQUAL")) {
            val cmp = when {
                a is String && b is String -> a.compareTo(b)
                integral(a) && integral(b) -> integer(a).compareTo(integer(b))
                a is Double && b is Double -> a.compareTo(b)
                else -> throw MiniException("Comparison requires two numbers or two strings of the same type")
            }
            return when (op) {
                "LESS" -> cmp < 0
                "LESS_EQUAL" -> cmp <= 0
                "GREATER" -> cmp > 0
                else -> cmp >= 0
            }
        }
        if (op == "ADD" && a is String && b is String) {
            if (a.length.toLong() + b.length > limits.maxStringChars) throw MiniException("String size limit exceeded")
            return a + b
        }
        if (!number(a) || !number(b)) throw MiniException("Arithmetic requires numbers")
        if (op != "DIVIDE" && integral(a) && integral(b)) {
            val x = integer(a); val y = integer(b)
            return checked(when (op) {
                "ADD" -> x + y
                "SUBTRACT" -> x - y
                "MULTIPLY" -> x * y
                else -> throw MiniException("Unknown operation $op")
            })
        }
        val x = (a as Number).toDouble(); val y = (b as Number).toDouble()
        val result = when (op) {
            "ADD" -> x + y
            "SUBTRACT" -> x - y
            "MULTIPLY" -> x * y
            "DIVIDE" -> { if (y == 0.0) throw MiniException("Division by zero"); x / y }
            else -> throw MiniException("Unknown operation $op")
        }
        if (!result.isFinite()) throw MiniException("Non-finite number")
        return result
    }
}
