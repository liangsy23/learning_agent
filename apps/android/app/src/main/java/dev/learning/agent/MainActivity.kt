package dev.learning.agent

import android.content.ContentResolver
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import java.io.IOException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.*
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import okio.source
import org.json.JSONArray
import org.json.JSONObject

data class Asset(val id: String, val name: String, val size: Long)

class Client : ViewModel() {
    var origin by mutableStateOf("http://10.0.2.2:8010")
    var account by mutableStateOf("")
    var signedIn by mutableStateOf(false)
        private set

    var files by mutableStateOf(emptyList<Asset>())
        private set

    var busy by mutableStateOf(false)
        private set

    var notice by mutableStateOf("")
    var selected: Asset? = null
    private var token = ""
    private val http = OkHttpClient.Builder().followRedirects(false).build()

    private fun request(
        path: String,
        body: RequestBody? = null,
        query: Pair<String, String>? = null,
    ): Request {
        val base = origin.trim().toHttpUrl()
        require(
            base.username.isEmpty() &&
                base.password.isEmpty() &&
                base.encodedPath == "/" &&
                base.query == null &&
                base.fragment == null
        ) {
            "请输入服务根地址"
        }
        val url = base.newBuilder().addPathSegments("api/$path")
        query?.let { url.addQueryParameter(it.first, it.second) }
        val builder = Request.Builder().url(url.build()).header("X-Learning-Client", "1")
        if (token.isNotEmpty()) builder.header("Authorization", "Bearer $token")
        if (body != null) builder.post(body)
        return builder.build()
    }

    private fun <T> execute(request: Request, consume: (ResponseBody) -> T): T {
        return http.newCall(request).execute().use { response ->
            val body = response.body ?: throw IOException("响应为空")
            if (!response.isSuccessful) throw IOException("请求失败（HTTP ${response.code}）")
            consume(body)
        }
    }

    private fun listFiles(): List<Asset> {
        val rows = execute(request("files")) { JSONArray(it.string()) }
        return List(rows.length()) { i ->
            val item = rows.getJSONObject(i)
            Asset(item.getString("id"), item.getString("name"), item.getLong("size"))
        }
    }

    private fun runAction(action: suspend () -> Unit) {
        if (busy) return
        busy = true
        notice = ""
        viewModelScope.launch {
            try {
                action()
            } catch (e: Exception) {
                notice = e.localizedMessage ?: "连接失败"
            } finally {
                busy = false
            }
        }
    }

    fun login(password: String) = runAction {
        val data = JSONObject().put("name", account).put("password", password).toString()
        token =
            withContext(Dispatchers.IO) {
                execute(
                    request(
                        "login",
                        data.toRequestBody("application/json".toMediaType()),
                        "mobile" to "true",
                    )
                ) {
                    JSONObject(it.string()).getString("token")
                }
            }
        signedIn = true
        files = withContext(Dispatchers.IO) { listFiles() }
    }

    fun refresh() = runAction { files = withContext(Dispatchers.IO) { listFiles() } }

    fun logout() = runAction {
        withContext(Dispatchers.IO) {
            execute(request("logout", ByteArray(0).toRequestBody())) { Unit }
        }
        token = ""
        files = emptyList()
        selected = null
        signedIn = false
    }

    fun upload(resolver: ContentResolver, uri: Uri) = runAction {
        files =
            withContext(Dispatchers.IO) {
                val name =
                    resolver
                        .query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                        ?.use { if (it.moveToFirst()) it.getString(0) else null } ?: "upload.bin"
                val body =
                    object : RequestBody() {
                        override fun contentType() = "application/octet-stream".toMediaType()

                        override fun writeTo(sink: BufferedSink) {
                            val input = resolver.openInputStream(uri) ?: throw IOException("无法打开文件")
                            input.source().use { sink.writeAll(it) }
                        }
                    }
                execute(request("files", body, "name" to name)) { Unit }
                listFiles()
            }
    }

    fun save(resolver: ContentResolver, uri: Uri, asset: Asset) = runAction {
        withContext(Dispatchers.IO) {
            execute(request("files/${asset.id}")) { data ->
                val out = resolver.openOutputStream(uri, "wt") ?: throw IOException("无法写入文件")
                out.use { data.byteStream().copyTo(it) }
            }
        }
        notice = "文件已保存"
    }
}

class MainActivity : ComponentActivity() {
    private val client by viewModels<Client>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                var password by remember { mutableStateOf("") }
                val open =
                    rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri
                        ->
                        if (uri != null) client.upload(contentResolver, uri)
                    }
                val save =
                    rememberLauncherForActivityResult(
                        ActivityResultContracts.CreateDocument("application/octet-stream")
                    ) { uri ->
                        client.selected?.let {
                            if (uri != null) client.save(contentResolver, uri, it)
                        }
                    }
                Column(
                    Modifier.fillMaxSize().safeDrawingPadding().padding(24.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text("学习空间", style = MaterialTheme.typography.headlineLarge)
                    if (!client.signedIn) {
                        OutlinedTextField(
                            client.origin,
                            { client.origin = it },
                            label = { Text("服务地址") },
                            singleLine = true,
                            enabled = !client.busy,
                        )
                        OutlinedTextField(
                            client.account,
                            { client.account = it },
                            label = { Text("账号") },
                            singleLine = true,
                            enabled = !client.busy,
                        )
                        OutlinedTextField(
                            password,
                            { password = it },
                            label = { Text("密码") },
                            singleLine = true,
                            visualTransformation = PasswordVisualTransformation(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        )
                        Button(
                            onClick = {
                                client.login(password)
                                password = ""
                            },
                            enabled = !client.busy,
                        ) {
                            Text("登录")
                        }
                    } else {
                        Text(
                            "我的文件 · ${client.account}",
                            style = MaterialTheme.typography.titleLarge,
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(
                                onClick = { open.launch(arrayOf("*/*")) },
                                enabled = !client.busy,
                            ) {
                                Text("上传文件")
                            }
                            TextButton(onClick = { client.refresh() }, enabled = !client.busy) {
                                Text("刷新")
                            }
                            TextButton(onClick = { client.logout() }, enabled = !client.busy) {
                                Text("退出")
                            }
                        }
                        if (client.files.isEmpty() && !client.busy) Text("还没有文件")
                    }
                    if (client.busy) LinearProgressIndicator()
                    if (client.notice.isNotEmpty()) Text(client.notice)
                    LazyColumn {
                        items(client.files, key = { it.id }) { asset ->
                            TextButton(
                                enabled = !client.busy,
                                onClick = {
                                    client.selected = asset
                                    save.launch(asset.name)
                                },
                            ) {
                                Text("${asset.name} · ${asset.size} B")
                            }
                        }
                    }
                }
            }
        }
    }
}
