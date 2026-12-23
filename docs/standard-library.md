# Standard library

Call built-ins with parentheses. Arguments below are shown in order. Optional
arguments appear in brackets. See the [language reference](language.md) for
values and indexing.

## Text

| Function | Result |
| --- | --- |
| `length(value)` | Number of characters, list items or map entries. |
| `lower(text)`, `upper(text)` | Lowercase or uppercase text. |
| `trim(text)` | Text with surrounding whitespace removed. |
| `split(text, [separator])` | List of parts. Without a separator, splits on whitespace. |
| `join(strings, separator)` | One string joining a list of strings. |
| `replace(text, old, new, [count])` | Replaces occurrences, optionally up to a nonnegative count. |
| `starts_with(text, prefix)`, `ends_with(text, suffix)` | Boolean match. |
| `contains(value, item)` | Tests a substring, list item or map key. |
| `slice(value, start, end)` | A substring or list slice, excluding the end position. |

```mini
set colors to split("red,green,blue", ",")
say join(colors, " | ")
say slice("hello", 1, 4)
say starts_with("A Mini", "A")
```

## Lists and maps

| Function | Result |
| --- | --- |
| `range(stop)`, `range(start, stop, [step])` | List of integers up to the exclusive stop. Step cannot be zero. |
| `append(items, item)` | New list with one additional item. |
| `extend(items, more)` | New list with the second list added. |
| `remove(items, index)` | New list with the indexed item removed. |
| `remove(map, key)` | New map without the key, if present. |
| `sort(items)`, `reverse(items)` | New sorted or reversed list. |
| `unique(items)` | New list with duplicate scalar values removed. |
| `keys(map)`, `values(map)` | Lists of keys or values. |
| `get(map, key, [default])` | Value at a key, or the default (null if omitted). |
| `has_key(map, key)` | Whether the key is present. |
| `merge(left, right)` | New map with entries from both; right wins on duplicate keys. |

Collection helpers return new collections. Assign the result when you want
to keep the change. Indexed assignment updates the existing collection.

```mini
set tasks to ["Read"]
set tasks to append(tasks, "Practice")
set profile to merge({"name": "Ada"}, {"level": 1})
say get(profile, "missing", "unknown")
say range(1, 6, 2)
```

## Conversion and JSON

| Function | Result |
| --- | --- |
| `to_string(value)` | Text representation of a value. |
| `parse_int(text)`, `parse_float(text)` | Number parsed from text. Invalid input raises an error. |
| `json_encode(value)` | Compact JSON text. Object keys must be strings. |
| `json_decode(text)` | A Mini value parsed from JSON. |

```mini
set data to json_decode("{\"count\":2,\"ready\":true}")
say data["count"]
say json_encode(data)
```

## Host services

| Function | Result |
| --- | --- |
| `utc_now()` | Current UTC time as an ISO 8601 string. |
| `env(name, [default])` | Granted environment variable or fallback. |
| `open(path, mode)` | Managed file resource for use with `with`. |
| `read(file)` | Text from an open read resource. |
| `write(file, text)` | Writes text to an open write or append resource. |
| `http_get(url)`, `http_post(url, text)` | HTTP response text when the host permits the request. |

On desktop, file, environment and network access require host capabilities.
See [Embedding](embedding.md). Android uses app-private files and an optional
HTTP callback. Host behavior is described in the [Android guide](../android/README.md).

## Async and GUI

| Function | Purpose |
| --- | --- |
| `sleep(seconds)` | Await a delay in an async function. |
| `emit(name, payload)` | Send a JSON-compatible event payload. |
| `receive(name)` | Await the next payload for a named event. |
| `gui_window(title, width, height)` | Create a window and return its handle. |
| `gui_widget(window, spec)` | Create or update a widget. |
| `gui_text(window, id)` | Read a widget's text. |
| `gui_action(window, action, options)` | Perform a widget or window operation. |
| `gui_render(window, commands)` | Draw on the window's canvas. |
| `gui_next_event(window)` | Wait for a GUI event. |
| `gui_close(window)` | Close a window. |

See [Desktop GUI](desktop-gui.md) for widget specifications and events.
These functions depend on host services and may differ by platform.
