package com.example.linktolinux

import android.app.Activity
import android.app.NotificationManager
import android.Manifest
import android.content.Context
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.ContentResolver
import android.content.BroadcastReceiver
import android.content.ClipboardManager
import android.content.ClipData
import android.content.ContentUris
import android.content.ComponentName
import android.net.Uri
import android.database.Cursor
import android.provider.OpenableColumns
import android.os.BatteryManager
import android.os.PowerManager
import android.provider.Settings
import android.provider.MediaStore
import android.util.Size
import android.util.Log
import android.os.Environment
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material.icons.filled.Settings
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.core.view.WindowCompat
import com.example.linktolinux.ui.RedesignedLinkApp
import com.example.linktolinux.ui.theme.LinkToLinuxTheme
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import kotlinx.coroutines.channels.Channel
import org.json.JSONObject
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.ConnectException
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.UUID
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import com.example.linktolinux.BuildConfig

private const val PREFS_NAME = "link_to_linux_pairing"
private const val UPDATE_CHECK_INTERVAL_HOURS = 24
private const val PREF_LAST_NOTIFIED_VERSION = "last_notified_update_version"

internal data class PcFileEntry(val name: String, val dir: Boolean, val size: Long, val path: String = "")

internal data class FileTransferProgress(
    val filename: String,
    val direction: String,
    val transferredBytes: Long,
    val totalBytes: Long,
    val startedAtMillis: Long,
)

private fun hasNotificationListenerAccess(context: Context): Boolean = runCatching {
    context.getSystemService(NotificationManager::class.java)
        .isNotificationListenerAccessGranted(ComponentName(context, PhoneNotificationListener::class.java))
}.getOrDefault(false)

private fun parsePairingQr(raw: String?): JSONObject? {
    if (raw.isNullOrBlank()) return null
    val payload = runCatching { JSONObject(raw) }.getOrNull() ?: runCatching {
        val uri = Uri.parse(raw)
        if (uri.scheme != "linktolinux" || uri.host != "pair") return null
        JSONObject().put("kind", "linktolinux.pair")
            .put("version", uri.getQueryParameter("version")?.toIntOrNull() ?: 0)
            .put("host", uri.getQueryParameter("host"))
            .put("port", uri.getQueryParameter("port")?.toIntOrNull() ?: 44888)
            .put("code", uri.getQueryParameter("code"))
            .put("fingerprint", uri.getQueryParameter("fingerprint"))
    }.getOrNull()
    return payload?.takeIf {
        it.optString("kind") == "linktolinux.pair" && it.optInt("version") == 1 &&
            it.optString("host").isNotBlank() && it.optString("code").length == 6 &&
            it.optString("fingerprint").replace(":", "").length == 64
    }
}

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        intent?.getStringExtra(EXTRA_PAGE)?.let {
            NavigationRequest.request(it, intent?.getStringExtra(EXTRA_ACTION))
        }
        val preferences = getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
        setContent {
            var darkMode by remember { mutableStateOf(preferences.getBoolean("dark_mode", false)) }
            LinkToLinuxTheme(darkTheme = darkMode) {
                val controller = WindowCompat.getInsetsController(window, window.decorView)
                controller.isAppearanceLightStatusBars = !darkMode
                controller.isAppearanceLightNavigationBars = !darkMode
                Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                    LinkToLinuxApp(
                        darkMode = darkMode,
                        pairingLink = intent?.dataString,
                        onDarkModeChanged = {
                            darkMode = it
                            preferences.edit().putBoolean("dark_mode", it).apply()
                        },
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.getStringExtra(EXTRA_PAGE)?.let {
            NavigationRequest.request(it, intent.getStringExtra(EXTRA_ACTION))
        }
    }

    companion object {
        const val EXTRA_PAGE = "open_page"
        const val EXTRA_ACTION = "page_action"
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LinkToLinuxApp(darkMode: Boolean, pairingLink: String?, onDarkModeChanged: (Boolean) -> Unit) {
    val context = LocalContext.current
    val preferences = remember { context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) }
    val scope = rememberCoroutineScope()
    val remoteInputQueue = remember { Channel<RemoteInputCommand>(Channel.UNLIMITED) }
    val transferProgressState = remember { MutableStateFlow<FileTransferProgress?>(null) }
    val fileTransferProgress by transferProgressState.collectAsState()
    val notificationPermissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        requestBackgroundConnectionExemption(context)
    }
    val deviceId = remember {
        preferences.getString("device_id", null) ?: "android-${UUID.randomUUID()}".also {
            preferences.edit().putString("device_id", it).apply()
        }
    }
    var page by rememberSaveable { mutableStateOf("Home") }
    var pendingAction by remember { mutableStateOf<String?>(null) }
    val requestedPage by NavigationRequest.page.collectAsState()
    val requestedAction by NavigationRequest.action.collectAsState()
    LaunchedEffect(requestedPage, requestedAction) {
        val target = requestedPage ?: return@LaunchedEffect
        page = target
        pendingAction = requestedAction
        NavigationRequest.consume()
    }
    var fullRemoteMode by rememberSaveable { mutableStateOf(false) }
    var host by remember { mutableStateOf(preferences.getString("desktop_host", "") ?: "") }
    var port by remember { mutableStateOf(preferences.getString("desktop_port", "44888") ?: "44888") }
    var code by remember { mutableStateOf("") }
    var fingerprint by remember { mutableStateOf(preferences.getString("desktop_fingerprint", "") ?: "") }
    var desktopName by remember { mutableStateOf(preferences.getString("desktop_name", "") ?: "") }
    var appStreamPackage by remember { mutableStateOf<String?>(null) }
    // Streams one app into its own window on the desktop. It always starts from
    // a notification, because Android needs a visible activity for the prompt.
    val appStreamLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val data = result.data
        val packageName = appStreamPackage
        appStreamPackage = null
        if (result.resultCode != Activity.RESULT_OK || data == null || packageName.isNullOrBlank()) {
            ScreenShareStatus.message.value = "App streaming was cancelled."
            return@rememberLauncherForActivityResult
        }
        val intent = Intent(context, ScreenShareService::class.java)
            .putExtra(ScreenShareService.EXTRA_RESULT_CODE, result.resultCode)
            .putExtra(ScreenShareService.EXTRA_DATA, data)
            .putExtra(ScreenShareService.EXTRA_HOST, host.trim())
            .putExtra(ScreenShareService.EXTRA_FINGERPRINT, fingerprint)
            .putExtra(ScreenShareService.EXTRA_AUDIO, false)
            .putExtra(ScreenShareService.EXTRA_APP_PACKAGE, packageName)
        context.startForegroundService(intent)
    }
    LaunchedEffect(pendingAction) {
        val action = pendingAction ?: return@LaunchedEffect
        if (!action.startsWith("stream_app:")) return@LaunchedEffect
        pendingAction = null
        val packageName = action.removePrefix("stream_app:").trim()
        if (packageName.isBlank()) return@LaunchedEffect
        page = "Display"
        if (host.isBlank() || fingerprint.isBlank()) {
            ScreenShareStatus.message.value = "Pair the desktop before streaming an app."
            return@LaunchedEffect
        }
        appStreamPackage = packageName
        launchInstalledApp(context, packageName)
        appStreamLauncher.launch(screenCaptureIntent(context))
    }
    var liveSession by remember { mutableStateOf(ActiveLink.session) }
    var connected by remember { mutableStateOf(ActiveLink.session != null) }
    var desktopStatus by remember { mutableStateOf(ActiveLink.desktopStatus) }
    val desktopFileOffers = remember { mutableStateListOf<DesktopFileOffer>().apply { addAll(ActiveLink.pendingOffers()) } }
    var pcEntries by remember { mutableStateOf<List<PcFileEntry>>(emptyList()) }
    var pcPath by remember { mutableStateOf("") }
    var pcStatus by remember { mutableStateOf("") }

    fun loadPcFolder(path: String) {
        val session = liveSession
        if (session == null) {
            pcStatus = "Connect to your desktop before browsing its shared folder."
            return
        }
        scope.launch {
            pcStatus = "Loading…"
            val result = withContext(Dispatchers.IO) { runCatching { session.listPcFiles(path) } }
            result.onSuccess { reply ->
                pcPath = reply.optString("path")
                val message = reply.optString("message")
                val array = reply.optJSONArray("entries")
                val entries = ArrayList<PcFileEntry>()
                if (array != null) {
                    for (index in 0 until array.length()) {
                        val item = array.optJSONObject(index) ?: continue
                        entries.add(PcFileEntry(item.optString("name"), item.optBoolean("dir"), item.optLong("size", 0L), item.optString("path")))
                    }
                }
                pcEntries = entries
                pcStatus = if (message.isNotBlank()) message
                else if (entries.isEmpty()) "This folder is empty."
                else "${entries.size} items in ${reply.optString("folder_name")}"
            }.onFailure { pcStatus = "Could not read the shared folder: ${it.message}" }
        }
    }

    fun openPcEntry(entry: PcFileEntry) {
        val target = if (entry.path.isNotBlank()) entry.path else if (pcPath.isBlank()) entry.name else "$pcPath/${entry.name}"
        if (entry.dir) {
            loadPcFolder(target)
            return
        }
        val session = liveSession
        if (session == null) {
            pcStatus = "Connect to your desktop before requesting a file."
            return
        }
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { session.requestPcFile(target) } }
            result.onSuccess { name -> pcStatus = "$name is ready under Ready to receive." }
                .onFailure { pcStatus = "Could not request the file: ${it.message}" }
        }
    }
    var transferMessage by remember { mutableStateOf("") }
    var remoteStatusMessage by remember { mutableStateOf("") }
    var isPairing by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf("") }
    var isError by remember { mutableStateOf(false) }
    LaunchedEffect(pairingLink) {
        parsePairingQr(pairingLink)?.let { payload ->
            host = payload.optString("host")
            port = payload.optInt("port", 44888).toString()
            code = payload.optString("code")
            fingerprint = payload.optString("fingerprint")
            page = "Devices"
            message = "Desktop details scanned. Check the desktop, then tap Pair securely."
            isError = false
        }
    }
    var notificationSync by remember { mutableStateOf(preferences.getBoolean("notification_sync", false)) }
    var notificationAccessGranted by remember { mutableStateOf(hasNotificationListenerAccess(context)) }
    var phonePhotoAccess by remember { mutableStateOf(hasPhonePhotoAccess(context)) }
    var clipboardSync by remember { mutableStateOf(preferences.getBoolean("clipboard_sync", false)) }
    var downloadFolder by remember { mutableStateOf(preferences.getString("download_folder", "Not selected") ?: "Not selected") }
    var updateInfo by remember { mutableStateOf<UpdateInfo?>(null) }
    var lastNotifiedUpdateVersion by remember {
        mutableStateOf(preferences.getString(PREF_LAST_NOTIFIED_VERSION, "").orEmpty())
    }

    val acknowledgeUpdate = {
        updateInfo?.let { info ->
            preferences.edit().putString(PREF_LAST_NOTIFIED_VERSION, info.version).apply()
            lastNotifiedUpdateVersion = info.version
        }
        updateInfo = null
    }
    val openUpdateDownload: () -> Unit = {
        updateInfo?.let { info ->
            try {
                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(info.url)))
                acknowledgeUpdate()
            } catch (error: ActivityNotFoundException) {
                Log.w("LinkToLinuxUpdates", "No app is available to open the update link.")
                android.widget.Toast.makeText(context, "No browser is available to open the update.", android.widget.Toast.LENGTH_LONG).show()
            } catch (error: SecurityException) {
                Log.w("LinkToLinuxUpdates", "Platform security blocked the update link.")
                android.widget.Toast.makeText(context, "Android could not open the update link.", android.widget.Toast.LENGTH_LONG).show()
            }
        }
    }
    val photoAccessLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        phonePhotoAccess = hasPhonePhotoAccess(context)
    }
    DisposableEffect(context) {
        val activity = context as? ComponentActivity
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                notificationAccessGranted = hasNotificationListenerAccess(context)
            }
        }
        activity?.lifecycle?.addObserver(observer)
        onDispose { activity?.lifecycle?.removeObserver(observer) }
    }
    val primaryTabs = listOf("Home", "Devices", "Remote", "Files", "More")
    val moreDestinations = listOf("Display", "Photos", "Screen", "Desktop", "Notifications", "Clipboard", "Apps", "Settings", "About")
    BackHandler(enabled = page != "Home" || fullRemoteMode) {
        when {
            fullRemoteMode -> fullRemoteMode = false
            page in moreDestinations -> page = "More"
            else -> page = "Home"
        }
    }
    LaunchedEffect(context) {
        while (isActive) {
            val availableUpdate = withContext(Dispatchers.IO) {
                UpdateChecker.checkForUpdate(
                    installedVersion = BuildConfig.VERSION_NAME,
                    lastNotifiedVersion = lastNotifiedUpdateVersion,
                )
            }
            if (availableUpdate != null) {
                lastNotifiedUpdateVersion = availableUpdate.version
                updateInfo = availableUpdate
            }
            delay(UPDATE_CHECK_INTERVAL_HOURS * 60 * 60 * 1000L)
        }
    }

    LaunchedEffect(liveSession) {
        val session = liveSession ?: return@LaunchedEffect
        for (command in remoteInputQueue) {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    session.sendRemoteInput(
                        command.action,
                        command.dx,
                        command.dy,
                        command.button,
                        command.text,
                        command.key,
                        command.repeat,
                    )
                }
            }
            result.onFailure {
                if (liveSession === session) remoteStatusMessage = "Remote input failed: ${it.message}"
            }
        }
    }

    LaunchedEffect(deviceId) {
        val savedToken = preferences.getString("desktop_reconnect_token", "").orEmpty()
        val savedHost = preferences.getString("desktop_host", "").orEmpty()
        val savedPort = preferences.getString("desktop_port", "44888")?.toIntOrNull() ?: 44888
        val savedFingerprint = preferences.getString("desktop_fingerprint", "").orEmpty()
        if (savedToken.isNotBlank() && savedHost.isNotBlank() && liveSession == null) {
            isPairing = true
            message = "Reconnecting to your saved desktop…"
            val result = withContext(Dispatchers.IO) {
                requestPairing(savedHost, savedPort, "", savedFingerprint, deviceId, context, savedToken)
            }
            isPairing = false
            result.onSuccess { session ->
                liveSession = session
                ActiveLink.session = session
                connected = true
                desktopName = session.desktopName
                desktopStatus = session.latestDesktopStatus
                ActiveLink.desktopStatus = desktopStatus
                context.startForegroundService(Intent(context, LinkSessionService::class.java).setAction(LinkSessionService.ACTION_START))
                message = "Reconnected to saved desktop: ${session.desktopName}."
            }.onFailure {
                message = "Could not reconnect to the saved desktop. Make sure Link to Linux is open on the desktop, then pair again if needed."
            }
        }
    }

    DisposableEffect(context) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(receiverContext: Context?, intent: Intent?) {
                if (intent?.action == LinkSessionService.ACTION_CONNECTION_LOST) {
                    ActiveLink.session = null
                    liveSession = null
                    connected = false
                    transferMessage = "Desktop connection lost. Start a new pairing session to reconnect."
                } else if (intent?.action == LinkSessionService.ACTION_STATUS_UPDATED) {
                    intent.getStringExtra(LinkSessionService.EXTRA_DESKTOP_STATUS)?.let { raw ->
                        desktopStatus = runCatching { DesktopStatus.fromJson(JSONObject(raw)) }.getOrNull()
                        ActiveLink.desktopStatus = desktopStatus
                    }
                    intent.getStringExtra(LinkSessionService.EXTRA_FILE_OFFER)?.let { raw ->
                        runCatching { DesktopFileOffer.fromJson(JSONObject(raw)) }.getOrNull()?.let { offer ->
                            ActiveLink.addOffer(offer)
                            if (desktopFileOffers.none { it.transferId == offer.transferId }) {
                                desktopFileOffers.add(offer)
                                transferMessage = "Save ${offer.filename} from your laptop. Open Files and tap Save to phone."
                            }
                        }
                    }
                }
            }
        }
        context.registerReceiver(receiver, android.content.IntentFilter().apply {
            addAction(LinkSessionService.ACTION_CONNECTION_LOST)
            addAction(LinkSessionService.ACTION_STATUS_UPDATED)
        }, Context.RECEIVER_NOT_EXPORTED)
        onDispose { runCatching { context.unregisterReceiver(receiver) } }
    }

    var sendingFiles by remember { mutableStateOf(false) }
    var pendingRepeatSend by remember { mutableStateOf<Pair<List<Uri>, String>?>(null) }
    var pendingRepeatNames by remember { mutableStateOf<List<String>>(emptyList()) }
    fun rememberSentFile(name: String, sizeBytes: Long) {
        val existing = preferences.getStringSet("sent_files", emptySet()).orEmpty().toMutableSet()
        existing.add(sentFileKey(name, sizeBytes))
        val trimmed = existing.toList().takeLast(200).toSet()
        preferences.edit().putStringSet("sent_files", trimmed).apply()
    }
    fun wasSentBefore(name: String, sizeBytes: Long): Boolean {
        return preferences.getStringSet("sent_files", emptySet()).orEmpty().contains(sentFileKey(name, sizeBytes))
    }
    fun cancelActiveTransfer() {
        liveSession?.requestCancelTransfer()
        transferMessage = "Cancelling transfer…"
    }
    fun sendSelected(uris: List<Uri>, category: String, approvedRepeats: Boolean = false) {
        val session = liveSession
        if (session == null) { transferMessage = "Connect to the desktop before sending."; return }
        if (uris.isEmpty()) return
        if (sendingFiles) { transferMessage = "Wait for the current transfer to finish."; return }
        if (!approvedRepeats) {
            val repeats = uris.mapNotNull { uri ->
                val (name, size) = session.describeFile(context.contentResolver, uri)
                if (wasSentBefore(name, size)) name else null
            }
            if (repeats.isNotEmpty()) {
                pendingRepeatSend = uris to category
                pendingRepeatNames = repeats
                return
            }
        }
        sendingFiles = true
        scope.launch {
            var sentCount = 0
            var failure: String? = null
            for ((index, uri) in uris.withIndex()) {
                val filename = uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() } ?: "Selected file"
                val startedAt = android.os.SystemClock.elapsedRealtime()
                transferProgressState.value = FileTransferProgress(filename, "Sending", 0L, -1L, startedAt)
                transferMessage = if (uris.size == 1) "Sending…" else "Sending ${index + 1} of ${uris.size}…"
                val result = withContext(Dispatchers.IO) {
                    runCatching {
                        session.sendFile(context.contentResolver, uri, category) { sent, total ->
                            transferProgressState.value = FileTransferProgress(filename, "Sending", sent, total, startedAt)
                        }
                    }
                }
                val receipt = result.getOrNull()
                if (receipt == null) {
                    val error = result.exceptionOrNull()
                    failure = if (error is TransferCancelled || error?.cause is TransferCancelled) {
                        "cancelled"
                    } else {
                        error?.message ?: "unknown error"
                    }
                    break
                }
                sentCount += 1
                val size = session.describeFile(context.contentResolver, uri).second
                rememberSentFile(receipt.filename, size)
                postTransferNotification(context, "Desktop received ${receipt.filename}", "SHA-256 verification passed.")
                if (uris.size == 1) {
                    transferMessage = "Sent ${receipt.filename}. SHA-256 ${receipt.sha256.take(12)}…"
                }
            }
            transferProgressState.value = null
            sendingFiles = false
            if (failure == "cancelled") {
                transferMessage = if (sentCount == 0) {
                    "Transfer cancelled."
                } else {
                    "Sent $sentCount of ${uris.size}. Transfer cancelled."
                }
            } else if (failure != null) {
                transferMessage = if (sentCount == 0) {
                    "Transfer failed: $failure"
                } else {
                    "Sent $sentCount of ${uris.size}. Transfer failed: $failure"
                }
            } else if (uris.size > 1) {
                transferMessage = "Sent $sentCount files. SHA-256 verification passed."
            }
        }
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) sendSelected(uris, "file")
    }
    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) sendSelected(uris, "photo")
    }

    var selectedDesktopOffer by remember { mutableStateOf<DesktopFileOffer?>(null) }
    val desktopFilePicker = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("*/*")) { uri ->
        val offer = selectedDesktopOffer
        selectedDesktopOffer = null
        if (uri != null && offer != null) {
            val session = liveSession
            if (session == null) {
                transferMessage = "Desktop disconnected before the file could be received."
            } else {
                val startedAt = android.os.SystemClock.elapsedRealtime()
                transferProgressState.value = FileTransferProgress(offer.filename, "Receiving", 0L, offer.sizeBytes, startedAt)
                scope.launch {
                    transferMessage = "Receiving ${offer.filename}…"
                    val result = withContext(Dispatchers.IO) {
                        runCatching {
                            session.receiveFile(context.contentResolver, uri, offer) { received, total ->
                                transferProgressState.value = FileTransferProgress(offer.filename, "Receiving", received, total, startedAt)
                            }
                        }
                    }
                    transferProgressState.value = null
                    result.fold(
                        onSuccess = { receipt ->
                            desktopFileOffers.removeAll { it.transferId == offer.transferId }
                            ActiveLink.removeOffer(offer.transferId)
                            postTransferNotification(context, "Received ${receipt.filename}", "SHA-256 verification passed.")
                            transferMessage = "Received ${receipt.filename}. SHA-256 ${receipt.sha256.take(12)}…"
                        },
                        onFailure = { error ->
                            transferMessage = if (error is TransferCancelled || error.cause is TransferCancelled) {
                                "Transfer cancelled."
                            } else {
                                "Receive failed: ${error.message ?: "unknown error"}"
                            }
                        },
                    )
                }
            }
        }
    }

    val folderPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            downloadFolder = uri.toString()
            preferences.edit().putString("download_folder", downloadFolder).apply()
        }
    }

    var desktopFullscreen by rememberSaveable { mutableStateOf(false) }
    if (false) {
    val fullRemoteModeActive = page == "Remote" && fullRemoteMode
    val bottomSelected = when {
        page in primaryTabs -> page
        page in moreDestinations -> "More"
        else -> "Home"
    }
    Scaffold(
        topBar = {
            if (!fullRemoteModeActive) {
                TopAppBar(
                    title = {
                        Text(
                            when (page) {
                                "Devices" -> "Devices"
                                "Remote" -> "Remote"
                                else -> page
                            }
                        )
                    },
                )
            }
        },
        bottomBar = {
            if (!fullRemoteModeActive) {
                NavigationBar {
                    primaryTabs.forEach { destination ->
                        NavigationBarItem(
                            selected = bottomSelected == destination,
                            onClick = { page = destination },
                            icon = { DestinationIcon(destination) },
                            label = { Text(destination) },
                        )
                    }
                }
            }
        },
    ) { insets ->
        BoxWithConstraints(
            modifier = Modifier.fillMaxSize().padding(insets),
        ) {
        val contentWidth = if (fullRemoteModeActive) maxWidth else minOf(maxWidth, 720.dp)
        val horizontalPadding = when {
            fullRemoteModeActive -> 8.dp
            maxWidth < 360.dp -> 12.dp
            maxWidth >= 840.dp -> 24.dp
            else -> 16.dp
        }
        Column(
            modifier = Modifier
                .width(contentWidth)
                .align(Alignment.TopCenter)
                .fillMaxHeight()
                .then(if (fullRemoteModeActive) Modifier else Modifier.verticalScroll(rememberScrollState()))
                .padding(horizontal = horizontalPadding, vertical = if (fullRemoteModeActive) 8.dp else 12.dp),
            verticalArrangement = Arrangement.spacedBy(if (fullRemoteModeActive) 8.dp else 12.dp),
        ) {
            when (page) {
                "Home" -> HomePage(
                    desktopName = desktopName,
                    connected = connected,
                    transferMessage = transferMessage,
                    transferProgress = fileTransferProgress,
                    desktopStatus = desktopStatus,
                    updateInfo = updateInfo,
                    onDismissUpdate = acknowledgeUpdate,
                    onDownloadUpdate = openUpdateDownload,
                    onPair = { page = "Devices" },
                    onNavigate = { page = it },
                    lockEnabled = connected,
                    onLockDesktop = {
                        scope.launch {
                            runCatching { liveSession?.lockDesktop() }
                                .onFailure { transferMessage = "Lock failed: ${it.message ?: "unknown error"}" }
                        }
                    }
                )
                "Display" -> DisplayPage(
                    connected = connected,
                    desktopAllowsScreenShare = desktopStatus?.screenShareEnabled == true,
                    host = host,
                    fingerprint = fingerprint,
                    autoShare = pendingAction == "share",
                    onAutoHandled = { pendingAction = null },
                    onNavigate = { page = it },
                )
                "More" -> MorePage(onNavigate = { page = it })
                "Screen" -> ScreenSharePage(
                    connected = connected,
                    allowed = desktopStatus?.screenShareEnabled == true,
                    host = host,
                    fingerprint = fingerprint,
                )
                "Desktop" -> DesktopMirrorPage(
                    connected = connected,
                    host = host,
                    fingerprint = fingerprint,
                    autoStart = pendingAction == "view_desktop",
                    onAutoHandled = { pendingAction = null },
                )
                "Devices" -> PairingPage(
                    host = host, onHostChange = { host = it },
                    port = port, onPortChange = { port = it },
                    code = code, onCodeChange = { code = it },
                    fingerprint = fingerprint, onFingerprintChange = { fingerprint = it },
                    desktopName = desktopName, isPairing = isPairing,
                    message = message, isError = isError,
                    onForget = {
                        liveSession?.close()
                        ActiveLink.session = null
                        ActiveLink.desktopStatus = null
                        ActiveLink.pendingOffers().forEach { ActiveLink.removeOffer(it.transferId) }
                        desktopStatus = null
                        desktopFileOffers.clear()
                        context.stopService(Intent(context, LinkSessionService::class.java))
                        liveSession = null
                        connected = false
                        preferences.edit().remove("desktop_host").remove("desktop_port")
                            .remove("desktop_fingerprint").remove("desktop_name")
                            .remove("desktop_reconnect_token").apply()
                        host = ""
                        port = "44888"
                        code = ""
                        fingerprint = ""
                        desktopName = ""
                        message = "Saved desktop details removed from this phone. Revoke this phone in the desktop app too."
                        isError = false
                    },
                    onReconnect = {
                        val savedToken = preferences.getString("desktop_reconnect_token", "").orEmpty()
                        scope.launch {
                            isPairing = true
                            message = "Reconnecting to saved desktop…"
                            val result = withContext(Dispatchers.IO) {
                                requestPairing(host, port.toIntOrNull() ?: 44888, "", fingerprint, deviceId, context, savedToken)
                            }
                            isPairing = false
                            result.onSuccess { session ->
                                liveSession = session
                                ActiveLink.session = session
                                connected = true
                                desktopName = session.desktopName
                                desktopStatus = session.latestDesktopStatus
                                ActiveLink.desktopStatus = desktopStatus
                                context.startForegroundService(Intent(context, LinkSessionService::class.java).setAction(LinkSessionService.ACTION_START))
                                message = "Reconnected to ${session.desktopName}."
                                isError = false
                            }.onFailure { error ->
                                message = error.message ?: "Could not reconnect. Make sure the desktop app is open."
                                isError = true
                            }
                        }
                    },
                    onScan = {
                        val activity = context as? Activity
                        if (activity == null) {
                            message = "Could not open the scanner. Enter the desktop details manually."
                            isError = true
                        } else {
                            val options = GmsBarcodeScannerOptions.Builder()
                                .setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
                            GmsBarcodeScanning.getClient(activity, options).startScan()
                                .addOnSuccessListener { barcode ->
                                    val payload = parsePairingQr(barcode.rawValue)
                                    if (payload == null) {
                                        message = "That QR code is not a Link to Linux pairing code."
                                        isError = true
                                    } else {
                                        host = payload.optString("host")
                                        port = payload.optInt("port", 44888).toString()
                                        code = payload.optString("code")
                                        fingerprint = payload.optString("fingerprint")
                                        message = "Desktop details scanned. Check the desktop, then tap Pair securely."
                                        isError = false
                                    }
                                }
                                .addOnFailureListener { error ->
                                    message = error.localizedMessage ?: "QR scanning failed. Enter the details manually."
                                    isError = true
                                }
                        }
                    },
                    onPair = {
                        isPairing = true
                        message = "Connecting securely…"
                        isError = false
                        val pairingHost = host.trim()
                        val pairingPort = port.toIntOrNull() ?: 0
                        val pairingCode = code.trim()
                        val expectedFingerprint = fingerprint
                        scope.launch {
                            val result = withContext(Dispatchers.IO) {
                                requestPairing(pairingHost, pairingPort, pairingCode, expectedFingerprint, deviceId, context)
                            }
                            isPairing = false
                            result.fold(
                                onSuccess = { session ->
                                    liveSession?.close()
                                    liveSession = session
                                    ActiveLink.session = session
                                    connected = true
                                    desktopStatus = session.latestDesktopStatus
                                    ActiveLink.desktopStatus = desktopStatus
                                    context.startForegroundService(Intent(context, LinkSessionService::class.java).setAction(LinkSessionService.ACTION_START))
                                    if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                                        notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                                    } else {
                                        requestBackgroundConnectionExemption(context)
                                    }
                                    val pairedDesktop = session.desktopName
                                    desktopName = pairedDesktop
                                    message = "Connected to $pairedDesktop. Phone status sync is active."
                                    isError = false
                                    preferences.edit()
                                        .putString("desktop_host", pairingHost)
                                        .putString("desktop_port", pairingPort.toString())
                                        .putString("desktop_fingerprint", expectedFingerprint)
                                        .putString("desktop_name", pairedDesktop)
                                        .putString("desktop_reconnect_token", session.reconnectToken)
                                        .apply()
                                },
                                onFailure = { error ->
                                    message = pairingErrorMessage(error, pairingHost, pairingPort)
                                    isError = true
                                },
                            )
                        }
                    },
                )
                "Files" -> FilesPage(
                    desktopName, transferMessage, connected,
                    { filePicker.launch(arrayOf("*/*")) },
                    transferProgress = fileTransferProgress,
                    offers = desktopFileOffers.toList(),
                    onReceiveOffer = { offer -> selectedDesktopOffer = offer; desktopFilePicker.launch(offer.filename) },
                    pcEntries = pcEntries,
                    pcPath = pcPath,
                    pcStatus = pcStatus,
                    onLoadPcFolder = { path -> loadPcFolder(path) },
                    onOpenPcEntry = { entry -> openPcEntry(entry) },
                )
                "Remote" -> RemoteInputPage(
                    connected = connected,
                    available = desktopStatus?.remoteInputAvailable == true,
                    enabled = desktopStatus?.remoteInputEnabled == true,
                    statusMessage = remoteStatusMessage,
                    fullScreen = fullRemoteModeActive,
                    onToggleFullScreen = { fullRemoteMode = !fullRemoteMode },
                    onInput = { action, dx, dy, button, text, key, repeat ->
                        if (liveSession == null) {
                            remoteStatusMessage = "Connect to the paired desktop to use remote input."
                        } else {
                            remoteInputQueue.trySend(RemoteInputCommand(action, dx, dy, button, text, key, repeat))
                        }
                    },
                )
                "Photos" -> FilesPage(
                    desktopName, transferMessage, connected,
                    { photoPicker.launch(arrayOf("image/*")) }, photos = true,
                    transferProgress = fileTransferProgress,
                    phonePhotoAccess = phonePhotoAccess,
                    onGrantPhonePhotoAccess = {
                        val permissions = if (Build.VERSION.SDK_INT >= 34) {
                            arrayOf(Manifest.permission.READ_MEDIA_IMAGES, Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
                        } else arrayOf(Manifest.permission.READ_MEDIA_IMAGES)
                        photoAccessLauncher.launch(permissions)
                    },
                    offers = desktopFileOffers.filter { it.category == "photo" },
                    onReceiveOffer = { offer -> selectedDesktopOffer = offer; desktopFilePicker.launch(offer.filename) },
                )
                "Notifications" -> Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    ToggleFeaturePage(
                        title = "Notifications",
                        description = "",
                        label = "Share phone notifications",
                        enabled = notificationSync,
                        stateDescription = "",
                        onChanged = {
                            notificationSync = it
                            preferences.edit().putBoolean("notification_sync", it).apply()
                            if (it && !hasNotificationListenerAccess(context)) {
                                runCatching { context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }
                            }
                        },
                        actionLabel = "Open notification access settings",
                        onAction = { runCatching { context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) } },
                    )
                    if (!notificationAccessGranted) {
                        OutlinedButton(onClick = {
                            runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))) }
                        }, modifier = Modifier.fillMaxWidth()) { Text("Open app info") }
                    }
                }
                "Clipboard" -> ClipboardPage(
                    enabled = clipboardSync,
                    connected = connected,
                    transferMessage = transferMessage,
                    onEnabledChanged = {
                        clipboardSync = it
                        preferences.edit().putBoolean("clipboard_sync", it).apply()
                        val session = liveSession
                        if (session != null) scope.launch {
                            withContext(Dispatchers.IO) { runCatching { session.setClipboardEnabled(it) } }
                        }
                    },
                    onSendClipboard = {
                        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        val text = runCatching { clipboard.primaryClip?.getItemAt(0)?.coerceToText(context)?.toString() }.getOrNull()
                        val session = liveSession
                        if (text.isNullOrEmpty()) {
                            transferMessage = "Copy some text first, then tap Send copied text."
                        } else if (session == null || !clipboardSync) {
                            transferMessage = "Connect to a desktop and enable clipboard sharing on both devices."
                        } else {
                            scope.launch {
                                val result = withContext(Dispatchers.IO) { runCatching { session.sendClipboard(text) } }
                                transferMessage = result.fold({ "Copied text sent to the desktop." }, { "Clipboard send failed: ${it.message}" })
                            }
                        }
                    },
                )
                "Settings" -> SettingsPage(
                    darkMode = darkMode,
                    onDarkModeChanged = onDarkModeChanged,
                    downloadFolder = downloadFolder,
                    onChooseFolder = { folderPicker.launch(null) },
                )
                "About" -> AboutPage { url ->
                    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
                }
                else -> HomePage(
                    desktopName = desktopName,
                    connected = connected,
                    transferMessage = transferMessage,
                    transferProgress = fileTransferProgress,
                    desktopStatus = desktopStatus,
                    updateInfo = updateInfo,
                    onDismissUpdate = acknowledgeUpdate,
                    onDownloadUpdate = openUpdateDownload,
                    onPair = { page = "Devices" },
                    onNavigate = { page = it },
                    lockEnabled = connected,
                    onLockDesktop = {
                        scope.launch {
                            runCatching { liveSession?.lockDesktop() }
                                .onFailure { transferMessage = "Lock failed: ${it.message ?: "unknown error"}" }
                        }
                    }
                )
            }
        }
        }
    }
    }

    pendingRepeatSend?.let { (uris, category) ->
        val names = pendingRepeatNames.joinToString(", ")
        AlertDialog(
            onDismissRequest = {
                val fresh = uris.filter { uri ->
                    val session = liveSession ?: return@filter false
                    val (name, size) = session.describeFile(context.contentResolver, uri)
                    !wasSentBefore(name, size)
                }
                pendingRepeatSend = null
                pendingRepeatNames = emptyList()
                if (fresh.isEmpty()) {
                    transferMessage = "Those files were already sent."
                } else {
                    sendSelected(fresh, category, approvedRepeats = true)
                }
            },
            title = { Text("Already sent") },
            text = {
                Text(
                    if (pendingRepeatNames.size == 1) {
                        "$names was already sent. Send it again?"
                    } else {
                        "These files were already sent: $names. Send them again?"
                    },
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    pendingRepeatSend = null
                    pendingRepeatNames = emptyList()
                    sendSelected(uris, category, approvedRepeats = true)
                }) { Text("Send again") }
            },
            dismissButton = {
                TextButton(onClick = {
                    val fresh = uris.filter { uri ->
                        val session = liveSession ?: return@filter false
                        val (name, size) = session.describeFile(context.contentResolver, uri)
                        !wasSentBefore(name, size)
                    }
                    pendingRepeatSend = null
                    pendingRepeatNames = emptyList()
                    if (fresh.isEmpty()) {
                        transferMessage = "Those files were already sent."
                    } else {
                        sendSelected(fresh, category, approvedRepeats = true)
                    }
                }) { Text("Don't send") }
            },
        )
    }

    RedesignedLinkApp(
        page = page,
        onPageChange = { page = it },
        moreDestinations = moreDestinations,
        fullRemoteMode = fullRemoteMode,
        desktopFullscreen = desktopFullscreen,
        onDesktopFullscreenChange = { desktopFullscreen = it },
        darkMode = darkMode,
        onDarkModeChanged = onDarkModeChanged,
        desktopName = desktopName,
        connected = connected,
        isPairing = isPairing,
        message = message,
        isError = isError,
        host = host,
        onHostChange = { host = it },
        port = port,
        onPortChange = { port = it },
        code = code,
        onCodeChange = { code = it },
        fingerprint = fingerprint,
        onFingerprintChange = { fingerprint = it },
        onForget = {
            liveSession?.close()
            ActiveLink.session = null
            ActiveLink.desktopStatus = null
            ActiveLink.pendingOffers().forEach { ActiveLink.removeOffer(it.transferId) }
            desktopStatus = null
            desktopFileOffers.clear()
            context.stopService(Intent(context, LinkSessionService::class.java))
            liveSession = null
            connected = false
            preferences.edit().remove("desktop_host").remove("desktop_port")
                .remove("desktop_fingerprint").remove("desktop_name")
                .remove("desktop_reconnect_token").apply()
            host = ""
            port = "44888"
            code = ""
            fingerprint = ""
            desktopName = ""
            message = "Saved desktop details removed from this phone. Revoke this phone in the desktop app too."
            isError = false
        },
        onReconnect = {
            val savedToken = preferences.getString("desktop_reconnect_token", "").orEmpty()
            scope.launch {
                isPairing = true
                message = "Reconnecting to saved desktop…"
                val result = withContext(Dispatchers.IO) {
                    requestPairing(host, port.toIntOrNull() ?: 44888, "", fingerprint, deviceId, context, savedToken)
                }
                isPairing = false
                result.onSuccess { session ->
                    liveSession = session
                    ActiveLink.session = session
                    connected = true
                    desktopName = session.desktopName
                    desktopStatus = session.latestDesktopStatus
                    ActiveLink.desktopStatus = desktopStatus
                    context.startForegroundService(Intent(context, LinkSessionService::class.java).setAction(LinkSessionService.ACTION_START))
                    message = "Reconnected to ${session.desktopName}."
                    isError = false
                }.onFailure { error ->
                    message = error.message ?: "Could not reconnect. Make sure the desktop app is open."
                    isError = true
                }
            }
        },
        onScan = {
            val activity = context as? Activity
            if (activity == null) {
                message = "Could not open the scanner. Enter the desktop details manually."
                isError = true
            } else {
                val options = GmsBarcodeScannerOptions.Builder()
                    .setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
                GmsBarcodeScanning.getClient(activity, options).startScan()
                    .addOnSuccessListener { barcode ->
                        val payload = parsePairingQr(barcode.rawValue)
                        if (payload == null) {
                            message = "That QR code is not a Link to Linux pairing code."
                            isError = true
                        } else {
                            host = payload.optString("host")
                            port = payload.optInt("port", 44888).toString()
                            code = payload.optString("code")
                            fingerprint = payload.optString("fingerprint")
                            message = "Desktop details scanned. Check the desktop, then tap Pair securely."
                            isError = false
                        }
                    }
                    .addOnFailureListener { error ->
                        message = error.localizedMessage ?: "QR scanning failed. Enter the details manually."
                        isError = true
                    }
            }
        },
        onPair = {
            isPairing = true
            message = "Connecting securely…"
            isError = false
            val pairingHost = host.trim()
            val pairingPort = port.toIntOrNull() ?: 0
            val pairingCode = code.trim()
            val expectedFingerprint = fingerprint
            scope.launch {
                val result = withContext(Dispatchers.IO) {
                    requestPairing(pairingHost, pairingPort, pairingCode, expectedFingerprint, deviceId, context)
                }
                isPairing = false
                result.fold(
                    onSuccess = { session ->
                        liveSession?.close()
                        liveSession = session
                        ActiveLink.session = session
                        connected = true
                        desktopStatus = session.latestDesktopStatus
                        ActiveLink.desktopStatus = desktopStatus
                        context.startForegroundService(Intent(context, LinkSessionService::class.java).setAction(LinkSessionService.ACTION_START))
                        if (Build.VERSION.SDK_INT >= 33 && context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                            notificationPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                        } else {
                            requestBackgroundConnectionExemption(context)
                        }
                        val pairedDesktop = session.desktopName
                        desktopName = pairedDesktop
                        message = "Connected to $pairedDesktop. Phone status sync is active."
                        isError = false
                        preferences.edit()
                            .putString("desktop_host", pairingHost)
                            .putString("desktop_port", pairingPort.toString())
                            .putString("desktop_fingerprint", expectedFingerprint)
                            .putString("desktop_name", pairedDesktop)
                            .putString("desktop_reconnect_token", session.reconnectToken)
                            .apply()
                    },
                    onFailure = { error ->
                        message = pairingErrorMessage(error, pairingHost, pairingPort)
                        isError = true
                    },
                )
            }
        },
        transferMessage = transferMessage,
        transferProgress = fileTransferProgress,
        onCancelTransfer = { cancelActiveTransfer() },
        desktopStatus = desktopStatus,
        updateInfo = updateInfo,
        onDismissUpdate = acknowledgeUpdate,
        onDownloadUpdate = openUpdateDownload,
        onLockDesktop = {
            scope.launch {
                runCatching { liveSession?.lockDesktop() }
                    .onFailure { transferMessage = "Lock failed: ${it.message ?: "unknown error"}" }
            }
        },
        remoteStatusMessage = remoteStatusMessage,
        onToggleFullRemote = { fullRemoteMode = !fullRemoteMode },
        onRemoteInput = { action, dx, dy, button, text, key, repeat ->
            if (liveSession == null) {
                remoteStatusMessage = "Connect to the paired desktop to use remote input."
            } else {
                remoteInputQueue.trySend(RemoteInputCommand(action, dx, dy, button, text, key, repeat))
            }
        },
        onChooseFile = { filePicker.launch(arrayOf("*/*")) },
        onChoosePhoto = { photoPicker.launch(arrayOf("image/*")) },
        phonePhotoAccess = phonePhotoAccess,
        onGrantPhonePhotoAccess = {
            val permissions = if (Build.VERSION.SDK_INT >= 34) {
                arrayOf(Manifest.permission.READ_MEDIA_IMAGES, Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED)
            } else arrayOf(Manifest.permission.READ_MEDIA_IMAGES)
            photoAccessLauncher.launch(permissions)
        },
        offers = desktopFileOffers.toList(),
        onReceiveOffer = { offer -> selectedDesktopOffer = offer; desktopFilePicker.launch(offer.filename) },
        pcEntries = pcEntries,
        pcPath = pcPath,
        pcStatus = pcStatus,
        onLoadPcFolder = { path -> loadPcFolder(path) },
        onOpenPcEntry = { entry -> openPcEntry(entry) },
        notificationSync = notificationSync,
        notificationAccessGranted = notificationAccessGranted,
        onNotificationSyncChanged = {
            notificationSync = it
            preferences.edit().putBoolean("notification_sync", it).apply()
            if (it && !hasNotificationListenerAccess(context)) {
                runCatching { context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }
            }
        },
        onOpenNotificationSettings = {
            runCatching { context.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }
        },
        onOpenAppInfo = {
            runCatching { context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${context.packageName}"))) }
        },
        clipboardSync = clipboardSync,
        onClipboardEnabledChanged = {
            clipboardSync = it
            preferences.edit().putBoolean("clipboard_sync", it).apply()
            val session = liveSession
            if (session != null) scope.launch {
                withContext(Dispatchers.IO) { runCatching { session.setClipboardEnabled(it) } }
            }
        },
        onSendClipboard = {
            val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val text = runCatching { clipboard.primaryClip?.getItemAt(0)?.coerceToText(context)?.toString() }.getOrNull()
            val session = liveSession
            if (text.isNullOrEmpty()) {
                transferMessage = "Copy some text first, then tap Send copied text."
            } else if (session == null || !clipboardSync) {
                transferMessage = "Connect to a desktop and enable clipboard sharing on both devices."
            } else {
                scope.launch {
                    val result = withContext(Dispatchers.IO) { runCatching { session.sendClipboard(text) } }
                    transferMessage = result.fold({ "Copied text sent to the desktop." }, { "Clipboard send failed: ${it.message}" })
                }
            }
        },
        downloadFolder = downloadFolder,
        onChooseFolder = { folderPicker.launch(null) },
        onOpenBatterySettings = { requestBackgroundConnectionExemption(context) },
        pendingAction = pendingAction,
        onAutoHandled = { pendingAction = null },
        onOpenLink = { url -> runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } },
    )
}

@Composable
private fun ColumnScope.RemoteInputPage(
    connected: Boolean,
    available: Boolean,
    enabled: Boolean,
    statusMessage: String,
    fullScreen: Boolean,
    onToggleFullScreen: () -> Unit,
    onInput: (String, Int, Int, Int, String, String, Int) -> Unit,
) {
    var draft by remember { mutableStateOf(TextFieldValue("")) }
    var committed by remember { mutableStateOf("") }
    val density = androidx.compose.ui.platform.LocalDensity.current.density
    val lastMoveAt = remember { longArrayOf(0L) }
    if (fullScreen) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Remote mode", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
            TextButton(onClick = onToggleFullScreen) { Text("Exit full screen") }
        }
    } else {
        OutlinedButton(onClick = onToggleFullScreen, modifier = Modifier.fillMaxWidth()) {
            Text("Enter full-screen remote mode")
        }
    }
    if (statusMessage.isNotBlank()) {
        Text(statusMessage, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (!connected) {
        SectionCard("Desktop disconnected", "Reconnect in Devices.")
        return
    }
    if (!available) {
        SectionCard("Remote input unavailable", "Set up ydotool (Wayland) or xdotool (X11) on the desktop.")
        return
    }
    if (!enabled) {
        SectionCard("Remote input is off", "Enable remote input on the desktop.")
        return
    }
    Card(
        modifier = Modifier.fillMaxWidth()
            .then(if (fullScreen) Modifier.weight(1f) else Modifier.height(280.dp)),
    ) {
        Box(
            modifier = Modifier.fillMaxSize()
                .background(MaterialTheme.colorScheme.surfaceVariant)
                .pointerInput(onInput, density) {
                    awaitEachGesture {
                        val firstDown = awaitFirstDown(requireUnconsumed = false)
                        var maxPointers = 1
                        var dragging = false
                        var oneFingerDelta = Offset.Zero
                        var scrollRemainderX = 0f
                        var scrollRemainderY = 0f
                        var previousPositions = mapOf(firstDown.id to firstDown.position)
                        val touchSlop = viewConfiguration.touchSlop
                        while (true) {
                            val event = awaitPointerEvent()
                            val pressed = event.changes.filter { it.pressed }
                            maxPointers = maxOf(maxPointers, pressed.size)
                            if (pressed.isEmpty()) break
                            if (maxPointers == 1 && pressed.size == 1) {
                                val change = pressed.single()
                                val previous = previousPositions[change.id]
                                if (previous != null) {
                                    val delta = change.position - previous
                                    oneFingerDelta += delta
                                    if (dragging || oneFingerDelta.getDistance() >= touchSlop) {
                                        dragging = true
                                        val now = android.os.SystemClock.uptimeMillis()
                                        if (now - lastMoveAt[0] >= 32L) {
                                            onInput(
                                                "move",
                                                (oneFingerDelta.x * 2f).toInt(),
                                                (oneFingerDelta.y * 2f).toInt(),
                                                1, "", "", 1,
                                            )
                                            oneFingerDelta = Offset.Zero
                                            lastMoveAt[0] = now
                                        }
                                        change.consume()
                                    }
                                }
                            } else if (pressed.size >= 2) {
                                val deltas = pressed.mapNotNull { change ->
                                    previousPositions[change.id]?.let { change.position - it }
                                }
                                if (deltas.isNotEmpty()) {
                                    val averageDelta = deltas.reduce(Offset::plus) / deltas.size.toFloat()
                                    scrollRemainderX += averageDelta.x / (32f * density)
                                    scrollRemainderY -= averageDelta.y / (32f * density)
                                    val horizontal = scrollRemainderX.toInt().coerceIn(-12, 12)
                                    val vertical = scrollRemainderY.toInt().coerceIn(-12, 12)
                                    if (horizontal != 0 || vertical != 0) {
                                        onInput("scroll", horizontal, vertical, 1, "", "", 1)
                                        scrollRemainderX -= horizontal
                                        scrollRemainderY -= vertical
                                    }
                                    pressed.forEach { it.consume() }
                                }
                            }
                            previousPositions = pressed.associate { it.id to it.position }
                        }
                        if (dragging && (oneFingerDelta.x != 0f || oneFingerDelta.y != 0f)) {
                            onInput(
                                "move",
                                (oneFingerDelta.x * 2f).toInt(),
                                (oneFingerDelta.y * 2f).toInt(),
                                1, "", "", 1,
                            )
                        }
                        if (!dragging) {
                            when (maxPointers) {
                                1 -> onInput("click", 0, 0, 1, "", "", 1)
                                2 -> onInput("click", 0, 0, 3, "", "", 1)
                            }
                        }
                    }
                },
            contentAlignment = Alignment.Center,
        ) {
            Text(
                "Move · tap = click · 2 fingers = scroll",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = androidx.compose.ui.text.style.TextAlign.Center,
            )
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
        OutlinedButton(onClick = { onInput("click", 0, 0, 1, "", "", 1) }, modifier = Modifier.weight(1f)) { Text("Left click") }
        OutlinedButton(onClick = { onInput("click", 0, 0, 3, "", "", 1) }, modifier = Modifier.weight(1f)) { Text("Right click") }
    }
    val pushText = { updated: String ->
        val limited = updated.take(1024)
        val prefix = committed.commonPrefixWith(limited).length
        val removed = committed.length - prefix
        val added = limited.substring(prefix)
        if (removed > 0) onInput("key", 0, 0, 1, "", "Backspace", removed)
        if (added.isNotEmpty()) onInput("type", 0, 0, 1, added, "", 1)
        committed = limited
    }
    val submitEnter = { source: String ->
        val pending = source.substringBefore('\n').take(1024)
        if (pending != committed) pushText(pending)
        onInput("key", 0, 0, 1, "", "Enter", 1)
        committed = ""
        draft = TextFieldValue("")
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
        OutlinedButton(onClick = {
            val current = draft.text
            if (current.isNotEmpty()) {
                pushText(current.dropLast(1))
                draft = TextFieldValue(committed)
            } else {
                onInput("key", 0, 0, 1, "", "Backspace", 1)
            }
        }, modifier = Modifier.weight(1f)) { Text("⌫") }
        OutlinedButton(onClick = { submitEnter(draft.text) }, modifier = Modifier.weight(1f)) { Text("Enter") }
    }
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Live keyboard", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            OutlinedTextField(
                value = draft,
                onValueChange = { next ->
                    if (next.composition != null) {
                        draft = next
                        return@OutlinedTextField
                    }
                    val updated = next.text.take(1024)
                    if ('\n' in updated) {
                        submitEnter(updated)
                        return@OutlinedTextField
                    }
                    pushText(updated)
                    draft = next.copy(text = committed)
                },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Type here") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(
                    capitalization = KeyboardCapitalization.Sentences,
                    autoCorrectEnabled = true,
                    keyboardType = KeyboardType.Text,
                    imeAction = ImeAction.Default,
                ),
                keyboardActions = KeyboardActions { submitEnter(draft.text) },
            )
        }
    }
}

@Composable
private fun DestinationIcon(destination: String) {
    when (destination) {
        "Home" -> Icon(Icons.Filled.Home, contentDescription = destination)
        "Display" -> Icon(painterResource(R.drawable.ic_nav_display), contentDescription = destination)
        "Devices" -> Icon(painterResource(R.drawable.ic_nav_devices), contentDescription = destination)
        "Files" -> Icon(painterResource(R.drawable.ic_nav_folder), contentDescription = destination)
        "Remote" -> Icon(painterResource(R.drawable.ic_nav_remote), contentDescription = destination)
        "More" -> Icon(Icons.Filled.Menu, contentDescription = destination)
        "Photos" -> Icon(painterResource(R.drawable.ic_nav_photos), contentDescription = destination)
        "Screen" -> Icon(painterResource(R.drawable.ic_nav_display), contentDescription = destination)
        "Desktop" -> Icon(Icons.Filled.Info, contentDescription = destination)
        "Notifications" -> Icon(Icons.Filled.Notifications, contentDescription = destination)
        "Clipboard" -> Icon(painterResource(R.drawable.ic_nav_clipboard), contentDescription = destination)
        "Settings" -> Icon(Icons.Filled.Settings, contentDescription = destination)
        else -> Icon(Icons.Filled.Info, contentDescription = destination)
    }
}

@Composable
private fun HomePage(
    desktopName: String,
    connected: Boolean,
    transferMessage: String,
    desktopStatus: DesktopStatus?,
    updateInfo: UpdateInfo?,
    onDismissUpdate: () -> Unit,
    onDownloadUpdate: () -> Unit,
    onPair: () -> Unit,
    onNavigate: (String) -> Unit,
    onLockDesktop: () -> Unit = {},
    lockEnabled: Boolean = false,
    transferProgress: FileTransferProgress? = null,
) {
    updateInfo?.let { info ->
        UpdateBanner(info, onDismissUpdate, onDownloadUpdate)
    }
    transferProgress?.let { TransferProgressCard(it) }
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                if (connected) "Connected" else if (desktopName.isNotBlank()) "Offline" else "Not paired",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(
                if (desktopName.isBlank()) "No desktop paired" else desktopName,
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.SemiBold,
            )
            if (transferMessage.isNotBlank()) {
                Text(transferMessage, style = MaterialTheme.typography.bodyMedium)
            }
            if (desktopName.isBlank()) {
                Button(onClick = onPair) { Text("Pair a desktop") }
            } else if (!connected) {
                OutlinedButton(onClick = onPair) { Text("Reconnect") }
            } else if (lockEnabled) {
                OutlinedButton(onClick = onLockDesktop) { Text("Lock desktop") }
            }
        }
    }
    DesktopStatusCard(desktopStatus, connected)
    Text("Features", style = MaterialTheme.typography.titleMedium)
    listOf("Display", "Remote", "Files", "Photos", "More").forEach { title ->
        Card(modifier = Modifier.fillMaxWidth().clickable { onNavigate(title) }) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                DestinationIcon(title)
                Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun FeatureCard(title: String, enabled: Boolean, onClick: () -> Unit) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (enabled) Modifier.clickable(onClick = onClick) else Modifier),
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            DestinationIcon(title)
            Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Text("›", style = MaterialTheme.typography.titleLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun AppsPage(connected: Boolean) {
    val context = LocalContext.current
    var apps by remember { mutableStateOf<List<InstalledAppInfo>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var query by remember { mutableStateOf("") }
    LaunchedEffect(Unit) {
        val loaded = withContext(Dispatchers.IO) { InstalledApps.catalog(context) }
        apps = loaded
        loading = false
    }
    OutlinedTextField(
        query,
        { query = it },
        modifier = Modifier.fillMaxWidth(),
        placeholder = { Text("Search apps…") },
        singleLine = true,
    )
    if (loading) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            CircularProgressIndicator(modifier = Modifier.height(18.dp), strokeWidth = 2.dp)
            Text("Loading installed apps…", style = MaterialTheme.typography.bodyMedium)
        }
    } else {
        val filtered = apps.filter {
            query.isBlank() || it.label.contains(query, ignoreCase = true) || it.packageName.contains(query, ignoreCase = true)
        }
        Text(
            "${filtered.size} of ${apps.size} apps",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        filtered.take(60).forEach { app ->
            Card(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable {
                        runCatching {
                            val intent = context.packageManager.getLaunchIntentForPackage(app.packageName)
                            intent?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                            if (intent != null) context.startActivity(intent)
                        }
                    },
            ) {
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    AppIconImage(packageName = app.packageName, size = 40.dp)
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(app.label, style = MaterialTheme.typography.titleSmall)
                        Text(app.packageName, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

@Composable
private fun DisplayPage(
    connected: Boolean,
    desktopAllowsScreenShare: Boolean,
    host: String,
    fingerprint: String,
    autoShare: Boolean,
    onAutoHandled: () -> Unit,
    onNavigate: (String) -> Unit,
) {
    val context = LocalContext.current
    val preferences = remember { context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) }
    val active by ScreenShareStatus.active
    val audioActive by ScreenShareStatus.audioActive
    val statusMessage by ScreenShareStatus.message
    var shareAudio by remember { mutableStateOf(preferences.getBoolean("share_app_audio", true)) }
    var allowControl by remember { mutableStateOf(preferences.getBoolean("allow_desktop_control", false)) }
    var controlReady by remember { mutableStateOf(PhoneControlService.ready(context)) }
    DisposableEffect(context) {
        val activity = context as? ComponentActivity
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_RESUME) {
                controlReady = PhoneControlService.ready(context)
            }
        }
        activity?.lifecycle?.addObserver(observer)
        onDispose { activity?.lifecycle?.removeObserver(observer) }
    }
    val shareScreen = rememberScreenShareAction(host, fingerprint, shareAudio)
    LaunchedEffect(autoShare) {
        if (!autoShare) return@LaunchedEffect
        onAutoHandled()
        if (connected && desktopAllowsScreenShare && !ScreenShareStatus.active.value) {
            shareScreen()
        }
    }
    val linkDisplayConfig = DisplayConfigStore.current
    Text("Phone window on the desktop", style = MaterialTheme.typography.titleMedium)
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(
                if (active) "Sharing this screen" else "Not sharing",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
            if (statusMessage.isNotBlank()) {
                Text(statusMessage, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Text(
                "Desktop profile: ${linkDisplayConfig.profile} · ${linkDisplayConfig.width}x${linkDisplayConfig.height} @ ${linkDisplayConfig.fps} fps · ${linkDisplayConfig.bitrateMbps} Mbps H.264 · audio ${if (linkDisplayConfig.audio) "on" else "off"}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Share app audio", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                Switch(
                    checked = shareAudio,
                    onCheckedChange = {
                        shareAudio = it
                        preferences.edit().putBoolean("share_app_audio", it).apply()
                    },
                    enabled = !active,
                )
            }
            Button(
                onClick = shareScreen,
                enabled = connected && desktopAllowsScreenShare && !active,
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Share screen") }
            if (active) {
                Button(
                    onClick = {
                        context.startService(
                            Intent(context, ScreenShareService::class.java).setAction(ScreenShareService.ACTION_STOP),
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) { Text("Stop sharing") }
            }
        }
    }
    Text("Desktop control", style = MaterialTheme.typography.titleMedium)
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text("Allow desktop control", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                Switch(
                    checked = allowControl,
                    onCheckedChange = { enabled ->
                        allowControl = enabled
                        preferences.edit().putBoolean("allow_desktop_control", enabled).apply()
                        if (enabled && !PhoneControlService.ready(context)) {
                            runCatching { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
                        }
                    },
                )
            }
            OutlinedButton(
                onClick = { runCatching { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) } },
                modifier = Modifier.fillMaxWidth(),
            ) { Text("Open accessibility settings") }
        }
    }
    Text("Modes", style = MaterialTheme.typography.titleMedium)
    FeatureCard("Remote", connected) { onNavigate("Remote") }
    FeatureCard("Desktop", connected) { onNavigate("Desktop") }
    FeatureCard("Second screen", connected) { onNavigate("Desktop") }
}

@Composable
private fun rememberScreenShareAction(
    host: String,
    fingerprint: String,
    shareAudio: Boolean,
): () -> Unit {
    val context = LocalContext.current
    val captureLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val data = result.data
        if (result.resultCode != Activity.RESULT_OK || data == null) {
            ScreenShareStatus.message.value = "Screen sharing was cancelled."
            return@rememberLauncherForActivityResult
        }
        val audioGranted = androidx.core.content.ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == android.content.pm.PackageManager.PERMISSION_GRANTED
        val intent = Intent(context, ScreenShareService::class.java)
            .putExtra(ScreenShareService.EXTRA_RESULT_CODE, result.resultCode)
            .putExtra(ScreenShareService.EXTRA_DATA, data)
            .putExtra(ScreenShareService.EXTRA_HOST, host.trim())
            .putExtra(ScreenShareService.EXTRA_FINGERPRINT, fingerprint)
            .putExtra(ScreenShareService.EXTRA_AUDIO, shareAudio && audioGranted)
        context.startForegroundService(intent)
    }
    val audioPermissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (!granted) ScreenShareStatus.message.value = "Audio access was denied, so only the screen is shared."
        captureLauncher.launch(screenCaptureIntent(context))
    }
    return {
        when {
            host.isBlank() || fingerprint.isBlank() ->
                ScreenShareStatus.message.value = "Pair the desktop before sharing your screen."
            shareAudio && androidx.core.content.ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.RECORD_AUDIO,
            ) != android.content.pm.PackageManager.PERMISSION_GRANTED ->
                audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
            else -> captureLauncher.launch(screenCaptureIntent(context))
        }
    }
}

/**
 * On Android 14 and newer, ask the system for the share-scope chooser so the
 * user can pick one app and keep using the phone. Older versions mirror the
 * whole display because that is the only capture Android offers.
 */
private fun screenCaptureIntent(context: Context): Intent {
    val manager = context.getSystemService(android.media.projection.MediaProjectionManager::class.java)
    return if (Build.VERSION.SDK_INT >= 34) {
        manager.createScreenCaptureIntent(
            android.media.projection.MediaProjectionConfig.createConfigForUserChoice(),
        )
    } else {
        manager.createScreenCaptureIntent()
    }
}

@Composable
private fun DesktopStatusCard(status: DesktopStatus?, connected: Boolean) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Linux desktop", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    Text(
                        status?.deviceName ?: "Desktop status",
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                Text(
                    if (connected) "Live" else "Last known",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            if (status != null) {
                Text(status.model, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                val battery = status.batteryPercent
                Text(
                    if (battery == null) "Battery · unavailable"
                    else "Battery · $battery%${if (status.charging) " · charging" else ""}",
                    style = MaterialTheme.typography.bodyMedium,
                )
                if (battery != null) LinearProgressIndicator(progress = { battery / 100f }, modifier = Modifier.fillMaxWidth())
                val total = status.storageTotalBytes
                val free = status.storageFreeBytes
                if (total > 0L && free >= 0L) {
                    Text(
                        "Storage · ${formatFileSize(free)} free of ${formatFileSize(total)}",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    LinearProgressIndicator(progress = { (free.toFloat() / total).coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
                }
            }
        }
    }
}


private fun formatFileSize(bytes: Long): String {
    if (bytes < 0L) return "Unknown size"
    if (bytes < 1000L) return "$bytes B"
    val units = arrayOf("KB", "MB", "GB", "TB")
    var amount = bytes.toDouble()
    var unit = -1
    do {
        amount /= 1000.0
        unit++
    } while (amount >= 1000.0 && unit < units.lastIndex)
    return String.format(java.util.Locale.getDefault(), "%.1f %s", amount, units[unit])
}

@Composable
private fun PairingPage(
    host: String, onHostChange: (String) -> Unit,
    port: String, onPortChange: (String) -> Unit,
    code: String, onCodeChange: (String) -> Unit,
    fingerprint: String, onFingerprintChange: (String) -> Unit,
    desktopName: String, isPairing: Boolean, message: String, isError: Boolean,
    onForget: () -> Unit, onReconnect: () -> Unit, onScan: () -> Unit, onPair: () -> Unit,
) {
    if (desktopName.isNotBlank()) {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Paired desktop", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                Text(desktopName, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                Button(onClick = onReconnect, modifier = Modifier.fillMaxWidth(), enabled = !isPairing) {
                    Text(if (isPairing) "Connecting…" else "Reconnect")
                }
                OutlinedButton(onClick = onForget, modifier = Modifier.fillMaxWidth(), enabled = !isPairing) {
                    Text("Forget this desktop")
                }
            }
        }
    }
    Button(onClick = onScan, modifier = Modifier.fillMaxWidth(), enabled = !isPairing) { Text("Scan desktop QR code") }
    OutlinedTextField(host, onHostChange, modifier = Modifier.fillMaxWidth(), label = { Text("Desktop IP address") }, placeholder = { Text("192.168.1.20 or USB address") }, singleLine = true, enabled = !isPairing)
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        OutlinedTextField(port, { onPortChange(it.filter(Char::isDigit).take(5)) }, modifier = Modifier.weight(0.8f), label = { Text("Port") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true, enabled = !isPairing)
        OutlinedTextField(code, { onCodeChange(it.filter(Char::isDigit).take(6)) }, modifier = Modifier.weight(1.2f), label = { Text("6 digit code") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword), singleLine = true, enabled = !isPairing)
    }
    OutlinedTextField(
        fingerprint,
        { value -> onFingerprintChange(value.filter { it.isDigit() || it.lowercaseChar() in 'a'..'f' || it == ':' || it == ' ' || it == '-' }) },
        modifier = Modifier.fillMaxWidth(), label = { Text("Desktop certificate SHA-256") },
        placeholder = { Text("Scan the QR code or paste the fingerprint") },
        minLines = 2, enabled = !isPairing,
    )
    Button(onClick = onPair, modifier = Modifier.fillMaxWidth(), enabled = !isPairing && host.isNotBlank() && code.length == 6 && fingerprint.isNotBlank()) {
        if (isPairing) { CircularProgressIndicator(modifier = Modifier.height(20.dp), strokeWidth = 2.dp); Spacer(Modifier.width(10.dp)) }
        Text(if (isPairing) "Pairing…" else "Pair securely")
    }
    if (message.isNotBlank()) Text(message, color = if (isError) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.bodyMedium)
}

@Composable
private fun FilesPage(
    desktopName: String,
    transferMessage: String,
    connected: Boolean,
    onChoose: () -> Unit,
    transferProgress: FileTransferProgress? = null,
    photos: Boolean = false,
    phonePhotoAccess: Boolean = false,
    onGrantPhonePhotoAccess: () -> Unit = {},
    offers: List<DesktopFileOffer> = emptyList(),
    onReceiveOffer: (DesktopFileOffer) -> Unit = {},
    pcEntries: List<PcFileEntry> = emptyList(),
    pcPath: String = "",
    pcStatus: String = "",
    onLoadPcFolder: (String) -> Unit = {},
    onOpenPcEntry: (PcFileEntry) -> Unit = {},
) {
    transferProgress?.let { progress ->
        TransferProgressCard(progress)
    }
    if (photos) {
        OutlinedButton(onClick = onGrantPhonePhotoAccess, modifier = Modifier.fillMaxWidth(), enabled = !phonePhotoAccess) {
            Text(if (phonePhotoAccess) "Photo access enabled" else "Allow desktop photo browsing")
        }
    }
    if (!connected) {
        SectionCard("Desktop disconnected", "Connect in Devices.")
    }
    Button(onClick = onChoose, modifier = Modifier.fillMaxWidth(), enabled = connected) {
        Text(if (photos) "Choose photos" else "Choose files")
    }
    if (!photos) {
        Text("From PC", style = MaterialTheme.typography.titleMedium)
        if (pcStatus.isNotBlank()) {
            Text(pcStatus, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        OutlinedButton(onClick = { onLoadPcFolder(pcPath) }, modifier = Modifier.fillMaxWidth(), enabled = connected) {
            Text(if (pcEntries.isEmpty()) "Browse PC files" else "Refresh folder")
        }
        if (pcPath.isNotBlank()) {
            OutlinedButton(
                onClick = { onLoadPcFolder(pcPath.substringBeforeLast('/', "")) },
                modifier = Modifier.fillMaxWidth(),
                enabled = connected,
            ) { Text("Back to the parent folder") }
        }
        pcEntries.forEach { entry ->
            Card(Modifier.fillMaxWidth()) {
                Row(
                    Modifier.fillMaxWidth().padding(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(entry.name, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium)
                        if (!entry.dir) {
                            Text(
                                formatFileSize(entry.size),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    Button(onClick = { onOpenPcEntry(entry) }, enabled = connected) {
                        Text(if (entry.dir) "Open" else "Get")
                    }
                }
            }
        }
    }
    if (offers.isNotEmpty()) {
        Text(if (photos) "From your desktop" else "Ready to receive", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
        offers.forEach { offer ->
            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(offer.filename, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("${offer.category.replaceFirstChar { it.uppercase() }} · ${formatFileSize(offer.sizeBytes)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Button(onClick = { onReceiveOffer(offer) }, enabled = connected) { Text("Save to phone") }
                }
            }
        }
    }
    if (transferMessage.isNotBlank()) SectionCard("Transfer", transferMessage)
}

@Composable
private fun TransferProgressCard(progress: FileTransferProgress, onCancel: (() -> Unit)? = null) {
    Card(Modifier.fillMaxWidth()) {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text("${progress.direction} ${progress.filename}", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            val total = progress.totalBytes
            if (total >= 0L) {
                val fraction = if (total == 0L) 1f else (progress.transferredBytes.toFloat() / total).coerceIn(0f, 1f)
                LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth().height(8.dp))
                val elapsedSeconds = ((android.os.SystemClock.elapsedRealtime() - progress.startedAtMillis) / 1000.0).coerceAtLeast(0.1)
                val bytesPerSecond = progress.transferredBytes / elapsedSeconds
                val remainingSeconds = if (bytesPerSecond > 0 && total > progress.transferredBytes) {
                    ((total - progress.transferredBytes) / bytesPerSecond).toLong()
                } else 0L
                val status = buildString {
                    append("${formatFileSize(progress.transferredBytes)} of ${formatFileSize(total)} · ${(fraction * 100).toInt()}%")
                    if (progress.transferredBytes > 0L) {
                        append(" · ${formatFileSize(bytesPerSecond.toLong())}/s")
                        if (remainingSeconds > 0L) append(" · ${formatTransferTime(remainingSeconds)} left")
                    }
                }
                Text(
                    status,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            } else {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                Text(
                    "${formatFileSize(progress.transferredBytes)} sent · total size unavailable",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (onCancel != null) {
                OutlinedButton(onClick = onCancel, modifier = Modifier.fillMaxWidth()) {
                    Text("Cancel")
                }
            }
        }
    }
}

private fun formatTransferTime(seconds: Long): String = when {
    seconds < 60 -> "${seconds}s"
    seconds < 3600 -> "${seconds / 60}m ${seconds % 60}s"
    else -> "${seconds / 3600}h ${(seconds % 3600) / 60}m"
}

@Composable
private fun ToggleFeaturePage(
    title: String,
    description: String,
    label: String,
    enabled: Boolean,
    stateDescription: String,
    onChanged: (Boolean) -> Unit,
    actionLabel: String? = null,
    onAction: () -> Unit = {},
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(label, modifier = Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
            Switch(checked = enabled, onCheckedChange = onChanged)
        }
    }
    if (actionLabel != null) OutlinedButton(onClick = onAction, modifier = Modifier.fillMaxWidth()) { Text(actionLabel) }
}

@Composable
private fun ClipboardPage(enabled: Boolean, connected: Boolean, transferMessage: String, onEnabledChanged: (Boolean) -> Unit, onSendClipboard: () -> Unit) {
    Card(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Enable clipboard sharing", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Switch(checked = enabled, onCheckedChange = onEnabledChanged)
        }
    }
    Button(onClick = onSendClipboard, modifier = Modifier.fillMaxWidth(), enabled = enabled && connected) { Text("Send copied text to desktop") }
    if (transferMessage.isNotBlank()) SectionCard("Clipboard", transferMessage)
}

@Composable
private fun SettingsPage(darkMode: Boolean, onDarkModeChanged: (Boolean) -> Unit, downloadFolder: String, onChooseFolder: () -> Unit) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("Dark mode", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Switch(checked = darkMode, onCheckedChange = onDarkModeChanged)
        }
    }
    SectionCard("Download location", downloadFolder)
    Button(onClick = onChooseFolder, modifier = Modifier.fillMaxWidth()) { Text("Choose download folder") }
}

@Composable
private fun ScreenSharePage(connected: Boolean, allowed: Boolean, host: String, fingerprint: String) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val preferences = remember { context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) }
    val message by ScreenShareStatus.message
    val active by ScreenShareStatus.active
    val audioActive by ScreenShareStatus.audioActive
    var shareAudio by remember { mutableStateOf(preferences.getBoolean("share_app_audio", true)) }
    val shareScreen = rememberScreenShareAction(host, fingerprint, shareAudio)
    SectionCard(
        if (active) "Sharing" else "Not sharing",
        when {
            !connected -> "Connect in Devices."
            !allowed -> "Enable screen sharing on the desktop."
            else -> message
        },
    )
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Share app audio", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
        Switch(
            checked = shareAudio,
            onCheckedChange = {
                shareAudio = it
                preferences.edit().putBoolean("share_app_audio", it).apply()
            },
            enabled = !active,
        )
    }
    Button(
        onClick = shareScreen,
        enabled = connected && allowed && !active && host.isNotBlank() && fingerprint.isNotBlank(),
        modifier = Modifier.fillMaxWidth(),
    ) { Text("Share screen") }
    if (active) {
        Button(
            onClick = { context.startService(Intent(context, ScreenShareService::class.java).setAction(ScreenShareService.ACTION_STOP)) },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Stop sharing") }
    }
}

@Composable
private fun DesktopMirrorPage(
    connected: Boolean,
    host: String,
    fingerprint: String,
    autoStart: Boolean,
    onAutoHandled: () -> Unit,
) {
    val context = androidx.compose.ui.platform.LocalContext.current
    val activity = context as? ComponentActivity
    val view = androidx.compose.ui.platform.LocalView.current
    val scope = rememberCoroutineScope()
    var frame by remember { mutableStateOf<android.graphics.Bitmap?>(null) }
    var running by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("Not viewing.") }
    var socket by remember { mutableStateOf<javax.net.ssl.SSLSocket?>(null) }
    var fullscreen by remember { mutableStateOf(false) }
    var fillMode by remember { mutableStateOf(false) }
    var zoom by remember { mutableStateOf(1f) }
    var panX by remember { mutableStateOf(0f) }
    var panY by remember { mutableStateOf(0f) }
    var brightness by remember { mutableStateOf(-1f) }
    var localFps by remember { mutableStateOf(0.0) }
    var localMbps by remember { mutableStateOf(0.0) }
    var frameWidth by remember { mutableStateOf(0) }
    var frameHeight by remember { mutableStateOf(0) }
    var remoteStats by remember { mutableStateOf("") }
    var selectedMonitor by remember { mutableStateOf("Current display") }

    DisposableEffect(Unit) {
        onDispose {
            running = false
            runCatching { socket?.close() }
        }
    }

    DisposableEffect(fullscreen) {
        val window = activity?.window
        if (window != null) {
            val controller = androidx.core.view.WindowCompat.getInsetsController(window, view)
            if (fullscreen) {
                controller.hide(androidx.core.view.WindowInsetsCompat.Type.systemBars())
                controller.systemBarsBehavior =
                    androidx.core.view.WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            } else {
                controller.show(androidx.core.view.WindowInsetsCompat.Type.systemBars())
            }
        }
        onDispose {
            if (fullscreen) {
                activity?.window?.let { window ->
                    androidx.core.view.WindowCompat.getInsetsController(window, view)
                        .show(androidx.core.view.WindowInsetsCompat.Type.systemBars())
                }
            }
        }
    }

    DisposableEffect(running) {
        val window = activity?.window
        if (running) {
            window?.addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        onDispose {
            window?.clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    fun stopViewing() {
        running = false
        runCatching { socket?.close() }
        socket = null
        status = "Stopped viewing."
        localFps = 0.0
        localMbps = 0.0
    }

    val startViewing: () -> Unit = {
        if (!running) {
            running = true
            status = "Connecting…"
            scope.launch(kotlinx.coroutines.Dispatchers.IO) {
                var current: javax.net.ssl.SSLSocket? = null
                try {
                    val session = ActiveLink.session ?: throw IllegalStateException("Connect to the desktop first.")
                    val metrics = context.resources.displayMetrics
                    val config = DisplayConfigStore.current
                    val usbHost = UsbLinkStore.host
                    val reply = session.exchange(
                        org.json.JSONObject()
                            .put("kind", "mirror.start")
                            .put("direction", "desktop_to_phone")
                            .put("codec", "jpeg")
                            .put("width", metrics.widthPixels.coerceAtMost(1280))
                            .put("height", metrics.heightPixels.coerceAtMost(1280))
                    )
                    if (reply.optString("kind") != "mirror.accept") throw IllegalStateException(reply.optString("message", "Desktop declined."))
                    val port = reply.optInt("port")
                    val token = reply.optString("token")
                    if (port !in 1..65535 || token.isBlank()) throw IllegalStateException("No screen connection.")
                    val active = openDisplaySocket(host.trim(), port, fingerprint)
                    current = active
                    socket = active
                    val output = active.outputStream
                    output.write((org.json.JSONObject().put("kind", "mirror.hello").put("token", token).toString() + "\n").toByteArray(java.nio.charset.StandardCharsets.UTF_8))
                    output.flush()
                    val input = active.inputStream
                    val header = ByteArray(10)
                    var statStart = System.nanoTime()
                    var statFrames = 0
                    var statBytes = 0L
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) {
                        val link = if (usbHost.isNotBlank()) "USB link" else "network link"
                        status = "Connected · ${reply.optString("mode", "screen")} · ${config.profile} · $link"
                    }
                    while (running) {
                        readFully(input, header)
                        if (header[0] != 'L'.code.toByte() || header[1] != '2'.code.toByte() || header[2] != 'L'.code.toByte() || header[3] != 'F'.code.toByte()) throw IllegalStateException("Bad frame header.")
                        val frameType = header[5].toInt() and 0xFF
                        val size = ((header[6].toInt() and 0xFF) shl 24) or ((header[7].toInt() and 0xFF) shl 16) or ((header[8].toInt() and 0xFF) shl 8) or (header[9].toInt() and 0xFF)
                        if (size < 0 || size > 8 * 1024 * 1024) throw IllegalStateException("Frame is too large.")
                        val payload = ByteArray(size)
                        readFully(input, payload)
                        if (frameType == MirrorFrame.EVENT) {
                            val event = runCatching { org.json.JSONObject(String(payload, Charsets.UTF_8)) }.getOrNull() ?: continue
                            if (event.optString("kind") == "stream.stats") {
                                val text = "Desktop reports ${event.optDouble("fps", 0.0)} fps · ${event.optDouble("mbps", 0.0)} Mbps · ${event.optInt("width")}x${event.optInt("height")} · ${event.optString("profile", config.profile)}"
                                kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { remoteStats = text }
                            } else if (event.optString("kind") == "control.error") {
                                val message = event.optString("message", "Input was not accepted.")
                                kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { status = message }
                            }
                            continue
                        }
                        if (frameType != MirrorFrame.VIDEO) continue
                        val bmp = android.graphics.BitmapFactory.decodeByteArray(payload, 0, payload.size)
                        if (bmp != null) {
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
                            kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) {
                                frame = bmp
                                frameWidth = bmp.width
                                frameHeight = bmp.height
                                if (elapsed > 0.2) {
                                    localFps = measuredFps
                                    localMbps = measuredMbps
                                }
                            }
                        }
                    }
                } catch (error: Throwable) {
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) {
                        if (running) status = "Failed: ${error.message ?: "unknown"}"
                    }
                } finally {
                    runCatching { current?.close() }
                    if (socket === current) socket = null
                    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Main) { running = false }
                }
            }
        }
    }

    LaunchedEffect(autoStart) {
        if (autoStart) {
            onAutoHandled()
            if (connected) startViewing()
        }
    }

    val streamAspect = if (frameWidth > 0 && frameHeight > 0) {
        frameWidth.toFloat() / frameHeight.toFloat()
    } else {
        16f / 9f
    }
    val viewAspect = streamAspect.coerceIn(0.42f, 2.4f)
    val portraitStream = frameWidth > 0 && frameWidth < frameHeight

    SectionCard(if (running) "Viewing desktop" else "Not viewing", status)
    if (frame != null) {
        Text(
            if (portraitStream) "Portrait · auto rotate" else "Landscape · auto rotate",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.primary,
        )
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .then(
                    if (fullscreen) Modifier.height(640.dp)
                    else Modifier.aspectRatio(viewAspect)
                )
                .background(androidx.compose.ui.graphics.Color.Black)
                .pointerInput(Unit) {
                    detectTransformGestures { _, pan, gestureZoom, _ ->
                        zoom = (zoom * gestureZoom).coerceIn(1f, 4f)
                        panX = (panX + pan.x).coerceIn(-1600f, 1600f)
                        panY = (panY + pan.y).coerceIn(-1600f, 1600f)
                    }
                },
        ) {
            androidx.compose.foundation.Image(
                bitmap = frame!!.asImageBitmap(),
                contentDescription = "Desktop screen",
                modifier = Modifier.fillMaxSize().graphicsLayer(
                    scaleX = zoom,
                    scaleY = zoom,
                    translationX = panX,
                    translationY = panY,
                ),
                contentScale = if (fillMode) androidx.compose.ui.layout.ContentScale.Crop else androidx.compose.ui.layout.ContentScale.Fit,
            )
        }
        Text(
            "Measured: ${"%.1f".format(localFps)} fps · ${"%.2f".format(localMbps)} Mbps · ${frameWidth}x${frameHeight} · JPEG stream",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (remoteStats.isNotBlank()) {
            Text(remoteStats, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Button(
            onClick = startViewing,
            enabled = connected && !running && host.isNotBlank() && fingerprint.isNotBlank(),
            modifier = Modifier.weight(1f),
        ) { Text(if (running) "Viewing" else "View desktop") }
        if (running) {
            OutlinedButton(onClick = { stopViewing() }, modifier = Modifier.weight(1f)) { Text("Stop") }
        }
    }
    if (frame != null) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { fullscreen = !fullscreen }, modifier = Modifier.weight(1f)) {
                Text(if (fullscreen) "Exit fullscreen" else "Fullscreen")
            }
            OutlinedButton(onClick = { fillMode = !fillMode }, modifier = Modifier.weight(1f)) {
                Text(if (fillMode) "Fit to screen" else "Fill screen")
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { zoom = (zoom - 0.25f).coerceAtLeast(1f); if (zoom == 1f) { panX = 0f; panY = 0f } }, modifier = Modifier.weight(1f)) { Text("Zoom −") }
            OutlinedButton(onClick = { zoom = 1f; panX = 0f; panY = 0f }, modifier = Modifier.weight(1f)) { Text("Reset view") }
            OutlinedButton(onClick = { zoom = (zoom + 0.25f).coerceAtMost(4f) }, modifier = Modifier.weight(1f)) { Text("Zoom +") }
        }
    }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Brightness", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
        TextButton(onClick = {
            brightness = -1f
            activity?.window?.let { window ->
                window.attributes = window.attributes.apply { screenBrightness = -1f }
            }
        }) { Text("System") }
    }
    Slider(
        value = if (brightness < 0f) 0.5f else brightness,
        onValueChange = { value ->
            brightness = value.coerceIn(0.05f, 1f)
            activity?.window?.let { window ->
                window.attributes = window.attributes.apply { screenBrightness = brightness }
            }
        },
        valueRange = 0.05f..1f,
    )
}

private fun readFully(input: java.io.InputStream, buffer: ByteArray) {
    var offset = 0
    while (offset < buffer.size) {
        val read = input.read(buffer, offset, buffer.size - offset)
        if (read < 0) throw java.io.IOException("Connection closed.")
        offset += read
    }
}

private fun openMirrorSocket(host: String, port: Int, fingerprint: String): javax.net.ssl.SSLSocket {
    val expectedPin = fingerprint.filter { it.isDigit() || it.lowercaseChar() in 'a'..'f' }.lowercase()
    val trustManager = object : javax.net.ssl.X509TrustManager {
        override fun getAcceptedIssuers(): Array<java.security.cert.X509Certificate> = emptyArray()
        override fun checkClientTrusted(chain: Array<java.security.cert.X509Certificate>, authType: String) = Unit
        override fun checkServerTrusted(chain: Array<java.security.cert.X509Certificate>, authType: String) {
            if (chain.isEmpty()) throw java.security.cert.CertificateException("No certificate.")
            val actual = java.security.MessageDigest.getInstance("SHA-256").digest(chain[0].encoded).joinToString("") { "%02x".format(it) }
            if (!java.security.MessageDigest.isEqual(actual.toByteArray(), expectedPin.toByteArray())) throw java.security.cert.CertificateException("Fingerprint mismatch.")
        }
    }
    val tls = javax.net.ssl.SSLContext.getInstance("TLS")
    tls.init(null, arrayOf(trustManager), java.security.SecureRandom())
    val raw = java.net.Socket()
    raw.connect(java.net.InetSocketAddress(host, port), 6000)
    val secure = tls.socketFactory.createSocket(raw, host, port, true) as javax.net.ssl.SSLSocket
    secure.startHandshake()
    return secure
}

@Composable
private fun MorePage(onNavigate: (String) -> Unit) {
    listOf("Display", "Photos", "Screen", "Desktop", "Notifications", "Clipboard", "Settings", "About").forEach { destination ->
        Card(modifier = Modifier.fillMaxWidth().clickable { onNavigate(destination) }) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                DestinationIcon(destination)
                Text(destination, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun AppIconImage(packageName: String, size: androidx.compose.ui.unit.Dp) {
    val context = LocalContext.current
    val bitmap = remember(packageName) {
        runCatching {
            val encoded = InstalledApps.iconBase64(context, packageName)
            if (encoded.isBlank()) null
            else {
                val bytes = android.util.Base64.decode(encoded, android.util.Base64.DEFAULT)
                android.graphics.BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
            }
        }.getOrNull()
    }
    if (bitmap != null) {
        androidx.compose.foundation.Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = null,
            modifier = Modifier.size(size),
        )
    } else {
        Box(
            modifier = Modifier
                .size(size)
                .background(MaterialTheme.colorScheme.surfaceVariant, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                packageName.take(1).uppercase(),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun AboutPage(onOpenLink: (String) -> Unit) {
    SectionCard("Link to Linux · ${BuildConfig.VERSION_NAME}")
    SectionCard("Built by Young Jay · YoungTechsperts")
    Button(onClick = { onOpenLink("https://github.com/Youngjay42-real") }, modifier = Modifier.fillMaxWidth()) { Text("GitHub profile") }
    Button(onClick = { onOpenLink("https://youngai.site") }, modifier = Modifier.fillMaxWidth()) { Text("Visit youngai.site") }
}

@Composable
private fun SectionCard(title: String, description: String = "") {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            if (description.isNotBlank()) {
                Text(description, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

private fun pairingErrorMessage(error: Throwable, host: String, port: Int): String {
    val cause = generateSequence(error) { it.cause }.toList()
    return when {
        cause.any { it is ConnectException } -> "The desktop refused the connection at $host:$port. Restart pairing and scan the QR for the connection you are using (Wi-Fi, Ethernet, or USB / wired). Allow incoming TCP port 44888 through the desktop firewall."
        cause.any { it is SocketTimeoutException } -> "The desktop did not respond. Check that it is awake, both devices are on the same network, and pairing is still active; then scan a fresh QR code."
        cause.any { it is CertificateException } -> error.message ?: "The desktop certificate did not match. Stop pairing and scan the current desktop QR code again."
        else -> error.message ?: "Pairing failed. Start a fresh pairing session on the desktop and scan its QR code again."
    }
}

private fun requestPairing(host: String, port: Int, code: String, fingerprint: String, deviceId: String, context: Context, reconnectToken: String = ""): Result<LiveLinkSession> = runCatching {
    require(host.isNotBlank()) { "Enter the desktop IP address." }
    require(port in 1..65535) { "Enter a valid port." }
    require((code.length == 6 && code.all(Char::isDigit)) || reconnectToken.isNotBlank()) { "Enter the 6 digit pairing code." }
    val expectedPin = fingerprint.filter { it.isDigit() || it.lowercaseChar() in 'a'..'f' }.lowercase()
    require(expectedPin.length == 64) { "Scan the QR code or enter the complete 64 character SHA-256 fingerprint." }

    val trustManager = object : X509TrustManager {
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) = Unit
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
            if (chain.isEmpty()) throw CertificateException("Desktop did not provide a certificate.")
            val actualPin = MessageDigest.getInstance("SHA-256").digest(chain[0].encoded).joinToString("") { "%02x".format(it) }
            if (!MessageDigest.isEqual(actualPin.toByteArray(), expectedPin.toByteArray())) {
                throw CertificateException("Certificate fingerprint does not match the desktop. Pairing stopped.")
            }
        }
    }
    val tls = SSLContext.getInstance("TLS")
    tls.init(null, arrayOf(trustManager), SecureRandom())
    val raw = Socket()
    raw.connect(InetSocketAddress(host, port), 6000)
    raw.soTimeout = 8000
    val secure = tls.socketFactory.createSocket(raw, host, port, true) as SSLSocket
    secure.startHandshake()
    val session = LiveLinkSession(secure)
    try {
        val request = JSONObject()
            .put("kind", "pairing.request")
            .put("protocol_version", "1.0.0")
            .put("device_id", deviceId)
            .put("device_name", "${Build.MANUFACTURER} ${Build.MODEL}".take(80))
            .put("pairing_code", code)
            .put("reconnect_token", reconnectToken)
            .put("device_status", readPhoneStatus(context).put("clipboard_enabled", context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).getBoolean("clipboard_sync", false)))
            .put("clipboard_enabled", context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE).getBoolean("clipboard_sync", false))
        val payload = session.exchange(request)
        if (payload.optString("kind") != "pairing.accept") throw java.io.IOException(payload.optString("message", "Pairing was rejected by the desktop."))
        if (payload.optString("protocol_version") != "1.0.0") throw java.io.IOException("The desktop is using an unsupported pairing protocol.")
        session.desktopName = payload.optString("desktop_name").ifBlank { "Linux desktop" }
        session.reconnectToken = payload.optString("reconnect_token")
        if (session.reconnectToken.isBlank()) throw java.io.IOException("Desktop did not save this device for reconnecting.")
        payload.optJSONObject("desktop_status")?.let { session.latestDesktopStatus = DesktopStatus.fromJson(it) }
        session
    } catch (error: Throwable) {
        session.close()
        throw error
    }
}

internal fun readPhoneStatus(context: Context): JSONObject {
    val batteryIntent = context.registerReceiver(null, android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED))
    val level = batteryIntent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
    val scale = batteryIntent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
    val percent = if (level >= 0 && scale > 0) (level * 100 / scale).coerceIn(0, 100) else 0
    val plugged = (batteryIntent?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
    val root = Environment.getDataDirectory()
    val stats = android.os.StatFs(root.path)
    val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager
    val capabilities = connectivity?.let { it.getNetworkCapabilities(it.activeNetwork) }
    val wifiConnected = capabilities?.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI) == true
    val wifiEnabled = runCatching {
        (context.applicationContext.getSystemService(Context.WIFI_SERVICE) as? android.net.wifi.WifiManager)?.isWifiEnabled
    }.getOrNull() ?: false
    val cellularConnected = capabilities?.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR) == true
    val operatorName = runCatching {
        (context.getSystemService(Context.TELEPHONY_SERVICE) as? android.telephony.TelephonyManager)
            ?.networkOperatorName?.trim().orEmpty()
    }.getOrDefault("")
    val bluetoothEnabled = runCatching {
        (context.getSystemService(Context.BLUETOOTH_SERVICE) as? android.bluetooth.BluetoothManager)
            ?.adapter?.isEnabled
    }.getOrNull()
    val status = JSONObject()
        .put("kind", "device.status")
        .put("battery_percent", percent)
        .put("charging", plugged)
        .put("storage_total_bytes", stats.totalBytes)
        .put("storage_free_bytes", stats.availableBytes)
        .put("model", "${Build.MANUFACTURER} ${Build.MODEL}".take(100))
        .put("wifi_enabled", wifiEnabled)
        .put("wifi_connected", wifiConnected)
        .put("cellular_state", if (cellularConnected) "connected" else "disconnected")
        .put("android_version", Build.VERSION.RELEASE.take(40))
        .put("apps_supported", true)
        .put("control_ready", PhoneControlService.ready(context))
        .put(
            "control_allowed",
            context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .getBoolean("allow_desktop_control", false),
        )
        .put("screen_share_active", ScreenShareStatus.active.value)
    if (operatorName.isNotBlank()) status.put("network_operator", operatorName.take(80))
    if (bluetoothEnabled != null) status.put("bluetooth_enabled", bluetoothEnabled)
    return status
}

private fun requestBackgroundConnectionExemption(context: Context) {
    val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !power.isIgnoringBatteryOptimizations(context.packageName)) {
        runCatching {
            context.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}")))
        }
    }
}

internal fun hasPhonePhotoAccess(context: Context): Boolean {
    if (context.checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) == android.content.pm.PackageManager.PERMISSION_GRANTED) return true
    return Build.VERSION.SDK_INT >= 34 && context.checkSelfPermission(Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED) == android.content.pm.PackageManager.PERMISSION_GRANTED
}

@Suppress("DEPRECATION")
internal fun postTransferNotification(context: Context, title: String, message: String) {
    val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
    val channelId = "linktolinux-transfers"
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        manager.createNotificationChannel(
            android.app.NotificationChannel(channelId, "File transfers", android.app.NotificationManager.IMPORTANCE_DEFAULT)
                .apply { description = "Confirms files received by a paired device." },
        )
    }
    val notification = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        android.app.Notification.Builder(context, channelId)
    } else {
        android.app.Notification.Builder(context)
    }
        .setSmallIcon(android.R.drawable.stat_sys_download_done)
        .setContentTitle(title)
        .setContentText(message)
        .setAutoCancel(true)
        .build()
    manager.notify((System.currentTimeMillis() % Int.MAX_VALUE).toInt(), notification)
}

data class DesktopStatus(
    val deviceName: String,
    val model: String,
    val batteryPercent: Int?,
    val charging: Boolean,
    val storageTotalBytes: Long,
    val storageFreeBytes: Long,
    val remoteInputAvailable: Boolean,
    val remoteInputEnabled: Boolean,
    val screenShareEnabled: Boolean,
) {
    companion object {
        fun fromJson(value: JSONObject) = DesktopStatus(
            deviceName = value.optString("device_name", "Linux desktop"),
            model = value.optString("model", "Linux"),
            batteryPercent = if (value.isNull("battery_percent")) null else value.optInt("battery_percent"),
            charging = value.optBoolean("charging"),
            storageTotalBytes = value.optLong("storage_total_bytes"),
            storageFreeBytes = value.optLong("storage_free_bytes"),
            remoteInputAvailable = value.optBoolean("remote_input_available"),
            remoteInputEnabled = value.optBoolean("remote_input_enabled"),
            screenShareEnabled = value.optBoolean("screen_share_enabled"),
        )
    }
}

private data class RemoteInputCommand(
    val action: String,
    val dx: Int = 0,
    val dy: Int = 0,
    val button: Int = 1,
    val text: String = "",
    val key: String = "",
    val repeat: Int = 1,
)

data class DesktopFileOffer(
    val transferId: String,
    val filename: String,
    val sizeBytes: Long,
    val mimeType: String,
    val category: String,
) {
    companion object {
        fun fromJson(value: JSONObject) = DesktopFileOffer(
            transferId = value.getString("transfer_id"),
            filename = value.getString("filename"),
            sizeBytes = value.optLong("size_bytes"),
            mimeType = value.optString("mime_type", "application/octet-stream"),
            category = value.optString("category", "file"),
        )
    }
}

internal object NavigationRequest {
    val page = MutableStateFlow<String?>(null)
    val action = MutableStateFlow<String?>(null)

    fun request(target: String, pageAction: String? = null) {
        action.value = pageAction
        page.value = target
    }

    fun consume() {
        page.value = null
        action.value = null
    }
}

internal object ActiveLink {
    @Volatile var session: LiveLinkSession? = null
    @Volatile var desktopStatus: DesktopStatus? = null
    private val offers = linkedMapOf<String, DesktopFileOffer>()
    @Synchronized fun addOffer(offer: DesktopFileOffer) { offers[offer.transferId] = offer }
    @Synchronized fun removeOffer(id: String) { offers.remove(id) }
    @Synchronized fun pendingOffers(): List<DesktopFileOffer> = offers.values.toList()
}

@Composable
private fun UpdateBanner(
    info: UpdateInfo,
    onDismiss: () -> Unit,
    onDownload: () -> Unit,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
    ) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        "Update available · ${info.version}",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (info.notes.isNotBlank()) {
                        Text(
                            info.notes,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 2,
                            overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis
                        )
                    }
                    if (info.publishedAt.isNotBlank()) {
                        Text(
                            "Published ${info.publishedAt}",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    TextButton(onClick = onDismiss) {
                        Text("Later")
                    }
                    Button(onClick = onDownload, colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primary)) {
                        Text("Download update")
                    }
                }
            }
        }
    }
}
