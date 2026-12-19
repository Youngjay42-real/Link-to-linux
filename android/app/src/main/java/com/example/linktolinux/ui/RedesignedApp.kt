package com.example.linktolinux.ui

import androidx.compose.runtime.Composable
import com.example.linktolinux.DesktopFileOffer
import com.example.linktolinux.DesktopStatus
import com.example.linktolinux.FileTransferProgress
import com.example.linktolinux.PcFileEntry
import com.example.linktolinux.UpdateInfo
import com.example.linktolinux.ui.components.AppScaffold
import com.example.linktolinux.ui.screens.AboutScreen
import com.example.linktolinux.ui.screens.AppsScreen
import com.example.linktolinux.ui.screens.ClipboardScreen
import com.example.linktolinux.ui.screens.DesktopMirrorScreen
import com.example.linktolinux.ui.screens.DevicesScreen
import com.example.linktolinux.ui.screens.DisplayScreen
import com.example.linktolinux.ui.screens.FilesScreen
import com.example.linktolinux.ui.screens.HomeScreen
import com.example.linktolinux.ui.screens.MoreScreen
import com.example.linktolinux.ui.screens.NotificationsScreen
import com.example.linktolinux.ui.screens.RemoteScreen
import com.example.linktolinux.ui.screens.ScreenShareScreen
import com.example.linktolinux.ui.screens.SettingsScreen

@Composable
internal fun RedesignedLinkApp(
    page: String,
    onPageChange: (String) -> Unit,
    moreDestinations: List<String>,
    fullRemoteMode: Boolean,
    desktopFullscreen: Boolean,
    onDesktopFullscreenChange: (Boolean) -> Unit,
    darkMode: Boolean,
    onDarkModeChanged: (Boolean) -> Unit,
    desktopName: String,
    connected: Boolean,
    isPairing: Boolean,
    message: String,
    isError: Boolean,
    host: String,
    onHostChange: (String) -> Unit,
    port: String,
    onPortChange: (String) -> Unit,
    code: String,
    onCodeChange: (String) -> Unit,
    fingerprint: String,
    onFingerprintChange: (String) -> Unit,
    onForget: () -> Unit,
    onReconnect: () -> Unit,
    onScan: () -> Unit,
    onPair: () -> Unit,
    transferMessage: String,
    transferProgress: FileTransferProgress?,
    onCancelTransfer: () -> Unit = {},
    desktopStatus: DesktopStatus?,
    updateInfo: UpdateInfo?,
    onDismissUpdate: () -> Unit,
    onDownloadUpdate: () -> Unit,
    onLockDesktop: () -> Unit,
    remoteStatusMessage: String,
    onToggleFullRemote: () -> Unit,
    onRemoteInput: (String, Int, Int, Int, String, String, Int) -> Unit,
    onChooseFile: () -> Unit,
    onChoosePhoto: () -> Unit,
    phonePhotoAccess: Boolean,
    onGrantPhonePhotoAccess: () -> Unit,
    offers: List<DesktopFileOffer>,
    onReceiveOffer: (DesktopFileOffer) -> Unit,
    pcEntries: List<PcFileEntry>,
    pcPath: String,
    pcStatus: String,
    onLoadPcFolder: (String) -> Unit,
    onOpenPcEntry: (PcFileEntry) -> Unit,
    notificationSync: Boolean,
    notificationAccessGranted: Boolean,
    onNotificationSyncChanged: (Boolean) -> Unit,
    onOpenNotificationSettings: () -> Unit,
    onOpenAppInfo: () -> Unit,
    clipboardSync: Boolean,
    onClipboardEnabledChanged: (Boolean) -> Unit,
    onSendClipboard: () -> Unit,
    downloadFolder: String,
    onChooseFolder: () -> Unit,
    onOpenBatterySettings: () -> Unit,
    pendingAction: String?,
    onAutoHandled: () -> Unit,
    onOpenLink: (String) -> Unit,
) {
    val fullScreen = (page == "Remote" && fullRemoteMode) ||
        (page == "Desktop" && desktopFullscreen)
    AppScaffold(
        page = page,
        fullScreen = fullScreen,
        onSelectTab = onPageChange,
        onBack = {
            onPageChange(if (page in moreDestinations) "More" else "Home")
        },
        onNotifications = { onPageChange("Notifications") },
    ) { insets ->
        when (page) {
            "Home" -> HomeScreen(
                insets = insets,
                desktopName = desktopName,
                connected = connected,
                connecting = isPairing,
                connectionMessage = message,
                connectionIsError = isError,
                transferMessage = transferMessage,
                transferProgress = transferProgress,
                onCancelTransfer = onCancelTransfer,
                desktopStatus = desktopStatus,
                updateInfo = updateInfo,
                onDismissUpdate = onDismissUpdate,
                onDownloadUpdate = onDownloadUpdate,
                onPair = { onPageChange("Devices") },
                onReconnect = onReconnect,
                onOpenDevices = { onPageChange("Devices") },
                onLockDesktop = onLockDesktop,
                onNavigate = onPageChange,
            )
            "Devices" -> DevicesScreen(
                insets = insets,
                host = host,
                onHostChange = onHostChange,
                port = port,
                onPortChange = onPortChange,
                code = code,
                onCodeChange = onCodeChange,
                fingerprint = fingerprint,
                onFingerprintChange = onFingerprintChange,
                desktopName = desktopName,
                connected = connected,
                isPairing = isPairing,
                message = message,
                isError = isError,
                onForget = onForget,
                onReconnect = onReconnect,
                onScan = onScan,
                onPair = onPair,
            )
            "Remote" -> RemoteScreen(
                insets = insets,
                connected = connected,
                available = desktopStatus?.remoteInputAvailable == true,
                enabled = desktopStatus?.remoteInputEnabled == true,
                statusMessage = remoteStatusMessage,
                fullScreen = fullRemoteMode,
                onToggleFullScreen = onToggleFullRemote,
                onInput = onRemoteInput,
            )
            "Files" -> FilesScreen(
                insets = insets,
                desktopName = desktopName,
                transferMessage = transferMessage,
                connected = connected,
                onChoose = onChooseFile,
                transferProgress = transferProgress,
                onCancelTransfer = onCancelTransfer,
                offers = offers,
                onReceiveOffer = onReceiveOffer,
                pcEntries = pcEntries,
                pcPath = pcPath,
                pcStatus = pcStatus,
                onLoadPcFolder = onLoadPcFolder,
                onOpenPcEntry = onOpenPcEntry,
            )
            "Photos" -> FilesScreen(
                insets = insets,
                desktopName = desktopName,
                transferMessage = transferMessage,
                connected = connected,
                onChoose = onChoosePhoto,
                transferProgress = transferProgress,
                onCancelTransfer = onCancelTransfer,
                photos = true,
                phonePhotoAccess = phonePhotoAccess,
                onGrantPhonePhotoAccess = onGrantPhonePhotoAccess,
                offers = offers.filter { it.category == "photo" },
                onReceiveOffer = onReceiveOffer,
            )
            "Display" -> DisplayScreen(
                insets = insets,
                connected = connected,
                desktopAllowsScreenShare = desktopStatus?.screenShareEnabled == true,
                host = host,
                fingerprint = fingerprint,
                autoShare = pendingAction == "share",
                onAutoHandled = onAutoHandled,
                onNavigate = onPageChange,
            )
            "Screen" -> ScreenShareScreen(
                insets = insets,
                connected = connected,
                allowed = desktopStatus?.screenShareEnabled == true,
                host = host,
                fingerprint = fingerprint,
            )
            "Desktop" -> DesktopMirrorScreen(
                insets = insets,
                connected = connected,
                host = host,
                fingerprint = fingerprint,
                autoStart = pendingAction == "view_desktop",
                onAutoHandled = onAutoHandled,
                onFullscreenChange = onDesktopFullscreenChange,
            )
            "Notifications" -> NotificationsScreen(
                insets = insets,
                notificationSync = notificationSync,
                accessGranted = notificationAccessGranted,
                onEnabledChanged = onNotificationSyncChanged,
                onOpenSettings = onOpenNotificationSettings,
                onOpenAppInfo = onOpenAppInfo,
            )
            "Clipboard" -> ClipboardScreen(
                insets = insets,
                enabled = clipboardSync,
                connected = connected,
                transferMessage = transferMessage,
                onEnabledChanged = onClipboardEnabledChanged,
                onSendClipboard = onSendClipboard,
            )
            "Settings" -> SettingsScreen(
                insets = insets,
                darkMode = darkMode,
                onDarkModeChanged = onDarkModeChanged,
                downloadFolder = downloadFolder,
                onChooseFolder = onChooseFolder,
                onOpenBatterySettings = onOpenBatterySettings,
            )
            "About" -> AboutScreen(
                insets = insets,
                onOpenLink = onOpenLink,
            )
            "Apps" -> AppsScreen(insets = insets)
            "More" -> MoreScreen(
                insets = insets,
                onNavigate = onPageChange,
            )
            else -> HomeScreen(
                insets = insets,
                desktopName = desktopName,
                connected = connected,
                connecting = isPairing,
                connectionMessage = message,
                connectionIsError = isError,
                transferMessage = transferMessage,
                transferProgress = transferProgress,
                desktopStatus = desktopStatus,
                updateInfo = updateInfo,
                onDismissUpdate = onDismissUpdate,
                onDownloadUpdate = onDownloadUpdate,
                onPair = { onPageChange("Devices") },
                onReconnect = onReconnect,
                onOpenDevices = { onPageChange("Devices") },
                onLockDesktop = onLockDesktop,
                onNavigate = onPageChange,
            )
        }
    }
}
