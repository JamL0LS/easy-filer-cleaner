package com.jamlols.easyfilercleaner

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.DocumentsContract
import android.provider.Settings
import android.text.Html
import android.webkit.MimeTypeMap
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import androidx.core.view.WindowInsetsCompat
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.CountDownLatch

/** One screen: the same page as the Windows app, served by the same Python code running inside this app. */
class MainActivity : ComponentActivity() {
    private lateinit var web: WebView
    private var asking: AlertDialog? = null

    private val pickTree = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri ->
        Bridge.picked(uri?.let(::treeToPath))
    }
    private val askLegacy = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Bridge.activity = this
        web = WebView(this).apply {
            setBackgroundColor(0xFF060607.toInt())
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.userAgentString += " EFCAndroid"  // the page switches to phone words and hides PC-only buttons
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    if (request.url.host == "127.0.0.1") return false
                    openOutside(request.url)  // links such as the release page open in the browser
                    return true
                }
            }
        }
        // Android 15 draws apps under the status and navigation bars: pad the page so nothing hides behind them.
        val root = FrameLayout(this).apply { setBackgroundColor(0xFF060607.toInt()); addView(web) }
        root.setOnApplyWindowInsetsListener { v, insets ->
            val bars = WindowInsetsCompat.toWindowInsetsCompat(insets, v)
                .getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        setContentView(root)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                web.evaluateJavascript("window.efcBack ? efcBack() : false") { closed -> if (closed != "true") finish() }
            }
        })
    }

    override fun onDestroy() {
        if (Bridge.activity === this) Bridge.activity = null
        super.onDestroy()
    }

    // Checked on every return to the app, so coming back from the settings screen carries on by itself.
    override fun onResume() {
        super.onResume()
        if (web.url != null) return
        if (hasAccess()) start() else if (asking == null) askAccess()
    }

    private fun hasAccess() =
        if (Build.VERSION.SDK_INT >= 30) Environment.isExternalStorageManager()
        else checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED

    private fun askAccess() {
        asking = AlertDialog.Builder(this)
            .setTitle("Allow access to your files")
            .setMessage("Easy Filer Cleaner looks through your Downloads and storage for big, old and leftover files. " +
                "Android calls this \"All files access\". Nothing is deleted unless you pick it, and deleted files go to the app's Trash first.")
            .setPositiveButton("Allow") { _, _ ->
                asking = null
                if (Build.VERSION.SDK_INT >= 30) {
                    try {
                        startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, Uri.parse("package:$packageName")))
                    } catch (e: ActivityNotFoundException) {
                        startActivity(Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION))
                    }
                } else {
                    askLegacy.launch(arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE, Manifest.permission.WRITE_EXTERNAL_STORAGE))
                }
            }
            .setNegativeButton("Not now") { _, _ -> finish() }
            .setCancelable(false)
            .show()
    }

    private fun start() {
        url?.let { return web.loadUrl(it) }
        Thread {
            val page = try {
                if (!Python.isStarted()) Python.start(AndroidPlatform(applicationContext))
                Python.getInstance().getModule("android_main").callAttr(
                    "start", Bridge, filesDir.path, cacheDir.path, Environment.getExternalStorageDirectory().path
                ).toString().also { url = it }
            } catch (e: Throwable) {
                null.also { runOnUiThread { showError(e) } }
            }
            page?.let { runOnUiThread { web.loadUrl(it) } }
        }.start()
    }

    private fun showError(e: Throwable) {
        val text = Html.escapeHtml(e.stackTraceToString())
        web.loadDataWithBaseURL(null, "<body style='background:#060607;color:#ececf1;font-family:sans-serif'>" +
            "<h3>Easy Filer Cleaner couldn't start</h3><pre style='white-space:pre-wrap'>$text</pre>", "text/html", "utf-8", null)
    }

    fun openOutside(uri: Uri) {
        try { startActivity(Intent(Intent.ACTION_VIEW, uri)) } catch (_: ActivityNotFoundException) { }
    }

    fun launchFolderPicker() = pickTree.launch(null)

    /** "primary:Download/Old" -> /storage/emulated/0/Download/Old; "1A2B-3C4D:Music" -> /storage/1A2B-3C4D/Music */
    private fun treeToPath(uri: Uri): String? {
        if (uri.authority != "com.android.externalstorage.documents") return null  // e.g. a cloud folder: no real path
        val parts = DocumentsContract.getTreeDocumentId(uri).split(":", limit = 2)
        val root = if (parts[0] == "primary") Environment.getExternalStorageDirectory().path else "/storage/${parts[0]}"
        return if (parts.getOrElse(1) { "" }.isEmpty()) root else "$root/${parts[1]}"
    }

    companion object {
        @Volatile private var url: String? = null  // the server outlives the screen: reuse its address
    }
}

/** What the Python side (efc_app.ANDROID) calls for things only Android can do. Runs on Python's threads. */
object Bridge {
    @Volatile var activity: MainActivity? = null
    private var latch: CountDownLatch? = null
    @Volatile private var pickedPath: String? = null

    fun openFile(path: String) = view(File(path), MimeTypeMap.getSingleton()
        .getMimeTypeFromExtension(File(path).extension.lowercase()) ?: "*/*", chooser = true)

    fun installApk(path: String) = view(File(path), "application/vnd.android.package-archive", chooser = false)

    /** A JPEG of a photo the WebView can't show (DNG, HEIC...), at most maxSide pixels wide or tall; null if Android can't read it. */
    @Synchronized  // one at a time: a grid full of 80 MB raw photos would otherwise run out of memory
    fun jpeg(path: String, maxSide: Int): ByteArray? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(path, bounds)
        if (bounds.outWidth <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= maxSide) sample *= 2
        val bmp = BitmapFactory.decodeFile(path, BitmapFactory.Options().apply { inSampleSize = sample }) ?: return null
        return ByteArrayOutputStream().use { out ->
            bmp.compress(Bitmap.CompressFormat.JPEG, 85, out)
            bmp.recycle()
            out.toByteArray()
        }
    }

    /** Blocks until the person picks a folder or backs out (then null). */
    fun pickFolder(): String? {
        val a = activity ?: return null
        val l = CountDownLatch(1)
        latch = l
        pickedPath = null
        a.runOnUiThread { a.launchFolderPicker() }
        l.await()
        return pickedPath
    }

    fun picked(path: String?) {
        pickedPath = path
        latch?.countDown()
    }

    private fun view(file: File, mime: String, chooser: Boolean) {
        val a = activity ?: return
        val uri = FileProvider.getUriForFile(a, "${a.packageName}.files", file)
        val intent = Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            a.startActivity(if (chooser) Intent.createChooser(intent, file.name) else intent)
        } catch (_: ActivityNotFoundException) { }
    }
}
