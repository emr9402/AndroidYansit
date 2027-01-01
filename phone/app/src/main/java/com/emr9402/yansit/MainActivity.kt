package com.emr9402.yansit

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

class MainActivity : Activity() {
    private lateinit var info: TextView
    private lateinit var btn: Button

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.BLACK)
            setPadding(48, 48, 48, 48)
        }
        TextView(this).apply {
            text = "AndroidYansit"; textSize = 26f; setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }.also { root.addView(it) }
        info = TextView(this).apply {
            textSize = 16f; setTextColor(Color.LTGRAY); gravity = Gravity.CENTER
            setPadding(0, 32, 0, 32)
        }
        root.addView(info)
        btn = Button(this).apply { setOnClickListener { toggle() } }
        root.addView(btn)
        setContentView(root)
        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    override fun onResume() { super.onResume(); refresh() }

    private fun refresh() {
        if (CaptureService.running) {
            btn.text = "Yansıtmayı Durdur"
            info.text = "Yayın açık.\nAynı Wi-Fi'deki bir tarayıcıdan açın:\n\nhttp://${CaptureService.localIp()}:${CaptureService.PORT}"
        } else {
            btn.text = "Yansıtmayı Başlat"
            info.text = "Ekranınızı Wi-Fi üzerinden tarayıcıya yansıtır."
        }
    }

    private fun toggle() {
        if (CaptureService.running) {
            stopService(Intent(this, CaptureService::class.java))
            btn.postDelayed({ refresh() }, 300)
        } else {
            val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
            startActivityForResult(mpm.createScreenCaptureIntent(), 42)
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        super.onActivityResult(req, res, data)
        if (req == 42 && res == RESULT_OK && data != null) {
            val i = Intent(this, CaptureService::class.java)
                .putExtra("code", res).putExtra("data", data)
            startForegroundService(i)
            btn.postDelayed({ refresh() }, 500)
        }
    }
}
