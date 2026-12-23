package com.samir.offlinetranslator

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import java.io.File

private val Indigo = Color(0xFF4F46E5)
private val Violet = Color(0xFF7C3AED)
private val Sky = Color(0xFF0EA5E9)
private val Rose = Color(0xFFF43F5E)
private val Green = Color(0xFF059669)
private val Bg = Color(0xFFF4F6FB)
private val Soft = Color(0xFFEEF2FF)
private val HeaderBrush = Brush.linearGradient(listOf(Indigo, Violet, Sky))
private val ButtonBrush = Brush.horizontalGradient(listOf(Indigo, Violet))

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) handleIntent(intent)
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Indigo, secondary = Violet, background = Bg)) {
                Screen(vm)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    /** Text or files shared from other apps, or "Translate" from the text-selection menu. */
    private fun handleIntent(intent: Intent?) {
        intent ?: return
        when (intent.action) {
            Intent.ACTION_PROCESS_TEXT -> intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.let {
                vm.input = it.toString(); vm.translate()
            }
            Intent.ACTION_SEND -> {
                val text = intent.getStringExtra(Intent.EXTRA_TEXT)
                val uri: Uri? = if (Build.VERSION.SDK_INT >= 33)
                    intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_STREAM)
                when {
                    uri != null -> vm.openUri(uri)
                    !text.isNullOrBlank() -> { vm.input = text; vm.translate() }
                }
            }
            Intent.ACTION_VIEW -> intent.data?.let { vm.openUri(it) }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Screen(vm: MainViewModel) {
    val context = LocalContext.current
    val cameraFile = remember { File(context.cacheDir, "camera/photo.jpg").apply { parentFile?.mkdirs() } }
    val cameraUri = remember {
        FileProvider.getUriForFile(context, context.packageName + ".files", cameraFile)
    }
    val takePicture = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) vm.openUri(Uri.fromFile(cameraFile))
    }
    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        uri?.let { vm.openUri(it) }
    }
    val pickFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let { vm.openUri(it) }
    }

    Column(
        Modifier
            .fillMaxSize()
            .background(Bg)
            .systemBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        // colourful header
        Box(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(18.dp))
                .background(HeaderBrush)
                .padding(horizontal = 16.dp, vertical = 14.dp)
        ) {
            Column {
                Text("🌍  Offline Translator", color = Color.White, fontSize = 22.sp, fontWeight = FontWeight.SemiBold)
                Text("15 languages · text, photos, PDF, Word · works offline",
                    color = Color(0xFFE0E7FF), fontSize = 13.sp)
            }
        }

        // languages
        Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = Color.White)) {
            Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                LanguagePicker("From", vm.src, includeAuto = true, Modifier.weight(1f)) { vm.setSource(it) }
                IconButton(onClick = { vm.swap() },
                    modifier = Modifier.padding(horizontal = 4.dp).clip(CircleShape).background(Soft)) {
                    Icon(Icons.Default.SwapHoriz, "Swap", tint = Indigo)
                }
                LanguagePicker("To", vm.tgt, includeAuto = false, Modifier.weight(1f)) { vm.setTarget(it) }
            }
        }

        // sources: camera / gallery / file / paste
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            SourceButton(Icons.Default.PhotoCamera, "Camera", Modifier.weight(1f)) { takePicture.launch(cameraUri) }
            SourceButton(Icons.Default.Image, "Photo", Modifier.weight(1f)) {
                pickImage.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
            }
            SourceButton(Icons.Default.Description, "PDF/Word", Modifier.weight(1f)) {
                pickFile.launch(arrayOf("application/pdf",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain", "image/*"))
            }
            SourceButton(Icons.Default.ContentPaste, "Paste", Modifier.weight(1f)) {
                val cb = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                val clip = cb.primaryClip
                if (clip != null && clip.itemCount > 0) {
                    val item = clip.getItemAt(0)
                    if (item.uri != null) vm.openUri(item.uri)
                    else vm.input = item.coerceToText(context).toString()
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(checked = vm.deep, onCheckedChange = { vm.toggleDeep(it) })
            Text("Deep scan for poor pictures (slower)", fontSize = 13.sp, color = Color(0xFF374151))
        }
        vm.fileName?.let {
            Text("📄 $it", color = Indigo, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }

        // input
        Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = Color.White)) {
            Column(Modifier.padding(10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("✏️  Original", color = Indigo, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    if (vm.input.isNotEmpty()) TextButton(onClick = { vm.clear() }) { Text("Clear") }
                }
                OutlinedTextField(
                    value = vm.input,
                    onValueChange = { vm.input = it },
                    placeholder = { Text("Type or paste text, or pick a photo / file above.\nText read from pictures appears here so you can fix mistakes.") },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 140.dp),
                    textStyle = TextStyle(fontSize = 17.sp, textDirection = TextDirection.Content),
                    shape = RoundedCornerShape(12.dp),
                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Indigo, unfocusedBorderColor = Color(0xFFC7D2FE))
                )
            }
        }

        // translate / stop
        if (vm.busy) {
            Button(onClick = { vm.stop() }, modifier = Modifier.fillMaxWidth().height(52.dp),
                shape = RoundedCornerShape(14.dp), colors = ButtonDefaults.buttonColors(containerColor = Rose)) {
                Icon(Icons.Default.Stop, null); Spacer(Modifier.width(8.dp)); Text("Stop", fontSize = 17.sp)
            }
        } else {
            Box(
                Modifier.fillMaxWidth().height(52.dp).clip(RoundedCornerShape(14.dp)).background(ButtonBrush),
                contentAlignment = Alignment.Center
            ) {
                TextButton(onClick = { vm.translate() }, modifier = Modifier.fillMaxSize()) {
                    Icon(Icons.Default.Translate, null, tint = Color.White)
                    Spacer(Modifier.width(8.dp))
                    Text("Translate", color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
        if (vm.busy) {
            if (vm.progress >= 0f) LinearProgressIndicator(progress = { vm.progress }, modifier = Modifier.fillMaxWidth(), color = Indigo)
            else LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = Indigo)
        }
        Text(vm.status, fontSize = 13.sp, color = Color(0xFF4B5563))

        // output
        Card(shape = RoundedCornerShape(16.dp), colors = CardDefaults.cardColors(containerColor = Color.White)) {
            Column(Modifier.padding(10.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("✅  Translation", color = Green, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    IconButton(onClick = {
                        val cb = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        cb.setPrimaryClip(ClipData.newPlainText("translation", vm.output))
                        Toast.makeText(context, "Copied", Toast.LENGTH_SHORT).show()
                    }, enabled = vm.output.isNotEmpty()) { Icon(Icons.Default.ContentCopy, "Copy", tint = Indigo) }
                    IconButton(onClick = {
                        val send = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, vm.output)
                        context.startActivity(Intent.createChooser(send, "Share translation"))
                    }, enabled = vm.output.isNotEmpty()) { Icon(Icons.Default.Share, "Share", tint = Indigo) }
                }
                SelectionContainer {
                    Text(
                        if (vm.output.isEmpty()) "Translation appears here." else vm.output,
                        color = if (vm.output.isEmpty()) Color(0xFF9CA3AF) else Color(0xFF111827),
                        style = TextStyle(fontSize = 17.sp, textDirection = TextDirection.Content),
                        modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp)
                            .border(1.dp, Color(0xFFD1FAE5), RoundedCornerShape(12.dp)).padding(12.dp)
                    )
                }
            }
        }
        Text("Translation: Google ML Kit (offline) · Text reading: Tesseract · v${BuildConfigVersion.name(context)}",
            fontSize = 11.sp, color = Color(0xFF9CA3AF), textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth())
    }
}

object BuildConfigVersion {
    fun name(context: Context): String =
        runCatching { context.packageManager.getPackageInfo(context.packageName, 0).versionName }.getOrNull() ?: ""
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun LanguagePicker(label: String, selected: String, includeAuto: Boolean, modifier: Modifier, onPick: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val text = if (selected == Languages.AUTO) "✨ Detect" else Languages.get(selected).name
    ExposedDropdownMenuBox(expanded = open, onExpandedChange = { open = it }, modifier = modifier) {
        OutlinedTextField(
            value = text, onValueChange = {}, readOnly = true, singleLine = true,
            label = { Text(label) },
            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(open) },
            modifier = Modifier.menuAnchor(MenuAnchorType.PrimaryNotEditable).fillMaxWidth(),
            shape = RoundedCornerShape(12.dp),
            colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Indigo, unfocusedBorderColor = Color(0xFFC7D2FE))
        )
        ExposedDropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            if (includeAuto) DropdownMenuItem(text = { Text("✨ Detect language") }, onClick = { onPick(Languages.AUTO); open = false })
            Languages.all.forEach { lang ->
                DropdownMenuItem(text = { Text(lang.label) }, onClick = { onPick(lang.key); open = false })
            }
        }
    }
}

@Composable
fun SourceButton(icon: ImageVector, label: String, modifier: Modifier, onClick: () -> Unit) {
    Surface(onClick = onClick, modifier = modifier, shape = RoundedCornerShape(14.dp), color = Soft,
        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFFC7D2FE))) {
        Column(Modifier.padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, label, tint = Indigo)
            Text(label, fontSize = 12.sp, color = Indigo, maxLines = 1)
        }
    }
}
