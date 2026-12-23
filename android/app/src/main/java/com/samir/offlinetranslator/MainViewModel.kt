package com.samir.offlinetranslator

import android.app.Application
import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainViewModel(app: Application) : AndroidViewModel(app) {
    private val prefs = app.getSharedPreferences("settings", Context.MODE_PRIVATE)
    private val engine = TranslateEngine()
    private val ocr = Ocr(app)
    private val documents = Documents(app, ocr)

    var input by mutableStateOf("")
    var output by mutableStateOf("")
    var src by mutableStateOf(prefs.getString("src", Languages.AUTO)!!)
        private set
    var tgt by mutableStateOf(prefs.getString("tgt", "en")!!)
        private set
    var deep by mutableStateOf(prefs.getBoolean("deep", false))
        private set
    var busy by mutableStateOf(false)
        private set
    var status by mutableStateOf("Ready. Works offline after the first download of each language.")
        private set
    var progress by mutableFloatStateOf(-1f)   // -1 = unknown
        private set
    var fileName by mutableStateOf<String?>(null)
        private set
    var detected by mutableStateOf<String?>(null)
        private set

    private var job: Job? = null

    private fun showStatus(s: String) { status = s }

    fun setSource(key: String) { src = key; prefs.edit().putString("src", key).apply() }

    fun setTarget(key: String) {
        val changed = key != tgt
        tgt = key
        prefs.edit().putString("tgt", key).apply()
        // changing the target language re-translates straight away
        if (changed && input.isNotBlank() && output.isNotBlank()) translate()
    }

    fun toggleDeep(on: Boolean) { deep = on; prefs.edit().putBoolean("deep", on).apply() }

    fun swap() {
        val s = if (src == Languages.AUTO) (detected ?: Detect.guess(input)) else src
        val newSrc = tgt
        src = newSrc; tgt = s
        prefs.edit().putString("src", src).putString("tgt", tgt).apply()
        if (output.isNotBlank()) { input = output; output = ""; translate() }
    }

    fun stop() {
        job?.cancel()
        ocr.stop()
        job = null
        busy = false
        progress = -1f
        status = "Stopped."
    }

    fun clear() { stop(); input = ""; output = ""; fileName = null; status = "Ready." }

    /** Run one task at a time; a new task (or Stop) cancels the previous one at once. */
    private fun launchTask(block: suspend () -> Unit) {
        job?.cancel()
        ocr.stop()
        busy = true
        progress = -1f
        job = viewModelScope.launch {
            try {
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                status = "Problem: ${e.message ?: e.javaClass.simpleName}"
            } finally {
                if (job == coroutineContext[Job]) { busy = false; progress = -1f }
            }
        }
    }

    fun translate() {
        val text = input
        if (text.isBlank()) { status = "Type, paste or open something to translate first."; return }
        val target = tgt
        val source = src
        launchTask {
            output = ""
            val from = if (source == Languages.AUTO) engine.detect(text) else source
            detected = from
            if (from == target) {
                output = text
                status = "The text is already in ${Languages.get(target).name}."
                return@launchTask
            }
            val result = engine.translate(text, from, target,
                status = { showStatus(it) },
                partial = { soFar, p -> output = soFar; progress = p })
            output = result
            status = "Translated from ${Languages.get(from).name} to ${Languages.get(target).name}."
        }
    }

    fun openUri(uri: Uri) {
        val name = documents.displayName(uri)
        fileName = name
        output = ""
        val source = src; val d = deep
        launchTask {
            status = "Reading $name…"
            val text = withContext(Dispatchers.IO) { documents.extract(uri, source, d) { s -> post { status = s } } }
            input = text
            if (text.isBlank()) { status = "No text found in this file."; return@launchTask }
            translateNow()
        }
    }

    fun openBitmap(bmp: Bitmap, label: String) {
        fileName = label
        output = ""
        val source = src; val d = deep
        launchTask {
            val text = withContext(Dispatchers.Default) { ocr.read(bmp, source, d) { s -> post { status = s } } }
            input = text
            if (text.isBlank()) { status = "No text found in the picture."; return@launchTask }
            translateNow()
        }
    }

    /** Called from inside a running task (keeps the same Stop button / job). */
    private suspend fun translateNow() {
        val text = input
        val from = if (src == Languages.AUTO) engine.detect(text) else src
        detected = from
        if (from == tgt) { output = text; status = "The text is already in ${Languages.get(tgt).name}."; return }
        output = engine.translate(text, from, tgt, status = { showStatus(it) },
            partial = { soFar, p -> output = soFar; progress = p })
        status = "Translated from ${Languages.get(from).name} to ${Languages.get(tgt).name}."
    }

    private fun post(block: () -> Unit) { viewModelScope.launch(Dispatchers.Main) { block() } }

    override fun onCleared() { job?.cancel() }
}
