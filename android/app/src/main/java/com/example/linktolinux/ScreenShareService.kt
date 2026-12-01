package com.example.linktolinux

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.util.DisplayMetrics
import android.view.WindowManager
import androidx.compose.runtime.mutableStateOf
import java.io.ByteArrayOutputStream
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
}

class ScreenShareService : Service() {
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var reader: ImageReader? = null
    private var video: SSLSocket? = null
    private var handlerThread: HandlerThread? = null
    private var lastFrameAt = 0L
    private val stopping = AtomicBoolean(false)
    private var foreground = false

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
            runCatching { openShare(host, fingerprint, capture, handler) }
                .onFailure { error -> stopSharing(error.message ?: "Screen sharing stopped.") }
        }, "linktolinux-screen-open").start()
        return START_NOT_STICKY
    }

    private fun openShare(host: String, fingerprint: String, capture: MediaProjection, handler: Handler) {
        val metrics = displayMetrics()
        val (width, height) = scaledSize(metrics.widthPixels, metrics.heightPixels)
        val session = ActiveLink.session ?: throw IllegalStateException("Connect to the desktop before sharing the screen.")
        val reply = session.exchange(
            JSONObject()
                .put("kind", "mirror.start")
                .put("direction", "phone_to_desktop")
                .put("codec", "jpeg")
                .put("width", width)
                .put("height", height)
        )
        if (reply.optString("kind") != "mirror.accept") {
            throw IllegalStateException(reply.optString("message", "The desktop declined screen sharing."))
        }
        val port = reply.optInt("port")
        val token = reply.optString("token")
        if (port !in 1..65535 || token.isBlank()) throw IllegalStateException("The desktop did not open a screen connection.")
        val socket = openPinnedSocket(host, port, fingerprint)
        video = socket
        val output = socket.outputStream
        val hello = JSONObject().put("kind", "mirror.hello").put("token", token).toString() + "\n"
        output.write(hello.toByteArray(StandardCharsets.UTF_8))
        output.flush()
        val images = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2)
        reader = images
        images.setOnImageAvailableListener({ imageReader -> publishFrame(imageReader, output) }, handler)
        display = capture.createVirtualDisplay(
            "linktolinux-screen",
            width,
            height,
            metrics.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            images.surface,
            null,
            handler,
        )
        ScreenShareStatus.active.value = true
        ScreenShareStatus.message.value = "Sharing this screen with the desktop."
    }

    private fun publishFrame(imageReader: ImageReader, output: OutputStream) {
        val now = android.os.SystemClock.elapsedRealtime()
        if (now - lastFrameAt < 200L) {
            imageReader.acquireLatestImage()?.close()
            return
        }
        val image = imageReader.acquireLatestImage() ?: return
        try {
            val plane = image.planes[0]
            val bitmap = Bitmap.createBitmap(image.width + plane.rowStride / plane.pixelStride - image.width, image.height, Bitmap.Config.ARGB_8888)
            plane.buffer.rewind()
            bitmap.copyPixelsFromBuffer(plane.buffer)
            val cropped = Bitmap.createBitmap(bitmap, 0, 0, image.width, image.height)
            bitmap.recycle()
            val jpeg = ByteArrayOutputStream()
            cropped.compress(Bitmap.CompressFormat.JPEG, 55, jpeg)
            cropped.recycle()
            val payload = jpeg.toByteArray()
            if (payload.size in 4..1_500_000 && payload[0] == 0xFF.toByte() && payload[1] == 0xD8.toByte()) {
                writeFrame(output, payload)
                lastFrameAt = now
            }
        } catch (_: Exception) {
            image.close()
            return
        }
        image.close()
    }

    private fun writeFrame(output: OutputStream, payload: ByteArray) {
        val header = ByteArray(10)
        header[0] = 'L'.code.toByte()
        header[1] = '2'.code.toByte()
        header[2] = 'L'.code.toByte()
        header[3] = 'F'.code.toByte()
        header[4] = 1
        header[5] = 1
        val size = payload.size
        header[6] = (size ushr 24).toByte()
        header[7] = (size ushr 16).toByte()
        header[8] = (size ushr 8).toByte()
        header[9] = size.toByte()
        synchronized(output) {
            output.write(header)
            output.write(payload)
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

    private fun scaledSize(width: Int, height: Int): Pair<Int, Int> {
        val longest = maxOf(width, height).coerceAtLeast(1)
        val scale = minOf(1f, 960f / longest)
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
            .setContentTitle("Sharing your screen")
            .setContentText("Link to Linux is sending the screen to your desktop.")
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
        ScreenShareStatus.message.value = message
        display?.release()
        display = null
        reader?.close()
        reader = null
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
        private const val NOTIFICATION_ID = 44889
    }
}

private fun openPinnedSocket(host: String, port: Int, fingerprint: String): SSLSocket {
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
