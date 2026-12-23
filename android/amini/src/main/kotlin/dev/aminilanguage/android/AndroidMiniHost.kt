package dev.aminilanguage.android

import android.app.Activity
import android.app.AlertDialog
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.widget.*
import dev.aminilanguage.vm.*
import java.io.File
import java.util.concurrent.Callable
import java.util.concurrent.FutureTask
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicLong

/**
 * Android host for MiniVm. Run the VM on a worker thread when using GUI events.
 * Asset names are relative to assetPrefix, and imports of .mini resolve to .amb.
 */
class AndroidMiniHost(
    private val activity: Activity,
    private val assetPrefix: String = "amini",
    private val onOutput: (Any?) -> Unit = { println(it) },
    private val httpHandler: ((String, String, String?) -> String)? = null
) : MiniHost {
    private data class Widget(val view: View, val children: ViewGroup? = null)
    private data class Window(
        val root: LinearLayout,
        val widgets: MutableMap<Int, Widget> = mutableMapOf(),
        val timers: MutableMap<Int, Runnable> = mutableMapOf(),
        val events: LinkedBlockingQueue<Map<String, Any?>> = LinkedBlockingQueue()
    )
    private val windows = mutableMapOf<Long, Window>()
    private val ids = AtomicLong(1)

    private fun <T> ui(action: () -> T): T {
        if (Looper.myLooper() == Looper.getMainLooper()) return action()
        val task = FutureTask(Callable { action() })
        activity.runOnUiThread(task)
        return task.get()
    }
    private fun window(id: Long) = windows[id] ?: throw MiniException("Unknown window")
    private fun dp(value: Int) = (value * activity.resources.displayMetrics.density + .5f).toInt()
    private fun asset(path: String) = File(assetPrefix, path).normalize().path.replace('\\', '/')
    private fun number(value: Any?) = (value as? Number)?.toInt() ?: 0
    private fun string(value: Any?) = value as? String ?: ""
    override fun output(value: Any?) = onOutput(value)
    /** Run a build-time compiled asset. Call from a worker thread for GUI programs. */
    fun runAsset(path: String, limits: MiniLimits = MiniLimits()): Any? {
        val bytecode = activity.assets.open(asset(path)).bufferedReader().use { it.readText() }
        return MiniVm(this, limits).run(bytecode, path)
    }
    override fun http(url: String, method: String, body: String?): String =
        httpHandler?.invoke(url, method, body) ?: super.http(url, method, body)

    override fun loadModule(path: String, from: String): MiniModule {
        val name = if (path.endsWith(".mini")) path.removeSuffix(".mini") + ".amb" else path
        val relative = File(File(from).parent ?: "", name).normalize().path.replace('\\', '/')
        return MiniModule(relative, activity.assets.open(asset(relative)).bufferedReader().use { it.readText() })
    }

    override fun open(path: String, mode: String): MiniResource {
        require(mode in listOf("r", "w", "a")) { "Unknown file mode" }
        val file = File(activity.filesDir, path).canonicalFile
        require(file.path.startsWith(activity.filesDir.canonicalPath + File.separator)) { "File must be in app storage" }
        return object : MiniResource {
            private var writer: java.io.OutputStreamWriter? = null
            private var reader: java.io.Reader? = null
            init {
                if (mode == "r") reader = file.reader(Charsets.UTF_8)
                else {
                    file.parentFile?.mkdirs()
                    writer = java.io.FileOutputStream(file, mode == "a").writer(Charsets.UTF_8)
                }
            }
            override fun read() = reader?.readText() ?: throw MiniException("File is not open for reading")
            override fun write(text: String) {
                val target = writer ?: throw MiniException("File is not open for writing")
                target.write(text); target.flush()
            }
            override fun close() { reader?.close(); writer?.close(); reader = null; writer = null }
        }
    }

    override fun guiWindow(title: String, width: Int, height: Int): Long = ui {
        val root = LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(12), dp(12), dp(12))
        }
        val id = ids.getAndIncrement()
        windows[id] = Window(root)
        activity.title = title
        activity.setContentView(root)
        id
    }

    override fun guiWidget(window: Long, spec: Map<*, *>) = ui {
        val state = window(window)
        val id = number(spec["id"])
        val kind = string(spec["kind"])
        val text = string(spec["text"])
        val existing = state.widgets[id]?.view
        if (existing != null) {
            when (existing) {
                is CheckBox -> { existing.text = text; existing.isChecked = spec["checked"] == true }
                is EditText -> existing.setText(text)
                is TextView -> existing.text = text
            }
        } else {
            fun event(value: Any? = null, checked: Boolean? = null) {
                val data = mutableMapOf<String, Any?>("type" to "widget", "id" to id.toLong())
                if (value != null) data["value"] = value
                if (checked != null) data["checked"] = checked
                state.events.offer(data)
            }
            val view: View = when (kind) {
                "label" -> TextView(activity).apply { this.text = text; textSize = 16f }
                "button" -> Button(activity).apply { this.text = text; setOnClickListener { event() } }
                "checkbox" -> CheckBox(activity).apply {
                    this.text = text; isChecked = spec["checked"] == true
                    setOnCheckedChangeListener { _, checked -> event(checked = checked) }
                }
                "input", "text", "spinbox" -> EditText(activity).apply {
                    setText(text)
                    if (kind != "text") {
                        setSingleLine(true)
                        if (kind == "spinbox") inputType = android.text.InputType.TYPE_CLASS_NUMBER or android.text.InputType.TYPE_NUMBER_FLAG_SIGNED
                        setOnEditorActionListener { _, _, e ->
                            if (e == null || e.keyCode == KeyEvent.KEYCODE_ENTER) { event(this.text.toString()); true } else false
                        }
                    } else { minLines = 4 }
                }
                "frame", "labelframe" -> LinearLayout(activity).apply {
                    orientation = LinearLayout.VERTICAL
                    if (kind == "labelframe") { addView(TextView(activity).apply { this.text = text }) }
                }
                "notebook" -> MiniTabs(activity)
                "combobox" -> Spinner(activity).apply {
                    val items = (spec["items"] as? List<*>)?.map { string(it) } ?: emptyList()
                    adapter = ArrayAdapter(activity, android.R.layout.simple_spinner_dropdown_item, items)
                    val selection = items.indexOf(text)
                    if (selection >= 0) setSelection(selection)
                    onItemSelectedListener = object : android.widget.AdapterView.OnItemSelectedListener {
                        override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, position: Int, itemId: Long) { event(items.getOrNull(position)) }
                        override fun onNothingSelected(parent: android.widget.AdapterView<*>?) {}
                    }
                }
                "scale" -> SeekBar(activity).apply {
                    max = number(spec["max"]).takeIf { it > 0 } ?: 100
                    progress = text.toDoubleOrNull()?.toInt() ?: 0
                    setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                        override fun onProgressChanged(bar: SeekBar?, progress: Int, fromUser: Boolean) { if (fromUser) event(progress.toDouble()) }
                        override fun onStartTrackingTouch(bar: SeekBar?) {}
                        override fun onStopTrackingTouch(bar: SeekBar?) {}
                    })
                }
                "progress" -> ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal).apply {
                    max = number(spec["max"]).takeIf { it > 0 } ?: 100
                    progress = text.toDoubleOrNull()?.toInt() ?: 0
                }
                "listbox", "tree" -> MiniRows(activity) { event(listOf(it.toLong())) }.apply {
                    setItems(spec["items"] as? List<*> ?: emptyList<Any?>())
                }
                "menu" -> Button(activity).apply {
                    this.text = text
                    setOnClickListener {
                        val popup = PopupMenu(activity, this)
                        (spec["items"] as? List<*>)?.forEachIndexed { i, item -> popup.menu.add(0, i, i, string(item)) }
                        popup.setOnMenuItemClickListener { item -> event(item.title.toString()); true }
                        popup.show()
                    }
                }
                "separator" -> View(activity).apply { setBackgroundColor(Color.LTGRAY) }
                "scrollbar" -> {
                    val target = state.widgets[number(spec["target"])]?.view
                    require(target is ScrollView) { "Scrollbar target must be a list or tree" }
                    target.isVerticalScrollBarEnabled = true
                    target.isScrollbarFadingEnabled = false
                    View(activity).apply { visibility = View.GONE }
                }
                "canvas" -> MiniCanvas(activity, dp(number(spec["width"]).takeIf { it > 0 } ?: 300),
                    dp(number(spec["height"]).takeIf { it > 0 } ?: 200)) { x, y ->
                    event(mapOf("x" to x.toLong(), "y" to y.toLong()))
                }
                else -> throw MiniException("Unsupported Android widget: $kind")
            }
            val parent = (spec["parent"] as? Number)?.toInt()?.let { state.widgets[it]?.children } ?: state.root
            val params = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            params.setMargins(0, dp(3), 0, dp(3))
            if (parent is MiniTabs) parent.addPage(view, string(spec["title"]).ifEmpty { text.ifEmpty { "Tab" } })
            else parent.addView(view, params)
            state.widgets[id] = Widget(view, view as? ViewGroup)
        }
        Unit
    }

    private class MiniTabs(context: android.content.Context) : LinearLayout(context) {
        private val tabs = LinearLayout(context)
        private val pages = FrameLayout(context)
        var selected = -1
            private set
        init {
            orientation = VERTICAL
            addView(tabs)
            addView(pages)
        }
        fun addPage(page: View, title: String) {
            val index = pages.childCount
            pages.addView(page)
            tabs.addView(Button(context).apply { text = title; setOnClickListener { select(index) } })
            select(if (selected < 0) 0 else selected)
        }
        fun select(index: Int) {
            require(index in 0 until pages.childCount) { "Invalid tab index" }
            selected = index
            for (i in 0 until pages.childCount) pages.getChildAt(i).visibility = if (i == index) View.VISIBLE else View.GONE
        }
    }

    private class MiniRows(context: android.content.Context, val onSelect: (Int) -> Unit) : ScrollView(context) {
        private val column = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        var selected = -1
        init { addView(column) }
        fun setItems(items: List<*>) {
            column.removeAllViews()
            selected = -1
            items.forEachIndexed { index, item ->
                column.addView(Button(context).apply {
                    text = if (item is List<*>) item.joinToString("  ") else item.toString()
                    setOnClickListener { selected = index; onSelect(index) }
                })
            }
        }
    }

    private class MiniCanvas(context: android.content.Context, val desiredWidth: Int, val desiredHeight: Int,
                             val click: (Int, Int) -> Unit) : View(context) {
        private var lastX = 0
        private var lastY = 0
        var commands: List<*> = emptyList<Any?>()
        override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
            setMeasuredDimension(resolveSize(desiredWidth, widthMeasureSpec), resolveSize(desiredHeight, heightMeasureSpec))
        }
        override fun onTouchEvent(event: android.view.MotionEvent): Boolean {
            lastX = event.x.toInt(); lastY = event.y.toInt()
            if (event.action == android.view.MotionEvent.ACTION_UP) click(lastX, lastY)
            return true
        }
        override fun onDraw(canvas: Canvas) {
            val paint = Paint(Paint.ANTI_ALIAS_FLAG)
            for (entry in commands) {
                val cmd = entry as? Map<*, *> ?: continue
                paint.color = (0xff000000L or ((cmd["color"] as? Number)?.toLong() ?: 0)).toInt()
                val x = (cmd["x"] as? Number)?.toFloat() ?: 0f
                val y = (cmd["y"] as? Number)?.toFloat() ?: 0f
                val w = (cmd["width"] as? Number)?.toFloat() ?: 0f
                val h = (cmd["height"] as? Number)?.toFloat() ?: 0f
                when (cmd["op"]) {
                    "clear" -> canvas.drawColor(paint.color)
                    "rect" -> canvas.drawRect(x, y, x + w, y + h, paint)
                    "round_rect" -> {
                        val r = (cmd["radius"] as? Number)?.toFloat() ?: 8f
                        canvas.drawRoundRect(x, y, x + w, y + h, r, r, paint)
                    }
                    "text" -> {
                        paint.textSize = (cmd["font_size"] as? Number)?.toFloat() ?: 16f
                        paint.typeface = if (cmd["bold"] == true) android.graphics.Typeface.DEFAULT_BOLD else android.graphics.Typeface.DEFAULT
                        canvas.drawText(cmd["text"] as? String ?: "", x, y + paint.textSize, paint)
                    }
                }
            }
        }
    }

    override fun guiText(window: Long, id: Int): String = ui {
        (window(window).widgets[id]?.view as? TextView)?.text?.toString() ?: ""
    }
    override fun guiNextEvent(window: Long): Map<*, *> {
        check(Looper.myLooper() != Looper.getMainLooper()) { "Run the VM on a worker thread" }
        val queue = ui { window(window).events }
        return queue.take()
    }
    fun requestClose(window: Long) = ui { window(window).events.offer(mapOf("type" to "close")); Unit }
    /** Forward the Activity's back action to running A Mini windows. */
    fun requestCloseAll() = ui {
        windows.values.forEach { it.events.offer(mapOf("type" to "close")) }
    }
    override fun guiClose(window: Long) = ui {
        windows.remove(window)?.let { state ->
            state.timers.values.forEach { state.root.removeCallbacks(it) }
            (state.root.parent as? ViewGroup)?.removeView(state.root)
        }
        Unit
    }
    override fun guiRender(window: Long, commands: List<*>) {
        guiWidget(window, mapOf("id" to -1, "kind" to "canvas", "text" to ""))
        ui {
            val canvas = window(window).widgets[-1]?.view as? MiniCanvas ?: return@ui
            canvas.commands = commands; canvas.invalidate()
        }
    }
    override fun guiAction(window: Long, action: String, options: Map<*, *>): Any? {
        if (action == "dialog") {
            val result = LinkedBlockingQueue<Any>()
            ui {
                val dialog = AlertDialog.Builder(activity)
                    .setTitle(string(options["title"]))
                    .setMessage(string(options["message"]))
                if (options["kind"] == "confirm") {
                    dialog.setPositiveButton("Yes") { _, _ -> result.offer(true) }
                    dialog.setNegativeButton("No") { _, _ -> result.offer(false) }
                    dialog.setOnCancelListener { result.offer(false) }
                } else {
                    dialog.setPositiveButton("OK") { _, _ -> result.offer(true) }
                    dialog.setOnCancelListener { result.offer(false) }
                }
                dialog.show()
            }
            return if (Looper.myLooper() == Looper.getMainLooper()) null else result.take()
        }
        return ui {
            val state = window(window)
            val id = number(options["id"])
            val view = state.widgets[id]?.view
            when (action) {
                "theme" -> listOf("system")
                "geometry", "grid" -> null
                "title" -> { activity.title = string(options["text"]); null }
                "focus" -> { view?.requestFocus(); null }
                "enabled" -> { view?.isEnabled = options["value"] == true; null }
                "get" -> when (view) {
                    is CheckBox -> view.isChecked
                    is TextView -> view.text.toString()
                    is SeekBar -> view.progress.toLong()
                    is MiniRows -> if (view.selected < 0) emptyList<Long>() else listOf(view.selected.toLong())
                    is MiniTabs -> view.selected.toLong()
                    else -> null
                }
                "items" -> {
                    (view as? MiniRows)?.setItems(options["items"] as? List<*> ?: emptyList<Any?>())
                    if (view is Spinner) {
                        val items = (options["items"] as? List<*>)?.map { string(it) } ?: emptyList()
                        view.adapter = ArrayAdapter(activity, android.R.layout.simple_spinner_dropdown_item, items)
                    }
                    null
                }
                "select" -> {
                    val selection = options["value"]
                    val selected = if (selection is List<*>) number(selection.firstOrNull()) else number(selection)
                    when (view) {
                        is MiniTabs -> view.select(selected)
                        is MiniRows -> view.selected = selected
                    }
                    null
                }
                "destroy" -> {
                    view?.let { (it.parent as? ViewGroup)?.removeView(it) }
                    state.widgets.remove(id)
                    null
                }
                "value" -> {
                    when (view) {
                        is CheckBox -> view.isChecked = options["value"] == true
                        is TextView -> view.text = string(options["value"])
                        is SeekBar -> view.progress = number(options["value"])
                    }
                    null
                }
                "draw" -> { (view as? MiniCanvas)?.let { it.commands = options["commands"] as? List<*> ?: emptyList<Any?>(); it.invalidate() }; null }
                "after" -> {
                    state.timers.remove(id)?.let { state.root.removeCallbacks(it) }
                    val timer = Runnable {
                        state.timers.remove(id)
                        state.events.offer(mapOf("type" to "timer", "id" to id.toLong()))
                    }
                    state.timers[id] = timer
                    state.root.postDelayed(timer, (options["milliseconds"] as? Number)?.toLong() ?: 0L)
                    null
                }
                "cancel" -> { state.timers.remove(id)?.let { state.root.removeCallbacks(it) }; null }
                else -> throw MiniException("Unsupported Android GUI action: $action")
            }
        }
    }
}
