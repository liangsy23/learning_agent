package dev.learning.agent

import android.os.Bundle
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.security.MessageDigest
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

/** Only a disposable emulator with adb reverse to the isolated demo service. */
class ProductivityJourneyTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    private fun login(): CurrentUi {
        val args = Bundle(InstrumentationRegistry.getArguments())
        require(args.getString("origin") == "http://127.0.0.1:8010")
        require(args.getString("account")?.startsWith("demo-") == true)
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val file = File(ctx.cacheDir, "demo-session-once")
        if (file.isFile) {
            args.putString("password", file.readText().trim())
            check(file.delete())
        }
        return CurrentUi(screen).also { it.login(args) }
    }

    private fun tapPart(label: String) {
        val match = hasText(label, substring = true) and hasClickAction()
        screen.waitUntil(90_000) { screen.onAllNodes(match).fetchSemanticsNodes().isNotEmpty() }
        screen.onAllNodes(match).onLast().performSemanticsAction(SemanticsActions.OnClick)
    }

    @Test fun recordTwoPagesAndAttach() {
        val inst = InstrumentationRegistry.getInstrumentation()
        val ctx = inst.targetContext
        val args = InstrumentationRegistry.getArguments()
        require(ctx.packageName == "dev.learning.agent.productivity")
        require(android.os.Build.HARDWARE in setOf("ranchu", "goldfish"))
        require(args.getString("microphone") == "emulator-only")
        val lesson = requireNotNull(args.getString("lesson"))
        val asset = requireNotNull(args.getString("slides"))
        login()
        val classes = Classes(ctx)
        val sync = ClassSync(classes)
        sync.sync()
        check(classes.activeLesson() == null && !classes.automaticRecording)
        check(Recorder.captureState.value.phase == CapturePhase.IDLE)
        ctx.startForegroundService(Recorder.startIntent(ctx))
        val id: String
        try {
            screen.waitUntil(45_000) {
                val state = Recorder.captureState.value
                state.phase == CapturePhase.RECORDING &&
                    android.os.SystemClock.elapsedRealtime() - (state.startedAt ?: Long.MAX_VALUE) >= 1_000
            }
            id = requireNotNull(Recorder.captureState.value.recordingId)
            check(!Recorder.markDoubt(ctx, "another-recording", asset, 12))
            check(Recorder.markDoubt(ctx, id, asset, 13))
            check(Recorder.markDoubt(ctx, id, asset, 14))
            check(Recorder.captureState.value.markCount == 2)
        } finally {
            ctx.startService(Recorder.stopIntent(ctx))
        }
        screen.waitUntil(45_000) { Recorder.captureState.value.phase == CapturePhase.IDLE }
        check(!Recorder.markDoubt(ctx, id, asset, 15))
        val pending = classes.recordingItems().single { it.id == id }
        check(pending.state == RecordingUploadState.UNASSIGNED && pending.lessonId == null)
        val taps = pending.pageMarks
        check(taps.map { it.page } == listOf(13, 14) && taps[0].id != taps[1].id)
        val store = RecordingStore(classes.directory(classes.identity))
        val audio = store.audio().single { store.row(it)?.id == id }
        check(taps[0].offsetMs in 1..taps[1].offsetMs && taps[1].offsetMs <= recordedOffsetMs(audio.length()))
        val sha = MessageDigest.getInstance("SHA-256").digest(audio.readBytes())
            .joinToString("") { "%02x".format(it) }
        check(classes.associateRecording(id, lesson))
        sync.sync()
        sync.sync()
        val uploaded = classes.recordingItems().single { it.id == id }
        check(uploaded.state == RecordingUploadState.UPLOADED && uploaded.lessonId == lesson)
        check(taps == uploaded.pageMarks && !audio.exists())
        val receipt = JSONObject().put("recording", id).put("sha256", sha).put("marks", taps.payload())
        File(ctx.cacheDir, "demo-capture-receipt.json").writeText(receipt.toString())
    }

    @Test fun verifyEarlierReasonAndReturnToNewCourse() {
        val ui = login()
        ui.chat()
        ui.waitText("从变化处开始")
        ui.click("为什么从这里开始")
        ui.waitText("共同步骤")
        tapPart("看原答 · ")
        ui.waitText("先找等电阻圆")
        ui.click("回到当前题目")
        screen.waitUntil(90_000) {
            screen.onAllNodes(hasContentDescription("课件第 1 页")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test fun verifyWebExperimentAndOpenSource() {
        val ui = login()
        ui.chat()
        ui.waitText("动手验证")
        ui.click("回看验证结果")
        ui.waitText("新条件判分")
        ui.waitText("选择串联补偿方向 · 正确")
        ui.waitText("判断阻抗是否匹配 · 正确")
        ui.waitText("驻波比 1")
        ui.click("为什么建议我试这个？")
        ui.waitText("实验模板 v1")
        ui.click("回到原题")
        screen.waitUntil(90_000) {
            screen.onAllNodes(hasContentDescription("课件第 1 页")).fetchSemanticsNodes().isNotEmpty()
        }
    }

    /** Read the generated conditions from the UI, never the server's private trial. */
    @Test fun moveFaultReadPulsesAndTransfer() {
        val ui = login()
        ui.chat()
        fun exists(matcher: SemanticsMatcher) = screen.onAllNodes(matcher).fetchSemanticsNodes().isNotEmpty()
        fun shown(label: String) = exists(hasText(label, substring = true))
        fun tap(label: String) {
            val match = hasText(label, substring = true) and hasClickAction() and isEnabled()
            screen.waitUntil(60_000) { exists(match) }
            screen.onAllNodes(match).onLast().performSemanticsAction(SemanticsActions.OnClick)
        }
        fun read(label: String): String {
            ui.waitText(label)
            val node = screen.onAllNodes(hasText(label, substring = true)).onLast().fetchSemanticsNode()
            return node.config[SemanticsProperties.Text].joinToString(" ") { it.text }
        }
        fun adjust(label: String, value: Double) {
            screen.onNodeWithContentDescription(label).performSemanticsAction(SemanticsActions.SetProgress) {
                it(value.toFloat())
            }
            screen.waitForIdle()
        }

        ui.waitText("从回波能定位一处断点吗")
        val resume = when {
            shown("回看验证结果") -> "回看验证结果"
            shown("继续验证") -> "继续验证"
            else -> "试一次"
        }
        tap(resume)
        screen.waitUntil(60_000) {
            shown("先预测") || shown("模拟验证") || shown("换条件 · 自己判断") || shown("新条件判分")
        }
        if (shown("先预测")) {
            check(!exists(hasContentDescription("发射与回波波形")))
            tap("条件不足")
            tap("记录预测并验证")
            ui.waitText("模拟验证")
        }
        if (shown("模拟验证")) {
            val wave = read("模拟波形 · 波速")
            val speed = Regex("""波速 ([0-9.]+)""").find(wave)!!.groupValues[1].toDouble()
            val position = if ("断点位于 120 m" in wave) 80 else 120
            adjust("断点位置", position.toDouble())
            tap("移动断点")
            ui.waitText("断点位于 $position m")
            tap("标发射")
            adjust("时间光标", 2.0 * position / (100 * speed))
            tap("标回波")
            tap("重算距离")
            ui.waitText("标记在峰顶附近")
            tap("换一组条件独立判断")
            ui.waitText("换条件 · 自己判断")
        }
        if (shown("换条件 · 自己判断")) {
            check(!exists(hasContentDescription("发射与回波波形")))
            val question = read("× 10⁸ m/s · 往返时差")
            val (speed, delta) = Regex("""波速 ([0-9.]+) × 10⁸ m/s · 往返时差 ([0-9.]+)""")
                .find(question)!!.destructured
            val distance = speed.toDouble() * 50 * delta.toDouble()
            val field = hasSetTextAction() and hasText("断点距离（米）")
            screen.onNode(field).performTextReplacement(distance.toString())
            val condition = read("为什么不能直接测距")
            tap("还缺什么 ·")
            tap(when {
                "速度未知" in condition -> "缺少波速"
                "单频" in condition -> "没有往返时间"
                "多重回波" in condition -> "无法分辨回波"
                else -> error("Unrecognized alternative")
            })
            tap("这次作答 ·")
            tap("独立完成")
            tap("提交新判断")
        }
        ui.waitText("新条件判分")
        ui.waitText("由传播时差定位 · 正确")
        ui.waitText("判断测距条件是否足够 · 正确")
    }

    private fun openReview(): CurrentUi {
        val ui = login()
        ui.click("学习")
        ui.icon("课堂录音")
        ui.click("课堂疑点与补读")
        ui.waitText("课次 · ")
        if (screen.onAllNodes(hasText("课次 · 请选择", substring = true)).fetchSemanticsNodes().isNotEmpty()) {
            tapPart("课次 · 请选择")
            tapPart("微波技术")
        }
        ui.waitText("回听原声 · 0:59")
        ui.waitText("归一化阻抗")
        return ui
    }

    @Test fun openMatchingBookFromRecording() {
        val ui = openReview()
        ui.click("这段原声涉及的资料（3）")
        ui.waitText("本周作业.pdf")
        ui.click("电磁场应用.pdf · 印页 143 · PDF 155")
        screen.waitUntil(90_000) {
            screen.onAllNodes(hasContentDescription("课件第 155 页")).fetchSemanticsNodes().isNotEmpty()
        }
        ui.click("回到补读")
        ui.waitText("回听原声 · 0:59")
    }

    @Test fun openDesktopMarkAndReturnToTextbook() {
        val ui = openReview()
        ui.waitText("返回 印页 89 · PDF 89")
        ui.click("印页 143 · PDF 155")
        screen.waitUntil(90_000) { screen.onAllNodes(hasContentDescription("课件第 155 页")).fetchSemanticsNodes().isNotEmpty() }
        ui.click("回到补读")
        ui.click("返回 印页 89 · PDF 89")
        screen.waitUntil(90_000) { screen.onAllNodes(hasContentDescription("课件第 89 页")).fetchSemanticsNodes().isNotEmpty() }
    }
}
