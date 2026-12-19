package com.example.linktolinux

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentResolver
import android.content.ContentUris
import android.content.Context
import android.database.Cursor
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Base64
import android.util.Log
import android.util.Size
import java.io.ByteArrayOutputStream
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.UUID
import javax.net.ssl.SSLSocket
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.util.concurrent.CompletableFuture
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import java.util.concurrent.atomic.AtomicBoolean

private const val TRANSFER_CHUNK_BYTES = 256 * 1024

internal data class TransferReceipt(
    val filename: String,
    val sha256: String,
)

internal class TransferCancelled : java.io.IOException("Transfer cancelled.")

internal class LiveLinkSession(private val socket: SSLSocket) {
    private val reader = BufferedReader(InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8))
    private val writer = OutputStreamWriter(socket.getOutputStream(), StandardCharsets.UTF_8)
    var desktopName: String = "Linux desktop"
    var reconnectToken: String = ""
    private val cancelTransfer = AtomicBoolean(false)

    fun requestCancelTransfer() {
        cancelTransfer.set(true)
    }

    private fun throwIfTransferCancelled() {
        if (cancelTransfer.get()) throw TransferCancelled()
    }
    var latestDesktopStatus: DesktopStatus? = null

    // Channel for incoming async messages from desktop
    private val incomingMessages = Channel<JSONObject>(capacity = 50)
    private val scope = CoroutineScope(Dispatchers.IO)
    private var readerJob: kotlinx.coroutines.Job? = null
    private var isClosed = false
    private val writeLock = Any()
    private val pendingResponses = ConcurrentHashMap<String, CompletableFuture<JSONObject>>()

    fun exchange(message: JSONObject): JSONObject {
        check(!socket.isClosed) { "Desktop connection is closed." }
        if (readerJob == null) {
            synchronized(writeLock) {
                writer.write(message.toString())
                writer.write("\n")
                writer.flush()
                val responseLine = reader.readLine()
                    ?: throw java.io.IOException("Desktop closed the connection.")
                return JSONObject(responseLine)
            }
        }

        val requestId = UUID.randomUUID().toString()
        val response = CompletableFuture<JSONObject>()
        pendingResponses[requestId] = response
        message.put("request_id", requestId)
        try {
            sendControlMessage(message)
            return response.get(15, TimeUnit.SECONDS)
        } catch (error: TimeoutException) {
            throw java.io.IOException("Desktop did not respond to the request in time.", error)
        } catch (error: java.util.concurrent.ExecutionException) {
            throw java.io.IOException("The desktop session ended before responding.", error.cause)
        } finally {
            pendingResponses.remove(requestId)
        }
    }

    fun sendControlMessage(message: JSONObject) {
        check(!socket.isClosed) { "Desktop connection is closed." }
        synchronized(writeLock) {
            writer.write(message.toString())
            writer.write("\n")
            writer.flush()
        }
    }

    /**
     * Start listening for incoming async messages from the desktop.
     * This runs in a coroutine and puts messages into the incomingMessages channel.
     */
    fun startMessageListener() {
        if (readerJob != null) return
        readerJob = scope.launch {
            val job = coroutineContext[Job] ?: return@launch
            while (job.isActive && !isClosed && !socket.isClosed) {
                try {
                    val line = reader.readLine()
                    if (line == null) {
                        Log.d("LiveLinkSession", "Desktop closed connection (null line)")
                        break
                    }
                    if (line.isNotBlank()) {
                        try {
                            val msg = JSONObject(line)
                            val requestId = msg.optString("request_id")
                            val response = pendingResponses.remove(requestId)
                            if (response != null) {
                                response.complete(msg)
                            } else {
                                incomingMessages.trySend(msg)
                            }
                        } catch (e: Exception) {
                            Log.w("LiveLinkSession", "Failed to parse incoming message: $line", e)
                        }
                    }
                } catch (e: Exception) {
                    if (isClosed || socket.isClosed) break
                    Log.e("LiveLinkSession", "Error reading from desktop", e)
                    break
                }
            }
            val error = java.io.IOException("Desktop message listener stopped.")
            pendingResponses.values.forEach { it.completeExceptionally(error) }
            pendingResponses.clear()
            Log.d("LiveLinkSession", "Message listener stopped")
        }
    }

    /**
     * Stop the message listener.
     */
    fun stopMessageListener() {
        readerJob?.cancel()
        readerJob = null
    }

    /**
     * Get the channel for incoming messages.
     * Consumers should receive from this channel.
     */
    fun getIncomingMessages(): Channel<JSONObject> = incomingMessages

    fun sendRemoteInput(
        action: String,
        dx: Int,
        dy: Int,
        button: Int,
        text: String,
        key: String,
        repeat: Int = 1,
    ) {
        val message = JSONObject().put("kind", "remote.input").put("action", action)
        when (action) {
            "move" -> message.put("dx", dx).put("dy", dy)
            "click" -> message.put("button", button)
            "scroll" -> message.put("dx", dx).put("dy", dy)
            "type" -> message.put("text", text)
            "key" -> message.put("key", key).put("repeat", repeat)
            else -> throw IllegalArgumentException("Unsupported remote input action.")
        }
        val reply = exchange(message)
        if (reply.optString("kind") != "remote.input.accept") {
            throw java.io.IOException(reply.optString("message", "Desktop rejected remote input."))
        }
    }

    fun sendStatus(
        context: Context,
        clipboardEnabled: Boolean,
        phoneRinging: Boolean,
        mediaCommandAck: String,
        appLaunchAck: String = "",
        screenRequestAck: String = "",
        controlRequestAck: String = "",
        desktopShareAck: String = "",
        notificationCommandAck: String = "",
    ): JSONObject {
        val reply = exchange(readPhoneStatus(context)
            .put("clipboard_enabled", clipboardEnabled)
            .put("phone_ringing", phoneRinging)
            .put("media", PhoneMediaSessions.status(context))
            .put("media_command_ack", mediaCommandAck)
            .put("app_launch_ack", appLaunchAck)
            .put("screen_request_ack", screenRequestAck)
            .put("control_request_ack", controlRequestAck)
            .put("desktop_share_ack", desktopShareAck)
            .put("notification_command_ack", notificationCommandAck))
        if (reply.optString("kind") != "status.accept") throw java.io.IOException(reply.optString("message", "Status update rejected."))
        reply.optJSONObject("desktop_status")?.let { latestDesktopStatus = DesktopStatus.fromJson(it) }
        if (clipboardEnabled && reply.optBoolean("clipboard_enabled") && reply.has("clipboard_text")) {
            val text = reply.optString("clipboard_text")
            val manager = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val current = runCatching { manager.primaryClip?.getItemAt(0)?.coerceToText(context)?.toString() }.getOrNull()
            if (text != current) manager.setPrimaryClip(ClipData.newPlainText("Link to Linux", text))
        }
        reply.optJSONObject("file_offer")?.let { offer -> ActiveLink.addOffer(DesktopFileOffer.fromJson(offer)) }
        return reply
    }

    fun receiveFile(
        resolver: ContentResolver,
        uri: Uri,
        offer: DesktopFileOffer,
        onProgress: (Long, Long) -> Unit = { _, _ -> },
    ): TransferReceipt {
        require(offer.sizeBytes >= 0) { "The desktop reported an invalid file size." }
        var started = false
        cancelTransfer.set(false)
        try {
            var reply = exchange(JSONObject().put("kind", "file.get.begin").put("transfer_id", offer.transferId))
            if (reply.optString("kind") != "file.get.ready") throw java.io.IOException(reply.optString("message", "Desktop did not accept the transfer."))
            started = true
            val expectedSize = reply.optLong("size_bytes", -1)
            if (expectedSize != offer.sizeBytes || expectedSize < 0) throw java.io.IOException("Desktop file size changed.")
            onProgress(0L, expectedSize)
            val output = resolver.openOutputStream(uri, "w") ?: throw java.io.IOException("Could not open the selected save location.")
            val digest = MessageDigest.getInstance("SHA-256")
            var index = 0
            var written = 0L
            var lastProgressAt = android.os.SystemClock.uptimeMillis()
            var lastProgressBytes = 0L
            output.use { stream ->
                while (written < expectedSize) {
                    throwIfTransferCancelled()
                    reply = exchange(JSONObject().put("kind", "file.get.chunk").put("transfer_id", offer.transferId).put("index", index))
                    if (reply.optString("kind") != "file.get.data" || reply.optInt("index", -1) != index) throw java.io.IOException(reply.optString("message", "Desktop file transfer was interrupted."))
                    val chunk = android.util.Base64.decode(reply.getString("data"), android.util.Base64.DEFAULT)
                    if (chunk.isEmpty() || written + chunk.size > expectedSize) throw java.io.IOException("Desktop sent an invalid file chunk.")
                    stream.write(chunk)
                    digest.update(chunk)
                    written += chunk.size
                    index++
                    val now = android.os.SystemClock.uptimeMillis()
                    if (written - lastProgressBytes >= 128 * 1024 || now - lastProgressAt >= 100) {
                        onProgress(written, expectedSize)
                        lastProgressAt = now
                        lastProgressBytes = written
                    }
                }
                stream.flush()
            }
            onProgress(written, expectedSize)
            val verifiedSha256 = digest.digest().joinToString("") { "%02x".format(it) }
            reply = exchange(JSONObject().put("kind", "file.get.finish").put("transfer_id", offer.transferId)
                .put("sha256", verifiedSha256))
            started = false
            if (reply.optString("kind") != "file.get.saved") throw java.io.IOException(reply.optString("message", "Desktop could not verify the received file."))
            val desktopSha256 = reply.optString("sha256")
            if (desktopSha256 != verifiedSha256) throw java.io.IOException("The desktop SHA-256 did not match.")
            return TransferReceipt(reply.optString("filename", offer.filename), verifiedSha256)
        } catch (error: Throwable) {
            if (started) runCatching { exchange(JSONObject().put("kind", "file.get.cancel").put("transfer_id", offer.transferId)) }
            runCatching { resolver.delete(uri, null, null) }
            throw error
        }
    }

    @Synchronized
    fun sendClipboard(text: String) {
        require(text.toByteArray(StandardCharsets.UTF_8).size <= 64 * 1024) { "Clipboard text is limited to 64 KB." }
        val reply = exchange(JSONObject().put("kind", "clipboard.update").put("clipboard_enabled", true).put("text", text))
        if (reply.optString("kind") != "clipboard.accept") throw java.io.IOException(reply.optString("message", "Desktop rejected the clipboard update."))
    }

    /** Folder listing from the desktop's shared folder. */
    @Synchronized
    fun listPcFiles(path: String): JSONObject {
        val reply = exchange(JSONObject().put("kind", "pcfs.list").put("path", path.take(240)))
        if (reply.optString("kind") != "pcfs.entries") {
            throw java.io.IOException(reply.optString("message", "Desktop refused the folder request."))
        }
        return reply
    }

    /** Ask the desktop to offer one shared file through the normal transfer. */
    @Synchronized
    fun requestPcFile(path: String): String {
        val reply = exchange(JSONObject().put("kind", "pcfs.get").put("path", path.take(240)))
        if (reply.optString("kind") != "pcfs.offered") {
            throw java.io.IOException(reply.optString("message", "Desktop refused the file."))
        }
        return reply.optString("name")
    }

    @Synchronized
    fun sendPhoneNotification(
        appName: String,
        title: String,
        body: String,
        id: String = "",
        actions: List<String> = emptyList(),
    ) {
        val reply = exchange(JSONObject().put("kind", "notification.sync")
            .put("app_name", appName.take(120)).put("title", title.take(256)).put("body", body.take(2048))
            .put("id", id.take(200)).put("actions", org.json.JSONArray(actions.take(3).map { it.take(40) })))
        if (reply.optString("kind") != "notification.accept") {
            throw java.io.IOException(reply.optString("message", "Desktop rejected the phone notification."))
        }
    }

    @Synchronized
    fun sendInstalledAppsPage(context: Context, request: JSONObject) {
        val token = request.optString("id")
        val offset = request.optInt("offset", 0).coerceIn(0, 240)
        val limit = request.optInt("limit", 36).coerceIn(1, 40)
        if (token.isBlank()) return
        val apps = InstalledApps.catalog(context)
        if (apps.isEmpty()) {
            exchange(JSONObject().put("kind", "apps.unavailable")
                .put("message", "No launchable apps were found on this phone."))
            return
        }
        val slice = apps.drop(offset).take(limit)
        val rows = org.json.JSONArray()
        var iconChars = 0
        for (app in slice) {
            var icon = ""
            if (iconChars < 170_000) {
                val candidate = InstalledApps.iconBase64(context, app.packageName)
                if (iconChars + candidate.length <= 170_000) {
                    icon = candidate
                    iconChars += candidate.length
                }
            }
            rows.put(JSONObject().put("package", app.packageName)
                .put("label", app.label)
                .put("icon", icon)
                .put("system", false))
        }
        val reply = exchange(JSONObject().put("kind", "apps.page")
            .put("page_token", token)
            .put("offset", offset)
            .put("total", apps.size)
            .put("apps", rows))
        if (reply.optString("kind") != "apps.page.accept") {
            throw java.io.IOException(reply.optString("message", "Desktop did not accept the app list."))
        }
        Log.d("LiveLinkSession", "Sent app page $offset-${offset + slice.size} of ${apps.size}.")
    }

    @Synchronized
    fun sendPhonePhotos(context: Context, query: String = "", collection: String = "recent") {
        if (!hasPhonePhotoAccess(context)) {
            exchange(JSONObject().put("kind", "photos.unavailable")
                .put("message", "Open Link to Linux on Android and allow photo access from the Photos page."))
            return
        }
        val rows = org.json.JSONArray()
        var encodedBytes = 0
        val columns = arrayOf(MediaStore.Images.Media._ID, MediaStore.Images.Media.DISPLAY_NAME, MediaStore.Images.Media.DATE_ADDED)
        val safeQuery = query.trim().take(80)
        val safeCollection = collection.takeIf { it in setOf("recent", "camera", "screenshots", "downloads") }
            ?: "recent"
        val selections = mutableListOf<String>()
        val selectionArgs = mutableListOf<String>()
        if (safeQuery.isNotBlank()) {
            selections += "${MediaStore.Images.Media.DISPLAY_NAME} LIKE ?"
            selectionArgs += "%$safeQuery%"
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val folder = when (safeCollection) {
                "camera" -> "%DCIM/Camera%"
                "screenshots" -> "%Screenshots%"
                "downloads" -> "%Download%"
                else -> null
            }
            if (folder != null) {
                selections += "${MediaStore.Images.Media.RELATIVE_PATH} LIKE ?"
                selectionArgs += folder
            }
        }
        val cursor = context.contentResolver.query(
            MediaStore.Images.Media.EXTERNAL_CONTENT_URI,
            columns,
            selections.takeIf { it.isNotEmpty() }?.joinToString(" AND "),
            selectionArgs.takeIf { it.isNotEmpty() }?.toTypedArray(),
            "${MediaStore.Images.Media.DATE_ADDED} DESC",
        ) ?: run {
            exchange(JSONObject().put("kind", "photos.unavailable")
                .put("message", "Android could not read the photo library. Check photo access in Link to Linux settings."))
            return
        }
        cursor.use { images ->
            val idColumn = images.getColumnIndexOrThrow(MediaStore.Images.Media._ID)
            val nameColumn = images.getColumnIndexOrThrow(MediaStore.Images.Media.DISPLAY_NAME)
            val dateColumn = images.getColumnIndexOrThrow(MediaStore.Images.Media.DATE_ADDED)
            while (images.moveToNext() && rows.length() < 12) {
                val id = images.getLong(idColumn)
                val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, id)
                runCatching {
                    val bitmap = context.contentResolver.loadThumbnail(uri, Size(128, 128), null)
                    val output = ByteArrayOutputStream()
                    bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG, 48, output)
                    val bytes = output.toByteArray()
                    val encoded = android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP)
                    if (bytes.size <= 12 * 1024 && encodedBytes + encoded.length <= 72 * 1024) {
                        encodedBytes += encoded.length
                        rows.put(JSONObject().put("id", id.toString())
                            .put("name", images.getString(nameColumn).take(240))
                            .put("date_added", images.getLong(dateColumn))
                            .put("thumbnail", encoded))
                    }
                    bitmap.recycle()
                }
            }
        }
        val reply = exchange(JSONObject().put("kind", "photos.page").put("photos", rows)
            .put("query", safeQuery).put("collection", safeCollection))
        if (reply.optString("kind") != "photos.page.accept") {
            throw java.io.IOException(reply.optString("message", "Desktop could not display phone photos."))
        }
    }

    @Synchronized
    fun sendPhonePhoto(context: Context, mediaId: String, mode: String): String {
        require(mediaId.all(Char::isDigit)) { "Invalid phone photo selection." }
        require(mode == "save" || mode == "view") { "Invalid phone photo action." }
        if (!hasPhonePhotoAccess(context)) throw SecurityException("Allow photo access in Link to Linux on Android first.")
        val accepted = exchange(JSONObject().put("kind", "photos.download.accept").put("id", mediaId).put("mode", mode))
        if (accepted.optString("kind") != "photos.download.accepted") {
            throw java.io.IOException(accepted.optString("message", "Desktop photo request expired."))
        }
        val uri = ContentUris.withAppendedId(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, mediaId.toLong())
        return sendFile(context.contentResolver, uri, if (mode == "view") "preview" else "photo").filename
    }

    /** Lists phone media and documents for the desktop Files page. */
    @Synchronized
    fun sendPhoneFiles(context: Context, media: String) {
        val kind = media.takeIf { it in setOf("image", "video", "audio", "documents") } ?: "image"
        if (kind != "documents" && !hasPhonePhotoAccess(context)) {
            exchange(JSONObject().put("kind", "phonefs.unavailable")
                .put("message", "Allow photo and media access in Link to Linux on Android first."))
            return
        }
        val entries = org.json.JSONArray()
        try {
            val projection = mutableListOf(
                MediaStore.Files.FileColumns._ID,
                MediaStore.Files.FileColumns.DISPLAY_NAME,
                MediaStore.Files.FileColumns.SIZE,
                MediaStore.Files.FileColumns.MIME_TYPE,
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                projection.add(MediaStore.Files.FileColumns.RELATIVE_PATH)
            }
            val mediaType = when (kind) {
                "video" -> MediaStore.Files.FileColumns.MEDIA_TYPE_VIDEO
                "audio" -> MediaStore.Files.FileColumns.MEDIA_TYPE_AUDIO
                "image" -> MediaStore.Files.FileColumns.MEDIA_TYPE_IMAGE
                else -> MediaStore.Files.FileColumns.MEDIA_TYPE_NONE
            }
            val documentExtensions = setOf(
                "pdf", "txt", "md", "rtf", "doc", "docx", "odt", "xls", "xlsx", "ods",
                "ppt", "pptx", "odp", "csv", "epub", "json", "xml", "log",
            )
            val selection = if (kind == "documents")
                "${MediaStore.Files.FileColumns.MEDIA_TYPE} = ? OR ${MediaStore.Files.FileColumns.MEDIA_TYPE} IS NULL"
            else "${MediaStore.Files.FileColumns.MEDIA_TYPE} = ?"
            val cursor = context.contentResolver.query(
                MediaStore.Files.getContentUri("external"),
                projection.toTypedArray(),
                selection,
                arrayOf(mediaType.toString()),
                "${MediaStore.Files.FileColumns.DATE_ADDED} DESC",
            )
            cursor?.use { rows ->
                val idColumn = rows.getColumnIndexOrThrow(MediaStore.Files.FileColumns._ID)
                val nameColumn = rows.getColumnIndexOrThrow(MediaStore.Files.FileColumns.DISPLAY_NAME)
                val sizeColumn = rows.getColumnIndexOrThrow(MediaStore.Files.FileColumns.SIZE)
                val mimeColumn = rows.getColumnIndexOrThrow(MediaStore.Files.FileColumns.MIME_TYPE)
                val pathColumn = rows.getColumnIndex(MediaStore.Files.FileColumns.RELATIVE_PATH)
                while (rows.moveToNext() && entries.length() < 200) {
                    val name = rows.getString(nameColumn) ?: continue
                    val extension = name.substringAfterLast('.', "").lowercase()
                    if (kind == "documents" && extension !in documentExtensions) continue
                    entries.put(JSONObject()
                        .put("id", rows.getLong(idColumn).toString())
                        .put("name", name.take(120))
                        .put("size", rows.getLong(sizeColumn))
                        .put("mime", (rows.getString(mimeColumn) ?: "").take(80))
                        .put("folder", if (pathColumn >= 0) (rows.getString(pathColumn) ?: "").take(120) else ""))
                }
            }
        } catch (error: SecurityException) {
            exchange(JSONObject().put("kind", "phonefs.unavailable")
                .put("message", "Android did not allow document browsing. Use Files on the phone to choose a file, or allow storage access in Android settings."))
            return
        }
        exchange(JSONObject().put("kind", "phonefs.page").put("media", kind).put("entries", entries))
    }

    /** Sends one listed phone media or document file to the desktop. */
    @Synchronized
    fun sendPhoneFile(context: Context, mediaId: String): String {
        require(mediaId.all(Char::isDigit)) { "Invalid phone file selection." }
        val uri = ContentUris.withAppendedId(MediaStore.Files.getContentUri("external"), mediaId.toLong())
        if (!hasPhonePhotoAccess(context)) {
            val readable = runCatching {
                context.contentResolver.openAssetFileDescriptor(uri, "r")?.use { true } ?: false
            }.getOrDefault(false)
            if (!readable) throw SecurityException("Allow media access in Link to Linux on Android first.")
        }
        return sendFile(context.contentResolver, uri, "file").filename
    }

    @Synchronized
    fun setClipboardEnabled(enabled: Boolean) {
        val reply = exchange(JSONObject().put("kind", "clipboard.state").put("enabled", enabled))
        if (reply.optString("kind") != "clipboard.state.accept") throw java.io.IOException(reply.optString("message", "Desktop did not update the clipboard setting."))
    }

    @Synchronized
    fun sendFile(
        resolver: ContentResolver,
        uri: Uri,
        category: String,
        onProgress: (Long, Long) -> Unit = { _, _ -> },
    ): TransferReceipt {
        val name = queryName(resolver, uri)
        val size = querySize(resolver, uri)
        require(category != "preview" || size <= 32L * 1024 * 1024) {
            "This image is too large to preview (32 MB limit). Save it to the desktop instead."
        }
        val id = UUID.randomUUID().toString()
        val mime = resolver.getType(uri) ?: "application/octet-stream"
        var started = false
        cancelTransfer.set(false)
        try {
            var reply = exchange(JSONObject().put("kind", "file.begin").put("transfer_id", id).put("filename", name)
                .put("size_bytes", size).put("category", category).put("mime_type", mime))
            if (reply.optString("kind") != "file.ready") throw java.io.IOException(reply.optString("message", "Desktop did not accept the transfer."))
            started = true
            onProgress(0L, size)
            val digest = MessageDigest.getInstance("SHA-256")
            var chunkIndex = 0
            var total = 0L
            var lastProgressAt = android.os.SystemClock.uptimeMillis()
            var lastProgressBytes = 0L
            resolver.openInputStream(uri)?.use { input ->
                val buffer = ByteArray(TRANSFER_CHUNK_BYTES)
                while (true) {
                    throwIfTransferCancelled()
                    val count = input.read(buffer)
                    if (count < 0) break
                    if (count == 0) continue
                    check(total <= Long.MAX_VALUE - count) { "The selected file is too large for Android to count." }
                    total += count
                    require(category != "preview" || total <= 32L * 1024 * 1024) {
                        "This image is too large to preview (32 MB limit)."
                    }
                    digest.update(buffer, 0, count)
                    val encoded = android.util.Base64.encodeToString(buffer.copyOf(count), android.util.Base64.NO_WRAP)
                    reply = exchange(JSONObject().put("kind", "file.chunk").put("transfer_id", id).put("index", chunkIndex).put("data", encoded))
                    if (reply.optString("kind") != "file.ack" || reply.optInt("index", -1) != chunkIndex) throw java.io.IOException(reply.optString("message", "Desktop did not acknowledge a file chunk."))
                    chunkIndex++
                    val now = android.os.SystemClock.uptimeMillis()
                    if (total - lastProgressBytes >= 128 * 1024 || now - lastProgressAt >= 100) {
                        onProgress(total, size)
                        lastProgressAt = now
                        lastProgressBytes = total
                    }
                }
            } ?: throw java.io.IOException("Could not open the selected item.")
            if (size >= 0 && size != total) throw java.io.IOException("Selected file changed during transfer.")
            onProgress(total, if (size >= 0) size else total)
            val verifiedSha256 = digest.digest().joinToString("") { "%02x".format(it) }
            reply = exchange(JSONObject().put("kind", "file.finish").put("transfer_id", id)
                .put("sha256", verifiedSha256))
            started = false
            val expectedReply = if (category == "preview") "file.preview.saved" else "file.saved"
            if (reply.optString("kind") != expectedReply) throw java.io.IOException(reply.optString("message", "Desktop could not save the file."))
            val desktopSha256 = reply.optString("sha256")
            if (desktopSha256 != verifiedSha256) throw java.io.IOException("The desktop SHA-256 did not match.")
            return TransferReceipt(reply.optString("filename", name), verifiedSha256)
        } catch (error: Throwable) {
            if (started) runCatching { exchange(JSONObject().put("kind", "file.cancel").put("transfer_id", id)) }
            throw error
        }
    }

    @Synchronized
    fun lockDesktop() {
        val reply = exchange(JSONObject().put("kind", "device.lock"))
        if (reply.optString("kind") != "device.lock.accept") {
            throw java.io.IOException(reply.optString("message", "Desktop did not lock."))
        }
    }

    fun close() {
        isClosed = true
        stopMessageListener()
        runCatching { socket.close() }
    }

    fun describeFile(resolver: ContentResolver, uri: Uri): Pair<String, Long> {
        return queryName(resolver, uri) to querySize(resolver, uri)
    }

    private fun queryName(resolver: ContentResolver, uri: Uri): String {
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "shared-file"
        val cursor: Cursor? = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
        cursor?.use { if (it.moveToFirst()) name = it.getString(0) ?: name }
        return name.take(240).ifBlank { "shared-file" }
    }

    private fun querySize(resolver: ContentResolver, uri: Uri): Long {
        val cursor = resolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)
        cursor?.use { if (it.moveToFirst()) return it.getLong(0) }
        return -1L
    }
}
