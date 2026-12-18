package com.example.linktolinux.ui.theme

import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color

// Core palette from the Link to Linux mobile design language.
val BrandBlue = Color(0xFF0866CC)
val BrandBlueDark = Color(0xFF3899FF)
val BrandBlueContainer = Color(0xFFD6E8FF)
val BrandBlueOnContainer = Color(0xFF0B3B6F)

val LightBackground = Color(0xFFF7F8FA)
val LightSurface = Color(0xFFFFFFFF)
val LightSurfaceVariant = Color(0xFFEDF0F4)
val LightOnSurface = Color(0xFF16181D)
val LightOnSurfaceVariant = Color(0xFF626B78)
val LightOutline = Color(0xFFE0E4E9)
val LightConnected = Color(0xFF087F5B)
val LightWarning = Color(0xFF946200)
val LightError = Color(0xFFC62828)
val LightSelectedNav = Color(0xFFD6E8FF)

val DarkBackground = Color(0xFF101114)
val DarkSurface = Color(0xFF191C21)
val DarkSurfaceVariant = Color(0xFF22262D)
val DarkOnSurface = Color(0xFFF1F3F5)
val DarkOnSurfaceVariant = Color(0xFF9CA3AF)
val DarkOutline = Color(0xFF2C3038)
val DarkConnected = Color(0xFF24C990)
val DarkWarning = Color(0xFFF4B860)
val DarkError = Color(0xFFEF6464)
val DarkSelectedNav = Color(0xFF183653)

@Immutable
data class LinkExtendedColors(
    val elevatedSurface: Color,
    val divider: Color,
    val connected: Color,
    val warning: Color,
    val error: Color,
    val selectedNav: Color,
    val onPrimaryAccent: Color,
)

val LightExtendedColors = LinkExtendedColors(
    elevatedSurface = LightSurfaceVariant,
    divider = LightOutline,
    connected = LightConnected,
    warning = LightWarning,
    error = LightError,
    selectedNav = LightSelectedNav,
    onPrimaryAccent = Color(0xFFFFFFFF),
)

val DarkExtendedColors = LinkExtendedColors(
    elevatedSurface = DarkSurfaceVariant,
    divider = DarkOutline,
    connected = DarkConnected,
    warning = DarkWarning,
    error = DarkError,
    selectedNav = DarkSelectedNav,
    onPrimaryAccent = Color(0xFF07131F),
)
