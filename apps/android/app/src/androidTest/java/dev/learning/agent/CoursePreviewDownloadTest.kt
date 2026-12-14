package dev.learning.agent

import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import java.security.MessageDigest
import kotlinx.coroutines.runBlocking
import org.junit.Rule
import org.junit.Test

/** QA only. Verify bytes, not just HTTP status or the presence of a cache file. */
class CoursePreviewDownloadTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun uncachedCopiesMatchOriginal() {
        val args = InstrumentationRegistry.getArguments()
        val id = requireNotNull(args.getString("assetId"))
        val expected = requireNotNull(args.getString("sha256"))
        val count = args.getString("repeats")?.toInt()?.coerceIn(1, 30) ?: 3
        CurrentUi(screen).login(args)
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        var failures = 0
        runBlocking {
            repeat(count) {
                try {
                    val file = client.ensurePdfFile(id, refresh = true)
                    val digest = MessageDigest.getInstance("SHA-256")
                    file.inputStream().buffered().use { input ->
                        val buffer = ByteArray(32 * 1024)
                        while (true) {
                            val n = input.read(buffer)
                            if (n == -1) break
                            digest.update(buffer, 0, n)
                        }
                    }
                    check(digest.digest().joinToString("") { "%02x".format(it) } == expected)
                } catch (e: java.io.IOException) {
                    failures++
                    android.util.Log.w("AlanPdf", "QA request ${it + 1} failed (${e.javaClass.simpleName})")
                }
            }
        }
        check(failures == 0) { "$failures / $count previews failed" }
    }
}
