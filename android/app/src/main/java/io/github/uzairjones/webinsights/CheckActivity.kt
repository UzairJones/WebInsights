package io.github.uzairjones.webinsights

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.Messenger
import android.os.Process
import android.os.ResultReceiver
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.webkit.CookieManager
import android.webkit.GeolocationPermissions
import android.webkit.HttpAuthHandler
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import android.window.OnBackInvokedDispatcher
import androidx.webkit.ProxyConfig
import androidx.webkit.ProxyController
import androidx.webkit.WebViewFeature

/**
 * Shows a website while the engine watches it. Runs in a process of its own, with a web view that kept nothing from before and never
 * sees anything of the user: no permissions, no files, no cookies of other browsers. The process ends with this window.
 *
 * The engine watches through the socket for developer tools. Android only opens that for this app itself, and for a computer that the
 * user gave access to this phone. It is on in this process alone.
 */
class CheckActivity : Activity() {
    private lateinit var view: WebView
    private lateinit var title: TextView
    private lateinit var line: TextView
    private var answer: ResultReceiver? = null
    private var hidden = false
    private var opened = false

    private val anchor = object : ServiceConnection {
        override fun onServiceConnected(name: ComponentName, binder: IBinder) = Unit

        override fun onServiceDisconnected(name: ComponentName) = finish()      // without the engine nobody watches
    }

    private val hears = Messenger(Handler(Looper.getMainLooper()) { message ->
        when (message.what) {
            TELL -> message.data.getString("line").orEmpty().split("\n").let { (first, second) ->
                title.text = first
                line.text = second
            }
            CLOSE -> finish()
        }
        true
    })

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        @Suppress("DEPRECATION")
        answer = intent.getParcelableExtra("answer")
        if (state != null || answer == null) return finish()        // Android ended this process in the meantime, so the visit is lost
        hidden = intent.getBooleanExtra("hidden", true)
        bindService(Intent(this, Anchor::class.java), anchor, Context.BIND_AUTO_CREATE or Context.BIND_IMPORTANT)
        WebView.setWebContentsDebuggingEnabled(true)
        view = WebView(this)
        settle()
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            addView(bar())
            addView(FrameLayout(context).apply {
                addView(view, MATCH_PARENT, MATCH_PARENT)
                if (hidden) addView(curtain(), MATCH_PARENT, MATCH_PARENT)
            }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            keepClearOfBars(this)
        })
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT) { back() }
        keepQuiet { if (!isDestroyed) view.loadUrl("about:blank") }
    }

    // ------------------------------------------------------------ the web view

    @SuppressLint("SetJavaScriptEnabled")       // it has to show websites as a browser does
    private fun settle() {
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            loadWithOverviewMode = true
            useWideViewPort = true
            builtInZoomControls = true
            displayZoomControls = false
            mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        }
        CookieManager.getInstance().setAcceptThirdPartyCookies(view, true)      // as Chrome does, unless the user turned that off
        view.setDownloadListener { _, _, _, _, _ -> if (!hidden) Toast.makeText(this, R.string.no_downloads, Toast.LENGTH_SHORT).show() }
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = request.url.scheme?.lowercase() !in listOf("http", "https")

            override fun onPageStarted(view: WebView, url: String, icon: Bitmap?) = ready()

            override fun onPageFinished(view: WebView, url: String) = ready()

            override fun onReceivedHttpAuthRequest(view: WebView, handler: HttpAuthHandler, host: String, realm: String) = handler.cancel()

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                finish()
                return true
            }
        }
        view.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) = request.deny()

            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) = callback.invoke(origin, false, false)

            // Nobody is there to answer during a check
            override fun onJsAlert(view: WebView, url: String, text: String, result: JsResult) = hidden.also { if (it) result.cancel() }

            override fun onJsConfirm(view: WebView, url: String, text: String, result: JsResult) = hidden.also { if (it) result.cancel() }

            override fun onJsPrompt(view: WebView, url: String, text: String, given: String?, result: JsPromptResult) = hidden.also { if (it) result.cancel() }

            override fun onJsBeforeUnload(view: WebView, url: String, text: String, result: JsResult) = true.also { result.confirm() }
        }
    }

    /**
     * By itself, the web view asks Google about the fields it sees in websites. No website does that, so it leads nowhere here. If the
     * network has a proxy that everything has to go through, that has to stay as it is.
     */
    @SuppressLint("RequiresFeature")        // both are asked for in the first line
    private fun keepQuiet(done: Runnable) {
        val possible = WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE) && WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE_REVERSE_BYPASS)
        if (!possible || System.getProperty("http.proxyHost") != null) return done.run()
        val only = ProxyConfig.Builder().addProxyRule("127.0.0.1:9").addBypassRule("content-autofill.googleapis.com").setReverseBypassEnabled(true).build()
        ProxyController.getInstance().setProxyOverride(only, ::runOnUiThread, done)
    }

    /** The engine can start watching: it does before the first address is opened. */
    private fun ready() {
        if (opened) return
        opened = true
        answer?.send(OPENED, Bundle().apply {
            putInt("process", Process.myPid())
            putParcelable("messenger", hears)
        })
    }

    // ------------------------------------------------------------ around it

    private fun bar() = LinearLayout(this).apply {
        gravity = Gravity.CENTER_VERTICAL
        setPadding(size(16), size(10), size(12), size(10))
        title = TextView(context).apply {
            setText(if (hidden) R.string.checking else R.string.opening)
            setTextColor(Color.WHITE)
            textSize = 17f
            typeface = Typeface.DEFAULT_BOLD
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        line = TextView(context).apply {
            setTextColor(Color.rgb(0xDD, 0xD6, 0xE8))
            textSize = 14f
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        addView(LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            addView(title)
            addView(line)
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        addView(TextView(context).apply {
            setText(if (hidden) R.string.stop else R.string.done)
            setTextColor(Color.WHITE)
            textSize = 16f
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            minHeight = size(48)
            minWidth = size(80)
            background = GradientDrawable().apply {
                setColor(Color.rgb(0x7C, 0x3A, 0xED))
                cornerRadius = size(12).toFloat()
            }
            isClickable = true
            isFocusable = true
            contentDescription = text
            setOnClickListener { stop() }
        }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = size(12) })
    }

    /** During a check nothing may be touched, or it would no longer show what the website does by itself. */
    private fun curtain() = View(this).apply {
        setBackgroundColor(Color.argb(0x30, 0, 0, 0))
        isClickable = true
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    private fun size(dp: Int) = (dp * resources.displayMetrics.density).toInt()

    /** Tells the engine, which reads the cookies a last time and then closes this window. */
    private fun stop() {
        answer?.send(STOP, null)
        line.setText(R.string.closing)
        line.postDelayed({ finish() }, 6000)
    }

    private fun back() {
        if (!hidden && view.canGoBack()) view.goBack() else stop()
    }

    @SuppressLint("GestureBackNavigation")      // newer ones use the callback
    @Deprecated("Only used before Android 13")
    override fun onBackPressed() = back()

    override fun onDestroy() {
        super.onDestroy()
        if (this::view.isInitialized) view.destroy()
        answer?.send(CLOSED, null)
        Process.killProcess(Process.myPid())        // then everything that was kept is deleted: see Phone
    }

    companion object {
        const val OPENED = 1
        const val STOP = 2
        const val CLOSED = 3
        const val TELL = 4
        const val CLOSE = 5
    }
}
