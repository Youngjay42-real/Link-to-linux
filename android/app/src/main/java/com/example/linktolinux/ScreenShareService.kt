package com.example.linktolinux

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioPlaybackCaptureConfiguration
import android.media.AudioRecord
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.util.DisplayMetrics
import android.view.Surface
import android.view.WindowManager
import androidx.compose.runtime.mutableStateOf
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import java.util.concurrent.atomic.AtomicBoolean
import org.json.JSONObject

internal object ScreenShareStatus {
    val message = mutableStateOf("Screen sharing is off.")
    val active = mutableStateOf(false)
    val audioActive = mutableStateOf(false)
}

/** Frame type markers shared with the desktop side-channel parser. */
internal object MirrorFrame {
    const val VIDEO = 1
    const val AUDIO = 2
    const val VIDEO_H264 = 3
    const val EVENT = 9
}

class ScreenShareService : Service() {
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var inputSurface: Surface? = null
    private var encoder: MediaCodec? = null
    private var encoderThread: Thread? = null
    private var video: SSLSocket? = null
    private var handlerThread: HandlerThread? = null
    private val stopping = AtomicBoolean(false)
    private var foreground = false
    private var audioRecord: AudioRecord? = null
    private var audioThread: Thread? = null
    private var controlThread: Thread? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSharing("Screen sharing stopped.")
            return START_NOT_STICKY
        }
        startInForeground()
        val resultCode = intent?.getIntExtra(EXTRA_RESULT_CODE, 0) ?: 0
        val data = if (Build.VERSION.SDK_INT >= 33) {
            intent?.getParcelableExtra(EXTRA_DATA, Intent::class.java)
        } else {
            @Suppress("DEPRECATION")
            intent?.getParcelableExtra(EXTRA_DATA)
        }
        val host = intent?.getStringExtra(EXTRA_HOST).orEmpty()
        val fingerprint = intent?.getStringExtra(EXTRA_FINGERPRINT).orEmpty()
        val withAudio = intent?.getBooleanExtra(EXTRA_AUDIO, true) == true
        val appPackage = intent?.getStringExtra(EXTRA_APP_PACKAGE).orEmpty()
        if (data == null || host.isBlank() || fingerprint.isBlank()) {
            stopSharing("Screen sharing could not start.")
            return START_NOT_STICKY
        }
        startInForeground()
        val manager = getSystemService(MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val capture = manager.getMediaProjection(resultCode, data)
        if (capture == null) {
            stopSharing("Android did not allow screen capture.")
            return START_NOT_STICKY
        }
        projection = capture
        val thread = HandlerThread("linktolinux-screen")
        thread.start()
        handlerThread = thread
        val handler = Handler(thread.looper)
        capture.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() {
                stopSharing("Screen sharing stopped.")
            }
        }, handler)
        Thread({
            runCatching { openShare(host, fingerprint, capture, handler, withAudio, appPackage) }
                .onFailure { error -> stopSharing(error.message ?: "Screen sharing stopped.") }
        }, "linktolinux-screen-open").start()
        return START_NOT_STICKY
    }

    private fun openShare(
        host: String,
        fingerprint: String,
        capture: MediaProjection,
        handler: Handler,
        withAudio: Boolean,
        appPackage: String = "",
    ) {
        val metrics = displayMetrics()
        val config = DisplayConfigStore.current
        val (width, height) = scaledSize(metrics.widthPixels, metrics.heightPixels, config.targetLongEdge)
        val session = ActiveLink.session ?: throw IllegalStateException("Connect to the desktop before sharing the screen.")
        val start = JSONObject()
            .put("kind", "mirror.start")
            .put("direction", "phone_to_desktop")
            .put("codec", "h264")
            .put("width", width)
            .put("height", height)
        if (appPackage.isNotBlank()) start.put("app_package", appPackage)
        val reply = session.exchange(start)
        if (reply.optString("kind") != "mirror.accept") {
            throw IllegalStateException(reply.optString("message", "The desktop declined screen sharing."))
        }
        if (reply.optString("codec") != "h264") {
            throw IllegalStateException("Update the desktop app: it does not accept the new video codec.")
        }
        val port = reply.optInt("port")
        val token = reply.optString("token")
        if (port !in 1..65535 || token.isBlank()) throw IllegalStateException("The desktop did not open a screen connection.")
        val socket = openDisplaySocket(host, port, fingerprint)
        video = socket
        val output = socket.outputStream
        val hello = JSONObject().put("kind", "mirror.hello").put("token", token).toString() + "\n"
        output.write(hello.toByteArray(StandardCharsets.UTF_8))
        output.flush()
        val surface = startEncoder(width, height, output)
        display = capture.createVirtualDisplay(
            "linktolinux-screen",
            width,
            height,
            metrics.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            surface,
            null,
            handler,
        )
        startControlReader(socket, output)
        if (withAudio) {
            startAudioCapture(capture, output)
        } else {
            ScreenShareStatus.audioActive.value = false
        }
        ScreenShareStatus.active.value = true
        ScreenShareStatus.message.value = when {
            appPackage.isNotBlank() && appPackage == reply.optString("app_package", appPackage) ->
                "Streaming $appPackage to its own window on the desktop."
            appPackage.isNotBlank() -> "Streaming this app to its own window on the desktop."
            ScreenShareStatus.audioActive.value -> "Sharing this screen and app audio with the desktop."
            withAudio -> "Sharing this screen. App audio is unavailable on this device."
            else -> "Sharing this screen with the desktop."
        }
    }

    private fun startAudioCapture(capture: MediaProjection, output: OutputStream) {
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) !=
            android.content.pm.PackageManager.PERMISSION_GRANTED
        ) {
            ScreenShareStatus.audioActive.value = false
            return
        }
        try {
            val captureConfig = AudioPlaybackCaptureConfiguration.Builder(capture)
                .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                .addMatchingUsage(AudioAttributes.USAGE_GAME)
                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN)
                .build()
            val format = AudioFormat.Builder()
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setSampleRate(48_000)
                .setChannelMask(AudioFormat.CHANNEL_IN_STEREO)
                .build()
            val minBuffer = AudioRecord.getMinBufferSize(48_000, AudioFormat.CHANNEL_IN_STEREO, AudioFormat.ENCODING_PCM_16BIT)
            val record = AudioRecord.Builder()
                .setAudioFormat(format)
                .setAudioPlaybackCaptureConfig(captureConfig)
                .setBufferSizeInBytes(maxOf(minBuffer * 4, 48_000 * 2 * 2 / 5))
                .build()
            if (record.state != AudioRecord.STATE_INITIALIZED) {
                record.release()
                ScreenShareStatus.audioActive.value = false
                return
            }
            audioRecord = record
            record.startRecording()
            val thread = Thread({
                val chunk = ByteArray(9_600) // 50 ms of 48 kHz stereo 16-bit PCM.
                while (!stopping.get() && audioRecord === record) {
                    val read = runCatching { record.read(chunk, 0, chunk.size) }.getOrDefault(-1)
                    if (read <= 0) break
                    try {
                        writeFrame(output, chunk, read, MirrorFrame.AUDIO)
                    } catch (error: Exception) {
                        stopSharing("The desktop closed the audio connection.")
                        break
                    }
                }
            }, "linktolinux-audio")
            thread.isDaemon = true
            thread.start()
            audioThread = thread
            ScreenShareStatus.audioActive.value = true
        } catch (error: Exception) {
            ScreenShareStatus.audioActive.value = false
            ScreenShareStatus.message.value = "Sharing this screen. App audio is unavailable: ${error.message ?: "not supported"}."
        }
    }

    private fun startControlReader(socket: SSLSocket, output: OutputStream) {
        val thread = Thread({
            try {
                val stream = socket.getInputStream()
                val reader = BufferedReader(InputStreamReader(stream, StandardCharsets.UTF_8))
                while (!stopping.get()) {
                    val line = reader.readLine() ?: break
                    val event = runCatching { JSONObject(line) }.getOrNull() ?: continue
                    val error = PhoneControlService.handle(this, event)
                    if (error != null) {
                        android.util.Log.w("LinkToLinux", "Input event rejected: $error")
                        // Tell the desktop why a tap or key did nothing so it
                        // can show that instead of failing silently.
                        val message = JSONObject()
                            .put("kind", "control.error")
                            .put("message", error)
                            .toString()
                            .toByteArray(StandardCharsets.UTF_8)
                        runCatching { writeFrame(output, message, message.size, MirrorFrame.EVENT) }
                    }
                }
            } catch (error: Exception) {
                if (!stopping.get()) {
                    stopSharing("The desktop closed the control connection.")
                }
            }
        }, "linktolinux-control")
        thread.isDaemon = true
        thread.start()
        controlThread = thread
    }

    /** Starts the hardware H.264 encoder and the thread that sends its output. */
    private fun startEncoder(width: Int, height: Int, output: OutputStream): Surface {
        val format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, width, height)
        format.setInteger(
            MediaFormat.KEY_COLOR_FORMAT,
            MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface,
        )
        val config = DisplayConfigStore.current
        format.setInteger(MediaFormat.KEY_BIT_RATE, (config.bitrateMbps * 1_000_000).coerceIn(1_000_000, 25_000_000))
        format.setInteger(MediaFormat.KEY_FRAME_RATE, config.fps)
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2)
        runCatching {
            format.setInteger(
                MediaFormat.KEY_BITRATE_MODE,
                MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_CBR,
            )
        }
        val codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC)
        codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE)
        val surface = codec.createInputSurface()
        codec.start()
        encoder = codec
        inputSurface = surface
        val thread = Thread({ drainEncoder(codec, output) }, "linktolinux-encode")
        thread.isDaemon = true
        thread.start()
        encoderThread = thread
        return surface
    }

    private fun drainEncoder(codec: MediaCodec, output: OutputStream) {
        val info = MediaCodec.BufferInfo()
        try {
            while (!stopping.get()) {
                val index = codec.dequeueOutputBuffer(info, 10_000L)
                if (index < 0) continue
                val buffer = codec.getOutputBuffer(index)
                if (buffer != null && info.size > 0) {
                    val payload = ByteArray(info.size)
                    buffer.position(info.offset)
                    buffer.limit(info.offset + info.size)
                    buffer.get(payload)
                    if (hasStartCode(payload)) {
                        writeFrame(output, payload, payload.size, MirrorFrame.VIDEO_H264)
                    } else {
                        val framed = ByteArray(payload.size + 4)
                        framed[3] = 1
                        System.arraycopy(payload, 0, framed, 4, payload.size)
                        writeFrame(output, framed, framed.size, MirrorFrame.VIDEO_H264)
                    }
                }
                val endOfStream = info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0
                codec.releaseOutputBuffer(index, false)
                if (endOfStream) break
            }
        } catch (error: Exception) {
            if (!stopping.get()) {
                stopSharing("The desktop closed the screen connection.")
            }
        }
    }

    private fun hasStartCode(payload: ByteArray): Boolean {
        if (payload.size < 3) return false
        if (payload[0] == 0.toByte() && payload[1] == 0.toByte() && payload[2] == 1.toByte()) return true
        return payload.size >= 4 && payload[0] == 0.toByte() && payload[1] == 0.toByte() &&
            payload[2] == 0.toByte() && payload[3] == 1.toByte()
    }

    private fun bitrateFor(width: Int, height: Int): Int {
        // About 3 bits per pixel each second at 60 frames, capped for Wi-Fi.
        return (width * height * 3).coerceIn(4_000_000, 16_000_000)
    }

    private fun writeFrame(output: OutputStream, buffer: ByteArray, length: Int, frameType: Int) {
        if (length <= 0) return
        val header = ByteArray(10)
        header[0] = 'L'.code.toByte()
        header[1] = '2'.code.toByte()
        header[2] = 'L'.code.toByte()
        header[3] = 'F'.code.toByte()
        header[4] = 1
        header[5] = frameType.toByte()
        header[6] = (length ushr 24).toByte()
        header[7] = (length ushr 16).toByte()
        header[8] = (length ushr 8).toByte()
        header[9] = length.toByte()
        synchronized(output) {
            output.write(header)
            output.write(buffer, 0, length)
            output.flush()
        }
    }

    private fun displayMetrics(): DisplayMetrics {
        val metrics = DisplayMetrics()
        val window = getSystemService(WINDOW_SERVICE) as WindowManager
        @Suppress("DEPRECATION")
        window.defaultDisplay.getRealMetrics(metrics)
        return metrics
    }

    private fun scaledSize(width: Int, height: Int, targetLongEdge: Int = 1600): Pair<Int, Int> {
        val longest = maxOf(width, height).coerceAtLeast(1)
        // Hardware H.264 keeps the chosen profile sharp and smooth.
        val scale = minOf(1f, targetLongEdge.toFloat() / longest)
        return even((width * scale).toInt()) to even((height * scale).toInt())
    }

    private fun even(value: Int): Int = (value.coerceAtLeast(160) / 2) * 2

    private fun startInForeground() {
        val channelId = "screen-share"
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(channelId, "Screen sharing", NotificationManager.IMPORTANCE_LOW)
        )
        val pending = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE
        )
        val notification = Notification.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_menu_view)
            .setContentTitle("Sharing with your desktop")
            .setContentText("Link to Linux is sending the shared screen or app to your desktop.")
            .setContentIntent(pending)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        foreground = true
    }

    private fun stopSharing(message: String) {
        if (!stopping.compareAndSet(false, true)) return
        ScreenShareStatus.active.value = false
        ScreenShareStatus.audioActive.value = false
        ScreenShareStatus.message.value = message
        display?.release()
        display = null
        runCatching { encoder?.stop() }
        runCatching { encoder?.release() }
        encoder = null
        encoderThread?.interrupt()
        encoderThread = null
        runCatching { inputSurface?.release() }
        inputSurface = null
        audioThread?.interrupt()
        audioThread = null
        runCatching {
            audioRecord?.stop()
        }
        runCatching {
            audioRecord?.release()
        }
        audioRecord = null
        controlThread?.interrupt()
        controlThread = null
        projection?.stop()
        projection = null
        video?.close()
        video = null
        handlerThread?.quitSafely()
        handlerThread = null
        Thread({
            runCatching { ActiveLink.session?.exchange(JSONObject().put("kind", "mirror.stop")) }
        }, "linktolinux-screen-stop").start()
        if (foreground) stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        stopSharing("Screen sharing stopped.")
        super.onDestroy()
    }

    companion object {
        const val ACTION_STOP = "com.example.linktolinux.screen.STOP"
        const val EXTRA_RESULT_CODE = "result_code"
        const val EXTRA_DATA = "result_data"
        const val EXTRA_HOST = "host"
        const val EXTRA_FINGERPRINT = "fingerprint"
        const val EXTRA_AUDIO = "share_audio"
        const val EXTRA_APP_PACKAGE = "app_package"
        private const val NOTIFICATION_ID = 44889
    }
}

/** Use the USB tether address for video when advertised, and fall back to the session host. */
internal fun openDisplaySocket(host: String, port: Int, fingerprint: String): SSLSocket {
    val direct = host.trim()
    val usb = UsbLinkStore.host
    if (usb.isNotBlank() && usb != direct) {
        return try {
            openPinnedSocket(usb, port, fingerprint)
        } catch (error: Throwable) {
            openPinnedSocket(direct, port, fingerprint)
        }
    }
    return openPinnedSocket(direct, port, fingerprint)
}

internal fun openPinnedSocket(host: String, port: Int, fingerprint: String): SSLSocket {
    val expectedPin = fingerprint.filter { it.isDigit() || it.lowercaseChar() in 'a'..'f' }.lowercase()
    require(expectedPin.length == 64) { "The saved desktop fingerprint is incomplete." }
    val trustManager = object : X509TrustManager {
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = Unit
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
            if (chain.isEmpty()) throw CertificateException("Desktop did not provide a certificate.")
            val actualPin = MessageDigest.getInstance("SHA-256").digest(chain[0].encoded).joinToString("") { "%02x".format(it) }
            if (!MessageDigest.isEqual(actualPin.toByteArray(), expectedPin.toByteArray())) {
                throw CertificateException("Certificate fingerprint does not match the desktop.")
            }
        }
    }
    val tls = SSLContext.getInstance("TLS")
    tls.init(null, arrayOf(trustManager), SecureRandom())
    val raw = Socket()
    raw.connect(InetSocketAddress(host, port), 6000)
    val secure = tls.socketFactory.createSocket(raw, host, port, true) as SSLSocket
    secure.startHandshake()
    return secure
}
