package com.example.linktolinux.ui.screens

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.example.linktolinux.BuildConfig
import com.example.linktolinux.DisplayConfigStore
import com.example.linktolinux.PhoneControlService
import com.example.linktolinux.R
import com.example.linktolinux.ScreenShareService
import com.example.linktolinux.ScreenShareStatus
import com.example.linktolinux.ui.components.AppCard
import com.example.linktolinux.ui.components.FullDivider
import com.example.linktolinux.ui.components.GroupedCard
import com.example.linktolinux.ui.components.HomeLogo
import com.example.linktolinux.ui.components.InlineStatusMessage
import com.example.linktolinux.ui.components.MenuIcon
import com.example.linktolinux.ui.components.PrimaryActionButton
import com.example.linktolinux.ui.components.RowDivider
import com.example.linktolinux.ui.components.ScreenPage
import com.example.linktolinux.ui.components.SecondaryActionButton
import com.example.linktolinux.ui.components.SectionHeader
import com.example.linktolinux.ui.components.SettingsRow
import com.example.linktolinux.ui.components.SettingsSwitchRow
import com.example.linktolinux.ui.theme.Dim
import com.example.linktolinux.ui.theme.LinkTheme
import org.json.JSONObject

private const val PREFS_NAME = "link_to_linux_pairing"

// ---------------------------------------------------------------------------
// Display (phone screen and app windows on the desktop)
// ---------------------------------------------------------------------------

@Composable
fun DisplayScreen(
    insets: PaddingValues,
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

    ScreenPage(insets = insets) {
        SectionHeader(title = "Phone window on the desktop")
        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .background(
                            if (active) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
                            CircleShape,
                        ),
                )
                Text(
                    text = if (active) "Sharing this screen" else "Not sharing",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            if (statusMessage.isNotBlank()) {
                Text(
                    text = statusMessage,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(
                text = "Profile ${linkDisplayConfig.profile} · ${linkDisplayConfig.width}×${linkDisplayConfig.height} @ ${linkDisplayConfig.fps} fps · ${linkDisplayConfig.bitrateMbps} Mbps H.264 · Audio ${if (linkDisplayConfig.audio) "on" else "off"}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "Share app audio",
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Include sound in the phone window.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = shareAudio,
                    onCheckedChange = {
                        shareAudio = it
                        preferences.edit().putBoolean("share_app_audio", it).apply()
                    },
                    enabled = !active,
                )
            }
            if (!connected) {
                InlineStatusMessage("Connect to the desktop in Devices first.")
            } else if (!desktopAllowsScreenShare) {
                InlineStatusMessage("Turn on screen sharing in the desktop app.")
            }
            if (active) {
                PrimaryActionButton(
                    text = "Stop sharing",
                    onClick = {
                        context.startService(
                            Intent(context, ScreenShareService::class.java).setAction(ScreenShareService.ACTION_STOP),
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            } else {
                PrimaryActionButton(
                    text = "Share screen",
                    onClick = shareScreen,
                    enabled = connected && desktopAllowsScreenShare,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }

        SectionHeader(title = "Desktop control")
        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "Allow desktop control",
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Let the desktop tap, scroll, and type on this phone.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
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
            Text(
                text = if (controlReady) "Accessibility access is enabled." else "Accessibility access is not enabled yet.",
                style = MaterialTheme.typography.bodySmall,
                color = if (controlReady) LinkTheme.colors.connected else LinkTheme.colors.warning,
            )
            SecondaryActionButton(
                text = "Open accessibility settings",
                onClick = { runCatching { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) } },
                modifier = Modifier.fillMaxWidth(),
            )
        }

        SectionHeader(title = "Modes")
        GroupedCard {
            SettingsRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_remote)) },
                title = "Remote",
                subtitle = "Touchpad and keyboard",
                onClick = { onNavigate("Remote") },
            )
            RowDivider()
            SettingsRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_devices)) },
                title = "Desktop",
                subtitle = "View and control your desktop",
                onClick = { onNavigate("Desktop") },
            )
            RowDivider()
            SettingsRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_display)) },
                title = "Second screen",
                subtitle = "Open the desktop viewer",
                onClick = { onNavigate("Desktop") },
            )
        }
    }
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
        val audioGranted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED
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
            shareAudio && ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.RECORD_AUDIO,
            ) != PackageManager.PERMISSION_GRANTED ->
                audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
            else -> captureLauncher.launch(screenCaptureIntent(context))
        }
    }
}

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

// ---------------------------------------------------------------------------
// Screen sharing focused page
// ---------------------------------------------------------------------------

@Composable
fun ScreenShareScreen(
    insets: PaddingValues,
    connected: Boolean,
    allowed: Boolean,
    host: String,
    fingerprint: String,
) {
    val context = LocalContext.current
    val preferences = remember { context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) }
    val message by ScreenShareStatus.message
    val active by ScreenShareStatus.active
    var shareAudio by remember { mutableStateOf(preferences.getBoolean("share_app_audio", true)) }
    val shareScreen = rememberScreenShareAction(host, fingerprint, shareAudio)

    ScreenPage(insets = insets) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(top = Dim.Small),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(Dim.Small),
        ) {
            Box(
                modifier = Modifier
                    .size(68.dp)
                    .background(LinkTheme.colors.elevatedSurface, RoundedCornerShape(20.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    painter = painterResource(R.drawable.ic_nav_phone),
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(32.dp),
                )
            }
            Text(
                text = "Share your screen",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
                textAlign = TextAlign.Center,
            )
            Text(
                text = "Send this phone screen to your Linux desktop.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
        }

        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .background(
                            if (active) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
                            CircleShape,
                        ),
                )
                Text(
                    text = if (active) "Sharing" else "Not sharing",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.weight(1f),
                )
            }
            Text(
                text = when {
                    !connected -> "Connect to the desktop in Devices first."
                    !allowed -> "Turn on screen sharing in the desktop app."
                    else -> message
                },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        text = "Share app audio",
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Include sound from apps in the stream.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = shareAudio,
                    onCheckedChange = {
                        shareAudio = it
                        preferences.edit().putBoolean("share_app_audio", it).apply()
                    },
                    enabled = !active,
                )
            }
            if (active) {
                PrimaryActionButton(
                    text = "Stop sharing",
                    onClick = {
                        context.startService(
                            Intent(context, ScreenShareService::class.java).setAction(ScreenShareService.ACTION_STOP),
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
            } else {
                PrimaryActionButton(
                    text = "Share screen",
                    onClick = shareScreen,
                    enabled = connected && allowed && host.isNotBlank() && fingerprint.isNotBlank(),
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Notifications
// ---------------------------------------------------------------------------

@Composable
fun NotificationsScreen(
    insets: PaddingValues,
    notificationSync: Boolean,
    accessGranted: Boolean,
    onEnabledChanged: (Boolean) -> Unit,
    onOpenSettings: () -> Unit,
    onOpenAppInfo: () -> Unit,
) {
    ScreenPage(insets = insets) {
        SectionHeader(title = "Phone notifications")
        GroupedCard {
            SettingsSwitchRow(
                icon = {
                    Icon(
                        imageVector = Icons.Filled.Notifications,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(Dim.Icon),
                    )
                },
                title = "Share phone notifications",
                subtitle = "Forward app names, titles, and text to your desktop.",
                checked = notificationSync,
                onCheckedChange = onEnabledChanged,
            )
            RowDivider()
            SettingsRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_apps)) },
                title = "Open notification access settings",
                subtitle = if (accessGranted) "Android notification access is allowed." else "Android notification access is not allowed yet.",
                showChevron = false,
                onClick = onOpenSettings,
            )
        }

        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .background(
                            if (accessGranted) LinkTheme.colors.connected else LinkTheme.colors.warning,
                            CircleShape,
                        ),
                )
                Text(
                    text = if (accessGranted) "Notification access allowed" else "Notification access not allowed",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            Text(
                text = "The sharing switch and Android notification access are separate. Turning on sharing does not grant access by itself.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        if (!accessGranted) {
            AppCard {
                Text(
                    text = "If Android says the app was denied access, open app info, allow restricted settings, then enable notification access for Link to Linux.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                SecondaryActionButton(
                    text = "Open app info",
                    onClick = onOpenAppInfo,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Clipboard
// ---------------------------------------------------------------------------

@Composable
fun ClipboardScreen(
    insets: PaddingValues,
    enabled: Boolean,
    connected: Boolean,
    transferMessage: String,
    onEnabledChanged: (Boolean) -> Unit,
    onSendClipboard: () -> Unit,
) {
    ScreenPage(insets = insets) {
        GroupedCard {
            SettingsSwitchRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_clipboard)) },
                title = "Enable clipboard sharing",
                subtitle = "Sync copied text while connected. Turn it on for both devices.",
                checked = enabled,
                onCheckedChange = onEnabledChanged,
            )
        }
        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .background(
                            if (connected) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
                            CircleShape,
                        ),
                )
                Text(
                    text = if (connected) "Desktop connected" else "Desktop disconnected",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
            Text(
                text = "Text copied on the desktop goes to this phone when sharing is on. Use the button below to send text from this phone.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (!enabled) {
                InlineStatusMessage("Turn on clipboard sharing first.")
            } else if (!connected) {
                InlineStatusMessage("Connect to your desktop first.")
            }
            PrimaryActionButton(
                text = "Send copied text to desktop",
                onClick = onSendClipboard,
                enabled = enabled && connected,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        if (transferMessage.isNotBlank()) {
            InlineStatusMessage(
                text = transferMessage,
                isError = transferMessage.startsWith("Clipboard send failed"),
            )
        }
    }
}

// ---------------------------------------------------------------------------
// Settings
// ---------------------------------------------------------------------------

@Composable
fun SettingsScreen(
    insets: PaddingValues,
    darkMode: Boolean,
    onDarkModeChanged: (Boolean) -> Unit,
    downloadFolder: String,
    onChooseFolder: () -> Unit,
    onOpenBatterySettings: () -> Unit,
) {
    var privacyExpanded by remember { mutableStateOf(false) }
    ScreenPage(insets = insets) {
        SectionHeader(title = "Appearance")
        GroupedCard {
            SettingsSwitchRow(
                icon = {
                    Icon(
                        imageVector = Icons.Filled.Settings,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(Dim.Icon),
                    )
                },
                title = "Dark mode",
                subtitle = "Use dark colors across the app.",
                checked = darkMode,
                onCheckedChange = onDarkModeChanged,
            )
        }

        SectionHeader(title = "Storage")
        GroupedCard {
            SettingsRow(
                icon = { MenuIcon(painter = painterResource(R.drawable.ic_nav_folder)) },
                title = "Download folder",
                subtitle = downloadFolder.ifBlank { "Not selected" },
                onClick = onChooseFolder,
            )
        }

        SectionHeader(title = "Background connection")
        AppCard {
            Text(
                text = "Keep the link active while the screen is off. Android may ask you to allow unrestricted battery use.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            SecondaryActionButton(
                text = "Battery settings",
                onClick = onOpenBatterySettings,
                modifier = Modifier.fillMaxWidth(),
            )
        }

        SectionHeader(title = "Privacy and security")
        GroupedCard {
            SettingsRow(
                icon = {
                    Icon(
                        imageVector = Icons.Filled.Info,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(Dim.Icon),
                    )
                },
                title = "Privacy and security",
                subtitle = if (privacyExpanded) "Tap to hide details" else "Tap for details",
                showChevron = false,
                onClick = { privacyExpanded = !privacyExpanded },
            )
            if (privacyExpanded) {
                FullDivider()
                Column(
                    modifier = Modifier.fillMaxWidth().padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(Dim.Small),
                ) {
                    Text(
                        text = "Pairing runs directly on your local network. The connection is encrypted, and this phone checks the desktop certificate before pairing.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        text = "Notifications, clipboard, photos, screen sharing, and desktop control stay off until you enable them and Android grants permission. A background notification stays visible while the link is active.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// About
// ---------------------------------------------------------------------------

@Composable
fun AboutScreen(
    insets: PaddingValues,
    onOpenLink: (String) -> Unit,
) {
    ScreenPage(insets = insets) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(top = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(Dim.Small),
        ) {
            HomeLogo(size = Dim.AboutLogoSize)
            Spacer(Modifier.height(2.dp))
            Text(
                text = "Link to Linux",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            Text(
                text = "Version ${BuildConfig.VERSION_NAME}",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = "Built by Young Jay · YoungTechsperts",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
        }
        Spacer(Modifier.height(Dim.Section))
        Column(
            modifier = Modifier.fillMaxWidth().widthIn(max = 340.dp).align(Alignment.CenterHorizontally),
            verticalArrangement = Arrangement.spacedBy(Dim.Medium),
        ) {
            PrimaryActionButton(
                text = "GitHub profile",
                onClick = { onOpenLink("https://github.com/Youngjay42-real") },
                modifier = Modifier.fillMaxWidth(),
            )
            SecondaryActionButton(
                text = "Visit youngai.site",
                onClick = { onOpenLink("https://youngai.site") },
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
