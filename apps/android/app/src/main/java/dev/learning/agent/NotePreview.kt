package dev.learning.agent

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException

@Composable
internal fun NotePreview(content: String, client: Client, alwaysExpanded: Boolean = false) {
    var expanded by remember { mutableStateOf(alwaysExpanded) }
    if (!alwaysExpanded) TextButton(onClick = { expanded = !expanded }) { Text(if (expanded) "收起阅读" else "阅读笔记") }
    if (!expanded) return
    val links = remember(content) { Regex("""!?\[([^\]]*)\]\((/api/files/([0-9a-f-]{36})(?:/image)?)(?:#[^)]*)?\)""").findAll(content).toList() }
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        var offset = 0
        for (match in links) {
            LearningText(content.substring(offset, match.range.first))
            val key = match.groupValues[3]
            if (match.value.startsWith("!")) {
                var bitmap by remember(key) { mutableStateOf<android.graphics.Bitmap?>(null) }
                var error by remember(key) { mutableStateOf("") }
                LaunchedEffect(key) {
                    try { bitmap = client.noteImage(key) }
                    catch(e: CancellationException) { throw e }
                    catch(e: Exception) { error = e.message ?: "图片无法读取" }
                }
                bitmap?.let { Image(it.asImageBitmap(), match.groupValues[1], Modifier.fillMaxWidth().heightIn(max = 600.dp)) }
                if(error.isNotBlank()) Text(error)
            } else {
                Text("附件：${match.groupValues[1]}（可在课程资料中打开）")
            }
            offset = match.range.last + 1
        }
        LearningText(content.substring(offset))
    }
}
