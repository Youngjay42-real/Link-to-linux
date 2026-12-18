package com.example.linktolinux

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Path
import android.os.Build
import android.os.Bundle
import android.util.DisplayMetrics
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONObject

/**
 * Opt-in accessibility service that lets the paired desktop tap, scroll, and
 * enter text in the phone window. Nothing runs unless the user enables this
 * service in Android settings *and* turns on desktop control in the app.
 * No screen content leaves the phone; only the gestures requested by the
 * paired desktop are performed.
 */
class PhoneControlService : AccessibilityService() {

    private var eventsThisSecond = 0
    private var secondWindowStart = 0L

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) = Unit

    override fun onInterrupt() = Unit

    override fun onUnbind(intent: Intent?): Boolean {
        if (instance === this) instance = null
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    /** Applies one desktop input event. Returns an error message or null. */
    private fun inject(event: JSONObject): String? {
        if (!rateLimitOk()) return "Too many input events; ignoring some."
        return when (event.optString("kind")) {
            "input.tap" -> injectTap(event)
            "input.swipe" -> injectSwipe(event)
            "input.scroll" -> injectScroll(event)
            "input.text" -> injectText(event.optString("text"))
            "input.backspace" -> injectBackspace()
            "input.key" -> injectKey(event.optString("key"))
            else -> "Unsupported input event."
        }
    }

    private fun rateLimitOk(): Boolean {
        val now = System.currentTimeMillis()
        if (now - secondWindowStart > 1000) {
            secondWindowStart = now
            eventsThisSecond = 0
        }
        eventsThisSecond += 1
        return eventsThisSecond <= 120
    }

    private fun realDisplaySize(): Pair<Int, Int> {
        val metrics = DisplayMetrics()
        if (Build.VERSION.SDK_INT >= 30) {
            val windowMetrics = getSystemService(WindowManager::class.java).maximumWindowMetrics
            metrics.widthPixels = windowMetrics.bounds.width()
            metrics.heightPixels = windowMetrics.bounds.height()
        } else {
            @Suppress("DEPRECATION")
            (getSystemService(WINDOW_SERVICE) as WindowManager).defaultDisplay.getRealMetrics(metrics)
        }
        val width = maxOf(1, metrics.widthPixels)
        val height = maxOf(1, metrics.heightPixels)
        return width to height
    }

    private fun gesture(durationMs: Long, build: (Path) -> Unit): String? {
        if (durationMs < 1 || durationMs > 5_000) return "Invalid gesture duration."
        val path = Path()
        build(path)
        val stroke = GestureDescription.StrokeDescription(path, 0, durationMs)
        val description = GestureDescription.Builder().addStroke(stroke).build()
        val dispatched = runCatching { dispatchGesture(description, null, null) }.getOrDefault(false)
        return if (dispatched) null else "Android did not accept the gesture."
    }

    private fun screenPoint(event: JSONObject, xKey: String, yKey: String): Pair<Float, Float>? {
        if (!event.has(xKey) || !event.has(yKey)) return null
        val nx = event.optDouble(xKey, Double.NaN)
        val ny = event.optDouble(yKey, Double.NaN)
        if (nx.isNaN() || ny.isNaN() || nx < 0.0 || nx > 1.0 || ny < 0.0 || ny > 1.0) return null
        val (width, height) = realDisplaySize()
        return (nx.toFloat() * width) to (ny.toFloat() * height)
    }

    private fun injectTap(event: JSONObject): String? {
        val point = screenPoint(event, "x", "y") ?: return "Invalid tap position."
        val duration = event.optLong("duration", 60L).coerceIn(1L, 2_000L)
        return gesture(duration) { path ->
            path.moveTo(point.first, point.second)
            path.lineTo(point.first + 0.5f, point.second + 0.5f)
        }
    }

    private fun injectSwipe(event: JSONObject): String? {
        val start = screenPoint(event, "x1", "y1") ?: return "Invalid swipe start."
        val end = screenPoint(event, "x2", "y2") ?: return "Invalid swipe end."
        val duration = event.optLong("duration", 220L).coerceIn(80L, 2_000L)
        return gesture(duration) { path ->
            path.moveTo(start.first, start.second)
            path.lineTo(end.first, end.second)
        }
    }

    private fun injectScroll(event: JSONObject): String? {
        val point = screenPoint(event, "x", "y") ?: return "Invalid scroll position."
        val dx = event.optDouble("dx", 0.0).coerceIn(-20.0, 20.0)
        val dy = event.optDouble("dy", 0.0).coerceIn(-20.0, 20.0)
        if (dx == 0.0 && dy == 0.0) return null
        val (width, height) = realDisplaySize()
        val span = 0.22f
        val startX: Float
        val startY: Float
        val endX: Float
        val endY: Float
        if (kotlin.math.abs(dy) >= kotlin.math.abs(dx)) {
            // Dragging up scrolls content down; the mouse wheel follows this.
            startY = point.second + span * height
            endY = point.second - span * height
            startX = point.first
            endX = point.first
        } else {
            startX = point.first + span * width
            endX = point.first - span * width
            startY = point.second
            endY = point.second
        }
        val clampedStartX = startX.coerceIn(1f, (width - 2).toFloat())
        val clampedEndX = endX.coerceIn(1f, (width - 2).toFloat())
        val clampedStartY = startY.coerceIn(1f, (height - 2).toFloat())
        val clampedEndY = endY.coerceIn(1f, (height - 2).toFloat())
        return gesture(220) { path ->
            path.moveTo(clampedStartX, clampedStartY)
            path.lineTo(clampedEndX, clampedEndY)
        }
    }

    private fun injectKey(key: String): String? {
        return when (key) {
            "back" -> {
                performGlobalAction(GLOBAL_ACTION_BACK)
                null
            }
            "home" -> {
                performGlobalAction(GLOBAL_ACTION_HOME)
                null
            }
            "recents" -> {
                performGlobalAction(GLOBAL_ACTION_RECENTS)
                null
            }
            "enter" -> injectEnter()
            else -> "Unsupported key."
        }
    }

    private fun injectEnter(): String? {
        val node = focusedNode() ?: return "No focused field for Enter."
        if (Build.VERSION.SDK_INT >= 30) {
            val imeEnter = AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER
            if (node.actionList.contains(imeEnter)) {
                return if (node.performAction(imeEnter.id)) null else "Enter was not accepted."
            }
        }
        return pasteInto(node, "\n") ?: "Enter was not accepted."
    }

    private fun injectText(text: String): String? {
        if (text.isEmpty() || text.length > 4000) return "Invalid text."
        val node = focusedNode() ?: return "No focused text field."
        return pasteInto(node, text)
    }

    private fun injectBackspace(): String? {
        val node = focusedNode() ?: return "No focused text field."
        val text = node.text?.toString() ?: return "No text to edit."
        val start = node.textSelectionStart
        val end = node.textSelectionEnd
        val replacement = when {
            start in 1..text.length && start == end -> text.removeRange(start - 1, start)
            start in 0..text.length && end in start..text.length && start != end -> text.removeRange(start, end)
            else -> text.dropLast(1)
        }
        val arguments = Bundle()
        arguments.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, replacement)
        return if (node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, arguments)) {
            null
        } else {
            "The focused field did not accept text edits."
        }
    }

    private fun focusedNode(): AccessibilityNodeInfo? {
        val root = rootInActiveWindow ?: return null
        return root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) ?: root.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY)
    }

    private fun pasteInto(node: AccessibilityNodeInfo, text: String): String? {
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager ?: return "No clipboard service."
        clipboard.setPrimaryClip(ClipData.newPlainText("Link to Linux", text))
        return if (node.performAction(AccessibilityNodeInfo.ACTION_PASTE)) null else "The focused field did not accept pasted text."
    }

    /** Starts an activity for an app the desktop asked to launch. */
    fun startLaunch(intent: Intent): Boolean {
        return runCatching { startActivity(intent) }.isSuccess
    }

    companion object {
        @Volatile
        private var instance: PhoneControlService? = null

        private fun allowed(context: Context): Boolean =
            context.getSharedPreferences("link_to_linux_pairing", Context.MODE_PRIVATE)
                .getBoolean("allow_desktop_control", false)

        fun ready(context: Context): Boolean = instance != null

        fun enabled(context: Context): Boolean = instance != null && allowed(context)

        /** Applies one validated event. Returns an error message or null. */
        fun handle(context: Context, event: JSONObject): String? {
            val service = instance ?: return "Enable the Link to Linux accessibility service to control the phone."
            if (!allowed(context)) return "Desktop control is off in the phone's Display page."
            return service.inject(event)
        }

        fun launchApp(context: Context, intent: Intent): Boolean {
            val service = instance ?: return false
            if (!allowed(context)) return false
            return service.startLaunch(intent)
        }
    }
}
