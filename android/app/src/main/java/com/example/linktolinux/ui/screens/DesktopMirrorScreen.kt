package com.example.linktolinux.ui.screens

import android.content.pm.ActivityInfo
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Info
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import com.example.linktolinux.DesktopViewer
import com.example.linktolinux.ui.components.AppCard
import com.example.linktolinux.ui.components.EmptyState
import com.example.linktolinux.ui.components.InlineStatusMessage
import com.example.linktolinux.ui.components.PrimaryActionButton
import com.example.linktolinux.ui.components.ScreenPage
import com.example.linktolinux.ui.components.SecondaryActionButton
import com.example.linktolinux.ui.components.SectionHeader
import com.example.linktolinux.ui.theme.Dim
import com.example.linktolinux.ui.theme.LinkTheme

@Composable
fun DesktopMirrorScreen(
    insets: PaddingValues,
    connected: Boolean,
    host: String,
    fingerprint: String,
    autoStart: Boolean,
    onAutoHandled: () -> Unit,
    onFullscreenChange: (Boolean) -> Unit = {},
) {
    val context = LocalContext.current
    val activity = context as? ComponentActivity
    val view = LocalView.current
    val frame by DesktopViewer.frame.collectAsState()
    val running by DesktopViewer.running.collectAsState()
    val status by DesktopViewer.status.collectAsState()
    val localFps by DesktopViewer.localFps.collectAsState()
    val localMbps by DesktopViewer.localMbps.collectAsState()
    val frameWidth by DesktopViewer.frameWidth.collectAsState()
    val frameHeight by DesktopViewer.frameHeight.collectAsState()
    val remoteStats by DesktopViewer.remoteStats.collectAsState()
    var fullscreen by remember { mutableStateOf(autoStart) }
    var fillMode by remember { mutableStateOf(false) }
    var zoom by remember { mutableStateOf(1f) }
    var panX by remember { mutableStateOf(0f) }
    var panY by remember { mutableStateOf(0f) }
    var brightness by remember { mutableStateOf(-1f) }

    fun stopViewing() {
        DesktopViewer.stop()
        fullscreen = false
    }

    DisposableEffect(fullscreen) {
        onFullscreenChange(fullscreen)
        if (fullscreen) {
            activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_FULL_USER
        } else {
            activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
        val window = activity?.window
        if (window != null) {
            val controller = WindowCompat.getInsetsController(window, view)
            if (fullscreen) {
                controller.hide(WindowInsetsCompat.Type.systemBars())
                controller.systemBarsBehavior =
                    WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            } else {
                controller.show(WindowInsetsCompat.Type.systemBars())
            }
        }
        onDispose {
            if (fullscreen) {
                activity?.window?.let { window ->
                    WindowCompat.getInsetsController(window, view)
                        .show(WindowInsetsCompat.Type.systemBars())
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

    val startViewing: () -> Unit = {
        DesktopViewer.start(context, host, fingerprint)
    }

    LaunchedEffect(autoStart) {
        if (autoStart) {
            fullscreen = true
            onAutoHandled()
            if (connected) startViewing()
        }
    }

    BackHandler(enabled = fullscreen) { fullscreen = false }

    val streamAspect = if (frameWidth > 0 && frameHeight > 0) {
        frameWidth.toFloat() / frameHeight.toFloat()
    } else {
        16f / 9f
    }
    val viewAspect = streamAspect.coerceIn(0.42f, 2.4f)
    val portraitStream = frameWidth > 0 && frameWidth < frameHeight

    if (fullscreen) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black)
                .pointerInput(Unit) {
                    detectTransformGestures { _, pan, gestureZoom, _ ->
                        zoom = (zoom * gestureZoom).coerceIn(1f, 4f)
                        panX = (panX + pan.x).coerceIn(-1600f, 1600f)
                        panY = (panY + pan.y).coerceIn(-1600f, 1600f)
                    }
                },
        ) {
            val current = frame
            if (current != null) {
                Image(
                    bitmap = current.asImageBitmap(),
                    contentDescription = "Desktop screen",
                    modifier = Modifier.fillMaxSize().graphicsLayer(
                        scaleX = zoom,
                        scaleY = zoom,
                        translationX = panX,
                        translationY = panY,
                    ),
                    contentScale = if (fillMode) ContentScale.Crop else ContentScale.Fit,
                )
            }
            Text(
                text = if (current == null) status else "",
                color = Color.White,
                modifier = Modifier.align(Alignment.Center).padding(24.dp),
            )
            SecondaryActionButton(
                text = "Exit full screen",
                onClick = { fullscreen = false },
                modifier = Modifier.align(Alignment.TopEnd).padding(insets).padding(12.dp),
            )
        }
        return
    }

    ScreenPage(insets = insets) {
        SectionHeader(title = if (running) "Viewing desktop" else "Desktop viewer")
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
                            if (running) LinkTheme.colors.connected else MaterialTheme.colorScheme.onSurfaceVariant,
                            RoundedCornerShape(50),
                        ),
                )
                Text(
                    text = status,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        if (frame != null) {
            Text(
                text = if (portraitStream) "Portrait · auto rotate" else "Landscape · auto rotate",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
            )
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(viewAspect)
                    .background(Color.Black)
                    .pointerInput(Unit) {
                        detectTransformGestures { _, pan, gestureZoom, _ ->
                            zoom = (zoom * gestureZoom).coerceIn(1f, 4f)
                            panX = (panX + pan.x).coerceIn(-1600f, 1600f)
                            panY = (panY + pan.y).coerceIn(-1600f, 1600f)
                        }
                    },
            ) {
                Image(
                    bitmap = frame!!.asImageBitmap(),
                    contentDescription = "Desktop screen",
                    modifier = Modifier.fillMaxSize().graphicsLayer(
                        scaleX = zoom,
                        scaleY = zoom,
                        translationX = panX,
                        translationY = panY,
                    ),
                    contentScale = if (fillMode) ContentScale.Crop else ContentScale.Fit,
                )
            }
            Text(
                text = "Measured: ${"%.1f".format(localFps)} fps · ${"%.2f".format(localMbps)} Mbps · ${frameWidth}x${frameHeight} · JPEG stream",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (remoteStats.isNotBlank()) {
                Text(
                    text = remoteStats,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            EmptyState(
                icon = {
                    Icon(
                        imageVector = Icons.Filled.Info,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(Dim.Icon),
                    )
                },
                title = "See your desktop on this phone",
                message = "Start viewing to stream the desktop screen here. Pair the desktop first.",
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(Dim.Small),
        ) {
            PrimaryActionButton(
                text = if (running) "Viewing" else "View desktop",
                onClick = startViewing,
                enabled = connected && !running && host.isNotBlank() && fingerprint.isNotBlank(),
                modifier = Modifier.weight(1f),
            )
            if (running) {
                SecondaryActionButton(
                    text = "Stop",
                    onClick = { stopViewing() },
                    modifier = Modifier.weight(1f),
                )
            }
        }
        if (!connected) {
            InlineStatusMessage(
                text = "Connect to your desktop first, then start viewing.",
                isError = false,
            )
        }

        if (frame != null) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(Dim.Small),
            ) {
                SecondaryActionButton(
                    text = "Full screen",
                    onClick = { fullscreen = true },
                    modifier = Modifier.weight(1f),
                )
                SecondaryActionButton(
                    text = if (fillMode) "Fit to screen" else "Fill screen",
                    onClick = { fillMode = !fillMode },
                    modifier = Modifier.weight(1f),
                )
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(Dim.Small),
            ) {
                SecondaryActionButton(
                    text = "Zoom −",
                    onClick = {
                        zoom = (zoom - 0.25f).coerceAtLeast(1f)
                        if (zoom == 1f) {
                            panX = 0f
                            panY = 0f
                        }
                    },
                    modifier = Modifier.weight(1f),
                )
                SecondaryActionButton(
                    text = "Reset view",
                    onClick = {
                        zoom = 1f
                        panX = 0f
                        panY = 0f
                    },
                    modifier = Modifier.weight(1f),
                )
                SecondaryActionButton(
                    text = "Zoom +",
                    onClick = { zoom = (zoom + 0.25f).coerceAtMost(4f) },
                    modifier = Modifier.weight(1f),
                )
            }
        }

        SectionHeader(title = "Brightness")
        AppCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    text = if (brightness < 0f) "Following system brightness" else "Custom brightness",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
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
    }
}

