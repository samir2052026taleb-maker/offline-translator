package com.samir.offlinetranslator

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import com.googlecode.tesseract.android.TessBaseAPI
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * Reading text from photos and scans with Tesseract, after cleaning the picture up
 * (enlarge small pictures, white-on-black to black-on-white, remove shadows, black/white).
 */
class Ocr(private val context: Context) {
    private val dataDir = File(context.filesDir, "ocr")          // must contain tessdata/
    private val tessdata = File(dataDir, "tessdata")
    @Volatile private var api: TessBaseAPI? = null

    companion object {
        private const val REPO = "https://huggingface.co/IrieDinamik/ocr-tessdata-best/resolve/1fb855ea745f5b6001a575c698f74f02c8b66818/"
    }

    fun stop() { api?.stop() }

    /** Download the OCR data files we still miss (each 2-15 MB, once). */
    private fun ensure(names: List<String>, status: (String) -> Unit) {
        for (name in names) {
            val dest = File(tessdata, "$name.traineddata")
            if (dest.exists()) continue
            status("Downloading text-reading data for ${name.substringAfter('/')} (once)…")
            dest.parentFile?.mkdirs()
            val part = File(dest.path + ".part")
            val conn = URL(REPO + "$name.traineddata").openConnection() as HttpURLConnection
            conn.connectTimeout = 30000
            conn.readTimeout = 60000
            conn.instanceFollowRedirects = true
            conn.inputStream.use { input -> part.outputStream().use { input.copyTo(it) } }
            part.renameTo(dest)
        }
    }

    // ------------------------------------------------------------- image loading & clean-up
    fun loadBitmap(uri: Uri): Bitmap {
        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        context.contentResolver.openInputStream(uri)!!.use { BitmapFactory.decodeStream(it, null, opts) }
        var sample = 1
        while (max(opts.outWidth, opts.outHeight) / sample > 4000) sample *= 2
        val bmp = context.contentResolver.openInputStream(uri)!!.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
        } ?: error("Cannot open this image")
        val rotation = runCatching {
            context.contentResolver.openInputStream(uri)!!.use {
                ExifInterface(it).rotationDegrees
            }
        }.getOrDefault(0)
        if (rotation == 0) return bmp
        val m = Matrix().apply { postRotate(rotation.toFloat()) }
        return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true)
    }

    private class Gray(val w: Int, val h: Int, val px: IntArray) {
        fun toBitmap(): Bitmap {
            val colors = IntArray(px.size) { val v = px[it]; Color.rgb(v, v, v) }
            return Bitmap.createBitmap(colors, w, h, Bitmap.Config.ARGB_8888)
        }
    }

    private fun toGray(src: Bitmap): Gray {
        var bmp = src
        val longest = max(bmp.width, bmp.height)
        val target = when {
            longest < 1800 -> 1800        // small/low-res picture: enlarge
            longest > 3200 -> 3200        // huge photo: shrink (only slows things down)
            else -> longest
        }
        if (target != longest) {
            val f = target.toFloat() / longest
            bmp = Bitmap.createScaledBitmap(bmp, (bmp.width * f).roundToInt(), (bmp.height * f).roundToInt(), true)
        }
        val w = bmp.width; val h = bmp.height
        val argb = IntArray(w * h)
        bmp.getPixels(argb, 0, w, 0, 0, w, h)
        var sum = 0L
        val g = IntArray(w * h) { i ->
            val c = argb[i]
            val v = (Color.red(c) * 299 + Color.green(c) * 587 + Color.blue(c) * 114) / 1000
            sum += v; v
        }
        if (sum / g.size < 110) for (i in g.indices) g[i] = 255 - g[i]   // light text on dark
        return Gray(w, h, g)
    }

    /** Divide by a heavily blurred copy: removes shadows, uneven light and paper texture. */
    private fun flatten(g: Gray): Gray {
        val w = g.w; val h = g.h; val r = max(15, max(w, h) / 60)
        val integral = LongArray((w + 1) * (h + 1))
        for (y in 0 until h) {
            var row = 0L
            for (x in 0 until w) {
                row += g.px[y * w + x]
                integral[(y + 1) * (w + 1) + x + 1] = integral[y * (w + 1) + x + 1] + row
            }
        }
        val out = IntArray(w * h)
        for (y in 0 until h) {
            val y0 = max(0, y - r); val y1 = minOf(h, y + r + 1)
            for (x in 0 until w) {
                val x0 = max(0, x - r); val x1 = minOf(w, x + r + 1)
                val s = integral[y1 * (w + 1) + x1] - integral[y0 * (w + 1) + x1] - integral[y1 * (w + 1) + x0] + integral[y0 * (w + 1) + x0]
                val mean = s.toDouble() / ((y1 - y0) * (x1 - x0))
                out[y * w + x] = minOf(255, (g.px[y * w + x] * 255.0 / max(1.0, mean)).roundToInt())
            }
        }
        return Gray(w, h, out)
    }

    private fun otsu(g: Gray): Gray {
        val hist = IntArray(256)
        g.px.forEach { hist[it]++ }
        val total = g.px.size
        var sumAll = 0.0
        for (i in 0..255) sumAll += i * hist[i].toDouble()
        var sumB = 0.0; var wB = 0; var best = 0.0; var threshold = 128
        for (t in 0..255) {
            wB += hist[t]; if (wB == 0) continue
            val wF = total - wB; if (wF == 0) break
            sumB += t * hist[t].toDouble()
            val mB = sumB / wB; val mF = (sumAll - sumB) / wF
            val between = wB.toDouble() * wF * (mB - mF) * (mB - mF)
            if (between > best) { best = between; threshold = t }
        }
        return Gray(g.w, g.h, IntArray(total) { if (g.px[it] > threshold) 255 else 0 })
    }

    // ------------------------------------------------------------- reading
    private fun run(bmp: Bitmap, lang: String, psm: Int): Pair<Int, String> {
        val t = TessBaseAPI()
        api = t
        try {
            if (!t.init(dataDir.absolutePath, lang, TessBaseAPI.OEM_LSTM_ONLY)) error("OCR data missing for $lang")
            t.pageSegMode = psm
            t.setVariable("preserve_interword_spaces", "1")
            t.setImage(bmp)
            val text = t.utF8Text ?: ""
            val conf = t.meanConfidence()
            val lines = text.lines().filter { line -> line.count { it.isLetter() } >= 2 || line.isBlank() }
            return conf to lines.joinToString("\n").replace(Regex("\\n{3,}"), "\n\n").trim()
        } finally {
            api = null
            t.recycle()
        }
    }

    private fun langsFor(src: String): List<String> =
        if (src == Languages.AUTO) listOf("ara", "fas", "eng")
        else Languages.get(src).tess.let { if (it == "eng") listOf("eng") else listOf(it, "eng") }

    /**
     * Read text from a picture. Quick path first; more clean-ups only if the result
     * looks unsure or [deep] is on. Returns the text.
     */
    suspend fun read(bitmap: Bitmap, src: String, deep: Boolean, status: (String) -> Unit): String {
        var names = langsFor(src)
        ensure(names, status)
        status("Reading text from the picture…")
        val gray = toGray(bitmap)
        currentCoroutineContext().ensureActive()
        val flat = flatten(gray)
        val clean = otsu(flat)
        var lang = names.joinToString("+")
        var best = run(clean.toBitmap(), lang, TessBaseAPI.PageSegMode.PSM_SINGLE_BLOCK)
        currentCoroutineContext().ensureActive()

        // "Detect language": the picture turned out to be in a Latin alphabet -> re-read
        // with the model that knows French/German/Turkish/... letters
        if (src == Languages.AUTO) {
            val latin = best.second.count { it in 'A'..'z' || it in '\u00C0'..'\u024F' }
            val arabic = best.second.count { it in '\u0600'..'\u06FF' }
            if (latin > arabic * 2 && latin > 10) {
                names = listOf("script/Latin"); ensure(names, status)
                lang = names.joinToString("+")
                best = run(clean.toBitmap(), lang, TessBaseAPI.PageSegMode.PSM_SINGLE_BLOCK)
            }
        }
        if (deep || best.first < 75) {
            status(if (deep) "Deep scan: trying more clean-ups…" else "Picture is unclear, trying more clean-ups…")
            val tries = listOf(
                { run(flat.toBitmap(), lang, TessBaseAPI.PageSegMode.PSM_SINGLE_BLOCK) },
                { run(gray.toBitmap(), lang, TessBaseAPI.PageSegMode.PSM_SINGLE_BLOCK) },
                { run(clean.toBitmap(), lang, TessBaseAPI.PageSegMode.PSM_AUTO) },
            )
            for (t in tries) {
                currentCoroutineContext().ensureActive()
                val r = t()
                if (r.first > best.first) best = r
            }
        }
        return best.second
    }
}
