package dev.learning.agent

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import java.util.UUID
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject

internal data class ProbeReceipt(val input: ProbeInput, val id: String)
internal data class ProbeInput(val revision: Int, val choice: Int, val reason: String, val assistance: String) {
    fun receipt(last: ProbeReceipt?): ProbeReceipt =
        last?.takeIf { it.input == this } ?: ProbeReceipt(this, UUID.randomUUID().toString())

    fun json(id: String) = JSONObject().put("request_id",id).put("revision",revision)
        .put("choice",choice).put("reason",reason).put("assistance",assistance)
}

@Composable
internal fun TeachingCard(client: Client, summary: JSONObject, open: (JSONObject) -> Unit) {
    val key = summary.getString("run_id")
    val path = "agent/teaching/$key"
    val scope = rememberCoroutineScope()
    var current by remember(key) { mutableStateOf<JSONObject?>(null) }
    var selected by remember(key) { mutableStateOf(-1) }
    var reason by remember(key) { mutableStateOf("") }
    var help by remember(key) { mutableStateOf("unknown") }
    var receipt by remember(key) { mutableStateOf<ProbeReceipt?>(null) }
    var busy by remember(key) { mutableStateOf(false) }
    var error by remember(key) { mutableStateOf("") }
    var showWhy by remember(key) { mutableStateOf(false) }
    var old by remember(key) { mutableStateOf<JSONObject?>(null) }
    fun reset() { selected = -1; reason = ""; help = "unknown"; receipt = null }
    fun read(submit: Boolean=false, original: String?=null, back: Boolean=false) {
        if (busy) return
        val previous = current?.getInt("revision")
        if (submit && (selected < 0 || previous == null)) return
        busy = true
        error = ""
        old = null
        scope.launch {
            try {
                val next = if (submit && previous != null) {
                    val input = ProbeInput(previous,selected,reason,help)
                    val request = input.receipt(receipt)
                    receipt = request
                    client.apiCall("$path/answer","POST",input.json(request.id))
                } else client.apiCall(path)
                next as JSONObject
                if (previous != next.getInt("revision")) reset()
                current = next
                if (back) open(next.getJSONObject("source"))
                if (original != null && next.getJSONArray("records").objects().any { it.getString("id") == original }) {
                    old = client.apiCall(recordPath(original)) as JSONObject
                }
            } catch (e: CancellationException) { throw e }
            catch (e: ApiRequestRejected) {
                if (e.status in listOf(401,403,404,409)) { reset(); current=null }
                error=e.message ?: "原题有变，请刷新。"
            } catch (_: Exception) { error="未收到回执，可以重试或重新读取。" }
            finally { busy = false }
        }
    }
    LaunchedEffect(key, summary.optInt("revision"), client.historyRevision) { read() }
    OutlinedCard(modifier=Modifier.fillMaxWidth().testTag("personal-teaching")) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement=Arrangement.spacedBy(8.dp)) {
            current?.let { view ->
                val title = when(view.getString("stage")) {
                    "probe" -> "先核对一步"
                    "repair" -> "只补这一步"
                    "skip" -> "从变化处开始"
                    "resume" -> "接回原题"
                    else -> "回看原页"
                }
                Text(title+" · "+view.getString("skill"),fontWeight=FontWeight.SemiBold)
                Text(view.optionalText("feedback") ?: view.getString("reason"))
                view.optJSONObject("probe")?.let { question ->
                    Text(question.getString("prompt"))
                    question.optionalText("image")?.let { uri ->
                        val bitmap = remember(uri) {
                            val bytes = Base64.decode(uri.substringAfter(','), Base64.DEFAULT)
                            BitmapFactory.decodeByteArray(bytes,0,bytes.size)?.asImageBitmap()
                        }
                        bitmap?.let { Image(it, "阻抗圆图上的红点", Modifier.fillMaxWidth().heightIn(max=300.dp)) }
                    }
                    val options = question.getJSONArray("options")
                    repeat(options.length()) { i ->
                        OutlinedButton(enabled=!busy, onClick={selected=i},
                            modifier=Modifier.fillMaxWidth().testTag("probe-choice-$i")) {
                            Text((if (selected==i) "✓ " else "") + options.getString(i))
                        }
                    }
                    OutlinedTextField(value=reason, onValueChange={reason=it.take(600)}, enabled=!busy,
                        label={Text("当时怎么想的（选填）")},modifier=Modifier.fillMaxWidth())
                    ReviewPicker("这次作答", help, helpOptions, !busy) { help=it }
                    Button(enabled=!busy && selected>=0, onClick={read(submit=true)},
                        modifier=Modifier.testTag("probe-submit")) {Text("核对这一步")}
                }
                view.optionalText("change")?.let { Text(it + "。" + view.optString("limit") + "。") }
                TextButton(onClick={showWhy=!showWhy}) {Text(if(showWhy) "收起依据" else "为什么从这里开始")}
                if (showWhy) {
                    if(view.has("feedback")) Text(view.getString("reason"))
                    Text("共同步骤 · " + view.getString("common"))
                    view.getJSONArray("records").objects().forEach { ref ->
                        TextButton(enabled=!busy,onClick={read(original=ref.getString("id"))}) {
                            Text("看原答 · "+ref.workDate()+" · "+ref.optString("course"))
                        }
                    }
                    old?.let { OriginalWork(client, it, open) }
                }
                if(view.getJSONObject("source").hasLocation()) {
                    TextButton(enabled=!busy,onClick={read(back=true)}) {Text("回到当前题目")}
                }
            }
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (error.isNotBlank()) {
                Text(error,color=MaterialTheme.colorScheme.error)
                TextButton(enabled=!busy,onClick={read()}) {Text("重新读取")}
            }
        }
    }
}
