package dev.learning.agent

import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test

/** First half only. The QA17 web test submits the two handwriting-only answers. */
class MethodCross17Test {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()
    private val ui=CurrentUi(screen)

    @Test fun draftTwoAnswersForWebSubmission(){
        val args=InstrumentationRegistry.getArguments()
        check(args.getString("origin")?.trimEnd('/')=="http://127.0.0.1:17613")
        ui.login(args);ui.chat()
        val client=screen.runOnIdle{ViewModelProvider(screen.activity)[Client::class.java]}
        val topic="双端手写 QA17"
        val id=runBlocking{(client.workspace("exams") as JSONArray).objects().single{it.getString("topic")==topic}.getString("id")}
        fun paper()=runBlocking{client.workspace("exams/$id") as JSONObject}
        val before=paper()
        val blanks=JSONArray(listOf("","")).toString()
        check(before.getString("state")=="active" && before.getJSONArray("answers").toString()==blanks)
        check(before.getJSONArray("question_data").objects().all{it.getJSONArray("strokes").length()==0})
        if(screen.onAllNodesWithContentDescription("更多").fetchSemanticsNodes().isNotEmpty())ui.icon("更多")
        else ui.icon("账号和设置")
        ui.click("自测记录")
        ui.click(topic)
        ui.waitText("2 未答")
        for(index in 0..1){
            val blank=hasText("手写步骤 · 0 笔") and hasClickAction()
            screen.onAllNodes(blank).onFirst().performSemanticsAction(SemanticsActions.OnClick)
            val area=screen.onAllNodesWithContentDescription("本题手写纸").onLast()
            area.performScrollTo().performTouchInput{
                if(index==0)swipe(centerLeft,centerRight,420) else swipe(centerRight,centerLeft,480)
            }
            ui.waitText((index+1).toString()+" 已答")
            val question=paper().getJSONArray("question_data").getJSONObject(index)
            check(question.getString("id")==before.getJSONArray("question_data").getJSONObject(index).getString("id"))
            val path=question.getJSONArray("strokes").getJSONArray(0)
            val increasing=path.getJSONArray(path.length()-1).getDouble(0)>path.getJSONArray(0).getDouble(0)
            check(increasing==(index==0))
            if(index==0)ui.click("手写步骤 · 1 笔")
        }
        val saved=paper()
        check(saved.getString("state")=="active" && saved.getJSONArray("answers").toString()==blanks)
        check(saved.getJSONArray("question_data").objects().all{it.getJSONArray("strokes").length()==1})
        ui.back();ui.waitText("自测记录")
    }
}
