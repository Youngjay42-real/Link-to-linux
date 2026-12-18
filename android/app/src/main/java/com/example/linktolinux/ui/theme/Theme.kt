package com.example.linktolinux.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf

val LocalLinkExtendedColors = staticCompositionLocalOf { LightExtendedColors }

object LinkTheme {
    val colors: LinkExtendedColors
        @Composable get() = LocalLinkExtendedColors.current
}

private val DarkColorScheme = darkColorScheme(
    primary = BrandBlueDark,
    onPrimary = DarkBackground,
    primaryContainer = DarkSelectedNav,
    onPrimaryContainer = BrandBlueDark,
    secondary = BrandBlueDark,
    onSecondary = DarkBackground,
    tertiary = BrandBlueDark,
    background = DarkBackground,
    onBackground = DarkOnSurface,
    surface = DarkSurface,
    onSurface = DarkOnSurface,
    surfaceVariant = DarkSurfaceVariant,
    onSurfaceVariant = DarkOnSurfaceVariant,
    surfaceContainer = DarkSurface,
    surfaceContainerHigh = DarkSurfaceVariant,
    surfaceContainerHighest = DarkSurfaceVariant,
    surfaceContainerLow = DarkSurface,
    outline = DarkOutline,
    outlineVariant = DarkOutline,
    error = DarkError,
    onError = ColorTokens.OnError,
)

private val LightColorScheme = lightColorScheme(
    primary = BrandBlue,
    onPrimary = ColorTokens.OnPrimaryLight,
    primaryContainer = BrandBlueContainer,
    onPrimaryContainer = BrandBlueOnContainer,
    secondary = BrandBlue,
    onSecondary = ColorTokens.OnPrimaryLight,
    tertiary = BrandBlue,
    background = LightBackground,
    onBackground = LightOnSurface,
    surface = LightSurface,
    onSurface = LightOnSurface,
    surfaceVariant = LightSurfaceVariant,
    onSurfaceVariant = LightOnSurfaceVariant,
    surfaceContainer = LightSurface,
    surfaceContainerHigh = LightSurfaceVariant,
    surfaceContainerHighest = LightSurfaceVariant,
    surfaceContainerLow = LightSurface,
    outline = LightOutline,
    outlineVariant = LightOutline,
    error = LightError,
    onError = ColorTokens.OnError,
)

private object ColorTokens {
    val OnPrimaryLight = androidx.compose.ui.graphics.Color(0xFFFFFFFF)
    val OnError = androidx.compose.ui.graphics.Color(0xFFFFFFFF)
}

@Composable
fun LinkToLinuxTheme(
    darkTheme: Boolean = false,
    content: @Composable () -> Unit,
) {
    val extended = if (darkTheme) DarkExtendedColors else LightExtendedColors
    CompositionLocalProvider(LocalLinkExtendedColors provides extended) {
        MaterialTheme(
            colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme,
            typography = LinkToLinuxTypography,
            content = content,
        )
    }
}
