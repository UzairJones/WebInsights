package io.github.uzairjones.webinsights

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Message
import android.os.Messenger
import android.os.Process
import android.os.RemoteException
import android.os.ResultReceiver
import android.os.SystemClock
import android.webkit.WebSettings
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.lang.ref.WeakReference
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** What the engine may ask of the app. Python calls these by name, and never on the main thread. */
object Phone {
    lateinit var app: App
    var screen = WeakReference<MainActivity>(null)

    /** An address that another app shared with this one. Handed out once. */
    @Volatile var sharedAddress = ""

    private class Visit {
        val opened = CountDownLatch(1)
        var process = 0
        var messenger: Messenger? = null
    }

    private var visit: Visit? = null
    private val cleaner = Executors.newSingleThreadExecutor { Thread(it, "cleaner") }

    private class Answer(private val visit: Visit) : ResultReceiver(null) {
        override fun onReceiveResult(code: Int, data: Bundle?) {
            when (code) {
                CheckActivity.OPENED -> {
                    visit.process = data?.getInt("process") ?: 0
                    @Suppress("DEPRECATION")
                    visit.messenger = data?.getParcelable("messenger")
                    visit.opened.countDown()
                }
                CheckActivity.STOP -> Thread { runCatching { app.engine.get().callAttr("stop_browsing") } }.start()
                CheckActivity.CLOSED -> visit.opened.countDown()
            }
        }
    }

    /** Opens an empty web view in a process of its own, and returns the number of that process. 0 when it didn't open. */
    fun openBrowser(hidden: Boolean): Int {
        closeBrowser(0)
        cleaner.submit { endChecks() }.get()        // a window that opens while the old process is ending would go with it
        val now = Visit()
        synchronized(this) { visit = now }
        val from = screen.get() ?: return 0
        from.runOnUiThread {
            from.startActivity(Intent(app, CheckActivity::class.java).putExtra("hidden", hidden).putExtra("dark", from.isDark()).putExtra("answer", Answer(now)))
        }
        now.opened.await(20, TimeUnit.SECONDS)
        if (now.process == 0) closeBrowser(0)
        return now.process
    }

    /** Closes the web view in that process, or whichever is open for 0, and deletes everything that websites kept in it. */
    fun closeBrowser(process: Int) {
        val open = synchronized(this) { visit?.takeIf { process == 0 || it.process == process }?.also { visit = null } } ?: return
        send(open, Message.obtain(null, CheckActivity.CLOSE))
        cleaner.execute {
            endChecks()
            app.forgetWebsites()
        }
    }

    /** Waits until the process for checks has ended, which it does by itself once its window is closed. If that takes too long, it is ended here. */
    private fun endChecks() {
        val begun = SystemClock.elapsedRealtime()
        while (true) {
            val process = app.processForChecks() ?: return
            val passed = SystemClock.elapsedRealtime() - begun
            if (passed > 8000) return
            if (passed > 4000) Process.killProcess(process)
            SystemClock.sleep(50)
        }
    }

    /** A line above the website: what was found so far. */
    fun tell(line: String) {
        val now = synchronized(this) { visit } ?: return
        send(now, Message.obtain(null, CheckActivity.TELL).apply { data = Bundle().apply { putString("line", line) } })
    }

    private fun send(to: Visit, message: Message) {
        try {
            to.messenger?.send(message)
        } catch (_: RemoteException) {
            // It closed by itself
        }
    }

    fun about(): String {
        val metrics = app.resources.displayMetrics
        return JSONObject()
            .put("version", BuildConfig.VERSION_NAME)
            .put("android", Build.VERSION.RELEASE)
            .put("model", Build.MODEL)
            .put("agent", WebSettings.getDefaultUserAgent(app))
            .put("screen", JSONArray(listOf(metrics.widthPixels, metrics.heightPixels).map { Math.round(it / metrics.density) }))
            .toString()
    }

    fun shared(): String = sharedAddress.also { sharedAddress = "" }

    /** Opens an address in the user's own browser. */
    fun openLink(address: String): Boolean {
        val from = screen.get() ?: return false
        if (!address.startsWith("https://")) return false
        return try {
            from.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(address)))
            true
        } catch (_: ActivityNotFoundException) {
            false
        }
    }

    /** Lets the user choose where a file goes. It is deleted here once it's there. */
    fun save(path: String, name: String, type: String): Boolean {
        val from = screen.get() ?: return false
        from.runOnUiThread { from.save(File(path), name, type) }
        return true
    }
}
