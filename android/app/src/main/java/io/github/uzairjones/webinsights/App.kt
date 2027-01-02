package io.github.uzairjones.webinsights

import android.app.ActivityManager
import android.app.Application
import android.os.Build
import android.os.Process
import android.util.Log
import android.webkit.WebView
import com.chaquo.python.PyException
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.Future

/**
 * Runs in two processes. The main one has the pages and the engine, and never opens a website. The other one opens the websites that
 * are checked, and has nothing of the user: see CheckActivity.
 */
class App : Application() {
    /** The engine, which takes a second or two to start. */
    lateinit var engine: Future<PyObject>
        private set

    private val checking by lazy { nameOfProcess().endsWith(CHECKS) }

    override fun onCreate() {
        super.onCreate()
        if (checking) {
            forgetWebsites()
            if (Build.VERSION.SDK_INT >= 28) WebView.setDataDirectorySuffix(SUFFIX.drop(1))
            return
        }
        Phone.app = this
        // Left behind when the phone was switched off during a check
        Thread { if (processForChecks() == null) forgetWebsites() }.start()
        engine = Executors.newSingleThreadExecutor { Thread(it, "engine") }.submit(Callable {
            if (!Python.isStarted()) Python.start(AndroidPlatform(this))
            Python.getInstance().getModule("main").also { it.callAttr("start", Phone, File(filesDir, "webinsights").path) }
        })
    }

    /** Before Android 9, both processes would share one folder for their web views. This gives the checks their own. */
    override fun getDir(name: String, mode: Int): File = super.getDir(if (checking && Build.VERSION.SDK_INT < 28) name + SUFFIX else name, mode)

    /** One question from the pages, answered as JSON. */
    fun ask(name: String, given: String): String = try {
        engine.get().callAttr("call", name, given).toString()
    } catch (e: Exception) {
        Log.e("WebInsights", "$name failed", if (e is PyException) e else e.cause ?: e)
        throw e
    }

    /** Deletes everything that websites kept in the web view for checks. Only while that isn't open. */
    fun forgetWebsites() {
        for (folder in listOf(File(applicationInfo.dataDir), cacheDir)) {
            folder.listFiles { file -> file.name.lowercase().endsWith("webview$SUFFIX") }.orEmpty().forEach { it.deleteRecursively() }
        }
    }

    private fun nameOfProcess(): String {
        if (Build.VERSION.SDK_INT >= 28) return getProcessName()
        return processes().firstOrNull { it.pid == Process.myPid() }?.processName ?: packageName
    }

    /** The number of the process that opens websites, or null. Android is asked, because newer versions hide it from this one in /proc. */
    fun processForChecks(): Int? = processes().firstOrNull { it.processName.endsWith(CHECKS) }?.pid

    /** Those of this app. Android doesn't tell about others. */
    private fun processes() = (getSystemService(ACTIVITY_SERVICE) as ActivityManager).runningAppProcesses.orEmpty()

    private companion object {
        const val CHECKS = ":check"
        const val SUFFIX = "_check"
    }
}
