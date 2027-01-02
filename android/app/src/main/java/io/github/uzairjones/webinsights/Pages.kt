package io.github.uzairjones.webinsights

import android.content.res.AssetManager
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import java.io.ByteArrayInputStream
import java.io.IOException

/** This app's own pages, straight from the app. The web view that shows them never gets anything from the internet, and never goes anywhere else. */
class Pages(private val assets: AssetManager, private val crashed: () -> Unit) : WebViewClient() {
    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val name = request.url.path.orEmpty().removePrefix("/")
        val type = TYPES[name.substringAfterLast('.')]
        if (request.method == "GET" && request.url.scheme == "https" && request.url.host == HOST && type != null && '/' !in name) {
            try {
                return WebResourceResponse(type, if (type.startsWith("font")) null else "utf-8", 200, "OK", HEADERS, assets.open("web/$name"))
            } catch (_: IOException) {
                // There is no such page
            }
        }
        return WebResourceResponse("text/plain", "utf-8", 404, "Not found", HEADERS, ByteArrayInputStream(ByteArray(0)))
    }

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

    override fun onRenderProcessGone(view: WebView, detail: android.webkit.RenderProcessGoneDetail): Boolean {
        crashed()
        return true
    }

    companion object {
        private const val HOST = "webinsights.invalid"      // a name that can't exist on the internet
        const val HOME = "https://$HOST/index.html"
        private val TYPES = mapOf("html" to "text/html", "css" to "text/css", "js" to "text/javascript", "woff2" to "font/woff2")
        private val HEADERS = mapOf("X-Content-Type-Options" to "nosniff", "Cache-Control" to "no-store")
    }
}
