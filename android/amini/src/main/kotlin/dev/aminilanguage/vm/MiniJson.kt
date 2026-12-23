package dev.aminilanguage.vm

import java.math.BigInteger

/** JSON used by portable .amb documents and A Mini's JSON functions. */
object MiniJson {
    fun decode(text: String): Any? = Reader(text).readDocument()

    fun encode(value: Any?): String = buildString { appendValue(value, 0) }

    private fun StringBuilder.appendValue(value: Any?, depth: Int) {
        require(depth <= 256) { "JSON nesting limit exceeded" }
        when (value) {
            null -> append("null")
            is Boolean, is BigInteger, is Long, is Int -> append(value.toString())
            is Double -> { require(value.isFinite()) { "Non-finite number" }; append(value.toString()) }
            is String -> {
                append('"')
                for (c in value) when (c) {
                    '"' -> append("\\\"")
                    '\\' -> append("\\\\")
                    '\n' -> append("\\n")
                    '\r' -> append("\\r")
                    '\t' -> append("\\t")
                    '\b' -> append("\\b")
                    '\u000c' -> append("\\f")
                    else -> if (c < ' ') append("\\u%04x".format(c.code)) else append(c)
                }
                append('"')
            }
            is List<*> -> {
                append('[')
                value.forEachIndexed { i, item -> if (i > 0) append(','); appendValue(item, depth + 1) }
                append(']')
            }
            is Map<*, *> -> {
                append('{')
                value.entries.forEachIndexed { i, entry ->
                    require(entry.key is String) { "JSON map keys must be strings" }
                    if (i > 0) append(',')
                    appendValue(entry.key, depth + 1); append(':'); appendValue(entry.value, depth + 1)
                }
                append('}')
            }
            else -> error("Cannot encode ${value.javaClass.simpleName}")
        }
    }

    private class Reader(val text: String) {
        var pos = 0
        fun space() { while (pos < text.length && text[pos].isWhitespace()) pos++ }
        fun consume(c: Char): Boolean {
            space()
            if (pos < text.length && text[pos] == c) { pos++; return true }
            return false
        }
        fun readDocument(): Any? {
            val result = value(0)
            space()
            require(pos == text.length) { "Unexpected JSON at $pos" }
            return result
        }
        fun value(depth: Int): Any? {
            require(depth <= 256) { "JSON nesting limit exceeded" }
            space()
            require(pos < text.length) { "Unexpected end of JSON" }
            return when (text[pos]) {
                '"' -> string()
                '[' -> {
                    pos++
                    val result = mutableListOf<Any?>()
                    if (!consume(']')) {
                        do { result.add(value(depth + 1)) } while (consume(','))
                        require(consume(']')) { "Expected ] at $pos" }
                    }
                    result
                }
                '{' -> {
                    pos++
                    val result = linkedMapOf<Any?, Any?>()
                    if (!consume('}')) {
                        do {
                            space()
                            val key = string()
                            require(consume(':')) { "Expected : at $pos" }
                            result[key] = value(depth + 1)
                        } while (consume(','))
                        require(consume('}')) { "Expected } at $pos" }
                    }
                    result
                }
                't' -> literal("true", true)
                'f' -> literal("false", false)
                'n' -> literal("null", null)
                else -> number()
            }
        }
        fun literal(word: String, result: Any?): Any? {
            require(text.startsWith(word, pos)) { "Invalid JSON at $pos" }
            pos += word.length
            return result
        }
        fun number(): Number {
            val start = pos
            if (pos < text.length && text[pos] == '-') pos++
            while (pos < text.length && text[pos].isDigit()) pos++
            if (pos < text.length && text[pos] == '.') {
                pos++
                while (pos < text.length && text[pos].isDigit()) pos++
            }
            if (pos < text.length && (text[pos] == 'e' || text[pos] == 'E')) {
                pos++
                if (pos < text.length && (text[pos] == '+' || text[pos] == '-')) pos++
                while (pos < text.length && text[pos].isDigit()) pos++
            }
            require(pos > start) { "Invalid JSON number at $pos" }
            val raw = text.substring(start, pos)
            return if (raw.contains('.') || raw.contains('e', true)) {
                raw.toDouble().also { require(it.isFinite()) }
            } else raw.toLongOrNull() ?: BigInteger(raw)
        }
        fun string(): String {
            require(pos < text.length && text[pos++] == '"') { "Expected JSON string" }
            val result = StringBuilder()
            while (pos < text.length) {
                val c = text[pos++]
                if (c == '"') return result.toString()
                if (c != '\\') { require(c >= ' '); result.append(c); continue }
                require(pos < text.length)
                when (val escaped = text[pos++]) {
                    '"', '\\', '/' -> result.append(escaped)
                    'n' -> result.append('\n')
                    'r' -> result.append('\r')
                    't' -> result.append('\t')
                    'b' -> result.append('\b')
                    'f' -> result.append('\u000c')
                    'u' -> {
                        require(pos + 4 <= text.length)
                        result.append(text.substring(pos, pos + 4).toInt(16).toChar()); pos += 4
                    }
                    else -> error("Invalid JSON escape")
                }
            }
            error("Unterminated JSON string")
        }
    }
}
