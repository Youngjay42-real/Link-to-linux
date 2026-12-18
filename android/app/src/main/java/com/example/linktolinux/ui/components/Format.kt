package com.example.linktolinux.ui.components

import java.util.Locale

internal fun formatFileSize(bytes: Long): String {
    if (bytes < 0L) return "Unknown size"
    if (bytes < 1000L) return "$bytes B"
    val units = arrayOf("KB", "MB", "GB", "TB")
    var amount = bytes.toDouble()
    var unit = -1
    do {
        amount /= 1000.0
        unit++
    } while (amount >= 1000.0 && unit < units.lastIndex)
    return String.format(Locale.getDefault(), "%.1f %s", amount, units[unit])
}

internal fun formatTransferTime(seconds: Long): String = when {
    seconds < 60 -> "${seconds}s"
    seconds < 3600 -> "${seconds / 60}m ${seconds % 60}s"
    else -> "${seconds / 3600}h ${(seconds % 3600) / 60}m"
}
