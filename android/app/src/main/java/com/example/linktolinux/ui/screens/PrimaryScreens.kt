package com.example.linktolinux.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.example.linktolinux.DesktopFileOffer
import com.example.linktolinux.DesktopStatus
import com.example.linktolinux.FileTransferProgress
import com.example.linktolinux.InstalledApps
import com.example.linktolinux.PcFileEntry
import com.example.linktolinux.R
import com.example.linktolinux.UpdateInfo
import com.example.linktolinux.ui.components.AppCard
import com.example.linktolinux.ui.components.ConnectionCard
import com.example.linktolinux.ui.components.ConfirmationDialog
import com.example.linktolinux.ui.components.DesktopStatusCard
import com.example.linktolinux.ui.components.DeviceStatusIndicator
import com.example.linktolinux.ui.components.EmptyState
import com.example.linktolinux.ui.components.GroupedCard
import com.example.linktolinux.ui.components.InlineStatusMessage
import com.example.linktolinux.ui.components.LinkConnectionState
import com.example.linktolinux.ui.components.MenuIcon
import com.example.linktolinux.ui.components.PrimaryActionButton
import com.example.linktolinux.ui.components.RowDivider
import com.example.linktolinux.ui.components.ScreenPage
import com.example.linktolinux.ui.components.SecondaryActionButton
import com.example.linktolinux.ui.components.SectionHeader
import com.example.linktolinux.ui.components.SettingsRow
import com.example.linktolinux.ui.components.TransferProgressItem
import com.example.linktolinux.ui.components.UpdateBanner
import com.example.linktolinux.ui.components.formatFileSize
import com.example.linktolinux.ui.theme.Dim
import com.example.linktolinux.ui.theme.LinkTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

// ---------------------------------------------------------------------------
// Home
// ---------------------------------------------------------------------------

@Composable
internal fun HomeScreen(
    insets: PaddingValues,
    desktopName: String,
    connected: Boolean,
    connecting: Boolean,
    connectionMessage: String,
    connectionIsError: Boolean,
    transferMessage: String,
    transferProgress: FileTransferProgress?,
    onCancelTransfer: () -> Unit = {},
    desktopStatus: DesktopStatus?,
    updateInfo: UpdateInfo?,
    onDismissUpdate: () -> Unit,
    onDownloadUpdate: () -> Unit,
    onPair: () -> Unit,
    onReconnect: () -> Unit,
    onOpenDevices: () -> Unit,
    onLockDesktop: () -> Unit,
    onNavigate: (String) -> Unit,
) {
    ScreenPage(insets = insets) {
        updateInfo?.let { info ->
            UpdateBanner(
                version = info.version,
                notes = info.notes,
                publishedAt = info.publishedAt,
                onDownload = onDownloadUpdate,
                onDismiss = onDismissUpdate,
            )
        }

        ConnectionCard(
            desktopName = desktopName,
            connected = connected,
            connecting = connecting,
            errorMessage = if (connectionIsError && connectionMessage.isNotBlank()) connectionMessage else null,
            onPair = onPair,
            onReconnect = onReconnect,
            onOpenDevices = onOpenDevices,
            onLockDesktop = onLockDesktop,
            lockEnabled = connected,
        )

        DesktopStatusCard(status = desktopStatus, connected = connected)

        SectionHeader(title = "Transfers")
        if (transferProgress != null) {
            TransferProgressItem(
                filename = transferProgress.filename,
                direction = transferProgress.direction,
                transferredBytes = transferProgress.transferredBytes,
                totalBytes = transferProgress.totalBytes,
                startedAtMillis = transferProgress.startedAtMillis,
                onCancel = onCancelTransfer,
            )
        } else {
            AppCard(contentPadding = PaddingValues(14.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Column(
                        modifier = Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Text(
                            text = "No active transfers",
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            text = "Send files or photos to your desktop.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    SecondaryActionButton(
                        text = "Send files",
                        onClick = { onNavigate("Files") },
                        modifier = Modifier.heightIn(min = 40.dp),
                    )
                }
            }
        }
        if (transferMessage.isNotBlank()) {
            InlineStatusMessage(
                text = transferMessage,
                isError = transferMessage.startsWith("Transfer failed") ||
                    transferMessage.startsWith("Receive failed") ||
                    transferMessage.startsWith("Lock failed") ||
                    transferMessage.startsWith("Desktop disconnected"),
            )
        }

        SectionHeader(title = "Quick actions")
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(Dim.Medium),
        ) {
            QuickAction(
                title = "Phone window",
                subtitle = "Show this phone",
                painter = R.drawable.ic_nav_display,
                modifier = Modifier.weight(1f),
                onClick = { onNavigate("Display") },
            )
            QuickAction(
                title = "View desktop",
                subtitle = "Look at your PC",
                painter = R.drawable.ic_nav_devices,
                modifier = Modifier.weight(1f),
                onClick = { onNavigate("Desktop") },
            )
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(Dim.Medium),
        ) {
            QuickAction(
                title = "Remote",
                subtitle = "Touchpad and keys",
                painter = R.drawable.ic_nav_remote,
                modifier = Modifier.weight(1f),
                onClick = { onNavigate("Remote") },
            )
            QuickAction(
                title = "Photos",
                subtitle = "Send and save photos",
                painter = R.drawable.ic_nav_photos,
                modifier = Modifier.weight(1f),
                onClick = { onNavigate("Photos") },
            )
        }
    }
}

@Composable
private fun QuickAction(
    title: String,
    subtitle: String,
    painter: Int,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    AppCard(
        modifier = modifier,
        onClick = onClick,
        contentPadding = PaddingValues(14.dp),
    ) {
        Box(
            modifier = Modifier
                .size(36.dp)
                .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(10.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                painter = painterResource(painter),
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(Dim.Icon),
            )
        }
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Devices and pairing
// ---------------------------------------------------------------------------

@Composable
fun DevicesScreen(
    insets: PaddingValues,
    host: String,
    onHostChange: (String) -> Unit,
    port: String,
    onPortChange: (String) -> Unit,
    code: String,
    onCodeChange: (String) -> Unit,
    fingerprint: String,
    onFingerprintChange: (String) -> Unit,
    desktopName: String,
    connected: Boolean,
    isPairing: Boolean,
    message: String,
    isError: Boolean,
    onForget: () -> Unit,
    onReconnect: () -> Unit,
    onScan: () -> Unit,
    onPair: () -> Unit,
) {
    var showForgetDialog by remember { mutableStateOf(false) }
    if (showForgetDialog) {
        ConfirmationDialog(
            title = "Forget this desktop?",
            message = "This phone will remove the saved desktop details and stop the secure link. You can pair again later.",
            confirmLabel = "Forget",
            onConfirm = {
                showForgetDialog = false
                onForget()
            },
            onDismiss = { showForgetDialog = false },
        )
    }

    ScreenPage(insets = insets) {
        if (desktopName.isNotBlank()) {
            SectionHeader(title = "Saved desktop")
            AppCard {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(44.dp)
                            .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(12.dp)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            painter = painterResource(R.drawable.ic_nav_display),
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.size(24.dp),
                        )
                    }
                    Column(
                        modifier = Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        Text(
                            text = desktopName,
                            style = MaterialTheme.typography.titleMedium,
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        DeviceStatusIndicator(
                            state = when {
                                connected -> LinkConnectionState.Connected
                                isPairing -> LinkConnectionState.Connecting
                                isError -> LinkConnectionState.Error
                                else -> LinkConnectionState.Offline
                            },
                        )
                    }
                }
                if (!connected) {
                    PrimaryActionButton(
                        text = if (isPairing) "Connecting…" else "Reconnect",
                        onClick = onReconnect,
                        enabled = !isPairing,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                SecondaryActionButton(
                    text = "Forget this desktop",
                    onClick = { showForgetDialog = true },
                    enabled = !isPairing,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }

        SectionHeader(title = "Pair a desktop")
        PrimaryActionButton(
            text = "Scan desktop QR code",
            onClick = onScan,
            enabled = !isPairing,
            modifier = Modifier.fillMaxWidth(),
            leadingIcon = {
                Icon(
                    painter = painterResource(R.drawable.ic_nav_display),
                    contentDescription = null,
                    modifier = Modifier.size(Dim.Icon),
                )
            },
        )
        Text(
            text = "Open pairing on the desktop, then scan its QR code.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        SectionHeader(title = "Manual pairing")
        AppCard {
            OutlinedTextField(
                value = host,
                onValueChange = onHostChange,
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Desktop IP address") },
                placeholder = { Text("192.168.1.20 or USB address") },
                singleLine = true,
                enabled = !isPairing,
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedTextField(
                    value = port,
                    onValueChange = { onPortChange(it.filter(Char::isDigit).take(5)) },
                    modifier = Modifier.weight(0.8f),
                    label = { Text("Port") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    enabled = !isPairing,
                )
                OutlinedTextField(
                    value = code,
                    onValueChange = { onCodeChange(it.filter(Char::isDigit).take(6)) },
                    modifier = Modifier.weight(1.2f),
                    label = { Text("6-digit code") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    singleLine = true,
                    enabled = !isPairing,
                )
            }
            OutlinedTextField(
                value = fingerprint,
                onValueChange = { value ->
                    onFingerprintChange(
                        value.filter {
                            it.isDigit() || it.lowercaseChar() in 'a'..'f' || it == ':' || it == ' ' || it == '-'
                        },
                    )
                },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Certificate fingerprint") },
                placeholder = { Text("Scan the QR code or paste the fingerprint") },
                supportingText = { Text("Used to verify your desktop before pairing.") },
                minLines = 2,
                maxLines = 4,
                enabled = !isPairing,
            )
            PrimaryActionButton(
                text = if (isPairing) "Pairing…" else "Pair securely",
                onClick = onPair,
                enabled = !isPairing && host.isNotBlank() && code.length == 6 && fingerprint.isNotBlank(),
                modifier = Modifier.fillMaxWidth(),
            )
            if (isPairing) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                    Text(
                        text = "Connecting securely…",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (message.isNotBlank()) {
                InlineStatusMessage(
                    text = message,
                    isError = isError,
                    isSuccess = !isError && (
                        message.startsWith("Connected") ||
                            message.startsWith("Reconnected") ||
                            message.startsWith("Desktop details scanned")
                        ),
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Remote control
// ---------------------------------------------------------------------------

@Composable
private fun RemoteTouchpad(
    modifier: Modifier = Modifier,
    onInput: (String, Int, Int, Int, String, String, Int) -> Unit,
) {
    val density = LocalDensity.current.density
    val lastMoveAt = remember { longArrayOf(0L) }
    val shape = RoundedCornerShape(Dim.CardRadius)
    Box(
        modifier = modifier
            .clip(shape)
            .background(Color(0xFF161A20))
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
            text = "Move · tap = click\n2 fingers = scroll · 2-finger tap = right click",
            color = Color(0xFF9CA3AF),
            style = MaterialTheme.typography.bodySmall,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(16.dp),
        )
    }
}

@Composable
private fun RemoteControls(
    onInput: (String, Int, Int, Int, String, String, Int) -> Unit,
) {
    var draft by remember { mutableStateOf(TextFieldValue("")) }
    var committed by remember { mutableStateOf("") }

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

    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        SecondaryActionButton(
            text = "Left click",
            onClick = { onInput("click", 0, 0, 1, "", "", 1) },
            modifier = Modifier.weight(1f),
        )
        SecondaryActionButton(
            text = "Right click",
            onClick = { onInput("click", 0, 0, 3, "", "", 1) },
            modifier = Modifier.weight(1f),
        )
    }
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        SecondaryActionButton(
            text = "Backspace",
            onClick = {
                val current = draft.text
                if (current.isNotEmpty()) {
                    pushText(current.dropLast(1))
                    draft = TextFieldValue(committed)
                } else {
                    onInput("key", 0, 0, 1, "", "Backspace", 1)
                }
            },
            modifier = Modifier.weight(1f),
        )
        SecondaryActionButton(
            text = "Enter",
            onClick = { submitEnter(draft.text) },
            modifier = Modifier.weight(1f),
        )
    }
    AppCard {
        Text(
            text = "Live keyboard",
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.onSurface,
        )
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
            label = { Text("Live keyboard") },
            placeholder = { Text("Type on your desktop…") },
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

@Composable
private fun RemoteUnavailable(
    title: String,
    message: String,
) {
    AppCard {
        Text(
            text = title,
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.onSurface,
        )
        Text(
            text = message,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
fun RemoteScreen(
    insets: PaddingValues,
    connected: Boolean,
    available: Boolean,
    enabled: Boolean,
    statusMessage: String,
    fullScreen: Boolean,
    onToggleFullScreen: () -> Unit,
    onInput: (String, Int, Int, Int, String, String, Int) -> Unit,
) {
    if (fullScreen) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(insets)
                .padding(horizontal = 12.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "Remote control",
                        style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    DeviceStatusIndicator(
                        state = when {
                            connected && available && enabled -> LinkConnectionState.Connected
                            connected -> LinkConnectionState.Error
                            else -> LinkConnectionState.Offline
                        },
                    )
                }
                TextButton(onClick = onToggleFullScreen) {
                    Text("Exit full screen")
                }
            }
            if (statusMessage.isNotBlank()) {
                InlineStatusMessage(text = statusMessage, isError = true)
            }
            if (!connected) {
                RemoteUnavailable("Desktop disconnected", "Reconnect to your paired desktop before sending pointer or keyboard input.")
                return@Column
            }
            if (!available) {
                RemoteUnavailable("Desktop input support unavailable", "Install and start ydotool on Wayland, or install xdotool on X11. Then reopen Remote.")
                return@Column
            }
            if (!enabled) {
                RemoteUnavailable("Remote input is off", "Enable remote input in the desktop app, then reopen Remote.")
                return@Column
            }
            RemoteTouchpad(
                modifier = Modifier.fillMaxWidth().weight(1f),
                onInput = onInput,
            )
            RemoteControls(onInput = onInput)
        }
        return
    }

    ScreenPage(insets = insets) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            DeviceStatusIndicator(
                state = when {
                    connected && available && enabled -> LinkConnectionState.Connected
                    connected -> LinkConnectionState.Error
                    else -> LinkConnectionState.Offline
                },
            )
            TextButton(onClick = onToggleFullScreen) {
                Text("Full screen")
            }
        }
        if (statusMessage.isNotBlank()) {
            InlineStatusMessage(text = statusMessage, isError = true)
        }
        if (!connected) {
            RemoteUnavailable("Desktop disconnected", "Reconnect to your paired desktop before sending pointer or keyboard input.")
            return@ScreenPage
        }
        if (!available) {
            RemoteUnavailable("Desktop input support unavailable", "Install and start ydotool on Wayland, or install xdotool on X11. Then reopen Remote.")
            return@ScreenPage
        }
        if (!enabled) {
            RemoteUnavailable("Remote input is off", "Enable remote input in the desktop app, then reopen Remote.")
            return@ScreenPage
        }
        RemoteTouchpad(
            modifier = Modifier.fillMaxWidth().height(300.dp),
            onInput = onInput,
        )
        RemoteControls(onInput = onInput)
    }
}

// ---------------------------------------------------------------------------
// Files and Photos
// ---------------------------------------------------------------------------

@Composable
internal fun FilesScreen(
    insets: PaddingValues,
    desktopName: String,
    transferMessage: String,
    connected: Boolean,
    onChoose: () -> Unit,
    transferProgress: FileTransferProgress?,
    onCancelTransfer: () -> Unit = {},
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
    Box(
        modifier = Modifier.fillMaxSize().padding(insets),
        contentAlignment = Alignment.TopCenter,
    ) {
        LazyColumn(
            modifier = Modifier.fillMaxWidth().widthIn(max = Dim.MaxContentWidth).fillMaxSize(),
            contentPadding = PaddingValues(horizontal = Dim.ScreenPadding, vertical = Dim.Medium),
            verticalArrangement = Arrangement.spacedBy(Dim.Medium),
        ) {
            if (transferProgress != null) {
                item(key = "active-transfer") {
                    TransferProgressItem(
                        filename = transferProgress.filename,
                        direction = transferProgress.direction,
                        transferredBytes = transferProgress.transferredBytes,
                        totalBytes = transferProgress.totalBytes,
                        startedAtMillis = transferProgress.startedAtMillis,
                        onCancel = onCancelTransfer,
                    )
                }
            }

            if (photos) {
                item(key = "photo-browsing") {
                    Column(verticalArrangement = Arrangement.spacedBy(Dim.Small)) {
                        SectionHeader(title = "Desktop photo browsing")
                        AppCard {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Text(
                                    text = "Photo access",
                                    style = MaterialTheme.typography.titleSmall,
                                    color = MaterialTheme.colorScheme.onSurface,
                                    modifier = Modifier.weight(1f),
                                )
                                Text(
                                    text = if (phonePhotoAccess) "Enabled" else "Not enabled",
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (phonePhotoAccess) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Text(
                                text = "Let your desktop view recent photos and save the ones you choose to share.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            SecondaryActionButton(
                                text = if (phonePhotoAccess) "Photo access enabled" else "Allow desktop photo browsing",
                                onClick = onGrantPhonePhotoAccess,
                                enabled = !phonePhotoAccess,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                }
            }

            item(key = "send-action") {
                Column(verticalArrangement = Arrangement.spacedBy(Dim.Small)) {
                    if (connected && desktopName.isNotBlank()) {
                        Text(
                            text = if (photos) "Send photos to $desktopName" else "Send files to $desktopName",
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }
                    if (!connected) {
                        InlineStatusMessage(
                            text = "Connect to a desktop in Devices before sending.",
                            isError = false,
                        )
                    }
                    PrimaryActionButton(
                        text = if (photos) "Choose photos" else "Choose files",
                        onClick = onChoose,
                        enabled = connected,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            if (!photos) {
                item(key = "pc-header") {
                    SectionHeader(title = "From PC")
                }
                if (pcStatus.isNotBlank()) {
                    item(key = "pc-status") {
                        Text(
                            text = pcStatus,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
                item(key = "pc-actions") {
                    Column(verticalArrangement = Arrangement.spacedBy(Dim.Small)) {
                        SecondaryActionButton(
                            text = if (pcEntries.isEmpty()) "Browse PC files" else "Refresh folder",
                            onClick = { onLoadPcFolder(pcPath) },
                            enabled = connected,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        if (pcPath.isNotBlank()) {
                            SecondaryActionButton(
                                text = "Back to parent folder",
                                onClick = { onLoadPcFolder(pcPath.substringBeforeLast('/', "")) },
                                enabled = connected,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                }
                items(pcEntries, key = { "pc:${it.path.ifBlank { it.name }}:${it.dir}" }) { entry ->
                    PcEntryCard(
                        entry = entry,
                        connected = connected,
                        onOpen = { onOpenPcEntry(entry) },
                    )
                }
            }

            item(key = "offers-header") {
                SectionHeader(title = if (photos) "Photo offers" else "Ready to receive")
            }
            if (offers.isEmpty()) {
                item(key = "offers-empty") {
                    if (photos) {
                        EmptyState(
                            icon = {
                                Icon(
                                    painter = painterResource(R.drawable.ic_nav_photos),
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(Dim.Icon),
                                )
                            },
                            title = "No incoming photos",
                            message = "Photos offered by your desktop will appear here.",
                        )
                    } else {
                        EmptyState(
                            icon = {
                                Icon(
                                    painter = painterResource(R.drawable.ic_nav_folder),
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.size(Dim.Icon),
                                )
                            },
                            title = "No incoming files",
                            message = "Files offered by your desktop will appear here.",
                        )
                    }
                }
            } else {
                items(offers, key = { "offer:${it.transferId}" }) { offer ->
                    IncomingFileCard(
                        offer = offer,
                        connected = connected,
                        onReceive = { onReceiveOffer(offer) },
                    )
                }
            }

            if (transferMessage.isNotBlank()) {
                item(key = "transfer-message") {
                    InlineStatusMessage(
                        text = transferMessage,
                        isError = transferMessage.startsWith("Transfer failed") ||
                            transferMessage.startsWith("Receive failed") ||
                            transferMessage.startsWith("Could not") ||
                            transferMessage.startsWith("Desktop disconnected"),
                    )
                }
            }
        }
    }
}

@Composable
private fun PcEntryCard(
    entry: PcFileEntry,
    connected: Boolean,
    onOpen: () -> Unit,
) {
    AppCard(contentPadding = PaddingValues(12.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                modifier = Modifier
                    .size(38.dp)
                    .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(10.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    painter = painterResource(if (entry.dir) R.drawable.ic_nav_folder else R.drawable.ic_nav_photos),
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(Dim.Icon),
                )
            }
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                Text(
                    text = entry.name,
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (!entry.dir) {
                    Text(
                        text = formatFileSize(entry.size),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            SecondaryActionButton(
                text = if (entry.dir) "Open" else "Get",
                onClick = onOpen,
                enabled = connected,
                modifier = Modifier.heightIn(min = 40.dp),
            )
        }
    }
}

@Composable
private fun IncomingFileCard(
    offer: DesktopFileOffer,
    connected: Boolean,
    onReceive: () -> Unit,
) {
    AppCard(contentPadding = PaddingValues(14.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                modifier = Modifier
                    .size(40.dp)
                    .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(10.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    painter = painterResource(if (offer.category.equals("photo", true)) R.drawable.ic_nav_photos else R.drawable.ic_nav_folder),
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(Dim.Icon),
                )
            }
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Text(
                    text = offer.filename,
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = "${offer.category.replaceFirstChar { it.uppercase() }} · ${formatFileSize(offer.sizeBytes)}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        PrimaryActionButton(
            text = "Save to phone",
            onClick = onReceive,
            enabled = connected,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

// ---------------------------------------------------------------------------
// More
// ---------------------------------------------------------------------------

@Composable
fun MoreScreen(
    insets: PaddingValues,
    onNavigate: (String) -> Unit,
) {
    val destinations = listOf(
        Triple("Display", "Use your phone screen on the desktop", R.drawable.ic_nav_display),
        Triple("Photos", "Send and share photos", R.drawable.ic_nav_photos),
        Triple("Screen", "Share your Android screen", R.drawable.ic_nav_phone),
        Triple("Remote", "Touchpad and keyboard", R.drawable.ic_nav_remote),
        Triple("Notifications", "Forward phone notifications", 0),
        Triple("Clipboard", "Sync copied text", R.drawable.ic_nav_clipboard),
        Triple("Apps", "Open apps on this phone", R.drawable.ic_nav_apps),
        Triple("Settings", "Appearance and storage", -1),
        Triple("About", "Version and developer", -2),
    )
    ScreenPage(insets = insets) {
        SectionHeader(title = "More")
        GroupedCard {
            destinations.forEachIndexed { index, (destination, description, iconRes) ->
                SettingsRow(
                    icon = {
                        when (iconRes) {
                            0 -> Icon(
                                imageVector = Icons.Filled.Notifications,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(Dim.Icon),
                            )
                            -1 -> Icon(
                                imageVector = Icons.Filled.Settings,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(Dim.Icon),
                            )
                            -2 -> Icon(
                                imageVector = Icons.Filled.Info,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.size(Dim.Icon),
                            )
                            else -> MenuIcon(painter = painterResource(iconRes))
                        }
                    },
                    title = destination,
                    subtitle = description,
                    onClick = { onNavigate(destination) },
                )
                if (index != destinations.lastIndex) RowDivider()
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Phone apps
// ---------------------------------------------------------------------------

@Composable
fun AppsScreen(insets: PaddingValues) {
    val context = LocalContext.current
    var apps by remember { mutableStateOf<List<AppInfoRow>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var query by remember { mutableStateOf("") }
    LaunchedEffect(Unit) {
        val loaded = withContext(Dispatchers.IO) {
            InstalledApps.catalog(context).map { AppInfoRow(it.packageName, it.label) }
        }
        apps = loaded
        loading = false
    }
    val filtered = apps.filter {
        query.isBlank() ||
            it.label.contains(query, ignoreCase = true) ||
            it.packageName.contains(query, ignoreCase = true)
    }
    Box(
        modifier = Modifier.fillMaxSize().padding(insets),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .widthIn(max = Dim.MaxContentWidth)
                .fillMaxSize()
                .padding(horizontal = Dim.ScreenPadding, vertical = Dim.Medium),
            verticalArrangement = Arrangement.spacedBy(Dim.Medium),
        ) {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                placeholder = { Text("Search apps…") },
                singleLine = true,
            )
            if (loading) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                    Text(
                        text = "Loading installed apps…",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            } else {
                Text(
                    text = "${filtered.size} of ${apps.size} apps",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().weight(1f),
                    verticalArrangement = Arrangement.spacedBy(Dim.Small),
                    contentPadding = PaddingValues(bottom = Dim.Section),
                ) {
                    items(filtered, key = { it.packageName }) { app ->
                        AppCard(
                            onClick = {
                                runCatching {
                                    val intent = context.packageManager.getLaunchIntentForPackage(app.packageName)
                                    intent?.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                                    if (intent != null) context.startActivity(intent)
                                }
                            },
                            contentPadding = PaddingValues(12.dp),
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                            ) {
                                InstalledAppIcon(packageName = app.packageName, size = 40.dp)
                                Column(
                                    modifier = Modifier.weight(1f),
                                    verticalArrangement = Arrangement.spacedBy(2.dp),
                                ) {
                                    Text(
                                        text = app.label,
                                        style = MaterialTheme.typography.titleSmall,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Text(
                                        text = app.packageName,
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

private data class AppInfoRow(val packageName: String, val label: String)

@Composable
private fun InstalledAppIcon(packageName: String, size: androidx.compose.ui.unit.Dp) {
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
                .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(10.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                text = packageName.take(1).uppercase(),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}
