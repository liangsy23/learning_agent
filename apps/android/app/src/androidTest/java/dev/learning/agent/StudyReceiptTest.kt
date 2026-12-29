package dev.learning.agent

import org.json.JSONObject
import org.junit.Test
import java.util.UUID

class StudyReceiptTest {
    @Test fun originalPageAndOnlyFreshNoteCanBeUndone() {
        val id=UUID.randomUUID().toString()
        val fresh=JSONObject().put("kind","note").put("note_id",id).put("revision",1)
        check(!requireNotNull(studyWriteTarget(fresh)).has("undo_revision"))
        val target=requireNotNull(studyWriteTarget(fresh.put("created",true)))
        check(target.getString("note_id")==id && target.getInt("undo_revision")==1)
        check(!requireNotNull(studyWriteTarget(fresh.put("revision",2))).has("undo_revision"))
        check(!requireNotNull(studyWriteTarget(fresh.put("created",false))).has("undo_revision"))
        check(studyWriteTarget(fresh.put("note_id","bad"))==null)
        val annotation=JSONObject().put("kind","annotation").put("asset_id",id).put("page",18)
        val page=requireNotNull(studyWriteTarget(annotation))
        check(page.getString("asset_id")==id && page.getInt("page")==18 && !page.has("undo_revision"))
        check(studyWriteTarget(annotation.put("page",0))==null)
        check(studyWriteTarget(JSONObject().put("kind","reminder"))==null)
    }
}
