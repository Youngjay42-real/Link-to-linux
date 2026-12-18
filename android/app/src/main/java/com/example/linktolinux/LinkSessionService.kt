package com.example.linktolinux

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.Ringtone
import android.media.RingtoneManager
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job

class LinkSessionService : Service() {
    private var worker: Thread? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null
    private var phoneRingtone: Ringtone? = null
    private var phoneRinging = false
    private var mediaCommandAck = ""
    private var appLaunchAck = ""
    private var lastMediaCommandId = ""
    private var lastMediaCommandAction = ""
    private var lastMediaCommandTime = 0L
    private var lastAppLaunchId = ""
    private var lastAppLaunchTime = 0L
    private var screenRequestAck = ""
    private var lastNotifiedFileOfferId = ""
    private var lastScreenRequestId = ""
    private var lastScreenRequestTime = 0L
    private var controlRequestAck = ""
    private var lastControlRequestId = ""
    private var lastControlRequestTime = 0L
    private var desktopShareAck = ""
    private var lastDesktopShareRequestId = ""
    private var lastDesktopShareRequestTime = 0L
    private var lastPhoneFsRequestId = ""
    private var lastPhoneFsRequestTime = 0L
    private var lastPhoneFileId = ""
    private var notificationCommandAck = ""
    private var lastNotificationCommandId = ""
    private var lastNotificationCommandTime = 0L
    private var messageJob: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            ActiveLink.session?.close()
            ActiveLink.session = null
            stopSelf()
            return START_NOT_STICKY
        }
        val session = ActiveLink.session
        if (session == null) {
            stopSelf()
            return START_NOT_STICKY
        }

        ensureNotificationChannel()
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        acquireWakeLock()
        acquireWifiLock()

        // Start message listener for async messages from desktop
        messageJob = Job()
        val messageScope = CoroutineScope(Dispatchers.IO + messageJob!!)
        session.startMessageListener()

        if (worker?.isAlive != true) {
            worker = Thread({ keepSessionAlive() }, "linktolinux-live-session").apply {
                isDaemon = true
                start()
            }
        }

        // Start async message handler
        messageScope.launch { handleIncomingMessages() }

        return START_STICKY
    }

    private fun keepSessionAlive() {
        while (!Thread.currentThread().isInterrupted) {
            val session = ActiveLink.session ?: break
            try {
                val prefs = getSharedPreferences("link_to_linux_pairing", Context.MODE_PRIVATE)
                val status = session.sendStatus(
                    this,
                    prefs.getBoolean("clipboard_sync", false),
                    phoneRinging,
                    mediaCommandAck,
                    appLaunchAck,
                    screenRequestAck,
                    controlRequestAck,
                    desktopShareAck,
                    notificationCommandAck,
                )
                mediaCommandAck = ""
                appLaunchAck = ""
                screenRequestAck = ""
                controlRequestAck = ""
                desktopShareAck = ""
                notificationCommandAck = ""
                status.optJSONObject("app_launch")?.let { command ->
                    val commandId = command.optString("id")
                    val packageName = command.optString("package")
                    val now = System.currentTimeMillis()
                    if (commandId.isNotBlank() && packageName.isNotBlank()) {
                        val isNewCommand = commandId != lastAppLaunchId || now - lastAppLaunchTime > 5000
                        if (isNewCommand) {
                            lastAppLaunchId = commandId
                            lastAppLaunchTime = now
                            // A stream request needs Android's capture prompt, so
                            // it always starts from a notification the user taps.
                            val result = if (command.optBoolean("stream")) {
                                postAppStreamNotification(this, packageName)
                                "stream-notification"
                            } else {
                                runCatching { launchInstalledApp(this, packageName) }
                                    .getOrDefault("unavailable")
                            }
                            Log.d("LinkToLinux", "App launch $packageName: $result")
                            appLaunchAck = commandId
                        } else {
                            appLaunchAck = commandId
                        }
                    }
                }
                status.optJSONObject("apps_request")?.let { request ->
                    Log.d("LinkToLinux", "Desktop requested app page ${request.optInt("offset", 0)}.")
                    runCatching { session.sendInstalledAppsPage(this, request) }
                        .onFailure { Log.w("LinkToLinux", "App list request failed: ${it.message}") }
                }
                status.optJSONObject("screen_request")?.let { request ->
                    val requestId = request.optString("id")
                    if (requestId.isNotBlank()) {
                        val now = System.currentTimeMillis()
                        val isNew = requestId != lastScreenRequestId || now - lastScreenRequestTime > 5_000
                        lastScreenRequestId = requestId
                        lastScreenRequestTime = now
                        if (isNew) {
                            Log.d("LinkToLinux", "Desktop requested screen sharing (id=$requestId).")
                            runCatching { postScreenRequestNotification() }
                        }
                        screenRequestAck = requestId
                    }
                }
                status.optJSONObject("control_request")?.let { request ->
                    val requestId = request.optString("id")
                    if (requestId.isNotBlank()) {
                        val now = System.currentTimeMillis()
                        val isNew = requestId != lastControlRequestId || now - lastControlRequestTime > 5_000
                        lastControlRequestId = requestId
                        lastControlRequestTime = now
                        if (isNew) runCatching { postControlRequestNotification() }
                        controlRequestAck = requestId
                    }
                }
                status.optJSONObject("desktop_share_request")?.let { request ->
                    val requestId = request.optString("id")
                    if (requestId.isNotBlank()) {
                        val now = System.currentTimeMillis()
                        val isNew = requestId != lastDesktopShareRequestId || now - lastDesktopShareRequestTime > 5_000
                        lastDesktopShareRequestId = requestId
                        lastDesktopShareRequestTime = now
                        if (isNew) runCatching { openDesktopViewer() }
                        desktopShareAck = requestId
                    }
                }
                status.optJSONObject("phonefs_request")?.let { request ->
                    val requestId = request.optString("id")
                    val now = System.currentTimeMillis()
                    if (requestId.isNotBlank() && (requestId != lastPhoneFsRequestId || now - lastPhoneFsRequestTime > 5_000)) {
                        lastPhoneFsRequestId = requestId
                        lastPhoneFsRequestTime = now
                        runCatching { session.sendPhoneFiles(this, request.optString("media", "image")) }
                            .onFailure { Log.w("LinkToLinux", "Phone file list failed: ${it.message}") }
                    }
                }
                val phoneFileId = status.optString("phonefs_download_id")
                if (phoneFileId.isNotBlank() && phoneFileId != lastPhoneFileId) {
                    lastPhoneFileId = phoneFileId
                    runCatching {
                        val name = session.sendPhoneFile(this, phoneFileId)
                        postTransferNotification(this, "Desktop received $name", "The selected phone file was saved on your Linux desktop.")
                    }.onFailure { Log.w("LinkToLinux", "Phone file send failed: ${it.message}") }
                }
                status.optJSONObject("notification_command")?.let { command ->
                    val commandId = command.optString("id")
                    if (commandId.isNotBlank()) {
                        val now = System.currentTimeMillis()
                        val isNew = commandId != lastNotificationCommandId || now - lastNotificationCommandTime > 5_000
                        if (isNew) {
                            lastNotificationCommandId = commandId
                            lastNotificationCommandTime = now
                            val key = command.optString("key")
                            val action = command.optString("action")
                            val done = when (action) {
                                "reply" -> PhoneNotificationListener.reply(this, key, command.optString("text"))
                                "dismiss" -> PhoneNotificationListener.dismiss(this, key)
                                "app_action" -> PhoneNotificationListener.runAction(
                                    this, key, command.optInt("index", -1)
                                )
                                else -> false
                            }
                            Log.d("LinkToLinux", "Notification $action for $key: $done")
                        }
                        notificationCommandAck = commandId
                    }
                }
                status.optJSONObject("media_command")?.let { command ->
                    val commandId = command.optString("id")
                    val commandAction = command.optString("action")
                    val now = System.currentTimeMillis()

                    // Check if this is a new command (not a duplicate)
                    val isNewCommand = commandId.isNotBlank() && (commandId != lastMediaCommandId || now - lastMediaCommandTime > 5000)

                    if (isNewCommand) {
                        Log.d("LinkToLinux", "Received media command: $commandAction (id=$commandId)")
                        lastMediaCommandId = commandId
                        lastMediaCommandAction = commandAction
                        lastMediaCommandTime = now
                        PhoneMediaSessions.control(this, commandAction)
                        mediaCommandAck = commandId
                    } else if (commandId.isNotBlank() && commandId == lastMediaCommandId) {
                        // Duplicate command, just ack it
                        Log.d("LinkToLinux", "Duplicate media command ignored: $commandAction (id=$commandId)")
                        mediaCommandAck = commandId
                    }
                }
                runCatching { updatePhoneRinging(status.optBoolean("ring_phone")) }
                if (status.optBoolean("photos_requested")) {
                    val query = status.optString("photos_query")
                    val collection = status.optString("photos_collection", "recent")
                    runCatching { session.sendPhonePhotos(this, query, collection) }
                }
                val requestedPhotoId = status.optString("photo_download_id")
                if (requestedPhotoId.isNotBlank()) {
                    runCatching {
                        val mode = status.optString("photo_download_mode", "save")
                        val name = session.sendPhonePhoto(this, requestedPhotoId, mode)
                        if (mode != "view") postTransferNotification(this, "Desktop received $name", "The selected phone photo was saved on your Linux desktop.")
                    }
                }
                status.optJSONObject("display_config")?.let { config ->
                    runCatching { DisplayConfigStore.update(config) }
                }
                runCatching { UsbLinkStore.update(status.optString("usb_host", "")) }
                status.optJSONObject("desktop_status")?.let { desktopStatus ->
                    val update = Intent(ACTION_STATUS_UPDATED)
                        .putExtra(EXTRA_DESKTOP_STATUS, desktopStatus.toString())
                        .setPackage(packageName)
                    status.optJSONObject("file_offer")?.let { offer ->
                        update.putExtra(EXTRA_FILE_OFFER, offer.toString())
                        val offerId = offer.optString("transfer_id")
                        val filename = offer.optString("filename").ifBlank { "A file" }
                        if (offerId.isNotBlank() && offerId != lastNotifiedFileOfferId) {
                            lastNotifiedFileOfferId = offerId
                            postIncomingFileNotification(filename)
                        }
                    }
                    sendBroadcast(update)
                }
                updateNotification()
            } catch (e: Exception) {
                Log.e("LinkToLinux", "Session error: ${e.message}", e)
                val wasCurrent = ActiveLink.session === session
                if (wasCurrent) ActiveLink.session = null
                session.close()
                if (wasCurrent) {
                    sendBroadcast(Intent(ACTION_CONNECTION_LOST).setPackage(packageName))
                    stopSelf()
                }
                return
            }
            try {
                // Keep photo browsing and desktop file requests responsive without a long polling wait.
                Thread.sleep(2_000)
            } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
            }
        }
        stopSelf()
    }

    /**
     * Handle incoming async messages from the desktop.
     */
    private suspend fun handleIncomingMessages() {
        val session = ActiveLink.session ?: return
        val channel = session.getIncomingMessages()

        for (msg in channel) {
            if (Thread.currentThread().isInterrupted) break
            if (ActiveLink.session !== session) break

            try {
                val kind = msg.optString("kind", "")
                Log.d("LinkSessionService", "Received async message: $kind")
                Log.d("LinkSessionService", "Unhandled async message kind: $kind")
            } catch (e: Exception) {
                Log.e("LinkSessionService", "Error handling async message", e)
            }
        }
        Log.d("LinkSessionService", "Incoming message handler stopped")
    }

    private fun ensureNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(CHANNEL_ID, "Desktop connection", NotificationManager.IMPORTANCE_LOW)
            channel.description = "Shows when Link to Linux is maintaining a secure desktop connection."
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun buildNotification(): Notification {
        val openApp = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_data_bluetooth)
            .setContentTitle("Link to Linux connected")
            .setContentText(ActiveLink.pendingOffers().firstOrNull()?.let { "${it.filename} is ready to receive" } ?: "Keeping your paired desktop link available")
            .setContentIntent(openApp)
            .setOngoing(true)
            .setCategory(Notification.CATEGORY_SERVICE)
            .build()
    }

    /** Tells the user a laptop file is waiting and has to be saved. */
    private fun postIncomingFileNotification(filename: String) {
        val manager = getSystemService(NotificationManager::class.java)
        val channelId = "incoming_files"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "Incoming files", NotificationManager.IMPORTANCE_HIGH)
                    .apply { description = "Shown when the laptop sends a file that still needs to be saved." },
            )
        }
        val open = PendingIntent.getActivity(
            this,
            44893,
            Intent(this, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_PAGE, "Files")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle("Save $filename")
            .setContentText("Your laptop sent a file. Open Files and tap Save to phone.")
            .setContentIntent(open)
            .setAutoCancel(true)
            .setCategory(Notification.CATEGORY_MESSAGE)
            .build()
        manager.notify(44893, notification)
    }

    private fun updateNotification() {
        getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification())
    }

    /** Offers to stream one app into its own window on the desktop. */
    private fun postAppStreamNotification(context: Context, packageName: String) {
        val manager = context.getSystemService(NotificationManager::class.java)
        val channelId = APP_STREAM_CHANNEL_ID
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "App windows", NotificationManager.IMPORTANCE_DEFAULT)
                    .apply { description = "Shown when the desktop asks to open a phone app in its own window." },
            )
        }
        val label = runCatching {
            context.packageManager.getApplicationLabel(
                context.packageManager.getApplicationInfo(packageName, 0),
            ).toString()
        }.getOrNull().orEmpty().ifBlank { "this app" }
        val open = PendingIntent.getActivity(
            context,
            packageName.hashCode(),
            Intent(context, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_PAGE, "Apps")
                .putExtra(MainActivity.EXTRA_ACTION, "stream_app:$packageName")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(context, channelId)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Open $label on your desktop")
            .setContentText("Tap, then pick this app in Android's capture prompt to give it its own window.")
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        manager.notify(packageName.hashCode() and 0x7fffffff, notification)
    }

    /** Tells the user the desktop asked to see the phone screen. */
    private fun postScreenRequestNotification() {
        val manager = getSystemService(NotificationManager::class.java)
        val channelId = SCREEN_REQUEST_CHANNEL_ID
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "Screen sharing requests", NotificationManager.IMPORTANCE_DEFAULT)
                    .apply { description = "Shown when your paired desktop asks to view this phone's screen." },
            )
        }
        val openScreen = PendingIntent.getActivity(
            this,
            SCREEN_REQUEST_NOTIFICATION_ID,
            Intent(this, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_PAGE, "Display")
                .putExtra(MainActivity.EXTRA_ACTION, "share")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Desktop is asking to view your screen")
            .setContentText("Tap to open the capture prompt. Android still asks for your permission.")
            .setContentIntent(openScreen)
            .setAutoCancel(true)
            .build()
        manager.notify(SCREEN_REQUEST_NOTIFICATION_ID, notification)
    }

    /** Tells the user the desktop asked for touch and keyboard control. */
    private fun postControlRequestNotification() {
        val manager = getSystemService(NotificationManager::class.java)
        val channelId = CONTROL_REQUEST_CHANNEL_ID
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "Desktop control requests", NotificationManager.IMPORTANCE_DEFAULT)
                    .apply { description = "Shown when your paired desktop asks to control this phone." },
            )
        }
        val open = PendingIntent.getActivity(
            this,
            CONTROL_REQUEST_NOTIFICATION_ID,
            Intent(this, MainActivity::class.java)
                .putExtra(MainActivity.EXTRA_PAGE, "Display")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = Notification.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_menu_edit)
            .setContentTitle("Desktop is asking to control this phone")
            .setContentText("Tap to allow touch and keyboard control. Nothing is allowed until you do.")
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        manager.notify(CONTROL_REQUEST_NOTIFICATION_ID, notification)
    }

    /** Opens the desktop viewer on this phone without waiting for a notification tap. */
    private fun openDesktopViewer() {
        NavigationRequest.request("Desktop", "view_desktop")
        val openIntent = Intent(this, MainActivity::class.java)
            .putExtra(MainActivity.EXTRA_PAGE, "Desktop")
            .putExtra(MainActivity.EXTRA_ACTION, "view_desktop")
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        val open = PendingIntent.getActivity(
            this,
            DESKTOP_SHARE_CHANNEL_ID.hashCode(),
            openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val manager = getSystemService(NotificationManager::class.java)
        val channelId = DESKTOP_SHARE_CHANNEL_ID
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "Desktop viewing", NotificationManager.IMPORTANCE_HIGH)
                    .apply {
                        description = "Opens the desktop viewer when a paired computer starts a display session."
                        lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
                    },
            )
        }
        val notification = Notification.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Link Display")
            .setContentText("Opening the desktop full screen.")
            .setCategory(Notification.CATEGORY_CALL)
            .setContentIntent(open)
            .setFullScreenIntent(open, true)
            .setAutoCancel(true)
            .build()
        manager.notify(DESKTOP_SHARE_NOTIFICATION_ID, notification)
        runCatching { startActivity(openIntent) }
    }

    private fun updatePhoneRinging(shouldRing: Boolean) {
        if (!shouldRing) {
            runCatching { phoneRingtone?.stop() }
            phoneRingtone = null
            phoneRinging = false
            return
        }
        if (phoneRinging && phoneRingtone?.isPlaying == true) return

        val ringtoneUri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
            ?: return
        val ringtone = RingtoneManager.getRingtone(this, ringtoneUri) ?: return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) ringtone.isLooping = true
        runCatching { ringtone.play() }
            .onSuccess {
                phoneRingtone = ringtone
                phoneRinging = true
            }
            .onFailure {
                phoneRingtone = null
                phoneRinging = false
            }
    }

    private fun acquireWakeLock() {
        if (wakeLock?.isHeld == true) return
        wakeLock = (getSystemService(POWER_SERVICE) as PowerManager)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "LinkToLinux:session")
            .apply { setReferenceCounted(false); acquire() }
    }

    private fun acquireWifiLock() {
        if (wifiLock?.isHeld == true) return
        wifiLock = (getSystemService(WIFI_SERVICE) as WifiManager)
            .createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "LinkToLinux:session")
            .apply { setReferenceCounted(false); acquire() }
    }

    override fun onDestroy() {
        worker?.interrupt()
        worker = null
        messageJob?.cancel()
        messageJob = null
        runCatching { phoneRingtone?.stop() }
        phoneRingtone = null
        phoneRinging = false
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        wifiLock?.let { if (it.isHeld) it.release() }
        wifiLock = null
        super.onDestroy()
    }

    companion object {
        const val ACTION_START = "com.example.linktolinux.START_SESSION"
        const val ACTION_STOP = "com.example.linktolinux.STOP_SESSION"
        const val ACTION_CONNECTION_LOST = "com.example.linktolinux.CONNECTION_LOST"
        const val ACTION_STATUS_UPDATED = "com.example.linktolinux.STATUS_UPDATED"
        const val EXTRA_DESKTOP_STATUS = "desktop_status"
        const val EXTRA_FILE_OFFER = "file_offer"
        private const val CHANNEL_ID = "link_session"
        private const val NOTIFICATION_ID = 44888
        private const val SCREEN_REQUEST_CHANNEL_ID = "screen_request"
        private const val SCREEN_REQUEST_NOTIFICATION_ID = 44890
        private const val CONTROL_REQUEST_CHANNEL_ID = "control_request"
        private const val CONTROL_REQUEST_NOTIFICATION_ID = 44891
        private const val APP_STREAM_CHANNEL_ID = "app_stream"
        private const val DESKTOP_SHARE_CHANNEL_ID = "desktop_share"
        private const val DESKTOP_SHARE_NOTIFICATION_ID = 44892
    }
}
