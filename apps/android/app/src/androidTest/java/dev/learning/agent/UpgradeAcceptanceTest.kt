package dev.learning.agent

import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Rule
import org.junit.Test

/** Install with adb -r over the real old package first; never clear app data. */
class UpgradeAcceptanceTest {
    @get:Rule val screen = createAndroidComposeRule<MainActivity>()

    @Test fun restoresExistingEncryptedSessionAfterCoverInstall() {
        val args = InstrumentationRegistry.getArguments()
        val expectedOrigin = requireNotNull(args.getString("expectedOrigin"))
        val expectedAccount = requireNotNull(args.getString("expectedAccount"))
        val session = checkNotNull(Classes(screen.activity).rememberedSession()) {
            "The old encrypted session was lost or could not be decrypted after upgrading"
        }
        check(session.origin == expectedOrigin && session.account == expectedAccount)
        check(session.token.isNotBlank())
        val client = screen.runOnIdle { ViewModelProvider(screen.activity)[Client::class.java] }
        screen.waitUntil(30_000) { !client.restoring }
        screen.runOnIdle {
            check(client.signedIn && client.origin == expectedOrigin && client.account == expectedAccount)
        }
    }
}
