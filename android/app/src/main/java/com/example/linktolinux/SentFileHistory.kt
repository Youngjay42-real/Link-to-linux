package com.example.linktolinux

internal fun sentFileKey(name: String, sizeBytes: Long): String = "$name\u0000$sizeBytes"
