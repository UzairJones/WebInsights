package io.github.uzairjones.webinsights

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.TextView
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature
import java.io.File
import java.io.IOException
import java.util.regex.Pattern

/** The window with the pages. */
class MainActivity : Activity() {
    val app get() = application as App
    private lateinit var frame: FrameLayout
    private var view: WebView? = null
    private var bridge: Bridge? = null
    private var inside = false
    private var saving: File? = null
    private val goBack by lazy { if (Build.VERSION.SDK_INT >= 33) OnBackInvokedCallback { run("back()") } else null }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        Phone.screen = java.lang.ref.WeakReference(this)
        saving = state?.getString("saving")?.let(::File)
        frame = FrameLayout(this).apply { setBackgroundColor(Color.BLACK) }
        setContentView(frame)
        keepClearOfBars(frame)
        if (state == null) take(intent)
        open()
    }

    @SuppressLint("SetJavaScriptEnabled")       // these are this app's own pages: see Pages
    private fun open() {
        val newest = try {
            Regex("Chrome/(\\d+)").find(WebSettings.getDefaultUserAgent(this))?.groupValues?.get(1)?.toInt() ?: 0
        } catch (_: Exception) {        // there is no web view, or it is being updated right now
            0
        }
        if (newest < OLDEST) return say(getString(R.string.old_web_view))
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true)        // for the tests
        val made = WebView(this)
        made.setBackgroundColor(Color.BLACK)
        made.settings.apply {
            javaScriptEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            minimumFontSize = 1        // otherwise very large letters can't be made to fit in the bar at the bottom
            minimumLogicalFontSize = 1
            blockNetworkLoads = false       // everything is answered in Pages, before it gets to the network
            setSupportMultipleWindows(false)
            setGeolocationEnabled(false)
            if (Build.VERSION.SDK_INT >= 26) safeBrowsingEnabled = false        // there is nothing to check in the pages
        }
        made.webViewClient = Pages(assets) { reopen() }
        bridge = Bridge(this).also { made.addJavascriptInterface(it, "app") }
        made.isVerticalScrollBarEnabled = false
        made.overScrollMode = View.OVER_SCROLL_NEVER
        frame.removeAllViews()
        frame.addView(made, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        view = made
        shutOff { if (view === made) made.loadUrl(Pages.HOME) }
    }

    /**
     * Leaves the web view no way out. The pages don't need one: Pages answers everything. But by itself, it asks Google about the
     * fields it sees in them. Nothing can listen at the address where this leads to, because apps don't get ports below 1024.
     */
    private fun shutOff(done: Runnable) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) return done.run()
        ProxyController.getInstance().setProxyOverride(ProxyConfig.Builder().addProxyRule("127.0.0.1:9").removeImplicitRules().build(), ::runOnUiThread, done)
    }

    private fun shut() {
        bridge?.close()
        view?.let { frame.removeView(it); it.destroy() }
        view = null
    }

    private fun reopen() {
        shut()
        setInside(false)
        if (!isFinishing) open()
    }

    private fun say(text: String) {
        val space = (24 * resources.displayMetrics.density).toInt()
        frame.removeAllViews()
        frame.addView(TextView(this).apply {
            this.text = text
            textSize = 17f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            setPadding(space, space, space, space)
        }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    /** Runs a line of script in the pages. */
    fun run(script: String) = runOnUiThread { view?.evaluateJavascript(script, null) }

    fun isDark() = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES

    override fun onConfigurationChanged(now: Configuration) {
        super.onConfigurationChanged(now)
        run("theme(${isDark()})")
    }

    // ------------------------------------------------------------ the back button

    fun setInside(yes: Boolean) {
        if (Build.VERSION.SDK_INT >= 33 && yes != inside) {
            val callback = goBack!!
            if (yes) onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, callback)
            else onBackInvokedDispatcher.unregisterOnBackInvokedCallback(callback)
        }
        inside = yes
    }

    @SuppressLint("GestureBackNavigation")      // newer ones use the callback
    @Deprecated("Only used before Android 13")
    override fun onBackPressed() {
        @Suppress("DEPRECATION")
        if (inside) run("back()") else super.onBackPressed()
    }

    // ------------------------------------------------------------ addresses from other apps

    override fun onNewIntent(next: Intent) {
        super.onNewIntent(next)
        take(next)
        run("shared()")
    }

    private fun take(from: Intent?) {
        if (from?.action != Intent.ACTION_SEND || from.type != "text/plain") return
        val text = try {
            from.getStringExtra(Intent.EXTRA_TEXT).orEmpty().take(10_000)
        } catch (_: RuntimeException) {         // another app put something in that can't be read
            return
        }
        val found = ADDRESS.matcher(text)
        Phone.sharedAddress = if (found.find()) found.group().take(2000) else text.trim().take(200)
    }

    // ------------------------------------------------------------ files

    fun save(file: File, name: String, type: String) {
        saving = file
        try {
            @Suppress("DEPRECATION")
            startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(type).putExtra(Intent.EXTRA_TITLE, name), SAVE)
        } catch (_: ActivityNotFoundException) {
            file.delete()
            run("toast('This phone has no app to choose a folder with.')")
        }
    }

    @Deprecated("The newer way needs a library")
    override fun onActivityResult(request: Int, result: Int, data: Intent?) {
        val file = saving
        val place = data?.data
        if (request != SAVE || file == null) return
        saving = null
        if (result != RESULT_OK || place == null) {
            file.delete()
            return
        }
        Thread {
            val done = try {
                contentResolver.openOutputStream(place, "wt")!!.use { out -> file.inputStream().use { it.copyTo(out) } }
                true
            } catch (_: IOException) {
                false
            } catch (_: SecurityException) {
                false
            }
            file.delete()
            run(if (done) "toast('Saved.')" else "toast('It could not be saved there.')")
        }.start()
    }

    override fun onSaveInstanceState(state: Bundle) {
        super.onSaveInstanceState(state)
        saving?.let { state.putString("saving", it.path) }
    }

    override fun onDestroy() {
        shut()
        super.onDestroy()
    }

    private companion object {
        const val SAVE = 1
        const val OLDEST = 74       // of Chromium, in which the pages were tested
        val ADDRESS: Pattern = Pattern.compile("https?://[^\\s<>\"]+", Pattern.CASE_INSENSITIVE)
    }
}
