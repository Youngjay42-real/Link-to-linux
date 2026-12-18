package com.example.linktolinux

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import org.json.JSONObject
import java.io.InputStream
import java.nio.charset.StandardCharsets
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.SSLSocket

/**
 * Desktop-to-phone video that stays up when the user leaves the Desktop page.
 * The screen only displays this state. Stop is explicit.
 */
internal object DesktopViewer {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val open = AtomicBoolean(false)
    private var socket: SSLSocket? = null
    private var job: Job? = null

    val running = MutableStateFlow(false)
    val frame = MutableStateFlow<Bitmap?>(null)
    val status = MutableStateFlow("Not viewing.")
    val localFps = MutableStateFlow(0.0)
    val localMbps = MutableStateFlow(0.0)
    val remoteStats = MutableStateFlow("")
    val frameWidth = MutableStateFlow(0)
    val frameHeight = MutableStateFlow(0)

    fun start(context: Context, host: String, fingerprint: String) {
        if (!open.compareAndSet(false, true)) return
        running.value = true
        status.value = "Connecting…"
        job = scope.launch {
            var current: SSLSocket? = null
            try {
                val session = ActiveLink.session ?: throw IllegalStateException("Connect to the desktop first.")
                val metrics = context.resources.displayMetrics
                val config = DisplayConfigStore.current
                val usbHost = UsbLinkStore.host
                val reply = session.exchange(
                    JSONObject()
                        .put("kind", "mirror.start")
                        .put("direction", "desktop_to_phone")
                        .put("codec", "jpeg")
                        .put("width", metrics.widthPixels.coerceAtMost(1280))
                        .put("height", metrics.heightPixels.coerceAtMost(1280)),
                )
                if (reply.optString("kind") != "mirror.accept") {
                    throw IllegalStateException(reply.optString("message", "Desktop declined."))
                }
                val port = reply.optInt("port")
                val token = reply.optString("token")
                if (port !in 1..65535 || token.isBlank()) throw IllegalStateException("No screen connection.")
                val active = openDisplaySocket(host.trim(), port, fingerprint)
                current = active
                socket = active
                val output = active.outputStream
                output.write(
                    (JSONObject().put("kind", "mirror.hello").put("token", token).toString() + "\n")
                        .toByteArray(StandardCharsets.UTF_8),
                )
                output.flush()
                val input = active.inputStream
                val header = ByteArray(10)
                var statStart = System.nanoTime()
                var statFrames = 0
                var statBytes = 0L
                val link = if (usbHost.isNotBlank()) "USB link" else "network link"
                status.value = "Connected · ${reply.optString("mode", "screen")} · ${config.profile} · $link"
                while (open.get()) {
                    readFully(input, header)
                    if (header[0] != 'L'.code.toByte() || header[1] != '2'.code.toByte() ||
                        header[2] != 'L'.code.toByte() || header[3] != 'F'.code.toByte()
                    ) {
                        throw IllegalStateException("Bad frame header.")
                    }
                    val frameType = header[5].toInt() and 0xFF
                    val size = ((header[6].toInt() and 0xFF) shl 24) or
                        ((header[7].toInt() and 0xFF) shl 16) or
                        ((header[8].toInt() and 0xFF) shl 8) or
                        (header[9].toInt() and 0xFF)
                    if (size < 0 || size > 8 * 1024 * 1024) throw IllegalStateException("Frame is too large.")
                    val payload = ByteArray(size)
                    readFully(input, payload)
                    if (frameType == MirrorFrame.EVENT) {
                        val event = runCatching { JSONObject(String(payload, Charsets.UTF_8)) }.getOrNull() ?: continue
                        if (event.optString("kind") == "stream.stats") {
                            remoteStats.value = "Desktop reports ${event.optDouble("fps", 0.0)} fps · " +
                                "${event.optDouble("mbps", 0.0)} Mbps · " +
                                "${event.optInt("width")}x${event.optInt("height")} · " +
                                event.optString("profile", config.profile)
                        } else if (event.optString("kind") == "control.error") {
                            status.value = event.optString("message", "Input was not accepted.")
                        }
                        continue
                    }
                    if (frameType != MirrorFrame.VIDEO) continue
                    val bmp = BitmapFactory.decodeByteArray(payload, 0, payload.size) ?: continue
                    statFrames += 1
                    statBytes += payload.size
                    val elapsed = (System.nanoTime() - statStart) / 1_000_000_000.0
                    val measuredFps = if (elapsed > 0.2) statFrames / elapsed else 0.0
                    val measuredMbps = if (elapsed > 0.2) (statBytes * 8 / 1_000_000.0) / elapsed else 0.0
                    if (elapsed > 0.5) {
                        statStart = System.nanoTime()
                        statFrames = 0
                        statBytes = 0
                    }
                    frame.value = bmp
                    frameWidth.value = bmp.width
                    frameHeight.value = bmp.height
                    if (elapsed > 0.2) {
                        localFps.value = measuredFps
                        localMbps.value = measuredMbps
                    }
                }
            } catch (error: Throwable) {
                if (open.get()) status.value = "Failed: ${error.message ?: "unknown"}"
            } finally {
                runCatching { current?.close() }
                if (socket === current) socket = null
                open.set(false)
                running.value = false
            }
        }
    }

    fun stop() {
        open.set(false)
        running.value = false
        runCatching { socket?.close() }
        socket = null
        job?.cancel()
        job = null
        status.value = "Stopped viewing."
        localFps.value = 0.0
        localMbps.value = 0.0
    }

    private fun readFully(input: InputStream, buffer: ByteArray) {
        var offset = 0
        while (offset < buffer.size) {
            val read = input.read(buffer, offset, buffer.size - offset)
            if (read < 0) throw java.io.IOException("Connection closed.")
            offset += read
        }
    }
}
