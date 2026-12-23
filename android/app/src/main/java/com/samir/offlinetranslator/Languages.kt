package com.samir.offlinetranslator

import com.google.mlkit.nl.translate.TranslateLanguage

/** The 15 supported languages: ML Kit code (translation), Tesseract model (OCR). */
data class Lang(val key: String, val name: String, val native: String, val mlkit: String, val tess: String, val rtl: Boolean = false) {
    val label get() = if (native == name) name else "$name — $native"
}

object Languages {
    const val AUTO = "auto"
    val all = listOf(
        Lang("ar", "Arabic", "العربية", TranslateLanguage.ARABIC, "ara", true),
        Lang("en", "English", "English", TranslateLanguage.ENGLISH, "eng"),
        Lang("fr", "French", "Français", TranslateLanguage.FRENCH, "fra"),
        Lang("de", "German", "Deutsch", TranslateLanguage.GERMAN, "deu"),
        Lang("tr", "Turkish", "Türkçe", TranslateLanguage.TURKISH, "tur"),
        Lang("fa", "Farsi", "فارسی", TranslateLanguage.PERSIAN, "fas", true),
        Lang("ru", "Russian", "Русский", TranslateLanguage.RUSSIAN, "rus"),
        Lang("zh", "Chinese", "中文", TranslateLanguage.CHINESE, "chi_sim"),
        Lang("es", "Spanish", "Español", TranslateLanguage.SPANISH, "spa"),
        Lang("it", "Italian", "Italiano", TranslateLanguage.ITALIAN, "ita"),
        Lang("pt", "Portuguese", "Português", TranslateLanguage.PORTUGUESE, "por"),
        Lang("ur", "Urdu", "اردو", TranslateLanguage.URDU, "urd", true),
        Lang("hi", "Hindi", "हिन्दी", TranslateLanguage.HINDI, "hin"),
        Lang("ja", "Japanese", "日本語", TranslateLanguage.JAPANESE, "jpn"),
        Lang("ko", "Korean", "한국어", TranslateLanguage.KOREAN, "kor"),
    )
    private val byKey = all.associateBy { it.key }
    fun get(key: String) = byKey.getValue(key)
    fun find(key: String) = byKey[key]
}
