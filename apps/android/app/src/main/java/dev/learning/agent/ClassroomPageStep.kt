package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject

/** Prepare only the open page while the student is recording this lesson. */
@Composable
internal fun ClassroomPageStep(client: Client, asset: String, page: Int, materialLoaded: Boolean) {
    val capture by Recorder.captureState.collectAsState()
    if (capture.phase != CapturePhase.RECORDING || asset.isBlank() || !materialLoaded) return
    val context = LocalContext.current
    key(capture.recordingId, asset, page) {
        val recordingId = capture.recordingId
        var saved by remember { mutableStateOf(false) }
        var opened by remember { mutableStateOf(false) }
        var explanation by remember { mutableStateOf<String?>(null) }
        var missing by remember { mutableStateOf("") }
        LaunchedEffect(Unit) {
            // Skip quick flips. A student's tap starts the request immediately.
            withTimeoutOrNull(900) { snapshotFlow { opened }.first { it } }
            try {
                val result = client.workspace("classroom-step", "POST",
                    JSONObject().put("asset_id", asset).put("page", page)) as JSONObject
                explanation = result.optString("explanation")
                missing = result.optString("reason")
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                explanation = ""
                missing = "这页暂时无法核对，课后可以回听。"
            }
        }
        TextButton(onClick = {
            if (!opened && recordingId != null) saved = Recorder.markDoubt(context, recordingId, asset, page)
            opened = true
        }) { Text("这步没跟上") }
        if (opened) AlertDialog(onDismissRequest = { opened = false },
            title = { Text("课件第 ${page} 页") },
            text = { Column(Modifier.semantics { stateDescription = when {
                explanation == null -> "正在核对课件"
                explanation.isNullOrBlank() -> "缺少推导依据"
                else -> "已显示本页补步"
            } }, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(if (saved) "已在本机记下这页和录音时间点。" else "未能保存标记，请检查录音状态和疑点数量。", fontSize = 13.sp)
                val answer = explanation
                when {
                    answer == null -> Text("正在对照这页课件…")
                    answer.isNotBlank() -> Text(inlineText(answer), color = MaterialTheme.colorScheme.onSurface)
                    else -> Text(missing)
                }
                Text("这里按课件说明；老师刚在课堂改过的条件，可在转写后核对。", color = CalmMuted, fontSize = 13.sp)
            } }, confirmButton = { TextButton(onClick = { opened = false }) { Text("回到课件") } })
    }
}
