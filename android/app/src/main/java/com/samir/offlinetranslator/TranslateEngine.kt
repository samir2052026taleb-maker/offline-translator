package com.samir.offlinetranslator

import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.common.model.RemoteModelManager
import com.google.mlkit.nl.languageid.LanguageIdentification
import com.google.mlkit.nl.translate.TranslateRemoteModel
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.tasks.await

/**
 * Offline translation with Google ML Kit. Each language pack (~30 MB) is downloaded
 * once; after that translation runs on the phone without internet.
 */
class TranslateEngine {
    private val translators = HashMap<Pair<String, String>, Translator>()
    private val modelManager = RemoteModelManager.getInstance()
    private val languageId = LanguageIdentification.getClient()

    suspend fun detect(text: String): String {
        val sample = text.take(2000)
        val code = runCatching { languageId.identifyLanguage(sample).await() }.getOrDefault("und")
        val ml = Languages.find(code)?.key
        // ML Kit confuses Arabic/Farsi/Urdu on short or OCR'd text: check the letters
        val script = Detect.guess(sample)
        return when {
            ml == null -> script
            ml in setOf("ar", "fa", "ur") && script in setOf("ar", "fa", "ur") -> script
            else -> ml
        }
    }

    suspend fun isDownloaded(key: String): Boolean {
        if (key == "en") return true
        val model = TranslateRemoteModel.Builder(Languages.get(key).mlkit).build()
        return modelManager.isModelDownloaded(model).await()
    }

    suspend fun downloadedLanguages(): Set<String> =
        modelManager.getDownloadedModels(TranslateRemoteModel::class.java).await()
            .mapNotNull { m -> Languages.all.firstOrNull { it.mlkit == m.language }?.key }.toSet() + "en"

    private fun translator(src: String, tgt: String): Translator =
        translators.getOrPut(src to tgt) {
            Translation.getClient(
                TranslatorOptions.Builder()
                    .setSourceLanguage(Languages.get(src).mlkit)
                    .setTargetLanguage(Languages.get(tgt).mlkit)
                    .build()
            )
        }

    /** Translate paragraph by paragraph, reporting the text translated so far. */
    suspend fun translate(
        text: String, src: String, tgt: String,
        status: (String) -> Unit,
        partial: (String, Float) -> Unit,
    ): String = coroutineScope {
        if (src == tgt) return@coroutineScope text
        val tr = translator(src, tgt)
        for (key in listOf(src, tgt)) {
            if (!isDownloaded(key)) {
                status("Downloading ${Languages.get(key).name} language pack (about 30 MB, only once)…")
            }
        }
        tr.downloadModelIfNeeded(DownloadConditions.Builder().build()).await()
        status("Translating…")
        val parts = Segments.split(text)
        val out = ArrayList<String>()
        parts.forEachIndexed { i, piece ->
            ensureActive()
            out += if (piece.isBlank()) piece else Segments.translatePiece(piece) { tr.translate(it).await() }
            partial(out.joinToString("\n"), (i + 1f) / parts.size)
        }
        out.joinToString("\n")
    }
}

/** Splitting text into pieces: one per line for poems/lists, joined sentences for wrapped prose. */
object Segments {
    fun split(text: String): List<String> {
        val result = ArrayList<String>()
        val paragraphs = text.trim().split(Regex("\\n\\s*\\n"))
        paragraphs.forEachIndexed { pi, para ->
            val lines = para.lines().map { it.trim() }.filter { it.isNotEmpty() }
            if (lines.isEmpty()) return@forEachIndexed
            val shortish = lines.count { it.split(Regex("\\s+")).size <= 7 || it.trimEnd().last() in ".!?؟:…" }
            if (shortish > lines.size * 0.6) result.addAll(lines) else result.add(lines.joinToString(" "))
            if (pi < paragraphs.lastIndex) result.add("")
        }
        return result
    }

    /** Long pieces are cut at sentence ends so each request stays small. */
    suspend fun translatePiece(piece: String, translate: suspend (String) -> String): String {
        if (piece.length < 1500) return translate(piece)
        val sentences = piece.split(Regex("(?<=[.!?؟。])\\s+"))
        val chunks = ArrayList<String>()
        val buf = StringBuilder()
        for (s in sentences) {
            if (buf.length + s.length > 1200 && buf.isNotEmpty()) { chunks += buf.toString(); buf.clear() }
            buf.append(s).append(' ')
        }
        if (buf.isNotEmpty()) chunks += buf.toString()
        return chunks.map { translate(it.trim()) }.joinToString(" ")
    }
}

/** Letter-based language guess, same rules as the Windows app (translator/detect.py). */
object Detect {
    fun guess(text: String): String {
        val s = text.take(4000)
        fun count(r: String) = Regex(r).findAll(s).count()
        val counts = mapOf(
            "arabic" to count("[\\u0600-\\u06FF\\u0750-\\u077F\\uFB50-\\uFDFF\\uFE70-\\uFEFF]"),
            "cyrillic" to count("[\\u0400-\\u04FF]"),
            "devanagari" to count("[\\u0900-\\u097F]"),
            "hangul" to count("[\\uAC00-\\uD7AF]"),
            "kana" to count("[\\u3040-\\u30FF]"),
            "han" to count("[\\u4E00-\\u9FFF]"),
            "latin" to count("[A-Za-z\\u00C0-\\u024F]"),
        )
        val script = counts.maxByOrNull { it.value }!!
        if (script.value == 0) return "en"
        return when (script.key) {
            "arabic" -> {
                if (Regex("[ٹڈڑںےۓھ]").containsMatchIn(s)) return "ur"
                val words = Regex("[\\u0600-\\u06FF]+").findAll(s).map { it.value }.toList()
                val faWords = setOf("است", "این", "را", "که", "من", "می", "نمی", "خیلی", "برای", "هم", "بود", "شد")
                val arWords = setOf("في", "من", "على", "إلى", "الذي", "التي", "هذا", "كان", "لا", "ما", "أن", "إن", "عن")
                val fa = count("[پچژگ]") * 2 + count("[کی]") + 3 * words.count { it in faWords || it.startsWith("می") }
                val ar = count("[ةإأؤ]") * 2 + 3 * words.count { it in arWords } + 2 * words.count { it.startsWith("ال") }
                if (fa > ar) "fa" else "ar"
            }
            "cyrillic" -> "ru"
            "devanagari" -> "hi"
            "hangul" -> "ko"
            "kana", "han" -> if (counts.getValue("kana") > 0) "ja" else "zh"
            else -> "en"   // Latin: ML Kit's detector decides between the Latin languages
        }
    }
}
