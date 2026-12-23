package com.samir.offlinetranslator

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import org.xmlpull.v1.XmlPullParser
import android.util.Xml
import java.io.File
import java.util.zip.ZipInputStream

/** Getting text out of PDF, Word (.docx), text files and pictures. */
class Documents(private val context: Context, private val ocr: Ocr) {

    fun displayName(uri: Uri): String =
        runCatching {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                if (it.moveToFirst()) it.getString(0) else null
            }
        }.getOrNull() ?: uri.lastPathSegment ?: "file"

    suspend fun extract(uri: Uri, src: String, deep: Boolean, status: (String) -> Unit): String {
        val name = displayName(uri).lowercase()
        val mime = context.contentResolver.getType(uri) ?: ""
        return when {
            mime == "application/pdf" || name.endsWith(".pdf") -> readPdf(uri, src, deep, status)
            name.endsWith(".docx") || mime.contains("wordprocessingml") -> readDocx(uri)
            name.endsWith(".doc") -> error("Old .doc files are not supported. Save it as .docx first.")
            mime.startsWith("image/") || Regex("\\.(png|jpe?g|webp|bmp|gif|heic)$").containsMatchIn(name) ->
                ocr.read(ocr.loadBitmap(uri), src, deep, status)
            mime.startsWith("text/") || name.endsWith(".txt") || name.endsWith(".srt") ->
                context.contentResolver.openInputStream(uri)!!.use { it.readBytes().toString(Charsets.UTF_8) }
            else -> error("This file type is not supported: $name")
        }
    }

    private fun readDocx(uri: Uri): String {
        context.contentResolver.openInputStream(uri)!!.use { input ->
            ZipInputStream(input).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    if (entry.name != "word/document.xml") continue
                    val parser = Xml.newPullParser()
                    parser.setFeature(XmlPullParser.FEATURE_PROCESS_NAMESPACES, false)
                    parser.setInput(zip, "UTF-8")
                    val out = StringBuilder()
                    val para = StringBuilder()
                    while (parser.next() != XmlPullParser.END_DOCUMENT) {
                        when (parser.eventType) {
                            XmlPullParser.START_TAG -> when (parser.name) {
                                "w:t" -> para.append(parser.nextText())
                                "w:tab" -> para.append('\t')
                                "w:br" -> para.append('\n')
                            }
                            XmlPullParser.END_TAG -> if (parser.name == "w:p") {
                                if (para.isNotBlank()) out.append(para.trim()).append("\n\n")
                                para.clear()
                            }
                        }
                    }
                    return out.toString().trim()
                }
            }
        }
        error("This Word file looks damaged.")
    }

    private suspend fun readPdf(uri: Uri, src: String, deep: Boolean, status: (String) -> Unit): String {
        // copy to a local file: needed by the page renderer
        val file = File(context.cacheDir, "shared/current.pdf").apply { parentFile?.mkdirs() }
        context.contentResolver.openInputStream(uri)!!.use { i -> file.outputStream().use { i.copyTo(it) } }
        PDFBoxResourceLoader.init(context)
        val pages = ArrayList<String>()
        PDDocument.load(file).use { doc ->
            val n = doc.numberOfPages
            val stripper = PDFTextStripper()
            ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY).use { pfd ->
                PdfRenderer(pfd).use { renderer ->
                    for (i in 0 until n) {
                        currentCoroutineContext().ensureActive()
                        status("Reading page ${i + 1} of $n…")
                        stripper.startPage = i + 1
                        stripper.endPage = i + 1
                        val text = runCatching { stripper.getText(doc).trim() }.getOrDefault("")
                        if (text.length >= 30) { pages += text; continue }
                        // scanned page: render it sharply and read it with OCR
                        renderer.openPage(i).use { page ->
                            val scale = 2400f / maxOf(page.width, page.height)
                            val bmp = Bitmap.createBitmap((page.width * scale).toInt(), (page.height * scale).toInt(), Bitmap.Config.ARGB_8888)
                            bmp.eraseColor(Color.WHITE)
                            page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                            pages += ocr.read(bmp, src, deep) { s -> status("Page ${i + 1}/$n: $s") }
                        }
                    }
                }
            }
        }
        return pages.filter { it.isNotBlank() }.joinToString("\n\n")
    }
}
