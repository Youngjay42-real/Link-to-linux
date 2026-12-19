package com.example.linktolinux.ui.components

import android.os.SystemClock
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.painter.Painter
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.example.linktolinux.DesktopStatus
import com.example.linktolinux.R
import com.example.linktolinux.ui.theme.Dim
import com.example.linktolinux.ui.theme.LinkTheme

// ---------------------------------------------------------------------------
// Surfaces and headings
// ---------------------------------------------------------------------------

@Composable
fun AppCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    contentPadding: PaddingValues = PaddingValues(16.dp),
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(Dim.CardRadius)
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = shape,
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, LinkTheme.colors.divider.copy(alpha = 0.7f)),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .then(
                    if (onClick != null) {
                        Modifier
                            .clip(shape)
                            .clickable(onClick = onClick)
                    } else {
                        Modifier
                    },
                )
                .padding(contentPadding),
            verticalArrangement = Arrangement.spacedBy(Dim.Small),
            content = content,
        )
    }
}

@Composable
fun SectionHeader(
    title: String,
    modifier: Modifier = Modifier,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = title,
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.onSurface,
            modifier = Modifier.weight(1f),
        )
        if (trailing != null) trailing()
    }
}

// ---------------------------------------------------------------------------
// Buttons
// ---------------------------------------------------------------------------

@Composable
fun PrimaryActionButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    leadingIcon: (@Composable () -> Unit)? = null,
) {
    Button(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.heightIn(min = Dim.TouchTarget),
        shape = RoundedCornerShape(Dim.ControlRadius),
        colors = ButtonDefaults.buttonColors(
            containerColor = MaterialTheme.colorScheme.primary,
            contentColor = MaterialTheme.colorScheme.onPrimary,
            disabledContainerColor = LinkTheme.colors.elevatedSurface,
            disabledContentColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f),
        ),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
    ) {
        if (leadingIcon != null) {
            leadingIcon()
            Spacer(Modifier.width(8.dp))
        }
        Text(text = text, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
fun SecondaryActionButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    leadingIcon: (@Composable () -> Unit)? = null,
) {
    OutlinedButton(
        onClick = onClick,
        enabled = enabled,
        modifier = modifier.heightIn(min = Dim.TouchTarget),
        shape = RoundedCornerShape(Dim.ControlRadius),
        border = BorderStroke(1.dp, LinkTheme.colors.divider),
        colors = ButtonDefaults.outlinedButtonColors(
            contentColor = MaterialTheme.colorScheme.onSurface,
            disabledContentColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f),
        ),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
    ) {
        if (leadingIcon != null) {
            leadingIcon()
            Spacer(Modifier.width(8.dp))
        }
        Text(text = text, style = MaterialTheme.typography.labelLarge)
    }
}

// ---------------------------------------------------------------------------
// Settings-style rows
// ---------------------------------------------------------------------------

@Composable
fun SettingsRow(
    icon: @Composable () -> Unit,
    title: String,
    subtitle: String? = null,
    onClick: (() -> Unit)? = null,
    trailing: (@Composable () -> Unit)? = null,
    showChevron: Boolean = true,
    destructive: Boolean = false,
    enabled: Boolean = true,
) {
    val contentColor = when {
        !enabled -> MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.5f)
        destructive -> LinkTheme.colors.error
        else -> MaterialTheme.colorScheme.onSurface
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.clickable(enabled = enabled, onClick = onClick) else Modifier)
            .heightIn(min = 58.dp)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier.size(24.dp),
            contentAlignment = Alignment.Center,
        ) {
            icon()
        }
        Spacer(Modifier.width(14.dp))
        Column(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                color = contentColor,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (!subtitle.isNullOrBlank()) {
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        if (trailing != null) {
            Spacer(Modifier.width(8.dp))
            trailing()
        } else if (showChevron && onClick != null) {
            Spacer(Modifier.width(8.dp))
            Text(
                text = "›",
                style = MaterialTheme.typography.titleLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
fun SettingsSwitchRow(
    icon: @Composable () -> Unit,
    title: String,
    subtitle: String? = null,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
    enabled: Boolean = true,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .toggleable(
                value = checked,
                enabled = enabled,
                role = Role.Switch,
                onValueChange = onCheckedChange,
            )
            .heightIn(min = 58.dp)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier.size(24.dp),
            contentAlignment = Alignment.Center,
        ) {
            icon()
        }
        Spacer(Modifier.width(14.dp))
        Column(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurface,
            )
            if (!subtitle.isNullOrBlank()) {
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Spacer(Modifier.width(12.dp))
        Switch(
            checked = checked,
            onCheckedChange = null,
            enabled = enabled,
        )
    }
}

// ---------------------------------------------------------------------------
// Messages, empty states, dialogs
// ---------------------------------------------------------------------------

@Composable
fun InlineStatusMessage(
    text: String,
    modifier: Modifier = Modifier,
    isError: Boolean = false,
    isSuccess: Boolean = false,
) {
    if (text.isBlank()) return
    val tone = when {
        isError -> LinkTheme.colors.error
        isSuccess -> LinkTheme.colors.connected
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(Dim.ControlRadius),
        color = tone.copy(alpha = 0.10f),
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = if (isError || isSuccess) tone else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
        )
    }
}

@Composable
fun EmptyState(
    icon: @Composable () -> Unit,
    title: String,
    message: String,
    modifier: Modifier = Modifier,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    Column(
        modifier = modifier.fillMaxWidth().padding(vertical = 18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(Dim.Small),
    ) {
        Box(
            modifier = Modifier
                .size(44.dp)
                .background(LinkTheme.colors.elevatedSurface, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            icon()
        }
        Text(
            text = title,
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.onSurface,
            textAlign = TextAlign.Center,
        )
        Text(
            text = message,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.padding(horizontal = 12.dp),
        )
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(2.dp))
            SecondaryActionButton(text = actionLabel, onClick = onAction)
        }
    }
}

@Composable
fun ConfirmationDialog(
    title: String,
    message: String,
    confirmLabel: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    destructive: Boolean = true,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = MaterialTheme.colorScheme.surface,
        titleContentColor = MaterialTheme.colorScheme.onSurface,
        textContentColor = MaterialTheme.colorScheme.onSurfaceVariant,
        title = { Text(title, style = MaterialTheme.typography.titleMedium) },
        text = { Text(message, style = MaterialTheme.typography.bodyMedium) },
        confirmButton = {
            TextButton(onClick = onConfirm) {
                Text(
                    text = confirmLabel,
                    color = if (destructive) LinkTheme.colors.error else MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.Medium,
                )
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Cancel", color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        },
    )
}

// ---------------------------------------------------------------------------
// Connection and desktop status
// ---------------------------------------------------------------------------

enum class LinkConnectionState { Connected, Offline, NotPaired, Connecting, Error }

@Composable
fun DeviceStatusIndicator(
    state: LinkConnectionState,
    modifier: Modifier = Modifier,
) {
    val (label, color) = when (state) {
        LinkConnectionState.Connected -> "Connected" to LinkTheme.colors.connected
        LinkConnectionState.Offline -> "Offline" to MaterialTheme.colorScheme.onSurfaceVariant
        LinkConnectionState.NotPaired -> "Not paired" to MaterialTheme.colorScheme.onSurfaceVariant
        LinkConnectionState.Connecting -> "Connecting" to LinkTheme.colors.warning
        LinkConnectionState.Error -> "Connection error" to LinkTheme.colors.error
    }
    Row(
        modifier = modifier,
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(
            modifier = Modifier
                .size(8.dp)
                .background(color, CircleShape),
        )
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = color,
        )
    }
}

@Composable
fun ConnectionCard(
    desktopName: String,
    connected: Boolean,
    connecting: Boolean,
    errorMessage: String?,
    onPair: () -> Unit,
    onReconnect: () -> Unit,
    onOpenDevices: () -> Unit,
    onLockDesktop: () -> Unit,
    lockEnabled: Boolean,
) {
    val state = when {
        connected -> LinkConnectionState.Connected
        connecting -> LinkConnectionState.Connecting
        desktopName.isBlank() -> LinkConnectionState.NotPaired
        !errorMessage.isNullOrBlank() -> LinkConnectionState.Error
        else -> LinkConnectionState.Offline
    }
    val title = when {
        desktopName.isNotBlank() -> desktopName
        state == LinkConnectionState.NotPaired -> "No desktop paired"
        else -> "Linux desktop"
    }
    val subtitle = when (state) {
        LinkConnectionState.Connected -> null
        LinkConnectionState.Connecting -> "Connecting securely…"
        LinkConnectionState.NotPaired -> "Pair a Linux desktop on your local network."
        LinkConnectionState.Offline -> "Desktop is offline."
        LinkConnectionState.Error -> errorMessage
    }
    AppCard(
        onClick = if (desktopName.isNotBlank()) onOpenDevices else null,
        contentPadding = PaddingValues(14.dp),
    ) {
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
                    text = title,
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                DeviceStatusIndicator(state)
                if (!subtitle.isNullOrBlank()) {
                    Text(
                        text = subtitle,
                        style = MaterialTheme.typography.bodySmall,
                        color = if (state == LinkConnectionState.Error) {
                            LinkTheme.colors.error
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        },
                        maxLines = 3,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            when (state) {
                LinkConnectionState.Connected -> {
                    if (lockEnabled) {
                        SecondaryActionButton(
                            text = "Lock",
                            onClick = onLockDesktop,
                            modifier = Modifier.heightIn(min = 40.dp),
                        )
                    }
                }
                LinkConnectionState.Connecting -> {
                    CircularProgressIndicator(
                        modifier = Modifier.size(22.dp),
                        strokeWidth = 2.dp,
                    )
                }
                LinkConnectionState.NotPaired -> {
                    Button(
                        onClick = onPair,
                        modifier = Modifier.heightIn(min = 40.dp),
                        shape = RoundedCornerShape(Dim.ControlRadius),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
                    ) {
                        Text("Pair", style = MaterialTheme.typography.labelLarge)
                    }
                }
                LinkConnectionState.Offline, LinkConnectionState.Error -> {
                    OutlinedButton(
                        onClick = onReconnect,
                        modifier = Modifier.heightIn(min = 40.dp),
                        shape = RoundedCornerShape(Dim.ControlRadius),
                        border = BorderStroke(1.dp, LinkTheme.colors.divider),
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                    ) {
                        Text("Reconnect", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }
    }
}

@Composable
fun DesktopStatusCard(
    status: DesktopStatus?,
    connected: Boolean,
    modifier: Modifier = Modifier,
) {
    AppCard(modifier = modifier) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Desktop status",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = if (connected) "Live" else "Last known",
                style = MaterialTheme.typography.labelMedium,
                color = if (connected) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (status == null) {
            Text(
                text = "Battery and storage appear after connection.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            return@AppCard
        }
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                text = status.deviceName,
                style = MaterialTheme.typography.titleSmall,
                color = MaterialTheme.colorScheme.onSurface,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (status.model.isNotBlank()) {
                Text(
                    text = status.model,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }

        val battery = status.batteryPercent
        HorizontalDivider(color = LinkTheme.colors.divider.copy(alpha = 0.7f))
        if (battery == null) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = "Battery",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = "Unavailable",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            val clampedBattery = battery.coerceIn(0, 100)
            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                Text(
                    text = "Battery",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = "$clampedBattery%",
                    style = MaterialTheme.typography.headlineSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            Text(
                text = if (status.charging) "Charging" else "On battery",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            LinearProgressIndicator(
                progress = { clampedBattery / 100f },
                modifier = Modifier.fillMaxWidth().height(Dim.ProgressHeight),
                color = if (status.charging) LinkTheme.colors.connected else MaterialTheme.colorScheme.primary,
                trackColor = LinkTheme.colors.elevatedSurface,
            )
        }

        val total = status.storageTotalBytes
        val free = status.storageFreeBytes
        if (total > 0L && free >= 0L) {
            val used = (total - free).coerceIn(0L, total)
            val usedFraction = used.toFloat() / total.toFloat()
            HorizontalDivider(color = LinkTheme.colors.divider.copy(alpha = 0.7f))
            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                verticalAlignment = Alignment.Bottom,
            ) {
                Text(
                    text = "Storage",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = "${formatFileSize(free)} free",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            Text(
                text = "${formatFileSize(used)} used of ${formatFileSize(total)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            LinearProgressIndicator(
                progress = { usedFraction.coerceIn(0f, 1f) },
                modifier = Modifier.fillMaxWidth().height(Dim.ProgressHeight),
                color = MaterialTheme.colorScheme.primary,
                trackColor = LinkTheme.colors.elevatedSurface,
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Transfer progress and update banner
// ---------------------------------------------------------------------------

@Composable
fun TransferProgressItem(
    filename: String,
    direction: String,
    transferredBytes: Long,
    totalBytes: Long,
    startedAtMillis: Long,
    onCancel: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    AppCard(modifier = modifier) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(
                    text = filename,
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = "$direction file",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (totalBytes >= 0L) {
                val fraction = if (totalBytes == 0L) 1f else (transferredBytes.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f)
                Text(
                    text = "${(fraction * 100).toInt()}%",
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        }
        if (totalBytes >= 0L) {
            val fraction = if (totalBytes == 0L) 1f else (transferredBytes.toFloat() / totalBytes.toFloat()).coerceIn(0f, 1f)
            LinearProgressIndicator(
                progress = { fraction },
                modifier = Modifier.fillMaxWidth().height(Dim.ProgressHeight),
                color = MaterialTheme.colorScheme.primary,
                trackColor = LinkTheme.colors.elevatedSurface,
            )
            val elapsedSeconds = ((SystemClock.elapsedRealtime() - startedAtMillis) / 1000.0).coerceAtLeast(0.1)
            val bytesPerSecond = (transferredBytes / elapsedSeconds).toLong()
            val remainingSeconds = if (bytesPerSecond > 0 && totalBytes > transferredBytes) {
                (totalBytes - transferredBytes) / bytesPerSecond
            } else {
                0L
            }
            val detail = buildString {
                append("${formatFileSize(transferredBytes)} of ${formatFileSize(totalBytes)}")
                if (transferredBytes > 0L) {
                    append(" · ${formatFileSize(bytesPerSecond)}/s")
                    if (remainingSeconds > 0L) append(" · ${formatTransferTime(remainingSeconds)} left")
                }
            }
            Text(
                text = detail,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            LinearProgressIndicator(
                modifier = Modifier.fillMaxWidth().height(Dim.ProgressHeight),
                color = MaterialTheme.colorScheme.primary,
                trackColor = LinkTheme.colors.elevatedSurface,
            )
            Text(
                text = "${formatFileSize(transferredBytes)} sent · total size unavailable",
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

@Composable
fun UpdateBanner(
    version: String,
    notes: String,
    publishedAt: String,
    onDownload: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(Dim.CardRadius),
        color = LinkTheme.colors.elevatedSurface,
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(Dim.Small),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(36.dp)
                        .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.14f), RoundedCornerShape(10.dp)),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = "↓",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "Update available",
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Version $version",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (notes.isNotBlank()) {
                Text(
                    text = notes,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (publishedAt.isNotBlank()) {
                Text(
                    text = "Published $publishedAt",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(onClick = onDismiss) {
                    Text("Later", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Spacer(Modifier.width(4.dp))
                Button(
                    onClick = onDownload,
                    shape = RoundedCornerShape(Dim.ControlRadius),
                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
                ) {
                    Text("Download", style = MaterialTheme.typography.labelLarge)
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Screens, bars, scaffold
// ---------------------------------------------------------------------------

@Composable
fun ScreenPage(
    insets: PaddingValues,
    modifier: Modifier = Modifier,
    scrollable: Boolean = true,
    content: @Composable ColumnScope.() -> Unit,
) {
    val screenWidth = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp
    val horizontalPadding = when {
        screenWidth < 360 -> 12.dp
        screenWidth >= 840 -> Dim.ScreenPaddingWide
        else -> Dim.ScreenPadding
    }
    Box(
        modifier = Modifier.fillMaxSize().padding(insets),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(
            modifier = modifier
                .fillMaxWidth()
                .widthIn(max = Dim.MaxContentWidth)
                .fillMaxSize()
                .then(if (scrollable) Modifier.verticalScroll(rememberScrollState()) else Modifier)
                .padding(horizontal = horizontalPadding, vertical = Dim.Medium),
            verticalArrangement = Arrangement.spacedBy(Dim.Medium),
            content = content,
        )
    }
}

@Composable
fun GroupedCard(
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(Dim.CardRadius)
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = shape,
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, LinkTheme.colors.divider.copy(alpha = 0.7f)),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().clip(shape),
            content = content,
        )
    }
}

@Composable
fun RowDivider() {
    HorizontalDivider(
        modifier = Modifier.padding(start = 54.dp),
        color = LinkTheme.colors.divider.copy(alpha = 0.7f),
    )
}

@Composable
fun FullDivider() {
    HorizontalDivider(color = LinkTheme.colors.divider.copy(alpha = 0.7f))
}

@Composable
fun ScreenColumn(
    modifier: Modifier = Modifier,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = Dim.ScreenPadding, vertical = Dim.Medium),
        verticalArrangement = Arrangement.spacedBy(Dim.Medium),
        content = content,
    )
}

@Composable
fun HomeLogo(modifier: Modifier = Modifier, size: Dp = Dim.LogoSize) {
    Box(
        modifier = modifier
            .size(size)
            .background(MaterialTheme.colorScheme.primary, RoundedCornerShape(size * 0.24f)),
        contentAlignment = Alignment.Center,
    ) {
        Image(
            painter = painterResource(R.drawable.ic_launcher_foreground),
            contentDescription = null,
            modifier = Modifier.size(size),
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AppTopBar(
    title: String,
    showLogo: Boolean = false,
    onBack: (() -> Unit)? = null,
    onNotifications: (() -> Unit)? = null,
) {
    TopAppBar(
        title = {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (showLogo) {
                    HomeLogo()
                }
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleLarge,
                    color = MaterialTheme.colorScheme.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        },
        navigationIcon = {
            if (onBack != null) {
                IconButton(onClick = onBack) {
                    Icon(
                        imageVector = Icons.Filled.ArrowBack,
                        contentDescription = "Back",
                        tint = MaterialTheme.colorScheme.onSurface,
                    )
                }
            }
        },
        actions = {
            if (onNotifications != null) {
                IconButton(onClick = onNotifications) {
                    Icon(
                        imageVector = Icons.Filled.Notifications,
                        contentDescription = "Notifications",
                        tint = MaterialTheme.colorScheme.onSurface,
                    )
                }
            }
        },
        colors = TopAppBarDefaults.topAppBarColors(
            containerColor = MaterialTheme.colorScheme.background,
            scrolledContainerColor = MaterialTheme.colorScheme.background,
            titleContentColor = MaterialTheme.colorScheme.onSurface,
            navigationIconContentColor = MaterialTheme.colorScheme.onSurface,
            actionIconContentColor = MaterialTheme.colorScheme.onSurface,
        ),
    )
}

private val primaryTabs = listOf("Home", "Devices", "Desktop", "Files", "More")
private val tabsWithSubpages = primaryTabs + listOf(
    "Display", "Photos", "Screen", "Desktop", "Notifications", "Clipboard", "Settings", "Apps", "About",
)

@Composable
private fun TabIcon(destination: String, tint: Color) {
    when (destination) {
        "Home" -> Icon(Icons.Filled.Home, contentDescription = null, tint = tint, modifier = Modifier.size(Dim.Icon))
        "Devices" -> Icon(painterResource(R.drawable.ic_nav_devices), contentDescription = null, tint = tint, modifier = Modifier.size(Dim.Icon))
        "Desktop" -> Icon(painterResource(R.drawable.ic_nav_display), contentDescription = null, tint = tint, modifier = Modifier.size(Dim.Icon))
        "Files" -> Icon(painterResource(R.drawable.ic_nav_folder), contentDescription = null, tint = tint, modifier = Modifier.size(Dim.Icon))
        else -> Icon(Icons.Filled.Menu, contentDescription = null, tint = tint, modifier = Modifier.size(Dim.Icon))
    }
}

@Composable
fun AppBottomNavigation(
    selected: String,
    onSelect: (String) -> Unit,
) {
    Column {
        HorizontalDivider(color = LinkTheme.colors.divider.copy(alpha = 0.7f))
        NavigationBar(
            containerColor = MaterialTheme.colorScheme.surface,
            tonalElevation = 0.dp,
        ) {
            primaryTabs.forEach { destination ->
                val isSelected = selected == destination
                val tint = if (isSelected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                NavigationBarItem(
                    selected = isSelected,
                    onClick = { onSelect(destination) },
                    icon = { TabIcon(destination, tint) },
                    label = {
                        Text(
                            text = destination,
                            style = MaterialTheme.typography.labelSmall,
                            maxLines = 1,
                        )
                    },
                    alwaysShowLabel = true,
                    colors = NavigationBarItemDefaults.colors(
                        selectedIconColor = MaterialTheme.colorScheme.primary,
                        selectedTextColor = MaterialTheme.colorScheme.primary,
                        indicatorColor = LinkTheme.colors.selectedNav,
                        unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
                        unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant,
                    ),
                )
            }
        }
    }
}

@Composable
fun AppScaffold(
    page: String,
    fullScreen: Boolean,
    onSelectTab: (String) -> Unit,
    onBack: () -> Unit,
    onNotifications: () -> Unit,
    content: @Composable (PaddingValues) -> Unit,
) {
    val isPrimaryTab = page in primaryTabs
    val selectedTab = if (isPrimaryTab) page else "More"
    val title = when (page) {
        "Home" -> "Link to Linux"
        "Desktop" -> "Desktop"
        "Apps" -> "Phone apps"
        else -> page
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            if (!fullScreen) {
                AppTopBar(
                    title = title,
                    showLogo = page == "Home",
                    onBack = if (!isPrimaryTab) onBack else null,
                    onNotifications = if (page == "Home") onNotifications else null,
                )
            }
        },
        bottomBar = {
            if (!fullScreen) {
                AppBottomNavigation(selected = selectedTab, onSelect = onSelectTab)
            }
        },
        content = { insets ->
            Box(
                modifier = Modifier.fillMaxWidth(),
            ) {
                content(insets)
            }
        },
    )
}

@Composable
fun MenuIcon(painter: Painter, tint: Color = MaterialTheme.colorScheme.onSurfaceVariant) {
    Icon(
        painter = painter,
        contentDescription = null,
        tint = tint,
        modifier = Modifier.size(Dim.Icon),
    )
}

@Composable
fun menuIconColor(): Color = MaterialTheme.colorScheme.onSurfaceVariant

@Composable
fun appContext(): android.content.Context = LocalContext.current
