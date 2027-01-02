package io.github.uzairjones.webinsights

import android.app.Service
import android.content.Intent
import android.os.Binder

/**
 * Does nothing. While a website is open, its window holds on to this, because Android then keeps the process with the engine as well as
 * the one in front. Otherwise a website that needs much memory could make Android end the engine, and the check would be lost.
 */
class Anchor : Service() {
    override fun onBind(intent: Intent) = Binder()
}
