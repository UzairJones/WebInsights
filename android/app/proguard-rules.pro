# The pages call this by name
-keepclassmembers class io.github.uzairjones.webinsights.Bridge { @android.webkit.JavascriptInterface public *; }
# The Python engine calls these by name
-keep class io.github.uzairjones.webinsights.Phone { public *; }
