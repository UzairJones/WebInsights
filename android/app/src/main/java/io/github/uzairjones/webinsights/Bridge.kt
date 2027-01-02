package io.github.uzairjones.webinsights

import android.webkit.JavascriptInterface
import org.json.JSONObject
import java.util.concurrent.Executors

/**
 * What the pages can call: one question, answered later. Only this app's own pages are ever shown in the web view that has it, and
 * nothing in it can load anything from elsewhere: see Pages.
 */
class Bridge(private val screen: MainActivity) {
    private val workers = Executors.newFixedThreadPool(3)

    @JavascriptInterface
    fun ask(number: Int, name: String, given: String) {
        workers.execute {
            val answer = try {
                "answer($number, ${JSONObject.quote(screen.app.ask(name, given))})"       // as a text, which the pages take apart: JSON isn't quite JavaScript
            } catch (_: Exception) {
                "answer($number, null, true)"
            }
            screen.run(answer)
        }
    }

    /** Whether the back button has a page to go back to. */
    @JavascriptInterface
    fun inside(yes: Boolean) = screen.runOnUiThread { screen.setInside(yes) }

    @JavascriptInterface
    fun dark(): Boolean = screen.isDark()

    fun close() = workers.shutdownNow()
}
