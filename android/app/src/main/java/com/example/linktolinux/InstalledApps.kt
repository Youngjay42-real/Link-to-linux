package com.example.linktolinux

import android.app.ActivityManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import android.os.Build
import android.os.Process
import android.util.Base64
import java.io.ByteArrayOutputStream

internal data class InstalledAppInfo(
    val packageName: String,
    val label: String,
)

/**
 * Reads launchable applications and prepares small, bounded icon previews.
 * The catalog is cached for a minute because status polling runs every couple
 * of seconds while the desktop app is open.
 */
internal object InstalledApps {
    private const val ICON_PIXELS = 96
    private const val MAX_ICON_BYTES = 48_000
    private var cached: List<InstalledAppInfo>? = null
    private var cachedAt = 0L
    private val icons = HashMap<String, String>()

    @Synchronized
    fun catalog(context: Context, refresh: Boolean = false): List<InstalledAppInfo> {
        val now = System.currentTimeMillis()
        cached?.let { if (!refresh && now - cachedAt < 60_000L) return it }
        val manager = context.packageManager
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val resolved = runCatching { manager.queryIntentActivities(launcher, 0) }.getOrDefault(emptyList())
        val apps = resolved.mapNotNull { info ->
            val activity = info.activityInfo ?: return@mapNotNull null
            val packageName = activity.packageName ?: return@mapNotNull null
            if (packageName == context.packageName) return@mapNotNull null
            val label = runCatching { activity.loadLabel(manager)?.toString() }
                .getOrNull()?.trim().orEmpty()
            if (label.isBlank()) return@mapNotNull null
            InstalledAppInfo(packageName, label.take(120))
        }.distinctBy { it.packageName }
            .sortedBy { it.label.lowercase() }
            .take(160)
        // Do not cache an empty result. A first query can run before the
        // launcher index is ready, and caching that would hide every app for
        // the next minute.
        cached = apps.ifEmpty { null }
        cachedAt = if (apps.isEmpty()) 0L else now
        val currentPackages = apps.map { it.packageName }.toSet()
        icons.keys.retainAll(currentPackages)
        return apps
    }

    @Synchronized
    fun iconBase64(context: Context, packageName: String): String {
        icons[packageName]?.let { return it }
        val encoded = runCatching {
            val drawable = context.packageManager.getApplicationIcon(packageName)
            val bitmap = drawableToBitmap(drawable, ICON_PIXELS)
            val output = ByteArrayOutputStream()
            // PNG keeps edges crisp and the transparent shape of adaptive
            // icons. JPEG at this size was visibly blurry on HiDPI desktops.
            bitmap.compress(Bitmap.CompressFormat.PNG, 100, output)
            bitmap.recycle()
            val bytes = output.toByteArray()
            if (bytes.size > MAX_ICON_BYTES) "" else Base64.encodeToString(bytes, Base64.NO_WRAP)
        }.getOrDefault("")
        icons[packageName] = encoded
        return encoded
    }

    private fun drawableToBitmap(drawable: Drawable, size: Int): Bitmap {
        if (drawable is BitmapDrawable) {
            val source = drawable.bitmap
            if (source != null && !source.isRecycled) return scale(source, size)
        }
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        drawable.setBounds(0, 0, size, size)
        drawable.draw(canvas)
        return bitmap
    }

    private fun scale(source: Bitmap, size: Int): Bitmap {
        val bitmap = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val scaled = Bitmap.createScaledBitmap(source, size, size, true)
        canvas.drawBitmap(scaled, 0f, 0f, null)
        if (scaled !== source) scaled.recycle()
        return bitmap
    }
}

/**
 * Launches a phone app requested from the desktop. Android 10+ blocks
 * background activity starts, so when the app is not visible the request is
 * posted as a notification the user can tap.
 */
internal fun launchInstalledApp(context: Context, packageName: String): String {
    val intent = context.packageManager.getLaunchIntentForPackage(packageName) ?: return "unavailable"
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    val activityManager = context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
    val visible = activityManager?.runningAppProcesses?.any {
        it.pid == Process.myPid() && it.importance <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND
    } == true
    if (visible) {
        val launched = runCatching { context.startActivity(intent); true }.getOrDefault(false)
        if (launched) return "launched"
    }
    // With desktop control enabled, the accessibility service may start
    // activities from the background so the desktop launch works without
    // tapping a phone notification first.
    if (PhoneControlService.launchApp(context, intent)) return "launched"
    postAppLaunchNotification(context, packageName, intent)
    return "notification"
}

private fun postAppLaunchNotification(context: Context, packageName: String, intent: Intent) {
    val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager ?: return
    val label = runCatching {
        context.packageManager.getApplicationLabel(context.packageManager.getApplicationInfo(packageName, 0)).toString()
    }.getOrNull().orEmpty().ifBlank { "Android app" }
    val channelId = "linktolinux-actions"
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        manager.createNotificationChannel(
            NotificationChannel(channelId, "Remote actions", NotificationManager.IMPORTANCE_DEFAULT)
        )
    }
    val pending = PendingIntent.getActivity(
        context,
        packageName.hashCode(),
        intent,
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    val notification = Notification.Builder(context, channelId)
        .setSmallIcon(android.R.drawable.ic_menu_view)
        .setContentTitle("Open $label")
        .setContentText("Tap to launch the app requested from your desktop.")
        .setContentIntent(pending)
        .setAutoCancel(true)
        .build()
    runCatching { manager.notify(packageName.hashCode() and 0x7fffffff, notification) }
}
